"""
scraper.py — Core Google News scraping and journalist extraction logic.
"""

import base64
import json
import logging
import re
import time
from urllib.parse import urlparse

import feedparser
import requests
from newspaper import Article, Config

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Source classification
# ---------------------------------------------------------------------------

CORPORATE_URL_PATTERNS = [
    "/blog/", "/blogs/", "/resources/", "/insights/", "/case-studies/",
    "/case-study/", "/whitepaper/", "/white-paper/", "/ebook/", "/webinar/",
    "/press-release/", "/press-releases/", "/newsroom/press", "/media-center/",
    "/about/news", "/company/news",
]

CORPORATE_DOMAINS = {
    "paloaltonetworks.com", "microsoft.com", "ibm.com", "salesforce.com",
    "oracle.com", "cisco.com", "google.com", "amazon.com", "aws.amazon.com",
    "cloud.google.com", "azure.microsoft.com", "shopify.com", "hubspot.com",
    "zoom.com", "slack.com", "atlassian.com", "crowdstrike.com", "cloudflare.com",
    "splunk.com", "mckinsey.com", "deloitte.com", "accenture.com", "pwc.com",
    "ey.com", "kpmg.com", "bain.com", "bcg.com", "gartner.com", "forrester.com",
    "prnewswire.com", "businesswire.com", "globenewswire.com",
}


def classify_source(url: str, domain: str) -> str:
    """Classify a source as 'media' or 'corporate' using URL patterns and domain list."""
    url_lower = url.lower()
    for pattern in CORPORATE_URL_PATTERNS:
        if pattern in url_lower:
            return "corporate"
    bare_domain = domain.lstrip("www.")
    if bare_domain in CORPORATE_DOMAINS:
        return "corporate"
    return "media"


# ---------------------------------------------------------------------------
# Beat inference
# ---------------------------------------------------------------------------

BEAT_RULES = [
    (["cyber", "hack", "breach", "ransomware", "malware", "phishing", "vulnerability"], "Cybersecurity"),
    (["supply chain risk", "third party risk", "vendor risk", "tprm", "supplier risk"], "Supply Chain Risk"),
    (["compliance", "regulation", "dora", "nis2", "gdpr", "ccpa", "regulatory"], "Regulation & Compliance"),
    (["data privacy", "privacy", "data protection", "consent", "cookie"], "Data Privacy"),
    (["fintech", "banking", "payments", "financial services"], "Fintech"),
    (["startup", "funding", "series a", "venture capital", "vc", "fundrais"], "Startups & VC"),
    (["fraud", "scam", "identity theft", "financial crime"], "Fraud & Financial Crime"),
    (["artificial intelligence", " ai ", "machine learning", "llm", "generative ai"], "AI & Machine Learning"),
    (["saas", "software", "cloud", "devops", "infrastructure"], "Enterprise Tech"),
    (["ecommerce", "e-commerce", "shopify", "retail tech"], "Ecommerce"),
]


def infer_beat(title: str) -> str | None:
    lower = title.lower()
    for keywords, beat in BEAT_RULES:
        for kw in keywords:
            if kw in lower:
                return beat
    return None


# ---------------------------------------------------------------------------
# Name cleaning and filtering
# ---------------------------------------------------------------------------

_STRIP_PREFIXES = re.compile(
    r"^(by|written by|reported by|from|author[:\s]|staff[:\s])\s+",
    re.IGNORECASE,
)

_SUBSTRING_REJECTS = [
    "min read", "photo credit", "source name", "sourceurl",
    "published at", "updated at", "edited by", "written by", "reported by",
    "compiled by", "contributed by", "reviewed by", "fact check",
    "media relations", "press release", "press contact",
    "about the author", "about the writers", "meet the team",
    "editorial board", "editorial staff", "editorial team",
    "news desk", "news team", "copy editor", "managing editor",
    "editor in chief", "editor-in-chief",
    "special to", "for the", "courtesy of", "image credit",
    "getty images", "shutterstock", "associated press", "reuters staff",
    "staff writer", "staff reporter", "senior writer", "senior reporter",
    "freelance reporter", "freelance writer",
    "contributing writer", "contributing editor", "correspondent",
    "more from", "follow on",
    "https://", "http://", ".com", ".org", ".net", ".co.uk", "@",
]

_EXACT_REJECTS = {
    "admin", "administrator", "author", "byline", "contributor",
    "correspondent", "desk", "editor", "editors", "guest", "guest author",
    "guest contributor", "guest post", "guest writer", "moderator",
    "news", "newsroom", "opinion", "reporter", "staff", "team",
    "unknown", "wire", "writer",
}

