#!/usr/bin/env python3
"""
build_report.py — Master orchestrator script.

Invokes site-crawler, fans out to all audit skills, normalizes, deduplicates,
scores, runs proactive audit, and assembles the final JSON report.

Usage:
    python skills/audit-orchestrator/scripts/build_report.py \
        --url https://example.com \
        --max-pages 25 \
        --output report.json \
        [--work-dir ./audit_work] \
        [--use-js-render]
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

# Allow importing sibling orchestrator scripts
THIS_DIR = Path(__file__).parent
sys.path.insert(0, str(THIS_DIR))
from concurrent.futures import ThreadPoolExecutor, as_completed
from normalize_findings import normalize_all
from deduplicate_findings import deduplicate
from score import (
    compute_summary,
    compute_agent_journey_scores,
    evaluate_agent_answerability,
    compute_top_priorities,
    get_journey_pillar_explanations
)
from target_resolver import (
    TargetResolutionStatus,
    TargetResolutionResult,
    resolve_target,
    normalize_target_url,
)
from evidence_enricher import enrich_finding, enrich_all_findings
from runtime_guard import (
    DEFAULT_GLOBAL_TIMEOUT,
    SUB_BUDGETS,
    AuditRuntimeTracker
)

MARKETPLACE_VERSION = "1.0.0"

METHODOLOGY_AND_LIMITATIONS = {
    "audit_scope": "Evaluates technical AI discoverability, content extractability, structured data completeness, and citation readiness based on an observable crawl snapshot.",
    "deterministic_scoring": "All scoring formulas and journey deductions are 100% deterministic and rule-grounded, measuring concrete technical readiness rather than subjective or volatile LLM search rankings.",
    "read_only_guarantee": "This audit operates purely in read-only analysis mode without modifying site infrastructure, publishing changes, or executing non-idempotent operations.",
    "limitations": [
        "Default crawl page budget is capped at 25 pages per run under standard execution parameters.",
        "Dynamic Single-Page Application (SPA) content requires headless rendering with Playwright fallback when JavaScript rendering is enabled.",
        "Content behind authentication, paywalls, or strict CAPTCHA barriers is outside audit scope.",
        "Findings reflect only the inspected crawl sample; absence of defect evidence in a sample does not constitute proof of site-wide absence."
    ]
}


def extract_target_url(query: str) -> str:
    """
    Accept direct URLs or natural-language audit requests (Req 1).
    Examples:
      - 'https://example.com' -> 'https://example.com'
      - 'example.com' -> 'https://example.com'
      - 'Check the Microsoft website and generate a report' -> 'https://www.microsoft.com'
      - 'Audit https://store.nike.com/us' -> 'https://store.nike.com/us'
    """
    q = query.strip()
    # 1. Check for explicit http(s) URL in string
    url_match = re.search(r'https?://[^\s\'"<>]+', q)
    if url_match:
        return url_match.group(0).rstrip(".,;")

    # 2. Check for domain pattern like example.com or sub.example.co.uk
    domain_match = re.search(r'\b([a-zA-Z0-9][-a-zA-Z0-9]*\.)+[a-zA-Z]{2,}\b', q)
    if domain_match:
        domain = domain_match.group(0).rstrip(".,;")
        return f"https://{domain}"

    # 3. Check for 'the <Brand> website' or 'check <Brand>'
    brand_match = re.search(r'(?:check|audit|analyze|inspect|test|report on)?\s*(?:the\s+)?([a-zA-Z0-9-]+)\s+(?:website|site|portal|web page)', q, re.IGNORECASE)
    if brand_match:
        brand = brand_match.group(1).lower().strip()
        if brand and brand not in ("a", "the", "this", "our"):
            return f"https://www.{brand}.com"

    # Fallback
    if not q.startswith("http://") and not q.startswith("https://"):
        return f"https://{q}"
    return q


AUDIT_SKILLS = [
    {
        "name": "crawlability-render-audit",
        "script": "skills/crawlability-render-audit/scripts/audit.py",
        "output_name": "crawlability_findings.json",
    },
    {
        "name": "structured-data-content-audit",
        "script": "skills/structured-data-content-audit/scripts/audit.py",
        "output_name": "structured_data_findings.json",
    },
    {
        "name": "entity-identity-audit",
        "script": "skills/entity-identity-audit/scripts/audit.py",
        "output_name": "entity_findings.json",
    },
    {
        "name": "freshness-corroboration-audit",
        "script": "skills/freshness-corroboration-audit/scripts/audit.py",
        "output_name": "freshness_findings.json",
    },
    {
        "name": "engagement-audit",
        "script": "skills/engagement-audit/scripts/audit.py",
        "output_name": "engagement_findings.json",
    },
]

PROACTIVE_SKILL = {
    "name": "proactive-opportunities-audit",
    "script": "skills/proactive-opportunities-audit/scripts/audit.py",
    "output_name": "proactive_findings.json",
}


def parse_args():
    p = argparse.ArgumentParser(
        description="Brand AI-Readiness Audit — Master Orchestrator"
    )
    p.add_argument("--url", default=None, help="Explicit site URL or domain to audit")
    p.add_argument("--query", default=None, help="Natural-language audit request containing brand/company or URL")
    p.add_argument("--snapshot", default=None, help="Path to pre-existing snapshot.json (replaces crawler/network step for offline execution)")
    p.add_argument("--max-pages", type=int, default=None, help="Maximum crawled pages (default crawl page budget = 25)")
    p.add_argument("--output", default="report.json")
    p.add_argument("--work-dir", default="./audit_work")
    p.add_argument("--use-js-render", action="store_true")
    p.add_argument("--stale-threshold-days", type=int, default=365)
    p.add_argument("--resolve-only", action="store_true", help="Resolve target candidates without crawling")
    p.add_argument("--confirm-candidate", action="store_true", help="Confirm inferred candidate target for crawling")
    p.add_argument("--timeout", type=float, default=DEFAULT_GLOBAL_TIMEOUT, help="Total global audit timeout in seconds (monotonic)")
    args = p.parse_args()
    if not args.url and not args.query and not args.snapshot:
        p.error("Either --url, --query, or --snapshot must be provided.")
    return args


def find_marketplace_root() -> Path:
    """Walk up from this script's location to find marketplace.json."""
    here = THIS_DIR
    for _ in range(5):
        if (here / "marketplace.json").exists():
            return here
        here = here.parent
    # Fallback: current working directory
    return Path.cwd()


