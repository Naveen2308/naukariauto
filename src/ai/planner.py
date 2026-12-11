import random
import re
from typing import Optional

from src.ai.json_utils import parse_llm_json
from src.config.settings import AppConfig, get_gemini_api_key
from src.utils.logger import warning


def _parse_experience_years(config: AppConfig) -> int:
    raw = config.user_data.total_experience or ""
    match = re.search(r"\d+", raw)
    if match:
        return int(match.group(0))
    return config.search.experience_min


def _build_diverse_candidates(config: AppConfig) -> list[tuple[str, str]]:
    """Build varied (keyword, search_type) pairs derived purely from the user's actual profile."""
    u = config.user_data
    it_skills = [s.strip() for s in (u.it_skills or []) if s.strip()]
    key_skills = [s.strip() for s in (u.skills or []) if s.strip()]

    candidates: list[tuple[str, str]] = []

    # 1. Role from profile — the user's actual designation and natural variations
    if u.current_designation:
        candidates.append((u.current_designation, "role"))

    # 2. Single-skill developer queries from actual IT skills
    for s in it_skills[:10]:
        candidates.append((f"{s} developer", "tech_stack"))

    # 3. Multi-skill combinations from actual skills
    if len(it_skills) >= 2:
        for i in range(0, min(len(it_skills) - 1, 8), 2):
            candidates.append((f"{it_skills[i]} {it_skills[i + 1]}", "skill_combo"))
        if len(it_skills) >= 3:
            candidates.append((f"{it_skills[0]} {it_skills[2]}", "skill_combo"))

    # 4. Key skills that aren't IT skills (domain knowledge, soft skills that map to roles)
    for s in key_skills[:5]:
        if s.lower() not in {sk.lower() for sk in it_skills}:
            candidates.append((s, "role"))

    # 5. Manual seed keywords if auto-detect is off
    if not config.search.auto_detect_from_profile:
        for kw in config.search.keywords:
            if kw.strip():
                candidates.append((kw.strip(), "custom"))

    # Deduplicate preserving order
    seen: set[str] = set()
    unique: list[tuple[str, str]] = []
    for kw, stype in candidates:
        low = kw.lower()
        if low not in seen:
            seen.add(low)
            unique.append((kw, stype))
    return unique or ([(u.current_designation, "role")] if u.current_designation else [("Software Developer", "role")])


def _default_search_plan(
    config: AppConfig,
    max_queries: Optional[int] = None,
    recent_searches: Optional[list[dict]] = None,
) -> list[dict]:
    u = config.user_data
    exp = _parse_experience_years(config)
    raw_locs = (
        (u.preferred_locations or ([u.current_location] if u.current_location else []))
        if config.search.auto_detect_from_profile
        else (config.search.locations or u.preferred_locations or ([u.current_location] if u.current_location else []))
    )
    locations = list(dict.fromkeys([
        loc.split("/")[0].strip()
        for loc in raw_locs
        if loc and loc.strip()
    ]))
    if not locations:
        locations = [""]

    recent_pairs = {
        (str(s.get("query", "")).strip().lower(), str(s.get("location", "")).strip().lower())
        for s in (recent_searches or [])[:15]
    }

    kw_candidates = _build_diverse_candidates(config)
    all_combos: list[dict] = []
    for kw, stype in kw_candidates:
        for loc in locations:
            all_combos.append({
                "keyword": kw,
                "location": loc,
                "experience": exp,
                "search_type": "remote_focus" if loc.lower() == "remote" else stype,
            })

    fresh = [
        c for c in all_combos
        if (c["keyword"].lower(), c["location"].lower()) not in recent_pairs
    ]
    pool = fresh if fresh else all_combos

    # Pick diverse search types + distinct locations rather than repeating one keyword/city
    rng = random.Random()
    shuffled = list(pool)
    rng.shuffle(shuffled)

    target = max_queries if (max_queries and max_queries > 0) else max(len(kw_candidates), len(locations))
    chosen: list[dict] = []
    used_kw: set[str] = set()
    used_loc: set[str] = set()

    # Pass 1: maximize diversity of both keyword AND location
    for item in shuffled:
        if item["keyword"].lower() not in used_kw and item["location"].lower() not in used_loc:
            chosen.append(item)
            used_kw.add(item["keyword"].lower())
            used_loc.add(item["location"].lower())
            if len(chosen) >= target:
                return chosen

    # Pass 2: fill remaining slots with unique keywords
    for item in shuffled:
        if item not in chosen and item["keyword"].lower() not in used_kw:
            chosen.append(item)
            used_kw.add(item["keyword"].lower())
            if len(chosen) >= target:
                return chosen

    for item in shuffled:
        if item not in chosen:
            chosen.append(item)
            if len(chosen) >= target:
                break
    return chosen


