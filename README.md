# Brand AI-Readiness Audit Marketplace

A specialized Agent Skill Marketplace built for the **Adobe University Hackathon 2026 (Round 3)**.

The marketplace audits any website to evaluate **AI Discoverability** (can autonomous AI agents and answer engines find, read, understand, and trust the brand?) and **On-Site Engagement** (do visitors who arrive understand the offering and take action?).

> **Core Philosophy:** This is **NOT** a traditional SEO checker.  
> It operates on the paradigm: **Crawl the website → Understand what an AI agent can reach, read, understand, and trust → Evaluate whether critical brand questions can be answered → Identify root causes → Prioritize high-ROI improvements → Provide actionable recommendations.**

---

## 1. Problem Statement

Search has fundamentally evolved from 10 blue links to **generative AI answer engines** (ChatGPT Search, Perplexity, Google Gemini, Claude) and **autonomous shopping / workflow agents**. 
When these agents inspect a website, traditional meta tags and keyword stuffing no longer suffice. Agents fail when:
- Content is trapped behind client-side JavaScript without server-side rendering.
- Machine-readable structured facts (`schema.org` JSON-LD) are missing, incomplete, or contradict visible copy.
- Brand identity is fractured across pages with inconsistent legal names, locations, and founding dates.
- Internal links lead to dead ends or redirect loops.
- Core brand queries ("What do you do?", "What does it cost?", "Where are you?") cannot be corroborated.

---

## 2. Key Novelty & Differentiators

Unlike generic SEO checkers that output hundreds of trivial warnings, this marketplace introduces:
1. **The AI Agent Journey Framework**: Evaluates 6 distinct pillars — **Reach, Read, Understand, Trust, Navigate, Act** — using evidence aggregated across specialized audit skills.
2. **Adaptive Agent Answerability Engine**: Dynamically detects website capabilities (*identity, products, services, pricing, locations, contact, education, hospitality*) and evaluates evidence-calibrated answers to both universal brand identity questions and detected offering questions (*Supported, Weakly supported, Conflicting, Not found*).
3. **Deterministic Page Importance Scoring**: Automatically ranks candidate crawl pages (0–100) using multi-signal BFS prioritization (link location, page type priority, click depth, and content richness) with dynamic queue re-ranking, ensuring high-value pages are prioritized within budget without hardcoded URL paths.
4. **Adaptive JavaScript Inspection**: Inspects raw HTML first; renders dynamically via Playwright only when content depends on JS; compares raw HTML vs rendered DOM and flags content disparity metrics.
5. **Context-Aware Auditing & False-Positive Elimination**: 13-type page classification (*Homepage, Product, Service, Pricing, About, Contact, Documentation, Blog/article, Event, Careers, Category/listing, Landing, Other/unknown*) ensures contextual rules apply (e.g., documentation pages are not penalized for missing conversion CTAs or commercial schemas).
6. **Cross-Page Fact Consistency**: Cross-references visible prices against JSON-LD offers, and verifies entity names, locations, and founding years across pages.
7. **Grounded Evidence & Actionable Mechanics**: Every finding includes exact text/tag citations, quantified site-wide crawl scope, conservative "Why AI Cares" rationale, and complete remediation mechanics (*summary, mechanism, expected benefit, priority, effort*).
8. **Crawl Coverage Visibility**: Explicitly reports crawl coverage levels (*complete, partial, minimal*), sampled vs. unsampled page types, and diagnostic boundary notes.
9. **Global Monotonic Runtime Hardening**: Enforces a strict 5-minute global monotonic deadline (default 300s) with bounded parallel fan-out (`max_workers=5`), graceful skill timeout isolation, and a 100% guarantee of schema-valid partial report generation on deadline exhaustion.

---

## 3. Architecture & Skill Marketplace

The marketplace is decomposed into 8 deterministic, sandboxed skills that collaborate via a single shared snapshot:

