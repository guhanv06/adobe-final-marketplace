---
name: site-crawler
description: >
  Shared web crawl engine for the Brand AI-Readiness Audit marketplace.
  Fetches up to max_pages pages from a target site, classifies page types,
  tracks redirects and canonicals, optionally renders JavaScript, checks
  robots.txt compliance, and serialises a single snapshot.json consumed
  by every downstream audit skill.
license: Apache-2.0
allowed-tools:
  - http_get
  - file_write
---

# site-crawler

## When to Use

Invoke **once per audit run**, before any audit skill. All audit skills read
from the shared `snapshot.json`; none of them re-crawl the live site.
This skill is *not* an audit skill — it produces no findings itself.

## Inputs

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `--url` | string | — | Fully-qualified URL or natural-language query to audit (required) |
| `--max-pages` | integer | 25 | Hard cap on maximum crawled pages (default crawl page budget = 25; up to 3 per repetitive leaf type) |
| `--timeout` | float | 180.0 | Monotonic crawl sub-budget in seconds |
| `--use-js-render` | boolean | false | If true, attempt headless render via Playwright for JS-dependent pages |
| `--output` | string | `./snapshot.json` | Where to write the snapshot |

## Procedure

1. **robots.txt Compliance** — fetch `{scheme}://{host}/robots.txt`; parse disallowed paths for
   `*` and `Googlebot` agents. Record `disallowed_paths` and `robots_status`.
   If `robots.txt` returns 4xx/5xx, treat as allowed but log status.
2. **Seed Queue** — add normalized `start_url` to the BFS frontier (if not disallowed).
3. **Crawl Loop** — while `queue` is non-empty and `len(visited) < max_pages`:
   a. **Deadline Check** — verify remaining monotonic time before every fetch (`deadline - now`).
      If remaining budget expires, exit loop cleanly and preserve all collected pages.
   b. **Adaptive Page Dequeue** — dequeue next candidate URL using deterministic Page Importance ordering:
      `-importance_score` -> `-PAGE_TYPE_PRIORITY` -> `depth` -> `discovery_order` -> `url`.
      Skip if already visited, disallowed by robots, or exceeding repetitive leaf thresholds.
   c. **HTTP GET** — fetch with `User-Agent: BrandAuditBot/1.0 (+https://github.com/adobe-hackathon/brand-ai-readiness-audit)`.
      Dynamic per-request timeout bounds request to remaining crawl budget (`min(15.0, remaining_time)`).
   d. **Redirects & Canonicals** — follow up to 5 redirects; record full redirect chain, canonical tags, and status codes.
   e. **JS Rendering Check** — if `use_js_render=true` and JS heuristics fire:
      - If remaining time is sufficient (≥ 4.0s), execute Playwright render.
      - If budget is constrained (< 4.0s), safely skip JS render, set `js_render_skipped_budget=true`, and parse raw HTML.
   f. **HTML Extraction** — extract title, meta, headings, JSON-LD, Open Graph, Twitter card,
      links (tagged with structural location: `nav`, `header`, `footer`, `body`), images with alt text,
      visible text, raw HTML, and last-modified.
   g. **Multi-Signal Semantic Classification** — classify page into one of 13 types: Homepage, Product, Service, Pricing,
      About, Contact, Documentation, Blog/article, Event, Careers, Category/listing, Landing, Other/unknown.
      Uses observable evidence from URL tokens, anchor text, title, headings, and Schema.org types without hardcoding paths.
   h. **Page Importance Calculation** — calculate deterministic `importance_score` (0–100) and explainable `importance_signals` based on
      link importance, inbound navigation frequency, page type priority, crawl depth, and content richness.
   i. **Internal Link Discovery & Dynamic Re-ranking** — enqueue internal `<a href>` links; dynamically update candidate
      priority scores if additional navigation references are discovered across site menus.
   j. Append page record to `pages[]` list with `importance_score` and `importance_signals`.
4. **Serialise & Partial Snapshot Preservation** — write `snapshot.json` according to schema.
   If the crawl was interrupted by a deadline, preserve the partial snapshot (`crawl_timeout_hit: true`)
   without discarding any successfully crawled pages.
5. **Return** — print path to `snapshot.json` on stdout.

## Output

`snapshot.json` — see `references/crawl-policy.md` for full field reference.
The orchestrator reads this file; no other output is produced by this skill.

## Execution

```bash
python skills/site-crawler/scripts/crawl.py \
  --url https://example.com \
  --max-pages 25 \
  --output snapshot.json
```