def generate_search_plan(
    config: AppConfig,
    max_queries: Optional[int] = None,
    api_key: str = "",
    recent_searches: Optional[list[dict]] = None,
) -> list[dict]:
    """Use Gemini to generate diverse search queries across roles, skill combos, and locations."""
    fallback = _default_search_plan(config, max_queries=max_queries, recent_searches=recent_searches)
    resolved_key = (api_key or "").strip() or get_gemini_api_key()
    if not resolved_key:
        return fallback

    u = config.user_data
    exp = _parse_experience_years(config)
    raw_locs = (
        (u.preferred_locations or ([u.current_location] if u.current_location else []))
        if config.search.auto_detect_from_profile
        else (config.search.locations or u.preferred_locations or [])
    )
    locs = [
        loc.split("/")[0].strip()
        for loc in raw_locs
        if loc and loc.strip()
    ]

    recent_text = ""
    if recent_searches:
        recent_items = [
            f"{s.get('query', '')} @ {s.get('location') or 'All'}"
            for s in recent_searches[:10]
            if s.get("query")
        ]
        if recent_items:
            recent_text = (
                "Recently searched (AVOID repeating these exact pairs; pick fresh angles & other cities): "
                + ", ".join(recent_items)
                + "\n"
            )

    manual_hint = ""
    if not config.search.auto_detect_from_profile and config.search.keywords:
        manual_hint = f"User Seed Keywords (include variations): {', '.join(config.search.keywords)}\n"

    emp_str = "; ".join(
        f"{e.get('designation', '')} at {e.get('company', '')} ({e.get('from', '')} to {e.get('to', '')})".strip()
        for e in (u.employment or [])
    )

    salary_hint = ""
    if u.expected_ctc:
        salary_hint = f"Expected CTC: {u.expected_ctc}\n"
    elif u.current_ctc:
        salary_hint = f"Current CTC: {u.current_ctc}\n"

    count_txt = f"{max_queries}" if (max_queries and max_queries > 0) else "a comprehensive set (8-14)"
    prompt = (
        f"You are a career-savvy job search strategist. Generate {count_txt} DIVERSE Naukri.com search queries "
        "for this candidate. Think like a human job seeker — consider:\n"
        "- Their career trajectory and natural next roles (not just current title)\n"
        "- Their strongest skill combinations that the market values\n"
        "- Both their primary domain AND adjacent roles they'd qualify for\n"
        "- Remote opportunities if they prefer flexibility\n"
        "- Broad first-pass coverage; filters are applied later from live Naukri filter IDs\n\n"
        "Mix these search types:\n"
        "1) 'role' — job titles matching their level & domain\n"
        "2) 'skill_combo' — 2-3 skill keywords recruiters search for\n"
        "3) 'tech_stack' — specific technology + 'developer/engineer'\n"
        "4) 'remote_focus' — same but targeting Remote location\n\n"
        "Do NOT invent search filters here. Naukri filters (salary, company type, work mode, "
        "department, industry, etc.) are chosen after the first live search, using the exact "
        "IDs returned by Naukri's own filter clusters. Keep every query broad and unfiltered.\n\n"
        "Spread across DIFFERENT locations. Use short Naukri-style keywords (2-3 words max).\n\n"
        f"## Candidate:\n"
        f"Current Role: {u.current_designation or 'Not specified'}\n"
        f"Experience: {u.total_experience or f'{exp} years'}\n"
        f"{salary_hint}"
        f"IT Skills: {', '.join(u.it_skills[:15])}\n"
        f"Key Skills: {', '.join(u.skills[:12])}\n"
        f"Employment History: {emp_str or 'N/A'}\n"
        f"Summary: {(u.summary or '')[:400]}\n"
        f"{manual_hint}"
        f"{recent_text}"
        f"Preferred Locations: {', '.join(locs) if locs else 'Not specified'}\n\n"
        "Return ONLY a JSON array of objects with keys: keyword, location, experience (int), search_type."
    )

    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
        llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite", google_api_key=resolved_key, temperature=0.3)
        resp = llm.invoke(prompt)
        content = resp.content if hasattr(resp, "content") else str(resp)
        if isinstance(content, list):
            content = "\n".join(
                p.get("text", str(p)) if isinstance(p, dict) else str(p) for p in content
            )
        items = parse_llm_json(str(content), expect=list)
        if not items:
            return fallback
        queries = []
        for item in items:
            if isinstance(item, dict) and item.get("keyword"):
                loc = str(item.get("location", "")).split("/")[0].strip()
                stype = str(item.get("search_type", "")).strip() or (
                    "remote_focus" if loc.lower() == "remote" else "ai_planned"
                )
                queries.append({
                    "keyword": str(item["keyword"]).strip(),
                    "location": loc,
                    "experience": int(item.get("experience", exp)),
                    "search_type": stype,
                })
        if max_queries and max_queries > 0:
            return queries[:max_queries] if queries else fallback
        return queries if queries else fallback
    except Exception as exc:
        warning(f"Gemini search planner failed, using default plan: {exc}")
        return fallback


