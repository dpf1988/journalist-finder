"""
domain_analyzer.py — Analyze a domain URL with Claude API to generate search keywords.

Requires ANTHROPIC_API_KEY to be set in the environment (or .env file).
"""

import json
import os

import requests
from newspaper import Article, Config

_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
}

_KEYWORDS_PROMPT = """\
You are analysing a company's website to generate Google News search keywords for finding \
journalists who cover this industry.

Your goal is to produce 45 keyword phrases across three lenses. These will be searched on \
Google News RSS to find recent articles and identify journalists who cover this space. Each \
lens targets a different type of journalist the client might want to pitch.

Generate THREE lenses of 15 keywords each:

CLIENT LENS (15 keywords): Keywords matching how the company positions itself and what its \
target audience cares about. What would a journalist writing a POSITIVE or NEUTRAL story \
about this company's space search for?

INDUSTRY LENS (15 keywords): Keywords covering the broader industry this company operates in. \
What would a market analyst or business journalist covering sector trends write about?

CRITICAL LENS (15 keywords): Keywords covering scrutiny, regulatory, and investigative angles. \
What would an investigative reporter or consumer affairs journalist search for?

Rules:
- No company names, product names, or brand terms — ever
- Write like news headlines and search queries, not marketing copy
- Each lens should find genuinely different journalists with different beats
- Mix of 1-5 word phrases, all lowercase
- IMPORTANT: You MUST generate exactly 15 keywords for EACH of the three lenses — 45 total

Return ONLY valid JSON in this exact format, no other text:
{
  "company_name": "detected company name",
  "company_summary": "one sentence summary of what they do",
  "client_keywords": ["keyword 1", ..., "keyword 15"],
  "industry_keywords": ["keyword 1", ..., "keyword 15"],
  "critical_keywords": ["keyword 1", ..., "keyword 15"]
}

Here is the website content:
"""


def fetch_url_content(url: str) -> str:
    """Extract main text content from a URL using newspaper3k with a requests fallback."""
    config = Config()
    config.browser_user_agent = _BROWSER_HEADERS["User-Agent"]
    config.request_timeout = 15

    article = Article(url, config=config)

    try:
        article.download()
        if article.download_state != 2:
            raise ValueError(f"download_state={article.download_state}")
    except Exception as e:
        print(f"[domain_analyzer] newspaper3k failed ({e}), trying requests fallback...")
        try:
            resp = requests.get(url, headers=_BROWSER_HEADERS, timeout=20, allow_redirects=True)
            resp.raise_for_status()
            article.set_html(resp.text)
            article.is_downloaded = True
        except Exception as e2:
            raise RuntimeError(f"Could not fetch {url}: {e2}") from e2

    article.parse()

    parts = []
    if article.title:
        parts.append(f"Title: {article.title}")
    if article.meta_description:
        parts.append(f"Description: {article.meta_description}")
    if article.text:
        parts.append(article.text[:3000])

    return "\n\n".join(parts)


def generate_keywords(page_content: str) -> dict:
    """Send page content to Claude API and return structured keyword data."""
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        raise ValueError("ANTHROPIC_API_KEY not set")

    response = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
        json={
            "model": "claude-sonnet-4-6",
            "max_tokens": 2048,
            "messages": [{"role": "user", "content": _KEYWORDS_PROMPT + page_content}],
        },
        timeout=60,
    )
    response.raise_for_status()
    text = response.json()["content"][0]["text"]

    text = text.strip().removeprefix("```json").removesuffix("```").strip()
    parsed = json.loads(text)

    client_kws = parsed.pop("client_keywords", [])
    industry_kws = parsed.pop("industry_keywords", [])
    critical_kws = parsed.pop("critical_keywords", [])
    parsed["keywords"] = client_kws + industry_kws + critical_kws

    return parsed


def analyze_domain(url: str) -> dict:
    """Full pipeline: URL → page content → Claude API → keywords dict."""
    print(f"[DOMAIN] Fetching {url}...")
    content = fetch_url_content(url)
    if not content or len(content) < 50:
        raise ValueError("Could not extract meaningful content from URL")

    print("[DOMAIN] Analyzing with Claude API...")
    result = generate_keywords(content)

    company = result.get("company_name", url)
    summary = result.get("company_summary", "")
    keywords = result.get("keywords", [])
    print(f"[DOMAIN] {company} — {summary}")
    print(f"[DOMAIN] Generated {len(keywords)} keywords across 3 lenses\n")

    return result
