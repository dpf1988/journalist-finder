# Journalist Finder

A command-line tool that searches Google News by keyword, extracts journalist bylines, and exports a CSV of names, publications, and contact information. No database, no server — just a Python script you run locally.

## Quick Start

```bash
pip install -r requirements.txt
python find_journalists.py "cybersecurity"
```

## Usage

**Search by keyword:**
```bash
python find_journalists.py "cybersecurity"
python find_journalists.py "fintech" "payments" "banking regulation"
```

**Search by domain** *(requires Anthropic API key — see below)*:
```bash
python find_journalists.py --domain https://example.com
```

Domain mode fetches the homepage, uses Claude to generate 45 search keywords across three angles (client/industry/critical), then runs all of them through the scraper automatically.

## Output

Results are saved to a CSV file named `journalists_[keyword]_[date].csv`.

| Column | Description |
|---|---|
| `name` | Journalist's full name |
| `publication` | Domain of the publication (e.g. `techcrunch.com`) |
| `article_title` | Title of the article they wrote |
| `article_url` | Direct URL to the article |
| `email` | Guessed email address (SMTP-verified where possible) |

Progress is printed to the terminal as the tool runs:

```
[SEARCHING] cybersecurity...
[FOUND] Jane Smith — techcrunch.com
[EMAIL] jane.smith@techcrunch.com — verified ✓
[OUTPUT] 42 journalists saved to journalists_cybersecurity_2025-01-15.csv
```

## Domain Analysis Mode (Optional)

Paste any company or product URL and the tool will analyze the page with Claude to generate targeted keywords before searching.

1. Copy `.env.example` to `.env`
2. Add your Anthropic API key: `ANTHROPIC_API_KEY=sk-ant-...`
3. Run: `python find_journalists.py --domain https://example.com`

If no key is set, keyword mode works without any API key.

## Notes

- Email verification uses SMTP probing (no email is sent). Many mail servers reject probes, so unverified guesses are common — treat them as starting points.
- Results cover articles from the past 30 days by default.
- The tool filters out corporate blogs, press releases, and wire service content, keeping only bylined journalists from editorial publications.
