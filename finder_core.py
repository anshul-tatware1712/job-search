"""
finder_core.py — Shared search + AI-draft logic for the recruiter/HR contact finder.

Used by both find_recruiters.py (CLI) and app.py (desktop app). Wraps the
Firecrawl CLI's LinkedIn profile search tool (harvestapi/linkedin/search-profiles)
and an OpenAI-compatible chat completions API for drafting outreach messages.
"""
import csv
import json
import os
import re
import ssl
import subprocess
import sys
import tempfile
import urllib.request
import urllib.error
from pathlib import Path

import certifi

_SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())

CONFIG_PATH = Path.home() / ".find_recruiters_config.json"
CSV_FIELDS = ["company", "website", "name", "title", "linkedin_url", "location", "matched_role_query"]

# Fixed set of titles worth searching directly — people who can actually make or
# influence a hiring decision. Each term costs 2 Firecrawl credits (one page, up to
# 10 results). Not user-configurable by design, to keep the app simple.
DECISION_MAKER_QUERIES = ["recruiter", "talent", "HR", "founder", "engineering manager", "hiring manager"]

# Final safety-net filter applied to every result (targeted search AND the
# all-employees fallback) to strip out unrelated titles. HarvestAPI's title
# filter is fuzzy, not exact, so some irrelevant profiles slip through otherwise.
DECISION_MAKER_KEYWORDS = [
    r"recruit", r"talent", r"\bhr\b", r"human resources", r"people (ops|partner|team)",
    r"founder", r"\bceo\b", r"\bowner\b",
    r"hiring manager", r"engineering (manager|lead|director)", r"tech(nical)? lead",
    r"head of (engineering|talent|people)", r"\bvp\b", r"\bcto\b",
]
_KEYWORD_RE = re.compile("|".join(DECISION_MAKER_KEYWORDS), re.IGNORECASE)

FALLBACK_MAX_PAGES = 3  # hard cap if the targeted search finds nobody (small companies)

DEFAULT_PROFILE = {
    "full_name": "",
    "title": "",
    "years_experience": "",
    "resume_link": "",
    "intro_link": "",
    "highlights": "",
}


# ---------------------------------------------------------------------------
# Config (API keys, AI provider, sender profile) — stored locally, never sent
# anywhere except the provider you configure.
# ---------------------------------------------------------------------------

def load_config() -> dict:
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text())
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def save_config(data: dict) -> None:
    existing = load_config()
    existing.update(data)
    CONFIG_PATH.write_text(json.dumps(existing, indent=2))
    os.chmod(CONFIG_PATH, 0o600)  # API keys inside, keep it user-readable only


def get_api_key() -> str:
    return os.environ.get("FIRECRAWL_API_KEY") or load_config().get("firecrawl_api_key", "")


def get_ai_config() -> dict:
    cfg = load_config()
    return {
        "base_url": os.environ.get("AI_BASE_URL") or cfg.get("ai_base_url", ""),
        "api_key": os.environ.get("AI_API_KEY") or cfg.get("ai_api_key", ""),
        "model": os.environ.get("AI_MODEL") or cfg.get("ai_model", ""),
    }


def get_profile() -> dict:
    cfg = load_config()
    profile = dict(DEFAULT_PROFILE)
    profile.update(cfg.get("profile", {}))
    return profile


def save_profile(profile: dict) -> None:
    save_config({"profile": profile})


# ---------------------------------------------------------------------------
# Firecrawl / LinkedIn search
# ---------------------------------------------------------------------------

def get_credit_status(api_key: str) -> dict:
    """Returns {'credits_used': int, 'credits_total': int} or {'error': str}."""
    try:
        result = subprocess.run(
            ["firecrawl", "--status"],
            capture_output=True, text=True, timeout=15,
            env={**os.environ, "FIRECRAWL_API_KEY": api_key},
        )
        if result.returncode != 0:
            return {"error": result.stderr.strip() or "firecrawl --status failed"}
        m = re.search(r"Credits:\s*([\d,]+)\s*/\s*([\d,]+)", result.stdout)
        if m:
            return {"credits_used": int(m.group(1).replace(",", "")), "credits_total": int(m.group(2).replace(",", ""))}
        return {"error": "Could not parse credit status"}
    except FileNotFoundError:
        return {"error": "firecrawl CLI not found. Run: npm install -g firecrawl-cli"}
    except Exception as exc:
        return {"error": str(exc)}


