import sys
from pathlib import Path

from rich.panel import Panel
from rich.table import Table

from src.config.settings import (
    load_config, save_config, populate_from_naukri_profile,
    get_naukri_username, get_naukri_password, get_gemini_api_key, get_nauk_at,
    AppConfig, CONFIG_PATH, ENV_PATH,
)
from src.client.naukri_auth import NaukriAuth
from src.client.job_client import JobClient
from src.client.profile_client import ProfileClient
from src.db.tracker import JobTracker
from src.agent.orchestrator import run_agent
from src.utils.logger import console, info, success, error, warning


BANNER = """
[bold cyan]╔══════════════════════════════════════════╗
║     Naukri Job Automation Agent          ║
║     Powered by LangChain + Gemini        ║
╚══════════════════════════════════════════╝[/bold cyan]
"""


def setup_env() -> None:
    """Create .env file with credentials if it doesn't exist."""
    console.print(BANNER)
    console.print("[bold]First-time setup[/bold]\n")
    console.print("[dim]Your skills, experience, CTC, and all profile data will be")
    console.print("auto-fetched from your Naukri profile after login. No manual entry needed.[/dim]\n")

    username = input("Naukri email/mobile: ").strip()
    password = input("Naukri password: ").strip()
    gemini_key = input("Gemini API key (free at aistudio.google.com, Enter to skip): ").strip()

    lines = [
        "# Naukri Credentials",
        f"NAUKRI_USERNAME={username}",
        f"NAUKRI_PASSWORD={password}",
        "",
        "# Gemini API Key",
        f"GEMINI_API_KEY={gemini_key}",
        "",
        "# Session tokens (auto-updated after login)",
        "NAUK_AT=",
        "NAUK_RT=",
    ]
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    success(f"Credentials saved to .env")

    # Reload env vars
    import os
    os.environ["NAUKRI_USERNAME"] = username
    os.environ["NAUKRI_PASSWORD"] = password
    if gemini_key:
        os.environ["GEMINI_API_KEY"] = gemini_key


def setup_preferences() -> AppConfig:
    """Optional: let user override search preferences. Mostly auto-detected."""
    config = load_config()

    console.print("\n[bold]Optional search preferences[/bold] (press Enter to auto-detect from your Naukri profile)\n")

    keywords = input("Job keywords (comma-separated, or Enter to auto-detect from skills): ").strip()
    if keywords:
        config.search.keywords = [k.strip() for k in keywords.split(",") if k.strip()]

    locations = input("Preferred locations (comma-separated, or Enter to use profile): ").strip()
    if locations:
        config.search.locations = [l.strip() for l in locations.split(",") if l.strip()]

    expected = input("Expected CTC override (e.g., '12 LPA', or Enter to use profile): ").strip()
    if expected:
        config.expected_ctc_override = expected

    threshold = input("Min AI score to suggest jobs (0-100, default 50): ").strip()
    if threshold.isdigit():
        config.apply.score_threshold = int(threshold)

    save_config(config)
    return config


def _show_fetched_profile(profile) -> None:
    table = Table(title="Your Naukri Profile (Auto-Fetched)", show_header=False)
    table.add_column("Field", style="cyan")
    table.add_column("Value", style="white")
    table.add_row("Name", profile.name)
    table.add_row("Email", profile.email)
    table.add_row("Current Role", f"{profile.current_designation} at {profile.current_company}")
    table.add_row("Location", profile.current_location)
    table.add_row("Experience", profile.total_experience)
    table.add_row("Current CTC", profile.current_ctc)
    table.add_row("Expected CTC", profile.expected_ctc)
    table.add_row("Notice Period", profile.notice_period)
    table.add_row("Skills", ", ".join(profile.skills[:10]) + ("..." if len(profile.skills) > 10 else ""))
    table.add_row("IT Skills", ", ".join(profile.it_skills[:8]) + ("..." if len(profile.it_skills) > 8 else ""))
    table.add_row("Pref. Locations", ", ".join(profile.preferred_locations) if profile.preferred_locations else "Not set")
    table.add_row("Profile Score", f"{profile.profile_score}/100")
    if profile.education:
        edu = profile.education[0]
        table.add_row("Education", f"{edu.get('degree', '')} — {edu.get('institution', '')}")
    if profile.employment:
        table.add_row("Employment", f"{len(profile.employment)} position(s)")
    table.add_row("Headline", (profile.headline[:80] + "...") if len(profile.headline) > 80 else profile.headline)
    console.print(table)
    console.print()