# Human-friendly labels for the filter groups Naukri returns in `clusters`.
# Only used to make the prompt readable — the IDs always come from the live response.
_CLUSTER_LABELS = {
    "salaryRange": "salary range",
    "business_size": "company type",
    "wfhType": "work mode (0=office, 3=hybrid, 2=remote)",
    "employement": "posted by (1=company, 2=consultant)",
    "glbl_RoleCat": "role category",
    "functionalAreaGid": "department / functional area",
    "industryTypeGid": "industry",
    "ugCourseGid": "UG education",
    "pgCourseGid": "PG education",
    "jobAge": "freshness (days)",
    "topGroupId": "top company group",
    "locationGid": "location",
    "experience": "experience bucket",
    "sort": "sort order",
}

_MAX_CLUSTER_OPTIONS = 40


def _compact_clusters(clusters: dict, max_options: int = _MAX_CLUSTER_OPTIONS) -> dict[str, list[dict]]:
    """Normalize Naukri's `clusters` payload to {param: [{id, label, count}, ...]}."""
    compact: dict[str, list[dict]] = {}
    for param, options in (clusters or {}).items():
        if not isinstance(options, list):
            continue
        picked: list[dict] = []
        seen: set[str] = set()
        for opt in options:
            if not isinstance(opt, dict):
                continue
            oid = opt.get("id", opt.get("gid"))
            if oid is None:
                continue
            oid = str(oid).strip()
            if not oid or oid in seen:
                continue
            seen.add(oid)
            entry: dict = {"id": oid, "label": str(opt.get("label") or opt.get("name") or "").strip()}
            count = opt.get("count")
            if count is not None:
                try:
                    entry["count"] = int(count)
                except (TypeError, ValueError):
                    pass
            picked.append(entry)
        if not picked:
            continue
        # Most useful (highest count) first; keep API order when counts are absent
        if all("count" in p for p in picked):
            picked.sort(key=lambda p: p["count"], reverse=True)
        compact[str(param)] = picked[:max_options]
    return compact


def _format_clusters(compact: dict[str, list[dict]]) -> str:
    lines = []
    for param, options in compact.items():
        label = _CLUSTER_LABELS.get(param, param)
        opts = ", ".join(
            f"{o['id']}={o['label']}" + (f" ({o['count']})" if "count" in o else "")
            for o in options
        )
        lines.append(f"- {param} [{label}]: {opts}")
    return "\n".join(lines)