```
                  ┌────────────────────────────────────────────────────────┐
                  │                 User / Agent Harness                   │
                  │   ("Check the Microsoft website and generate a report")│
                  └───────────────────────────┬────────────────────────────┘
                                              │
                                              ▼
                                ┌───────────────────────────┐
                                │ audit-orchestrator (Entry)│
                                └─────────────┬─────────────┘
                                              │ 0. Target Resolution & Monotonic Guard
                                              │ 1. Invokes crawl once
                                              ▼
                                ┌───────────────────────────┐
                                │        site-crawler       │
                                └─────────────┬─────────────┘
                                              │ Emits shared snapshot.json (Page Importance)
                                              ▼
          ┌───────────────────────────────────┼───────────────────────────────────┐
          │                                   │                                   │
          ▼                                   ▼                                   ▼
┌──────────────────┐               ┌──────────────────┐                ┌──────────────────┐
│ crawlability-    │               │ structured-data- │                │ entity-identity- │
│ render-audit     │               │ content-audit    │                │ audit            │
└─────────┬────────┘               └─────────┬────────┘                └─────────┬────────┘
          │                                   │                                   │
          ├───────────────────────────────────┼───────────────────────────────────┤
          │                                   │                                   │
          ▼                                   ▼                                   │
┌──────────────────┐               ┌──────────────────┐                           │
│ freshness-       │               │ engagement-audit │                           │
│ corroboration    │               │                  │                           │
└─────────┬────────┘               └─────────┬────────┘                           │
          │                                   │                                   │
          └───────────────────────────────────┼───────────────────────────────────┘
                                              │ Intermediate findings (parallel fan-out)
                                              ▼
                                ┌───────────────────────────┐
                                │ Normalize & Deduplicate   │
                                └─────────────┬─────────────┘
                                              │ Deduplicated defects + Evidence Enrichment
                                              ▼
                                ┌───────────────────────────┐
                                │ Adaptive Answerability    │
                                └─────────────┬─────────────┘
                                              │
                                              ▼
                                ┌───────────────────────────┐
                                │ proactive-opportunities-  │
                                │ audit                     │
                                └─────────────┬─────────────┘
                                              │ Proactive suggestions (non-duplicate)
                                              ▼
                                ┌───────────────────────────┐
                                │ Score & Assemble Report   │
                                │ (Guaranteed Partial/Full) │
                                └─────────────┬─────────────┘
                                              │
                                              ▼
                                   report.json & report.md
```

### Skill Catalog:
1. **`audit-orchestrator`** (Entrypoint): Coordinates pipeline execution, resolves brand targets or explicit URLs, enforces monotonic runtime deadlines, isolates skill failures, normalizes and deduplicates findings, enriches evidence, computes Journey and Answerability scores, and outputs authoritative `report.json` and companion `report.md`.
2. **`site-crawler`**: Crawls the target domain once, respects `robots.txt`, detects redirect loops and canonical disparities, ranks pages with deterministic Page Importance, applies adaptive JS rendering, and writes `snapshot.json`.
3. **`crawlability-render-audit`**: Checks robots exclusions, HTTP errors, redirect loops, canonical conflicts, and content hidden behind JavaScript.
4. **`structured-data-content-audit`**: Audits JSON-LD completeness, verifies schema relevance to page types, and detects visible vs structured data pricing conflicts.
5. **`entity-identity-audit`**: Cross-references organization name across `<title>`, `<h1>`, JSON-LD, About, and Contact pages; flags identity drift and conflicting founding dates.
5. **`freshness-corroboration-audit`**: Differentiates time-sensitive content (Pricing, Products) from evergreen documentation; detects stale dates and temporal contradictions.
7. **`engagement-audit`**: Audits visitor orientation, navigation labels, call-to-actions, and detects genuine dead-end pages while suppressing false positives on terminal doc pages.
8. **`proactive-opportunities-audit`**: Runs last to suggest high-ROI enhancements (e.g., FAQ schema, Event schema, BreadcrumbList) without duplicating existing defects.

---

## 4. Ingestion & Crawling Engine