_PUBLICATION_NAMES = {
    "good morning america", "climate change", "the penny hoarder",
    "allied market research", "grand view research", "market research",
    "fox news", "fox business", "cbs news", "nbc news", "abc news",
    "bbc news", "sky news", "the guardian", "the telegraph",
    "the independent", "financial times", "wall street journal",
    "new york times", "washington post", "usa today", "daily mail",
    "business insider", "tech crunch", "the verge", "ars technica",
    "wired magazine", "rolling stone", "national geographic",
    "the economist", "bloomberg news", "cnbc", "cnn", "npr", "ap news",
    "united nations", "world bank", "world health organization",
    "european commission", "federal reserve", "white house",
    "japan today", "travel dudes", "mayo clinic platform", "iron man",
}

_COMMON_WORDS = {
    "about", "after", "again", "all", "also", "am", "an", "and", "any",
    "are", "as", "at", "be", "been", "before", "being", "between", "both",
    "but", "by", "can", "did", "do", "does", "doing", "down", "during",
    "each", "few", "for", "from", "further", "get", "got", "had", "has",
    "have", "having", "he", "her", "here", "hers", "him", "his", "how",
    "if", "in", "into", "is", "it", "its", "just", "let", "like", "may",
    "me", "might", "more", "most", "must", "my", "new", "no", "nor",
    "not", "now", "of", "off", "old", "on", "once", "only", "or", "other",
    "our", "out", "over", "own", "per", "pm", "put", "say", "says", "she",
    "should", "so", "some", "such", "take", "than", "that", "the", "their",
    "them", "then", "there", "these", "they", "this", "those", "through",
    "to", "too", "under", "until", "up", "upon", "us", "very", "was", "we",
    "were", "what", "when", "where", "which", "while", "who", "whom", "why",
    "will", "with", "would", "you", "your",
}

_INVALID_PUNCTUATION = re.compile(r"[^\w\s\-']")

_ORG_LAST_WORDS = {
    "inc", "inc.", "llc", "ltd", "corp", "corp.", "corporation", "company",
    "co", "co.", "group", "partners", "holdings", "ventures", "capital",
    "consulting", "solutions", "services", "technologies", "systems",
    "associates", "foundation", "institute", "university", "college",
    "council", "commission", "committee", "association", "organization",
    "organisation", "network", "media", "digital", "labs", "studio",
    "studios", "agency", "enterprises",
    "platform", "clinic", "today", "dudes", "weekly", "daily", "post",
    "times", "tribune", "herald", "gazette", "journal", "press", "review",
    "observer", "chronicle", "dispatch", "sentinel", "register", "standard",
    "examiner", "inquirer", "mirror", "star", "sun", "globe", "beacon",
    "insider", "online", "wire", "monitor", "report", "bulletin", "digest",
    "briefing", "quarterly", "monthly", "annual",
}

_ORG_ANY_WORDS = {"llc", "inc", "corp", "ltd"}

# Job titles / role words that are never part of a person's name
_TITLE_WORDS = {
    "analyst", "senior", "junior", "director", "manager", "officer",
    "president", "vice", "executive", "editor", "reporter", "writer",
    "correspondent", "contributor", "columnist", "blogger", "author",
    "researcher", "scientist", "engineer", "developer", "specialist",
    "consultant", "advisor", "strategist", "partner", "associate",
    "principal", "fellow", "intern", "assistant", "deputy", "chief",
    "head", "lead", "general", "global", "regional", "national",
}


def clean_author_name(name: str) -> str | None:
    """
    Multi-layer name filtering:
      1. Strip whitespace, leading/trailing punctuation, and byline prefixes.
      2. Substring rejects — discard if any banned phrase appears.
      3. Exact-match rejects — discard generic labels.
      4. Publication/org name rejects.
      5. Structural validation — word count, length, capitalisation, digits, punctuation.
    Returns cleaned name string, or None if rejected.
    """
    if not name:
        return None

    name = name.strip()
    name = re.sub(r"\s+", " ", name)
    name = name.strip("\"'.,;:!?()[]{}|\\/<>")
    name = _STRIP_PREFIXES.sub("", name).strip()

    name = name.split(",")[0].strip()
    name = re.split(r"\s+and\s+", name, flags=re.IGNORECASE)[0].strip()
    if " - " in name:
        name = name.split(" - ")[0].strip()

    if not name:
        return None

    name_lower = name.lower()

    for phrase in _SUBSTRING_REJECTS:
        if phrase in name_lower:
            return None

    if name_lower in _EXACT_REJECTS:
        return None

    if name_lower in _PUBLICATION_NAMES:
        return None

    words_lower = [w.lower() for w in name.split()]
    if words_lower[-1] in _ORG_LAST_WORDS:
        return None
    if any(w in _ORG_ANY_WORDS for w in words_lower):
        return None

    if any(w in _TITLE_WORDS for w in words_lower):
        return None

    parts = name.split()

    if len(parts) < 2 or len(parts) > 4:
        return None

    if len(name) < 5 or len(name) > 40:
        return None

    for word in parts:
        if len(word) < 2:
            return None
        if len(word) > 14:
            return None
        if not word[0].isupper():
            return None
        if any(c.isdigit() for c in word):
            return None
        stripped = word.replace("-", "").replace("'", "")
        if _INVALID_PUNCTUATION.search(stripped):
            return None
        if word.lower() in _COMMON_WORDS:
            return None

    return " ".join(parts)


