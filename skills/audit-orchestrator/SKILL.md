---
name: audit-orchestrator
description: >
  Master entrypoint skill for the Brand AI-Readiness Audit marketplace. Accepts
  a website URL or natural-language query, invokes site-crawler to produce a shared
  snapshot, fans out to all supporting audit skills, normalises and deduplicates
  findings, computes the AI readiness score, 6-pillar Agent Journey scores, adaptive
  Agent Answerability matrix, multi-factor top priorities, executes proactive opportunities
  audit, and emits the final structured report.json and companion report.md.
license: Apache-2.0
allowed-tools:
  - file_read
  - file_write
  - subprocess
---

# audit-orchestrator

## When to Use

This is the **only skill the outside world calls**. Invoke it with a URL (or natural-language query) and
receive a complete audit report. It coordinates all other skills internally.

## Inputs

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `--url` | string | — | Explicit URL or domain of the site to audit |
| `--query` | string | — | Natural-language audit request containing brand/company name or URL to resolve |
| `--snapshot` | string | None | Optional path to pre-built `snapshot.json` (replaces crawler step for offline execution) |
| `--max-pages` | integer | 25 | Maximum crawled pages (default crawl page budget = 25) |
| `--output` | string | `./report.json` | Final JSON report output path (companion `.md` generated alongside) |
| `--work-dir` | string | `./audit_work/` | Temp dir for intermediate files |
| `--use-js-render` | boolean | false | Enable Playwright JS rendering |
| `--stale-threshold-days` | integer | 365 | Days before dates are flagged as stale |
| `--timeout` | float | 300.0 | Global monotonic audit deadline in seconds |
| `--resolve-only` | boolean | false | Resolve target candidates without crawling |
| `--confirm-candidate` | boolean | false | Confirm inferred candidate target for crawling |

## Procedure

The orchestrator executes an end-to-end, deterministic 10-stage audit pipeline:

1. **Target Resolution** — `scripts/target_resolver.py` distinguishes between explicit URLs and natural-language brand/company names. Discovers and validates candidate official domains via multi-source DNS/TLS evidence without hardcoded domain mappings.
2. **Site Crawler (Shared Crawl)** — initializes `AuditRuntimeTracker` (`scripts/runtime_guard.py`) with a centralized global monotonic deadline (default 300s) and invokes `site-crawler` once to produce `{work_dir}/snapshot.json` (or loads pre-existing `--snapshot`). Checks `robots.txt` compliance before crawling. All downstream audits consume this single snapshot without redundant network requests.
3. **Page Importance Ranking** — during crawl, pages are evaluated using a deterministic multi-signal Page Importance score (`page_importance.py`) based on link location (nav/header/body/footer), page type priority, crawl depth, and content richness, ensuring high-value pages are prioritized within the crawl budget without hardcoding URL paths.
4. **Supporting Audits (Bounded Concurrency)** — fans out to 5 independent read-only audit skills with bounded concurrency (`max_workers <= 5`):
   - `crawlability-render-audit` → `crawlability_findings.json`
   - `structured-data-content-audit` → `structured_data_findings.json`
   - `entity-identity-audit` → `entity_findings.json`
   - `freshness-corroboration-audit` → `freshness_findings.json`
   - `engagement-audit` → `engagement_findings.json`
   Individual skill failures or timeouts degrade gracefully without aborting the audit, recording per-skill diagnostic statuses (`completed`, `timed_out`, `failed`). Results are deterministically aggregated regardless of thread completion order.
5. **Adaptive Answerability** — `scripts/adaptive_answerability.py` dynamically infers site capabilities (identity, products, services, pricing, locations, contact, education, hospitality) from snapshot content and evaluates evidence-calibrated answers to both core identity questions and detected capability questions.
6. **Normalization & Deduplication** — `scripts/normalize_findings.py` assigns standardized `F-NNN` IDs and enforces taxonomy enums. `scripts/deduplicate_findings.py` clusters near-duplicate findings across skills into root cause groups (`RC-NNN`).
7. **Evidence & Recommendation Enrichment** — `scripts/evidence_enricher.py` enriches all findings with grounded contextual evidence (exact quotes, observed signals), quantified site-wide crawl scope, conservative "Why AI Cares" rationale, and actionable remediation mechanics (`summary`, `mechanism`, `recommendation`, `expected_benefit`, `priority`, `effort`).
8. **Prioritization & Scoring** — `scripts/score.py` computes:
   - `ai_readiness_score`: deterministic 0–100 score (`max(0, 100 - (critical*25) - (high*10) - (medium*4) - (low*1))`)
   - `agent_journey_scores`: 0–100 readiness scores across 6 pillars: Reach, Read, Understand, Trust, Navigate, Act + Overall Journey
   - `top_priorities`: ordered deterministically by `(-priority_score, severity_rank, -affected_pages_count, id)` using Impact × Reach × Confidence formulas
9. **Proactive Opportunities** — within remaining runtime budget, invokes `proactive-opportunities-audit` with snapshot + deduplicated findings to recommend high-ROI enhancements beyond defects without duplicating existing findings.
10. **Final Report Assembly & Runtime Hardening** — `scripts/build_report.py`:
    - Emits authoritative structured `report.json` with multi-signal `crawl_coverage` (coverage level, sampled/unsampled page types, budget, coverage notes) and `methodology_and_limitations`.
    - Guarantees schema-valid partial report emission if the global monotonic deadline expires, setting `status: "partial"`, `timeout_reached: true`, and tracking stage durations.
    - Generates human-readable companion `report.md`.
    - Prints scan-friendly summary dashboard to terminal `sys.stderr`.

See `references/orchestration-rules.md` for full data-flow diagram and error handling.

## Outputs

- `report.json` — the authoritative structured audit report matching `references/report-schema.md`.
- `report.md` — companion human-readable Markdown report with executive summaries and prioritized action tables.

## Execution

```bash
# Standard live audit
python skills/audit-orchestrator/scripts/build_report.py \
  --url https://example.com \
  --max-pages 25 \
  --output report.json

# Offline snapshot audit
python skills/audit-orchestrator/scripts/build_report.py \
  --snapshot snapshot.json \
  --output report.json
```
