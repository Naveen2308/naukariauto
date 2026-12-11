from rich.console import Console
from rich.theme import Theme

theme = Theme({
    "info": "cyan",
    "success": "bold green",
    "warning": "bold yellow",
    "error": "bold red",
    "job_title": "bold white",
    "company": "dim white",
    "score_high": "bold green",
    "score_mid": "yellow",
    "score_low": "red",
})

console = Console(theme=theme)


def info(msg: str) -> None:
    console.print(f"[info]ℹ {msg}[/info]")


def success(msg: str) -> None:
    console.print(f"[success]✓ {msg}[/success]")


def warning(msg: str) -> None:
    console.print(f"[warning]⚠ {msg}[/warning]")


def error(msg: str) -> None:
    console.print(f"[error]✗ {msg}[/error]")