# ---------------------------------------------------------------------------
# Google News RSS search
# ---------------------------------------------------------------------------

_TIME_RANGE_QDR = {"day": "d", "week": "w", "month": "m"}


def search_google_news(query: str, max_results: int = 15, time_range: str | None = None) -> list[dict]:
    encoded = query.replace(" ", "+")
    if time_range and time_range in _TIME_RANGE_QDR:
        time_param = f"&as_qdr={_TIME_RANGE_QDR[time_range]}"
        url = f"https://news.google.com/rss/search?q={encoded}{time_param}&hl=en-US&gl=US&ceid=US:en"
    else:
        url = f"https://news.google.com/rss/search?q={encoded}+when:30d&hl=en-US&gl=US&ceid=US:en"

    feed = feedparser.parse(url)
    entries = []
    for entry in feed.entries[:max_results]:
        rss_author = (
            entry.get("author")
            or entry.get("dc_creator")
            or entry.get("creator")
        )
        if not rss_author and entry.get("authors"):
            authors_list = entry.get("authors")
            if authors_list and isinstance(authors_list, list):
                rss_author = (
                    authors_list[0].get("name")
                    if isinstance(authors_list[0], dict)
                    else authors_list[0]
                )
        entries.append({
            "title": entry.get("title", ""),
            "url": entry.get("link", ""),
            "rss_author": rss_author,
        })
    return entries


# ---------------------------------------------------------------------------
# URL resolution
# ---------------------------------------------------------------------------

def _decode_google_news_url(url: str) -> str | None:
    try:
        from googlenewsdecoder import new_decoderv1
        result = new_decoderv1(url)
        if result and result.get("status"):
            return result["decoded_url"]
    except Exception:
        pass

    try:
        match = re.search(r"/articles/([^?]+)", url)
        if match:
            b64 = match.group(1)
            b64 += "=" * (-len(b64) % 4)
            decoded_bytes = base64.urlsafe_b64decode(b64)
            text = decoded_bytes.decode("latin-1")
            http_idx = text.find("http")
            if http_idx != -1:
                raw = text[http_idx:]
                end = next((i for i, c in enumerate(raw) if ord(c) < 32), len(raw))
                return raw[:end]
    except Exception:
        pass

    return None


def resolve_url(url: str) -> str:
    if "news.google.com" not in url:
        return url

    decoded = _decode_google_news_url(url)
    if decoded:
        return decoded

    try:
        resp = requests.get(url, allow_redirects=True, timeout=10, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        })
        if resp.url != url:
            return resp.url
    except Exception:
        pass

    return url


# ---------------------------------------------------------------------------
# Author extraction
# ---------------------------------------------------------------------------

_COMMENT_URL_PATTERNS = (
    "/comment", "/have-your-say", "/forum", "/discussion",
    "/community/", "/talk/", "/opinion/poll", "/user/",
)


def extract_authors_from_jsonld(html: str) -> list[str]:
    """Extract author names from JSON-LD <script> tags."""
    try:
        names = []

        def _from_author_value(val):
            if isinstance(val, str) and val:
                yield val
            elif isinstance(val, dict):
                n = val.get("name")
                if n and isinstance(n, str):
                    yield n
            elif isinstance(val, list):
                for item in val:
                    yield from _from_author_value(item)

        def _from_obj(obj):
            if not isinstance(obj, dict):
                return
            if "author" in obj:
                yield from _from_author_value(obj["author"])
            if "@graph" in obj and isinstance(obj["@graph"], list):
                for item in obj["@graph"]:
                    yield from _from_obj(item)

        for match in re.findall(
            r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            html, re.IGNORECASE | re.DOTALL,
        ):
            try:
                data = json.loads(match)
            except (ValueError, TypeError):
                continue
            if isinstance(data, list):
                for item in data:
                    names.extend(_from_obj(item))
            else:
                names.extend(_from_obj(data))

        return names
    except Exception:
        return []