def run_search(company: str, title: str, limit: int, page: int, api_key: str) -> list:
    options = {"keywordsCompany": company}
    if title:
        options["title"] = title
    if page > 1:
        options["page"] = page
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        cmd = [
            "firecrawl", "scrape",
            "--alexandria", "harvestapi/linkedin/search-profiles",
            "--options", json.dumps(options),
            "--json", "-o", tmp_path,
        ]
        env = {**os.environ, "FIRECRAWL_API_KEY": api_key}
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60, env=env)
        if result.returncode != 0:
            label = title or "(no title filter)"
            print(f"  [warn] search for '{label}' page {page} failed: {result.stderr.strip()}", file=sys.stderr)
            return []
        with open(tmp_path) as f:
            data = json.load(f)
        alexandria = data.get("data", {}).get("alexandria", [])
        if not alexandria:
            return []
        elements = alexandria[0].get("data", {}).get("elements", [])
        return elements[:limit]
    finally:
        os.unlink(tmp_path)


def _is_decision_maker(position: str) -> bool:
    return bool(_KEYWORD_RE.search(position or ""))


def _to_contact(element: dict, company: str, website: str, label: str) -> dict:
    return {
        "company": company,
        "website": website,
        "name": element.get("name", ""),
        "title": element.get("position", ""),
        "linkedin_url": element.get("linkedinUrl", ""),
        "location": (element.get("location") or {}).get("linkedinText", ""),
        "matched_role_query": label,
    }


def search_company(company: str, website: str, api_key: str, limit: int = 10, on_progress=None) -> list:
    """
    Finds people who can plausibly hire you at `company`: recruiters, talent
    acquisition, HR, founders/co-founders, engineering/hiring managers.

    Strategy: run fixed targeted title queries (cheap, precise), filter out any
    noise with a keyword safety net, and only fall back to paging through all
    employees (filtered the same way) if the targeted queries find nobody —
    which happens for very small companies with no dedicated recruiter/HR.
    """
    seen = {}
    for role in DECISION_MAKER_QUERIES:
        if on_progress:
            on_progress(f"Searching '{role}'...")
        for element in run_search(company, role, limit, 1, api_key):
            url = element.get("linkedinUrl", "")
            if not url or url in seen or not _is_decision_maker(element.get("position", "")):
                continue
            seen[url] = _to_contact(element, company, website, role)

    if seen:
        return list(seen.values())

    # Fallback for small companies with no dedicated recruiter/HR title at all:
    # page through everyone and keep only plausible decision-makers.
    for page in range(1, FALLBACK_MAX_PAGES + 1):
        if on_progress:
            on_progress(f"No targeted matches — scanning all employees (page {page})...")
        elements = run_search(company, "", limit, page, api_key)
        if not elements:
            break
        for element in elements:
            url = element.get("linkedinUrl", "")
            if not url or url in seen or not _is_decision_maker(element.get("position", "")):
                continue
            seen[url] = _to_contact(element, company, website, "all-employees fallback")
        if seen:
            break  # stop as soon as we found at least one plausible contact

    return list(seen.values())


def estimate_credits() -> dict:
    """Best-case (targeted only) and worst-case (+ fallback) credit cost for one company."""
    best = len(DECISION_MAKER_QUERIES) * 2
    worst = best + FALLBACK_MAX_PAGES * 2
    return {"best": best, "worst": worst}