def run_subprocess(cmd: list, label: str, timeout: float = 300.0) -> tuple[bool, str]:
    """Run a subprocess command; return (success, stderr_output)."""
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout  # Monotonically bounded timeout per skill
        )
        if result.stderr:
            for line in result.stderr.strip().splitlines():
                print(f"  [{label}] {line}", file=sys.stderr)
        if result.returncode != 0:
            print(f"[WARN] {label} exited with code {result.returncode}", file=sys.stderr)
            return False, result.stderr
        return True, result.stderr
    except subprocess.TimeoutExpired:
        print(f"[WARN] {label} timed out after {timeout:.1f}s", file=sys.stderr)
        return False, f"Subprocess timed out after {timeout:.1f}s"
    except Exception as e:
        print(f"[WARN] {label} failed: {e}", file=sys.stderr)
        return False, str(e)


def load_json_safe(path: str, label: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        print(f"[WARN] Output file not found for {label}: {path}", file=sys.stderr)
        return None
    except json.JSONDecodeError as e:
        print(f"[WARN] Invalid JSON from {label}: {e}", file=sys.stderr)
        return None


def main():
    args = parse_args()
    explicit_max_pages = args.max_pages is not None

    # Setup
    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    marketplace_root = find_marketplace_root()
    snapshot_path = str(work_dir / "snapshot.json")

    tracker = AuditRuntimeTracker(timeout=args.timeout)
    audited_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    # ── Target Resolution Only Mode ──────────────────────────────────────────
    if args.resolve_only:
        raw_input = args.query or args.url or ""
        res = resolve_target(raw_input)
        print(res.message)
        res_dict = {
            "status": res.status.value,
            "selected_url": res.selected_url,
            "candidates": res.candidates,
            "target_candidates": res.target_candidates,
            "message": res.message,
            "is_ready_to_audit": res.is_ready_to_audit,
        }
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump({"target_resolution": res_dict}, f, indent=2)
        return

    if args.snapshot:
        tracker.start_stage("crawl")
        # ── Snapshot Mode: replace ONLY the crawler/network step ───────────────
        snap_in = Path(args.snapshot)
        if not snap_in.exists():
            print(f"[ERROR] Specified snapshot not found: {snap_in}", file=sys.stderr)
            sys.exit(1)
        snapshot = load_json_safe(str(snap_in), "snapshot-input")
        if not snapshot:
            print(f"[ERROR] Cannot read snapshot from: {snap_in}", file=sys.stderr)
            sys.exit(1)
        with open(snapshot_path, "w", encoding="utf-8") as f:
            json.dump(snapshot, f, indent=2)
        crawl_meta = snapshot.get("crawl_meta", {})
        target_url = crawl_meta.get("start_url") or "https://example.com"
        query_input = args.query or args.url or target_url
        crawl_duration = crawl_meta.get("crawl_duration_seconds", 0.0)
        pages_crawled = crawl_meta.get("pages_crawled", len(snapshot.get("pages", [])))
        if explicit_max_pages:
            effective_max_pages = args.max_pages
        else:
            snap_max = crawl_meta.get("max_pages")
            if isinstance(snap_max, int) and snap_max > 0:
                effective_max_pages = snap_max
            else:
                effective_max_pages = 25
            if pages_crawled >= 25 and effective_max_pages < 25:
                effective_max_pages = max(25, pages_crawled)
        args.max_pages = effective_max_pages
        tracker.end_stage("crawl")
        print(f"[INFO] Marketplace root: {marketplace_root}", file=sys.stderr)
        print(f"[INFO] Auditing via snapshot: {snap_in} for {target_url}", file=sys.stderr)
        print(f"[INFO] Work dir: {work_dir.resolve()}", file=sys.stderr)
        print(f"\n[STEP 1] Reusing provided snapshot ({pages_crawled} pages) — skipping live crawl.", file=sys.stderr)
    else:
        # ── Standard Mode: resolve target & invoke site-crawler ───────────────
        if args.max_pages is None:
            args.max_pages = 25
        if args.query:
            res = resolve_target(args.query)
            query_input = args.query
            if res.is_ready_to_audit:
                target_url = res.selected_url
                print(f"[INFO] {res.message}", file=sys.stderr)
            elif res.status == TargetResolutionStatus.NEEDS_CONFIRMATION and args.confirm_candidate:
                target_url = res.selected_url
                print(f"[INFO] Target confirmed: {target_url}", file=sys.stderr)
            else:
                # Requires user confirmation, selection, or URL input
                print(res.message)
                res_dict = {
                    "status": res.status.value,
                    "selected_url": res.selected_url,
                    "candidates": res.candidates,
                    "target_candidates": res.target_candidates,
                    "message": res.message,
                    "is_ready_to_audit": res.is_ready_to_audit,
                }
                with open(args.output, "w", encoding="utf-8") as f:
                    json.dump({"target_resolution": res_dict}, f, indent=2)
                return
        else:
            target_url = extract_target_url(args.url)
            query_input = args.url

        print(f"[INFO] Marketplace root: {marketplace_root}", file=sys.stderr)
        print(f"[INFO] Auditing: {target_url} (input: '{query_input}')", file=sys.stderr)
        print(f"[INFO] Work dir: {work_dir.resolve()}", file=sys.stderr)

        crawler_script = str(marketplace_root / "skills" / "site-crawler" / "scripts" / "crawl.py")
        print(f"\n[STEP 1] Running site-crawler...", file=sys.stderr)
        tracker.start_stage("crawl")

        # Sub-budget for crawl: bounded by remaining global monotonic time
        crawl_budget = tracker.get_effective_timeout(SUB_BUDGETS["crawl"])
        crawler_cmd = [
            sys.executable, crawler_script,
            "--url", target_url,
            "--max-pages", str(args.max_pages),
            "--output", snapshot_path,
            "--timeout", str(crawl_budget),
        ]
        if args.use_js_render:
            crawler_cmd.append("--use-js-render")

        proc_timeout = max(1.0, min(crawl_budget + 5.0, tracker.get_remaining_time()))
        crawl_ok, crawl_err = run_subprocess(crawler_cmd, "site-crawler", timeout=proc_timeout)
        crawl_duration = tracker.end_stage("crawl")

        snapshot = None
        if Path(snapshot_path).exists():
            snapshot = load_json_safe(snapshot_path, "site-crawler")

        if not snapshot:
            print("[ERROR] Crawl failed and no snapshot produced — aborting audit.", file=sys.stderr)
            error_report = {
                "error": "crawl_failed",
                "reason": crawl_err or "site-crawler did not produce a snapshot.json",
                "url": target_url,
                "query_input": args.url,
                "audited_at": audited_at
            }
            with open(args.output, "w", encoding="utf-8") as f:
                json.dump(error_report, f, indent=2)
            sys.exit(1)

        crawl_meta = snapshot.get("crawl_meta", {})
        pages_crawled = crawl_meta.get("pages_crawled", len(snapshot.get("pages", [])))
        print(f"[INFO] Crawled {pages_crawled} pages in {crawl_duration:.1f}s", file=sys.stderr)

    # ── Step 2: Fan-out to audit skills ────────────────────────────────────
    print(f"\n[STEP 2] Running {len(AUDIT_SKILLS)} audit skills...", file=sys.stderr)
    tracker.start_stage("analysis")

    skill_outputs_by_name = {}
    skills_invoked = []
    failed_skills = []

    def execute_skill(skill: dict) -> dict:
        skill_name = skill["name"]
        skill_output_path = str(work_dir / skill["output_name"])
        skill_script = str(marketplace_root / skill["script"])

        cmd = [
            sys.executable, skill_script,
            "--snapshot", snapshot_path,
            "--output", skill_output_path,
        ]
        if skill_name == "freshness-corroboration-audit":
            cmd += ["--stale-threshold-days", str(args.stale_threshold_days)]

        effective_timeout = tracker.get_effective_timeout(SUB_BUDGETS["analysis"])
        if effective_timeout < 0.2:
            return {
                "skill": skill_name,
                "status": "timed_out",
                "duration": 0.0,
                "output": None,
                "error": "Analysis deadline exceeded before skill could execute"
            }

        skill_mono_start = time.monotonic()
        try:
            ok, stderr_output = run_subprocess(cmd, skill_name, timeout=effective_timeout)
            skill_duration = time.monotonic() - skill_mono_start
            if ok:
                output = load_json_safe(skill_output_path, skill_name)
                if output:
                    return {
                        "skill": skill_name,
                        "status": "completed",
                        "duration": skill_duration,
                        "output": output,
                        "error": ""
                    }
                else:
                    return {
                        "skill": skill_name,
                        "status": "failed",
                        "duration": skill_duration,
                        "output": None,
                        "error": "Output file missing or invalid"
                    }
            else:
                is_timeout = "timeout" in (stderr_output or "").lower()
                return {
                    "skill": skill_name,
                    "status": "timed_out" if is_timeout else "failed",
                    "duration": skill_duration,
                    "output": None,
                    "error": stderr_output or ("Analysis deadline exceeded" if is_timeout else "Non-zero exit code")
                }
        except Exception as exc:
            skill_duration = time.monotonic() - skill_mono_start
            return {
                "skill": skill_name,
                "status": "unavailable",
                "duration": skill_duration,
                "output": None,
                "error": str(exc)
            }

    # Bounded concurrency: max 5 workers
    max_workers = min(len(AUDIT_SKILLS), 5)
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(execute_skill, skill): skill["name"] for skill in AUDIT_SKILLS}
        for future in as_completed(futures):
            try:
                res = future.result()
                skill_outputs_by_name[res["skill"]] = res
            except Exception as exc:
                skill_name = futures[future]
                skill_outputs_by_name[skill_name] = {
                    "skill": skill_name,
                    "status": "failed",
                    "duration": 0.0,
                    "output": None,
                    "error": str(exc)
                }

    tracker.end_stage("analysis")

    # Assemble skill outputs in deterministic fixed order of AUDIT_SKILLS
    skill_outputs = []
    for skill in AUDIT_SKILLS:
        skill_name = skill["name"]
        res = skill_outputs_by_name.get(skill_name, {
            "skill": skill_name,
            "status": "unavailable",
            "duration": 0.0,
            "output": None,
            "error": "Skill was not executed"
        })
        status = res["status"]
        duration = res["duration"]
        err = res.get("error", "")

        tracker.record_skill_status(skill_name, status, duration, err)

        if status == "completed" and res["output"]:
            skill_outputs.append(res["output"])
            skills_invoked.append(skill_name)
        elif status == "timed_out":
            skills_invoked.append(f"{skill_name}_TIMED_OUT")
            failed_skills.append({"skill": skill_name, "error": err or "Timed out"})
        else:
            skills_invoked.append(f"{skill_name}_FAILED")
            failed_skills.append({"skill": skill_name, "error": err or "Execution failed"})

    # ── Step 3: Normalize ──────────────────────────────────────────────────
    tracker.start_stage("aggregation")
    print(f"\n[STEP 3] Normalizing findings...", file=sys.stderr)
    normalized_findings, all_strengths = normalize_all(skill_outputs)
    print(f"  {len(normalized_findings)} findings after normalization", file=sys.stderr)

    # ── Step 4: Deduplicate ────────────────────────────────────────────────
    print(f"\n[STEP 4] Deduplicating findings...", file=sys.stderr)
    deduped_findings = deduplicate(normalized_findings)
    print(f"  {len(deduped_findings)} findings after deduplication", file=sys.stderr)

    # Apply Phase 10C contextual evidence & recommendation enrichment with snapshot crawl context
    crawl_meta = snapshot.get("crawl_meta", {}) if isinstance(snapshot.get("crawl_meta"), dict) else {}
    pages_crawled_count = crawl_meta.get("pages_crawled", len(snapshot.get("pages", [])))
    pages_discovered_count = crawl_meta.get("pages_discovered", pages_crawled_count)
    is_partial_crawl_val = pages_crawled_count < pages_discovered_count or crawl_meta.get("pages_skipped", 0) > 0 or crawl_meta.get("crawl_timeout_hit", False)

    enrich_all_findings(
        deduped_findings,
        snapshot=snapshot,
        total_crawled=pages_crawled_count,
        pages_discovered=pages_discovered_count,
        is_partial=is_partial_crawl_val
    )

    # Save deduplicated findings for proactive skill
    dedup_path = str(work_dir / "deduplicated_findings.json")
    with open(dedup_path, "w", encoding="utf-8") as f:
        json.dump({"findings": deduped_findings}, f, indent=2, ensure_ascii=False)

    # ── Step 5: Score, Journey & Answerability ─────────────────────────────
    print(f"\n[STEP 5] Computing score, AI Agent Journey & Answerability...", file=sys.stderr)
    summary = compute_summary(deduped_findings, snapshot)
    journey_scores = compute_agent_journey_scores(deduped_findings)
    answerability = evaluate_agent_answerability(snapshot, deduped_findings)
    top_priorities = compute_top_priorities(deduped_findings, limit=5)
    print(f"  AI Readiness Score: {summary['ai_readiness_score']}/100", file=sys.stderr)
    print(f"  Agent Journey Overall: {journey_scores['overall_journey_score']}/100", file=sys.stderr)

    # ── Step 6: Proactive opportunities ───────────────────────────────────
    print(f"\n[STEP 6] Running proactive-opportunities-audit...", file=sys.stderr)
    proactive_output_path = str(work_dir / PROACTIVE_SKILL["output_name"])
    proactive_script = str(marketplace_root / PROACTIVE_SKILL["script"])

    proactive_recommendations = []
    proactive_budget = tracker.get_effective_timeout(15.0)
    if proactive_budget >= 0.5:
        proactive_cmd = [
            sys.executable, proactive_script,
            "--snapshot", snapshot_path,
            "--findings", dedup_path,
            "--output", proactive_output_path,
        ]
        pro_mono_start = time.monotonic()
        pro_ok, pro_err = run_subprocess(proactive_cmd, PROACTIVE_SKILL["name"], timeout=proactive_budget)
        pro_dur = time.monotonic() - pro_mono_start
        if pro_ok:
            pro_data = load_json_safe(proactive_output_path, PROACTIVE_SKILL["name"])
            if pro_data:
                proactive_recommendations = pro_data.get("recommendations", [])
                skills_invoked.append(PROACTIVE_SKILL["name"])
                tracker.record_skill_status(PROACTIVE_SKILL["name"], "completed", pro_dur)
            else:
                skills_invoked.append(f"{PROACTIVE_SKILL['name']}_SKIPPED")
                tracker.record_skill_status(PROACTIVE_SKILL["name"], "failed", pro_dur, "Empty output")
        else:
            is_to = "timeout" in (pro_err or "").lower()
            skills_invoked.append(f"{PROACTIVE_SKILL['name']}_{'TIMED_OUT' if is_to else 'SKIPPED'}")
            tracker.record_skill_status(PROACTIVE_SKILL["name"], "timed_out" if is_to else "failed", pro_dur, pro_err)
    else:
        print(f"[INFO] Skipping proactive opportunities audit due to remaining runtime budget", file=sys.stderr)
        skills_invoked.append(f"{PROACTIVE_SKILL['name']}_TIMED_OUT")
        tracker.record_skill_status(PROACTIVE_SKILL["name"], "timed_out", 0.0, "Global deadline exceeded before proactive opportunities stage")

    print(f"  {len(proactive_recommendations)} proactive recommendation(s)", file=sys.stderr)
    tracker.end_stage("aggregation")

    # ── Step 7: Build final report ─────────────────────────────────────────
    tracker.start_stage("report")
    print(f"\n[STEP 7] Building final report...", file=sys.stderr)

    site = urlparse(target_url).netloc or target_url

    # Build clean findings (remove internal fields)
    clean_findings = []
    for f in deduped_findings:
        clean_f = {
            "id": f["id"],
            "title": f["title"],
            "category": f["category"],
            "severity": f["severity"],
            "confidence": f["confidence"],
            "source_skill": f["source_skill"],
            "tags": f.get("tags", []),
            "affected_urls": f["affected_urls"],
            "evidence": f["evidence"],
            "evidence_details": f.get("evidence_details", {}),
            "root_cause_group": f.get("root_cause_group"),
            "suggested_action": f["suggested_action"]
        }
        # Include merged_from_skills if present
        if "merged_from_skills" in f:
            clean_f["merged_from_skills"] = f["merged_from_skills"]
        clean_findings.append(clean_f)

    # Crawl coverage info (Req 20 & Phase 10C)
    pages_list = snapshot.get("pages", []) if isinstance(snapshot.get("pages"), list) else []
    sampled_page_types = sorted(list({
        p.get("page_type") for p in pages_list
        if isinstance(p, dict) and p.get("page_type") and p.get("page_type") not in ("Other/unknown", "")
    }))

    crawled_urls_set = {p.get("url") for p in pages_list if isinstance(p, dict) and p.get("url")}
    crawled_urls_set |= {p.get("final_url") for p in pages_list if isinstance(p, dict) and p.get("final_url")}

    detected_unsampled = set()
    for p in pages_list:
        if not isinstance(p, dict):
            continue
        for link in p.get("links", []):
            href = ""
            text = ""
            if isinstance(link, dict):
                href = link.get("href", "") or link.get("url", "")
                text = link.get("text", "")
            elif isinstance(link, str):
                href = link
            if href and href not in crawled_urls_set:
                h_low = href.lower()
                t_low = text.lower()
                if any(k in h_low or k in t_low for k in ("pricing", "cost", "plans", "tier")):
                    detected_unsampled.add("Pricing")
                elif any(k in h_low or k in t_low for k in ("contact", "support", "help")):
                    detected_unsampled.add("Contact")
                elif any(k in h_low or k in t_low for k in ("about", "company", "team", "who-we-are")):
                    detected_unsampled.add("About")
                elif any(k in h_low or k in t_low for k in ("product", "feature", "catalog")):
                    detected_unsampled.add("Product")
                elif any(k in h_low or k in t_low for k in ("service", "solutions")):
                    detected_unsampled.add("Service")
                elif any(k in h_low or k in t_low for k in ("blog", "article", "news")):
                    detected_unsampled.add("Blog/article")
                elif any(k in h_low or k in t_low for k in ("docs", "api", "developer")):
                    detected_unsampled.add("Documentation")

    unsampled_page_types = sorted(list(detected_unsampled - set(sampled_page_types)))

    max_budget = args.max_pages if (hasattr(args, "max_pages") and args.max_pages is not None) else 25
    if pages_crawled_count >= 25 and max_budget < 25 and not explicit_max_pages:
        max_budget = max(25, pages_crawled_count)
    failed_pages_list = crawl_meta.get("failed_pages", [])
    if not isinstance(failed_pages_list, list):
        failed_pages_list = []

    if pages_crawled_count <= 1 or len(failed_pages_list) > pages_crawled_count:
        coverage_level = "minimal"
    elif is_partial_crawl_val:
        coverage_level = "partial"
    else:
        coverage_level = "complete"

    pages_discovered_count = max(pages_crawled_count, crawl_meta.get("pages_discovered", pages_crawled_count))
    raw_pages_skipped = crawl_meta.get("pages_skipped")
    if raw_pages_skipped is not None and isinstance(raw_pages_skipped, int):
        max_possible_skipped = max(0, pages_discovered_count - pages_crawled_count)
        if raw_pages_skipped > max_possible_skipped:
            pages_skipped_count = max_possible_skipped
        else:
            pages_skipped_count = max(0, raw_pages_skipped)
    else:
        pages_skipped_count = max(0, pages_discovered_count - pages_crawled_count)

    coverage_notes = []
    if coverage_level == "minimal":
        coverage_notes.append(
            f"Minimal crawl sample ({pages_crawled_count} page(s) inspected). Findings reflect only the examined sample; "
            "unexamined site sections cannot be assumed defect-free or clean."
        )
    elif coverage_level == "partial":
        coverage_notes.append(
            f"Partial crawl sample: {pages_crawled_count} of {pages_discovered_count} discovered pages inspected "
            f"({pages_skipped_count} skipped under budget cap of {max_budget}). Uncrawled pages are not verified clean."
        )
    else:
        coverage_notes.append(
            f"Complete crawl: All {pages_crawled_count} discovered internal pages within budget were successfully evaluated."
        )
    if crawl_meta.get("crawl_timeout_hit") or (is_partial_crawl_val and tracker.timeout_hit):
        coverage_notes.append(
            "The audit reached its runtime budget before the crawl was complete. "
            "Findings reflect the successfully processed sample."
        )
    if crawl_meta.get("js_rendering_status") == "skipped_due_to_runtime_budget":
        coverage_notes.append(
            "JavaScript rendering was skipped because of the remaining runtime budget."
        )
    timed_out_skills_list = [s["skill"] for s in tracker.skills_status if s.get("status") == "timed_out"]
    if timed_out_skills_list:
        coverage_notes.append(
            f"The following audit component(s) were not completed within the available runtime: {', '.join(timed_out_skills_list)}."
        )

    crawl_coverage = {
        "pages_discovered": pages_discovered_count,
        "pages_crawled": pages_crawled_count,
        "pages_skipped": pages_skipped_count,
        "failed_pages": failed_pages_list,
        "max_page_budget": max_budget,
        "crawl_duration_seconds": round(crawl_duration, 1),
        "robots_status": crawl_meta.get("robots_txt_status", "allowed"),
        "js_rendering_status": crawl_meta.get("js_rendering_status", "disabled"),
        "coverage_level": coverage_level,
        "sampled_page_types": sampled_page_types,
        "unsampled_page_types": unsampled_page_types,
        "coverage_notes": coverage_notes,
        "timeout_reached": crawl_meta.get("crawl_timeout_hit", False) or tracker.is_deadline_exceeded()
    }

    tracker.end_stage("report")
    runtime_info = tracker.get_runtime_info()
    completed_skills_list = [s["skill"] for s in tracker.skills_status if s.get("status") == "completed"]

    report = {
        "site": site,
        "audited_at": audited_at,
        "run_info": {
            "marketplace_version": MARKETPLACE_VERSION,
            "query_input": args.url or target_url,
            "target_url": target_url,
            "status": runtime_info["status"],
            "global_timeout_seconds": runtime_info["global_timeout_seconds"],
            "elapsed_seconds": runtime_info["elapsed_seconds"],
            "timeout_reached": runtime_info["timeout_reached"],
            "skills_invoked": skills_invoked,
            "failed_skills": failed_skills,
            "completed_skills": completed_skills_list,
            "timed_out_skills": timed_out_skills_list,
            "skills_status": runtime_info["skills_status"],
            "stage_durations": runtime_info["stage_durations"],
            "pages_crawled": pages_crawled,
            "max_pages": max_budget,
            "crawl_duration_seconds": round(crawl_duration, 1),
            "robots_txt_respected": crawl_meta.get("robots_txt_respected", True),
            "crawl_coverage": crawl_coverage
        },
        "summary": summary,
        "agent_journey_scores": journey_scores,
        "agent_answerability": answerability,
        "top_priorities": top_priorities,
        "findings": clean_findings,
        "proactive_recommendations": proactive_recommendations,
        "strengths": all_strengths,
        "methodology_and_limitations": {
            "audit_scope": METHODOLOGY_AND_LIMITATIONS["audit_scope"],
            "deterministic_scoring": METHODOLOGY_AND_LIMITATIONS["deterministic_scoring"],
            "read_only_guarantee": METHODOLOGY_AND_LIMITATIONS["read_only_guarantee"],
            "limitations": [
                (
                    "Default crawl page budget is capped at 25 pages per run under standard execution parameters."
                    if max_budget == 25
                    else f"Maximum crawled pages is capped at {max_budget} pages per run under standard execution parameters."
                ) if ("capped at" in lim or "budget" in lim.lower()) else lim
                for lim in METHODOLOGY_AND_LIMITATIONS.get("limitations", [])
            ]
        }
    }

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    out_p = Path(args.output)
    md_output_path = out_p.with_suffix(".md") if out_p.suffix == ".json" else out_p.parent / f"{out_p.name}.md"
    md_content = generate_markdown_report(report)
    with open(md_output_path, "w", encoding="utf-8") as f:
        f.write(md_content)

    print_terminal_summary(report)

    total_time = tracker.get_elapsed_time()
    print(f"[DONE] Audit completed in {total_time:.1f}s", file=sys.stderr)
    print(f"[DONE] Report written to: {args.output}", file=sys.stderr)
    print(f"[DONE] Companion Markdown written to: {md_output_path}", file=sys.stderr)
    print(args.output)