_GENERIC_EMAIL_PREFIXES = {
    "info", "contact", "support", "admin", "hello", "press", "media",
    "news", "editor", "webmaster", "noreply", "no-reply", "subscribe",
    "sales", "marketing", "privacy", "legal", "hr", "careers", "jobs",
    "advertising",
}

_TWITTER_SKIP = {
    "share", "intent", "search", "hashtag", "home", "i", "privacy", "tos",
    "login", "signup", "compose",
}


def extract_contact_info(html: str, author_name: str = "") -> dict:
    """Extract email, twitter, and linkedin from article HTML."""
    if not html:
        return {}
    try:
        result = {"email": None, "twitter": None, "linkedin": None}

        emails: set[str] = set()
        for m in re.findall(
            r'mailto:([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})',
            html, re.IGNORECASE,
        ):
            emails.add(m.lower())
        for m in re.findall(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', html):
            emails.add(m.lower())

        good_emails = [e for e in emails if e.split("@")[0] not in _GENERIC_EMAIL_PREFIXES]
        if good_emails:
            name_parts = [p.lower() for p in (author_name or "").split() if len(p) > 2]
            preferred = [e for e in good_emails if any(part in e for part in name_parts)]
            result["email"] = preferred[0] if preferred else good_emails[0]

        for m in re.finditer(
            r'(?:twitter\.com|x\.com)/([a-zA-Z0-9_]{1,15})(?:\?|/|"|\'|$)',
            html, re.IGNORECASE,
        ):
            username = m.group(1)
            if username.lower() not in _TWITTER_SKIP:
                result["twitter"] = f"@{username}"
                break

        m = re.search(r'linkedin\.com/in/([a-zA-Z0-9_%-]+)', html, re.IGNORECASE)
        if m:
            result["linkedin"] = f"https://linkedin.com/in/{m.group(1)}"

        return result
    except Exception:
        return {}


def extract_authors(url: str, rss_author: str | None = None) -> tuple[list[str], str | None]:
    """Return (authors_list, html_string). Uses RSS author if available, then newspaper3k."""
    url_lower = url.lower()
    if any(pattern in url_lower for pattern in _COMMENT_URL_PATTERNS):
        return [], None

    if rss_author:
        cleaned = clean_author_name(rss_author)
        if cleaned:
            return [cleaned], None

    try:
        config = Config()
        config.browser_user_agent = (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        config.request_timeout = 15
        article = Article(url, config=config)
        article.download()
        article.parse()
        article_html = article.html or ""

        authors = [clean_author_name(a) for a in (article.authors or [])]
        authors = [a for a in authors if a]

        if len(authors) > 8:
            return [], None

        if not authors:
            jsonld_names = extract_authors_from_jsonld(article_html)
            if jsonld_names:
                authors = [clean_author_name(a) for a in jsonld_names]
                authors = [a for a in authors if a]
                if len(authors) > 8:
                    return [], None

        return authors, article_html

    except Exception as e:
        err_str = str(e)
        if "403" not in err_str and "429" not in err_str:
            logger.debug("[newspaper3k error] %s: %s", type(e).__name__, e)
        return [], None


# ---------------------------------------------------------------------------
# Main scrape pipeline
# ---------------------------------------------------------------------------

def _extract_publication(url: str) -> str | None:
    try:
        host = urlparse(url).netloc
        return host.lstrip("www.")
    except Exception:
        return None


def scrape_keyword(
    keyword: str,
    max_results: int = 15,
    progress_callback=None,
    time_range: str | None = None,
) -> list[dict]:
    """
    Search Google News for a keyword and extract journalists.

    progress_callback(current, total, found_so_far) is called after each article.
    Returns list of dicts: {name, publication, beat, article_title, article_url,
                             source_type, email, twitter, linkedin}
    """
    entries = search_google_news(keyword, max_results, time_range=time_range)
    results = []
    total = len(entries)

    for i, entry in enumerate(entries):
        url = entry["url"]
        title = entry["title"]
        rss_author = entry.get("rss_author")

        resolved_url = resolve_url(url)
        authors, html = extract_authors(resolved_url, rss_author=rss_author)

        beat = infer_beat(title)
        publication = _extract_publication(resolved_url)
        source_type = classify_source(resolved_url, publication or "")
        contact = extract_contact_info(html, authors[0] if authors else "")

        if source_type == "corporate":
            continue

        for name in authors:
            results.append({
                "name": name,
                "publication": publication,
                "beat": beat,
                "article_title": title,
                "article_url": resolved_url,
                "source_type": source_type,
                "email": contact.get("email"),
                "twitter": contact.get("twitter"),
                "linkedin": contact.get("linkedin"),
            })

        if progress_callback:
            progress_callback(i + 1, total, len(results))

        time.sleep(1.8)

    return results