The crawler (`skills/site-crawler/scripts/crawl.py`) guarantees safe, fast, and representative site exploration:
- **Input Flexibility**: Accepts standard URLs (`https://example.com`), naked domains (`example.com`), and natural-language queries (`Audit Microsoft for AI readiness`).
- **Single Shared Snapshot**: All 5 downstream audit skills read from one authoritative `snapshot.json`. No skill performs redundant network requests.
- **Page Importance Queue Ranking**: Enqueues discovered links with multi-signal importance scoring (`page_importance.py`), dynamically elevating candidate pages found in navigation headers and menus over buried leaves.
- **Adaptive JS Handling**: First inspects raw HTML. Only executes Playwright rendering if visible text is low (<1000 chars) and an SPA root or missing headings indicate JS dependency. Reports `js_dependent_content` and content disparity metrics. Automatically skips JS rendering if crawl budget is constrained (<4s remaining).
- **13-Type Semantic Classification**: Classifies pages into 13 distinct categories: *Homepage, Product, Service, Pricing, About, Contact, Documentation, Blog/article, Event, Careers, Category/listing, Landing, Other/unknown* using observable signals.
- **Bounded Crawl Limits**: Caps representative pages per leaf category (max 3 pages per leaf type) and bounds maximum crawled pages (default crawl page budget = 25) to guarantee fast completion.
- **Protocol Safety & Partial Snapshot Preservation**: Strictly respects `robots.txt`, detects redirect loops (>5 hops), identifies conflicting canonical tags, and tracks 4xx/5xx HTTP errors. If a crawl timeout occurs, the partial snapshot is preserved without discarding collected pages.

---

## 5. The AI Agent Journey Framework

Rather than reporting isolated SEO errors, findings are grouped into the **6 Pillars of the AI Agent Journey**:

| Pillar | What It Measures | Example Finding |
|---|---|---|
| **Reach** | Can crawlers access and fetch the URLs without restriction? | `CRA-001`: robots.txt disallows all crawling |
| **Read** | Can an AI model extract clean text, headings, and metadata? | `CRA-008`: Critical content trapped in client-side JS |
| **Understand** | Can an AI engine parse machine-readable Schema.org facts? | `SDC-002`: Missing Product schema on catalog pages |
| **Trust** | Can an AI assistant verify authenticity, provenance, and freshness? | `ENT-009`: Conflicting founding years across pages |
| **Navigate** | Can an autonomous agent traverse links to complete tasks? | `ENG-004`: Dead-end pages with no onward internal links |
| **Act** | Can an agent or human execute conversion actions and transactions? | `ENG-001`: Missing primary call-to-action on landing page |

Each pillar receives a score from 0 to 100, providing website owners with a clear visual breakdown of their AI accessibility bottleneck.

---

## 6. Agent Answerability Matrix

The report includes an **Adaptive Agent Answerability** evaluation that audits whether an AI assistant or answer engine can answer critical brand questions directly from the crawled content:

- **Baseline Identity Questions** (Universal):
  - *What does this company do?* (Checks meta descriptions, homepage value propositions, and Organization descriptions)
  - *What is the primary brand name and identity?* (Checks `<title>`, `<h1>`, Organization/LocalBusiness schemas)
- **Dynamically Detected Offering Questions** (Adaptive based on detected capabilities):
  - **Products**: *What products does this company offer?* (Checks Product page types, catalog items, and `Product` schemas)
  - **Services**: *What services or solutions does this company provide?* (Checks Service page types and `Service` schemas)
  - **Pricing**: *What are the pricing tiers or product costs?* (Checks pricing pages, visible currency tokens, and `Offer` schemas)
  - **Location**: *Where is this business located?* (Checks postal address in Schema.org and contact/about page address patterns)
  - **Contact**: *How can users contact or reach customer support?* (Checks contact pages, email regex, phone regex, and `ContactPoint` schemas)
  - **Education**: *What degrees, programs, or courses are offered?* (Checks academic institutions and `Course`/`CollegeOrUniversity` schemas)
  - **Hospitality**: *What dining, lodging, or menu options are available?* (Checks hospitality establishments and `FoodEstablishment` schemas)