def refine_queries_with_filters(
    queries: list[dict],
    clusters: dict,
    config: AppConfig,
    api_key: str = "",
) -> list[dict]:
    """Attach real Naukri filter IDs to planned queries using live `clusters` from a search response.

    The AI only ever sees IDs that Naukri actually returned, so hallucinated params/IDs
    are dropped before the queries are used. Returns a list of the same length/order.
    If no Gemini key is available, the queries are returned unchanged (broad, unfiltered).
    """
    if not queries or not clusters:
        return queries

    compact = _compact_clusters(clusters)
    if not compact:
        return queries

    resolved_key = (api_key or "").strip() or get_gemini_api_key()
    if not resolved_key:
        return queries

    u = config.user_data
    salary_hint = u.expected_ctc or u.current_ctc or "not specified"
    query_lines = "\n".join(
        f"{i + 1}. keyword={q.get('keyword', '')!r} location={q.get('location') or 'All'!r} "
        f"experience={q.get('experience')} type={q.get('search_type', 'auto')}"
        for i, q in enumerate(queries)
    )

    prompt = (
        "You are refining Naukri.com job-search queries with filters.\n"
        "Below are the ACTUAL filter groups returned by a live Naukri search for this candidate. "
        "Choose filters for each query to raise result quality without over-restricting it.\n\n"
        "## Live filter groups (param [meaning]: id=label (result count))\n"
        f"{_format_clusters(compact)}\n\n"
        f"## Candidate\n"
        f"Role: {u.current_designation or 'Not specified'}\n"
        f"Experience: {u.total_experience or 'Not specified'}\n"
        f"Expected/current CTC: {salary_hint}\n"
        f"Skills: {', '.join(u.it_skills[:12])}\n\n"
        "## Queries to refine\n"
        f"{query_lines}\n\n"
        "Strategy:\n"
        "- Pick 0-3 filters per query, ONLY from the param names and IDs listed above.\n"
        "- Use ids with healthy counts; skip a group whose best option has a very low count.\n"
        "- Salary buckets should match what the candidate wants (e.g. next step up from current CTC).\n"
        "- Use wfhType (work mode) for remote/hybrid queries; employement=1 for direct company hiring.\n"
        "- Vary filters across queries: some get salary, some company type, some department/industry.\n"
        "- Leave a few queries unfiltered so broad coverage is not lost.\n"
        "- Multi-select is allowed: use a JSON array of IDs (e.g. [\"5\", \"8\"]).\n\n"
        "Return ONLY a JSON array with EXACTLY the same number of objects, in the same order. "
        "Each object must have: keyword, location, experience (int), search_type, and "
        "'filters' — an object mapping live param name -> chosen id (string) or list of ids. "
        "Use an empty object {} when no filter fits."
    )

    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
        llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite", google_api_key=resolved_key, temperature=0.2)
        resp = llm.invoke(prompt)
        content = resp.content if hasattr(resp, "content") else str(resp)
        if isinstance(content, list):
            content = "\n".join(
                p.get("text", str(p)) if isinstance(p, dict) else str(p) for p in content
            )
        items = parse_llm_json(str(content), expect=list)
        if not items:
            return queries

        allowed_by_param = {param: {o["id"] for o in opts} for param, opts in compact.items()}
        refined: list[dict] = []
        for idx, original in enumerate(queries):
            out = dict(original)
            item = items[idx] if idx < len(items) and isinstance(items[idx], dict) else {}
            raw_filters = item.get("filters")
            filters: dict = {}
            if isinstance(raw_filters, dict):
                for param, value in raw_filters.items():
                    allowed = allowed_by_param.get(param)
                    if not allowed:
                        continue  # hallucinated / unavailable filter group
                    if isinstance(value, (list, tuple)):
                        candidates = [str(v).strip() for v in value]
                    else:
                        candidates = [v.strip() for v in str(value).split(",")]
                    chosen = [c for c in candidates if c in allowed]
                    if not chosen:
                        continue
                    filters[param] = chosen[0] if len(chosen) == 1 else chosen
            if filters:
                out["filters"] = filters
            refined.append(out)
        return refined
    except Exception as exc:
        warning(f"Gemini filter refinement failed, keeping broad queries: {exc}")
        return queries


def generate_refreshed_headline(config: AppConfig, api_key: str = "") -> str:
    """Create a recruiter-friendly variation of the user's Naukri headline."""
    u = config.user_data
    current = (u.headline or "").strip()
    resolved_key = (api_key or "").strip() or get_gemini_api_key()
    if not resolved_key:
        return current

    skills = ", ".join((u.it_skills or u.skills)[:8])
    prompt = (
        "Rewrite this Naukri resume headline to keep it fresh, concise (max 240 chars), "
        "truthful to the candidate's real skills, and impactful for recruiters. "
        "Return ONLY the headline text without quotes.\n\n"
        f"Current Headline: {current or 'N/A'}\n"
        f"Role: {u.current_designation} ({u.total_experience})\n"
        f"Skills: {skills}\n"
        f"Summary: {(u.summary or '')[:300]}"
    )

    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
        llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite", google_api_key=resolved_key, temperature=0.5)
        resp = llm.invoke(prompt)
        content = resp.content if hasattr(resp, "content") else str(resp)
        if isinstance(content, list):
            content = " ".join(
                p.get("text", str(p)) if isinstance(p, dict) else str(p) for p in content
            )
        headline = str(content).strip().strip('"').strip("'")
        return headline[:250] if headline else current
    except Exception as exc:
        warning(f"Gemini headline refresh failed, keeping current headline: {exc}")
        return current