def generate_markdown_report(report: dict) -> str:
    site = report.get("site", "Unknown Site")
    audited_at = report.get("audited_at", "")
    run_info = report.get("run_info", {}) if isinstance(report.get("run_info"), dict) else {}
    summary = report.get("summary", {})
    if not isinstance(summary, dict):
        score_val = summary if isinstance(summary, (int, float)) else 0
        summary = {"ai_readiness_score": score_val, "total_findings": len(findings), "critical": 0, "high": 0, "medium": 0, "low": 0}

    journey = report.get("agent_journey_scores", {})
    if not isinstance(journey, dict):
        ovr_val = journey if isinstance(journey, (int, float)) else 100
        journey = {
            "reach": ovr_val, "read": ovr_val, "understand": ovr_val,
            "trust": ovr_val, "navigate": ovr_val, "act": ovr_val,
            "overall_journey_score": ovr_val
        }

    answerability = report.get("agent_answerability", []) if isinstance(report.get("agent_answerability"), list) else []
    top_priorities = report.get("top_priorities", []) if isinstance(report.get("top_priorities"), list) else []
    findings = report.get("findings", []) if isinstance(report.get("findings"), list) else []
    proactive = report.get("proactive_recommendations", []) if isinstance(report.get("proactive_recommendations"), list) else []
    strengths = report.get("strengths", []) if isinstance(report.get("strengths"), list) else []
    methodology = report.get("methodology_and_limitations", {}) if isinstance(report.get("methodology_and_limitations"), dict) else {}

    lines = []
    lines.append(f"# Brand AI-Readiness Audit Report: {site}\n")

    # Executive Summary
    lines.append("## Executive Summary\n")
    lines.append(f"- **Target URL**: {run_info.get('target_url', site)}")
    lines.append(f"- **Audited At**: {audited_at}")
    lines.append(f"- **AI Readiness Score**: `{summary.get('ai_readiness_score', 0)}/100`")
    lines.append(f"- **Overall Journey Score**: `{journey.get('overall_journey_score', 0)}/100`")
    crit = summary.get("critical", 0)
    high = summary.get("high", 0)
    med = summary.get("medium", 0)
    low = summary.get("low", 0)
    tot = summary.get("total_findings", 0)
    lines.append(f"- **Findings Summary**: {tot} total ({crit} critical, {high} high, {med} medium, {low} low)\n")

    if run_info.get("timeout_reached") or run_info.get("status") == "partial":
        lines.append("> ⚠️ **Notice**: The audit reached its runtime budget before all operations were complete. Findings reflect the successfully processed sample.\n")

    # 6-Pillar Agent Journey Scorecard
    lines.append("## Agent Journey Scorecard\n")
    lines.append("| Pillar | Score | Status | Description |")
    lines.append("|---|:---:|:---:|---|")
    pillar_desc = {
        "reach": "Crawlability, robots compliance, and indexability without barriers",
        "read": "Clean text and heading extractability without JavaScript traps",
        "understand": "Rich, valid Schema.org structured data and entity identity",
        "trust": "Freshness, provenance, and factual consistency across pages",
        "navigate": "Traversable internal link architecture without dead ends",
        "act": "Clear calls-to-action and machine-discoverable contact channels"
    }
    for p, desc in pillar_desc.items():
        score = journey.get(p, 100)
        status = "Optimal" if score >= 90 else ("Attention Needed" if score >= 70 else "At Risk")
        lines.append(f"| **{p.capitalize()}** | `{score}/100` | {status} | {desc} |")
    ovr = journey.get("overall_journey_score", 100)
    lines.append(f"| **Overall Journey** | `{ovr}/100` | - | Unweighted average across all 6 pillars |\n")

    # Crawl Coverage Summary
    cov = run_info.get("crawl_coverage", {})
    lines.append("## Crawl Coverage Summary\n")
    lines.append(f"- **Pages Discovered**: {cov.get('pages_discovered', 0)}")
    crawled_count = cov.get('pages_crawled', 0)
    budget_cap = cov.get('max_page_budget', run_info.get('max_pages', 25))
    if crawled_count >= 25 and budget_cap < 25:
        budget_cap = max(25, crawled_count)
    lines.append(f"- **Pages Crawled**: {crawled_count} / {budget_cap} cap")
    lines.append(f"- **Pages Skipped**: {cov.get('pages_skipped', 0)}")
    lines.append(f"- **Coverage Level**: `{cov.get('coverage_level', 'complete').capitalize()}`")
    lines.append(f"- **Crawl Duration**: {cov.get('crawl_duration_seconds', 0)}s")
    lines.append(f"- **Robots.txt Status**: `{cov.get('robots_status', 'allowed')}`")
    lines.append(f"- **JS Rendering**: `{cov.get('js_rendering_status', 'disabled')}`")
    sampled = cov.get("sampled_page_types", [])
    if sampled:
        lines.append(f"- **Sampled Page Types**: {', '.join(sampled)}")
    unsampled = cov.get("unsampled_page_types", [])
    if unsampled:
        lines.append(f"- **Relevant Unsampled Types**: {', '.join(unsampled)}")
    notes = cov.get("coverage_notes", [])
    if notes:
        for n in notes:
            lines.append(f"- **Coverage Note**: {n}")
    lines.append("")

    # Top Priorities
    lines.append("## Top Priorities\n")
    if top_priorities:
        lines.append("| Rank | Finding ID | Title | Severity | Confidence | Priority | Effort | Affected Pages | Priority Score | Suggested Action |")
        lines.append("|:---:|:---:|---|:---:|:---:|:---:|:---:|:---:|:---:|---|")
        for tp in top_priorities:
            lines.append(
                f"| {tp.get('priority_rank', '-')} | `{tp.get('id', '')}` | {tp.get('title', '')} | "
                f"`{tp.get('severity', '')}` | `{tp.get('confidence', '')}` | `{tp.get('priority', tp.get('severity', ''))}` | "
                f"`{tp.get('effort', 'medium')}` | {tp.get('affected_pages_count', 0)} | "
                f"`{tp.get('priority_score', 0)}` | {tp.get('suggested_action', '')} |"
            )
        lines.append("")
    else:
        lines.append("No priority remediation actions required.\n")

    # Agent Answerability Matrix
    lines.append("## Agent Answerability\n")
    if answerability:
        lines.append("| Question | Status | Confidence | Evidence & Citation |")
        lines.append("|---|:---:|:---:|---|")
        for qa in answerability:
            q = qa.get("question", "")
            st = qa.get("status", "Not found")
            conf = qa.get("confidence", "low")
            ev = qa.get("evidence", "")
            srcs = qa.get("sources", [])
            src_str = f"<br>*Sources: {', '.join(srcs)}*" if srcs else ""
            lines.append(f"| **{q}** | `{st}` | `{conf}` | {ev}{src_str} |")
        lines.append("")
    else:
        lines.append("No answerability data available.\n")

    # Strengths
    lines.append("## Strengths\n")
    if strengths:
        for s in strengths:
            lines.append(f"- **[{s.get('category', 'general').capitalize()}]** {s.get('title', '')}")
        lines.append("")
    else:
        lines.append("No explicit strength signals detected.\n")

    # Proactive Recommendations
    lines.append("## Proactive Opportunities\n")
    if proactive:
        lines.append("| ID | Title | Category | Priority | Rationale |")
        lines.append("|:---:|---|:---:|:---:|---|")
        for pr in proactive:
            lines.append(
                f"| `{pr.get('id', '')}` | {pr.get('title', '')} | `{pr.get('category', '')}` | "
                f"`{pr.get('priority', 'medium')}` | {pr.get('rationale', '')} |"
            )
        lines.append("")
    else:
        lines.append("No proactive recommendations recorded.\n")

    # Detailed Findings
    lines.append("## Detailed Audit Findings\n")
    if findings:
        for f in findings:
            fid = f.get("id", "F-???")
            title = f.get("title", "")
            sev = f.get("severity", "low")
            conf = f.get("confidence", "medium")
            cat = f.get("category", "")
            tags = ", ".join(f.get("tags", []))
            urls = f.get("affected_urls", [])
            ev = f.get("evidence", "")

            ev_det = f.get("evidence_details", {})
            what_detected = ev_det.get("what_detected", "") if isinstance(ev_det, dict) else ""
            scope = ev_det.get("scope", "") if isinstance(ev_det, dict) else ""
            why_it_matters = ev_det.get("why_it_matters", "") if isinstance(ev_det, dict) else ""

            action = f.get("suggested_action", {})
            action_summary = action.get("summary", "") if isinstance(action, dict) else str(action)
            action_priority = action.get("priority", sev) if isinstance(action, dict) else sev
            action_effort = action.get("effort", "medium") if isinstance(action, dict) else "medium"
            mechanism = action.get("mechanism", "") if isinstance(action, dict) else ""
            expected_benefit = action.get("expected_benefit", "") if isinstance(action, dict) else ""

            lines.append(f"### `{fid}`: {title}\n")
            lines.append(f"- **Severity**: `{sev.upper()}` | **Confidence**: `{conf}` | **Category**: `{cat}` | **Priority**: `{action_priority}` | **Effort**: `{action_effort}`")
            if tags:
                lines.append(f"- **Tags**: `{tags}`")
            if what_detected:
                lines.append(f"- **What Detected**: {what_detected}")
            lines.append(f"- **Evidence**: {ev}")
            if scope:
                lines.append(f"- **Scope**: {scope}")
            if why_it_matters:
                lines.append(f"- **Why AI Cares**: {why_it_matters}")
            if urls:
                sample_urls = urls[:5]
                more = f" *(and {len(urls) - 5} more)*" if len(urls) > 5 else ""
                lines.append(f"- **Affected URLs** ({len(urls)}): {', '.join(sample_urls)}{more}")
            lines.append(f"- **Suggested Action**: {action_summary}")
            if mechanism:
                lines.append(f"- **Mechanism**: {mechanism}")
            if expected_benefit:
                lines.append(f"- **Expected Benefit**: {expected_benefit}\n")
            else:
                lines.append("")
    else:
        lines.append("No defect findings detected.\n")

    # Methodology & Limitations
    lines.append("## Methodology & Limitations\n")
    lines.append(f"- **Scope**: {methodology.get('audit_scope', 'Deterministic AI discoverability audit.')}")
    lines.append(f"- **Scoring Principles**: {methodology.get('deterministic_scoring', 'Rule-based readiness scoring.')}")
    lines.append(f"- **Execution Guarantee**: {methodology.get('read_only_guarantee', 'Non-destructive read-only audit.')}")
    limits = methodology.get("limitations", [])
    if limits:
        lines.append("- **Known Boundaries & Constraints**:")
        for lm in limits:
            lines.append(f"  - {lm}")
    lines.append("")

    return "\n".join(lines)