Each query is deterministically assigned:
- **Status**: `Supported` | `Weakly supported` | `Conflicting` | `Not found`
- **Confidence**: `high` | `medium` | `low` (calibrated against direct quotes and multiple corroborating signals)
- **Evidence**: Grounded excerpt or schema extract demonstrating the answer
- **Sources**: Exact crawled URLs providing the supporting data

---

## 7. Evidence, Prioritization & Root Causes

- **Grounded Contextual Evidence**: Every finding includes specific URL citations, exact text/tag excerpts (`evidence_details.evidence_quote`), and what was detected (`evidence_details.what_detected`).
- **Quantified Crawl Scope**: Findings explicitly report site-wide scope (`evidence_details.scope`), quantifying affected URLs relative to total crawled and discovered pages.
- **"Why AI Cares" Rationale**: Explains the precise technical impediment for AI crawlers, LLMs, and workflow agents (`evidence_details.why_it_matters`).
- **Complete Recommendation Mechanics**: Suggested actions supply both strategy and execution details:
  - `summary`: High-level actionable fix
  - `mechanism`: Exact technical implementation approach
  - `expected_benefit`: Measurable discovery or engagement improvement
  - `priority`: `critical` | `high` | `medium` | `low`
  - `effort`: `low` | `medium` | `high`
- **Multi-Factor Prioritization**: Action items in `top_priorities` are ranked by `Impact × Reach × Confidence`, highlighting high-ROI items first rather than inflating minor missing tags to high severity.
- **Root-Cause Grouping**: If multiple findings share the same root cause (e.g. `entity_identity_drift` or `crawl_access_blocked`), they are clustered into `root_cause_group`s (`RC-NNN`) to prevent report fatigue.
- **Strengths Identification**: The report explicitly highlights what the website already does well (e.g., *"JSON-LD structured data present on all crawled pages"*, *"All crawled pages return HTTP 200"*).

---

## 8. Safety & Compliance Guarantees

- **Read-Only / Non-Destructive**: The marketplace only crawls and audits. It **never modifies the target website** or applies automated live fixes.
- **Zero Database Requirement**: Operates statelessly via filesystem JSON files. No database setup or persistent servers required.
- **Strict 5-Minute Monotonic Runtime Bound**: Enforced via a global monotonic deadline (`AuditRuntimeTracker`, default 300s) partitioned into stage sub-budgets:
  - Crawl stage: ≤ 180s (with dynamic per-request timeouts)
  - Analysis stage: ≤ 60s (with bounded parallel fan-out, `max_workers=5`)
  - Aggregation stage: ≤ 30s
  - Report stage: ≤ 10s
  - Safety reserve: 20s
- **Guaranteed Partial Report Generation**: If any stage or crawl hits the runtime budget, the pipeline immediately transitions to report generation, emitting a schema-valid partial report (`status: "partial"`, `timeout_reached: true`) containing all completed stages and diagnostic metadata.
- **Graceful Fault Tolerance**: If any individual audit skill encounters an unhandled exception or timeout, the orchestrator isolates the failure, records it in `run_info["skills_status"]`, and successfully produces the final report with all remaining skills.

---

## 9. Installation & Running

### Requirements
- Python 3.10+
- Dependencies listed in `requirements.txt`

```bash
# Clone the repository
git clone https://github.com/Nitharshan369/brand-ai-auditor.git
cd brand-ai-auditor

# Install dependencies
pip install -r requirements.txt

# (Optional) Install Playwright for headless JS rendering
pip install playwright && playwright install chromium
```

### Running an Audit

Accepts direct URLs, natural language queries, or pre-existing snapshots:

```bash
# Direct URL
python skills/audit-orchestrator/scripts/build_report.py \
    --url https://example.com \
    --max-pages 25 \
    --output report.json

# Natural Language Brand Request (resolves candidates via target_resolver)
python skills/audit-orchestrator/scripts/build_report.py \
    --query "Audit Microsoft for AI discoverability" \
    --output report.json

# Offline Snapshot Mode (replaces crawler/network step for offline execution)
python skills/audit-orchestrator/scripts/build_report.py \
    --snapshot snapshot.json \
    --output report.json
```

*Note: Running `build_report.py` produces both the authoritative `report.json` and a human-readable companion `report.md`, and prints a scan-friendly summary dashboard to `sys.stderr`.*

---

## 10. Automated Testing

The marketplace contains an offline, deterministic integration test suite covering **173 unit tests** across all 14 recommendation scenarios, 5 real-world architecture simulations, and all feature phases:

```bash
python -m unittest discover tests
```

### Test Suite Breakdown (173 Tests):
- **Core Engine, 14 Scenarios & Architectures (`tests/test_audit.py` — 83 tests)**: Validates clean site assertions (score ≥ 90, 0 critical/high findings), all 14 fixture scenarios (JS SPAs, canonical conflicts, redirect loops, broken links, robots restrictions, image-trapped data, entity drift, visible vs schema price conflicts, raw vs rendered DOM disparities, doc page contexts, limited crawl coverage), real-world architectural simulations (SPAs, headless CMSs, documentation, local business, ecommerce), scoring formulas, and marketplace manifest compliance.
- **Target Resolution UX (`tests/test_target_resolution.py` — 18 tests)**: Validates explicit URL extraction, brand-to-candidate discovery, DNS/TLS signal verification, candidate confirmation workflows, and resilience against unseen brands without hardcoded mappings.
- **Page Importance & Smart Crawl (`tests/test_page_importance.py` — 14 tests)**: Validates 0–100 deterministic importance scoring, navigation menu elevation, depth penalties, repetitive leaf deduplication, and 13 semantic page types.
- **Adaptive Agent Answerability (`tests/test_adaptive_answerability.py` — 18 tests)**: Validates automated capability detection, adaptive question generation, and evidence-grounded answer evaluation across diverse industries.
- **Evidence & Recommendation Enrichment (`tests/test_evidence_and_recommendations.py` — 22 tests)**: Validates grounded text quotes, site-wide scope quantification, "Why AI Cares" rationale, actionable mechanics (mechanism, expected benefit, priority, effort), and crawl coverage metrics.
- **Monotonic Runtime Hardening (`tests/test_runtime_hardening.py` — 18 tests)**: Validates global 300s deadline enforcement, sub-budget allocations, bounded concurrency, graceful skill timeout isolation, partial snapshot preservation, and guaranteed schema-valid partial report emission.

---

## 11. Report Schema Reference (`report.json`)