def show_status(config: AppConfig) -> None:
    table = Table(title="Current Settings", show_header=False)
    table.add_column("Setting", style="cyan")
    table.add_column("Value", style="white")
    table.add_row("Naukri User", get_naukri_username() or "[red]not set[/red]")
    table.add_row("Gemini API", "[green]configured[/green]" if get_gemini_api_key() else "[yellow]not set (no AI scoring)[/yellow]")
    table.add_row("Keywords", ", ".join(config.search.keywords) or "[dim]auto-detect[/dim]")
    table.add_row("Locations", ", ".join(config.search.locations) or "[dim]auto-detect[/dim]")
    table.add_row("Score Threshold", str(config.apply.score_threshold))
    table.add_row("Daily Limit", str(config.apply.daily_limit))
    table.add_row("Session", "[green]active[/green]" if get_nauk_at() else "[yellow]needs login[/yellow]")
    if config.user_data.name:
        table.add_row("Cached Profile", f"{config.user_data.name} — {config.user_data.current_designation}")
    console.print(table)


def _prompt_cookie_login(auth: NaukriAuth) -> None:
    console.print("\n[bold yellow]Login requires a browser cookie (Naukri uses BotGuard protection).[/bold yellow]")
    console.print("[dim]Steps:[/dim]")
    console.print("[dim]  1. Open naukri.com in Chrome and log in[/dim]")
    console.print("[dim]  2. Press F12 → Application → Cookies → naukri.com[/dim]")
    console.print("[dim]  3. Copy the value of 'nauk_at'[/dim]")
    console.print()
    cookie = input("Paste nauk_at cookie value: ").strip()
    if not cookie:
        error("No token provided. Cannot continue.")
        sys.exit(1)
    auth.from_browser_cookies(cookie)
    if not auth.restore_session():
        error("Token is invalid or expired. Try copying it again.")
        sys.exit(1)


def main() -> None:
    console.print(BANNER)

    # Step 1: Ensure .env exists with credentials
    if not ENV_PATH.exists() or not get_naukri_username():
        setup_env()

    # Step 2: Load preferences (config.json)
    if not CONFIG_PATH.exists():
        config = setup_preferences()
    else:
        config = load_config()
        show_status(config)

    if not get_naukri_username() or not get_naukri_password():
        error("No Naukri credentials found in .env file.")
        setup_env()

    if not get_gemini_api_key():
        warning("No Gemini API key in .env — AI scoring will be disabled, all jobs shown.")

    # Step 3: Authenticate (priority: restore+refresh → login with vid → cookie fallback)
    auth = NaukriAuth()

    if not auth.restore_session():
        info("Logging in to Naukri...")
        if not auth.login():
            _prompt_cookie_login(auth)

    session, _ = auth.get_authenticated_session()
    token = auth.token

    # Step 4: Initialize clients
    job_client = JobClient(session, token, refresh_token_fn=auth.refresh_session)
    profile_client = ProfileClient(session, token)
    tracker = JobTracker()

    # Step 5: Fetch full profile from Naukri (source of truth)
    naukri_profile = profile_client.fetch_full_profile()
    if naukri_profile:
        config = populate_from_naukri_profile(config, naukri_profile)
        save_config(config)
        _show_fetched_profile(naukri_profile)
    else:
        warning("Could not fetch Naukri profile.")
        if not config.user_data.name:
            error("No cached profile data either. Cannot proceed.")
            sys.exit(1)
        info("Using cached profile data from last session.")

    success("All systems ready!")
    console.print()

    # Step 6: Run the LangChain agent
    try:
        run_agent(config, job_client, profile_client, tracker)
    except KeyboardInterrupt:
        info("\nShutting down...")
    finally:
        tracker.close()
        info("Session ended. Applied jobs saved in database.")


if __name__ == "__main__":
    main()