def print_terminal_summary(report: dict):
    site = report.get("site", "Site")
    summary = report.get("summary", {})
    journey = report.get("agent_journey_scores", {})
    cov = report.get("run_info", {}).get("crawl_coverage", {}) if isinstance(report.get("run_info"), dict) else {}
    if not isinstance(cov, dict):
        cov = {}
    priorities = report.get("top_priorities", []) if isinstance(report.get("top_priorities"), list) else []

    if isinstance(journey, dict):
        overall_j = journey.get("overall_journey_score", 0)
        reach_s = journey.get("reach", 100)
        read_s = journey.get("read", 100)
        und_s = journey.get("understand", 100)
        tru_s = journey.get("trust", 100)
        nav_s = journey.get("navigate", 100)
        act_s = journey.get("act", 100)
    else:
        overall_j = journey if isinstance(journey, (int, float)) else 0
        reach_s = read_s = und_s = tru_s = nav_s = act_s = overall_j

    ai_score = summary.get("ai_readiness_score", 0) if isinstance(summary, dict) else (summary if isinstance(summary, (int, float)) else 0)

    print("\n" + "=" * 62, file=sys.stderr)
    print("           BRAND AI-READINESS AUDIT SUMMARY", file=sys.stderr)
    print("=" * 62, file=sys.stderr)
    print(f" Target Site:    {site}", file=sys.stderr)
    print(f" Audited At:     {report.get('audited_at', '')}", file=sys.stderr)
    print(f" AI Readiness:   {ai_score}/100", file=sys.stderr)
    print(f" Journey Score:  {overall_j}/100", file=sys.stderr)
    c_pages = cov.get("pages_crawled", 0)
    c_dur = cov.get("crawl_duration_seconds", 0)
    c_disc = cov.get("pages_discovered", 0)
    c_skip = cov.get("pages_skipped", 0)
    print(f" Crawl Coverage: {c_pages} pages crawled in {c_dur}s ({c_disc} discovered, {c_skip} skipped)", file=sys.stderr)
    print("-" * 62, file=sys.stderr)
    print(" AGENT JOURNEY PILLARS:", file=sys.stderr)
    print(f"   Reach:     {reach_s:>3}/100  | Read:    {read_s:>3}/100", file=sys.stderr)
    print(f"   Understand:{und_s:>3}/100  | Trust:   {tru_s:>3}/100", file=sys.stderr)
    print(f"   Navigate:  {nav_s:>3}/100  | Act:     {act_s:>3}/100", file=sys.stderr)
    print("-" * 62, file=sys.stderr)
    tot_f = summary.get("total_findings", 0) if isinstance(summary, dict) else 0
    cr_f = summary.get("critical", 0) if isinstance(summary, dict) else 0
    hi_f = summary.get("high", 0) if isinstance(summary, dict) else 0
    me_f = summary.get("medium", 0) if isinstance(summary, dict) else 0
    lo_f = summary.get("low", 0) if isinstance(summary, dict) else 0
    print(f" FINDINGS: {tot_f} Total (Critical: {cr_f}, High: {hi_f}, Medium: {me_f}, Low: {lo_f})", file=sys.stderr)
    if priorities:
        print(" TOP PRIORITIES:", file=sys.stderr)
        for p in priorities[:3]:
            pr_rank = p.get("priority_rank", "-")
            pr_id = p.get("id", "")
            pr_title = p.get("title", "")
            pr_sev = p.get("severity", "")
            pr_score = p.get("priority_score", 0)
            print(f"   {pr_rank}. [{pr_id}] {pr_title} (Severity: {pr_sev}, Score: {pr_score})", file=sys.stderr)
    print("=" * 62 + "\n", file=sys.stderr)


if __name__ == "__main__":
    main()