```json
{
  "site": "example.com",
  "audited_at": "2026-09-01T12:00:00Z",
  "run_info": {
    "marketplace_version": "1.0.0",
    "query_input": "https://example.com",
    "target_url": "https://example.com",
    "status": "complete",
    "global_timeout_seconds": 300.0,
    "elapsed_seconds": 18.4,
    "timeout_reached": false,
    "skills_invoked": [
      "crawlability-render-audit",
      "structured-data-content-audit",
      "entity-identity-audit",
      "freshness-corroboration-audit",
      "engagement-audit",
      "proactive-opportunities-audit"
    ],
    "failed_skills": [],
    "completed_skills": [
      "crawlability-render-audit",
      "structured-data-content-audit",
      "entity-identity-audit",
      "freshness-corroboration-audit",
      
      "engagement-audit",
      "proactive-opportunities-audit"
    ],
    "timed_out_skills": [],
    "skills_status": [
      { "skill": "crawlability-render-audit", "status": "completed", "duration_seconds": 1.2, "error": null },
      { "skill": "structured-data-content-audit", "status": "completed", "duration_seconds": 1.4, "error": null }
    ],
    "stage_durations": {
      "crawl": 12.5,
      "analysis": 4.1,
      "aggregation": 1.4,
      "report": 0.4
    },
    "pages_crawled": 12,
    "max_pages": 25,
    "crawl_duration_seconds": 12.5,
    "robots_txt_respected": true,
    "crawl_coverage": {
      "pages_discovered": 18,
      "pages_crawled": 12,
      "pages_skipped": 6,
      "failed_pages": [],
      "max_page_budget": 25,
      "crawl_duration_seconds": 12.5,
      "robots_status": "allowed",
      "js_rendering_status": "not_needed",
      "coverage_level": "partial",
      "sampled_page_types": ["About", "Contact", "Homepage", "Product"],
      "unsampled_page_types": ["Pricing"],
      "coverage_notes": [
        "Partial crawl sample: 12 of 18 discovered pages inspected (6 skipped under budget cap of 25). Uncrawled pages are not verified clean."
      ],
      "timeout_reached": false
    }
  },
  "summary": {
    "total_findings": 4,
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 1,
    "ai_readiness_score": 81,
    "by_category": {
      "discoverability": 3,
      "engagement": 1
    }
  },
  "agent_journey_scores": {
    "reach": 100,
    "read": 95,
    "understand": 80,
    "trust": 85,
    "navigate": 90,
    "act": 80,
    "overall_journey_score": 88
  },
  "agent_answerability": [
    {
      "question": "What does this company do?",
      "status": "Supported",
      "confidence": "high",
      "evidence": "Declared purpose: 'Cloud monitoring and compliance software...'",
      "sources": ["https://example.com/"]
    }
  ],
  "top_priorities": [
    {
      "id": "F-001",
      "title": "No structured data on product pages",
      "category": "discoverability",
      "severity": "high",
      "confidence": "high",
      "affected_pages_count": 3,
      "suggested_action": "Add Product/Offer JSON-LD to every product page.",
      "priority_score": 32.5,
      "priority_rank": 1
    }
  ],
  "findings": [
    {
      "id": "F-001",
      "title": "No JSON-LD structured data on product pages",
      "category": "discoverability",
      "severity": "high",
      "confidence": "high",
      "source_skill": "structured-data-content-audit",
      "tags": ["structured-data", "json-ld", "product-schema"],
      "affected_urls": ["https://example.com/products/a"],
      "evidence": "Crawled 3 product pages; 0/3 contain schema.org markup.",
      "evidence_details": {
        "what_detected": "Product pages lack Schema.org Product or Offer JSON-LD structured data.",
        "evidence_quote": "0/3 product pages contain schema.org markup.",
        "scope": "3 affected URLs identified across 12 crawled pages.",
        "why_it_matters": "Autonomous agents cannot reliably parse structured catalog specifications or pricing."
      },
      "root_cause_group": "RC-01",
      "suggested_action": {
        "summary": "Add Product/Offer JSON-LD to every product page.",
        "priority": "high",
        "effort": "low",
        "mechanism": "Inject machine-readable Schema.org JSON-LD scripts into page server templates.",
        "expected_benefit": "Enables AI search agents and comparison bots to extract accurate product specs."
      }
    }
  ],
  "proactive_recommendations": [],
  "strengths": [],
  "methodology_and_limitations": {
    "audit_scope": "Evaluates technical AI discoverability, content extractability, structured data completeness, and citation readiness based on an observable crawl snapshot.",
    "deterministic_scoring": "All scoring formulas and journey deductions are 100% deterministic and rule-grounded, measuring concrete technical readiness rather than subjective or volatile LLM search rankings.",
    "read_only_guarantee": "This audit operates purely in read-only analysis mode without modifying site infrastructure, publishing changes, or executing non-idempotent operations.",
    "limitations": [
      "Default crawl page budget is capped at 25 pages per run under standard execution parameters.",
      "Dynamic Single-Page Application (SPA) content requires headless rendering with Playwright fallback when JavaScript rendering is enabled.",
      "Content behind authentication, paywalls, or strict CAPTCHA barriers is outside audit scope."
    ]
  }
}
```