def append_contacts(rows: list, csv_path: Path) -> None:
    file_exists = csv_path.exists()
    with open(csv_path, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        if not file_exists:
            writer.writeheader()
        for row in rows:
            writer.writerow(row)


def read_contacts(csv_path: Path) -> list:
    if not csv_path.exists():
        return []
    with open(csv_path, newline="") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------------------
# AI-drafted outreach (email + LinkedIn message) — only called when the user
# clicks "Generate", using whatever OpenAI-compatible provider they configure.
# ---------------------------------------------------------------------------

def call_llm(system_prompt: str, user_prompt: str) -> str:
    ai = get_ai_config()
    if not ai["api_key"] or not ai["base_url"] or not ai["model"]:
        raise RuntimeError("AI provider not configured. Add your API key, base URL, and model in Settings.")

    url = ai["base_url"].rstrip("/") + "/chat/completions"
    payload = {
        "model": ai["model"],
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.6,
    }
    req = urllib.request.Request(
    url,
    data=json.dumps(payload).encode(),
    headers={
        "Content-Type": "application/json",
        "Authorization": f"Bearer {ai['api_key']}",
        "User-Agent": "claude-cli/1.0.0 (external, cli)",
    },
    method="POST",
)
    try:
        with urllib.request.urlopen(req, timeout=30, context=_SSL_CONTEXT) as resp:
            data = json.loads(resp.read().decode())
        return data["choices"][0]["message"]["content"].strip()
    except urllib.error.HTTPError as exc:
        body = exc.read().decode(errors="ignore")
        raise RuntimeError(f"AI provider error {exc.code}: {body[:300]}")
    except Exception as exc:
        raise RuntimeError(f"AI request failed: {exc}")


def _profile_block(profile: dict) -> str:
    lines = [
        f"Name: {profile.get('full_name', '')}",
        f"Title: {profile.get('title', '')}",
        f"Experience: {profile.get('years_experience', '')}",
        f"Resume link: {profile.get('resume_link', '') or '(not provided)'}",
        f"Intro link: {profile.get('intro_link', '') or '(not provided)'}",
        f"Highlights: {profile.get('highlights', '') or '(none provided)'}",
    ]
    return "\n".join(lines)


EMAIL_SYSTEM_PROMPT = """You write personalized cold outreach emails from a job seeker to someone who can
plausibly influence a hiring decision (recruiter, talent acquisition, HR, founder, or
engineering/hiring manager). Follow this structure, adapted from a well-regarded cold-outreach
guide — but keep it tight, this is still a cold email, not an essay:

1. PERSONALIZED HOOK (1 sentence): open with something specific and real — the job posting/JD
   if given, the contact's role at the company, or the company's product/mission. Never a generic
   "I hope this finds you well."
2. WHO YOU ARE (1 sentence): name, title, years of experience.
3. PROVE YOUR WORTH (2-3 short bullet points): pull the most relevant 2-3 items from the
   candidate's highlights/resume, prioritizing whatever best matches the job description if one
   is provided. Make them concrete (numbers, technologies, outcomes) — not generic adjectives.
4. CLARIFY INTENT (1 sentence): what kind of role/opportunity they're looking for there.
5. CALL TO ACTION (1 sentence): a specific, low-friction ask — e.g. a quick chat, or sharing the
   profile for relevant openings. Never leave it open-ended.
6. Links: include "Resume: <link>" and "Intro: <link>" lines only if those links are provided.

Adapt tone to the recipient's role (given in the contact's title):
- Recruiter / Talent Acquisition / HR: frame around fit for their open roles and team.
- Founder / CEO: frame around the company's mission/product and wanting to contribute directly.
- Engineering Manager / Hiring Manager / Tech Lead: frame around technical depth, systems/
  architecture experience, and what their team might need.

Formatting:
- Use "- " for bullet points, each on its own line.
- Casual but professional tone, first name greeting ("Hi <FirstName>,").
- Total body length: roughly 80-140 words. No corporate fluff, no "I hope this email finds you well."
- Output strict JSON: {"subject": "...", "body": "..."}. No markdown fences, no extra commentary.
- Subject: short and specific, referencing the role or company, e.g. "Full Stack Engineer — interested in <Company>'s <role> opening".
"""

LINKEDIN_SYSTEM_PROMPT = """You write short, personalized LinkedIn connection/DM messages from a job seeker to
someone who can plausibly influence a hiring decision (recruiter, talent acquisition, HR,
founder, or engineering/hiring manager).

Structure (condensed version of a full cold-email, since LinkedIn notes are tight):
1. One personalized opening clause tied to the job description (if given), the contact's role,
   or the company — not generic.
2. Who you are + strongest single proof point relevant to them (pulled from highlights/resume,
   matched to the job description if provided).
3. A soft, specific call to action (e.g. open to a quick chat, or sharing your profile for
   relevant roles).

Adapt tone to the recipient's role the same way as for emails: recruiters/HR get a fit-focused
pitch, founders get a mission/product-focused pitch, engineering/hiring managers get a
technical-depth-focused pitch.

Rules:
- 2-3 sentences max, casual tone, first name only.
- Include "Resume: <link>" / "Intro: <link>" only if those links are provided, appended at the end.
- LinkedIn connection notes have a tight character limit — keep the whole message under 300 characters including links.
- Output strict JSON: {"message": "..."}. No markdown fences, no extra commentary.
"""


def _build_user_prompt(contact: dict, profile: dict, job_description: str) -> str:
    parts = [
        f"Contact: {contact.get('name', '')}, title: {contact.get('title', '')}, company: {contact.get('company', '')}",
        "",
        "My profile:",
        _profile_block(profile),
    ]
    if job_description:
        parts += ["", "Job description / posting they are hiring for:", job_description.strip()[:2000]]
    else:
        parts += ["", "No job description provided — speak generally about relevant opportunities at this company."]
    return "\n".join(parts)


def generate_email(contact: dict, profile: dict, job_description: str = "") -> dict:
    raw = call_llm(EMAIL_SYSTEM_PROMPT, _build_user_prompt(contact, profile, job_description))
    return _parse_json_response(raw, {"subject": "", "body": raw})


def generate_linkedin_message(contact: dict, profile: dict, job_description: str = "") -> dict:
    raw = call_llm(LINKEDIN_SYSTEM_PROMPT, _build_user_prompt(contact, profile, job_description))
    return _parse_json_response(raw, {"message": raw})


def _parse_json_response(raw: str, fallback: dict) -> dict:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(json)?", "", cleaned).rstrip("`").strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        return fallback
