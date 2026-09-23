#!/usr/bin/env python3
"""
score.py — Computes AI readiness score, AI Agent Journey scores, Agent Answerability,
and multi-factor prioritized recommendations.

Usage:
    from score import (
        compute_summary,
        compute_agent_journey_scores,
        evaluate_agent_answerability,
        compute_top_priorities,
        get_journey_pillar_explanations
    )
"""

import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from adaptive_answerability import evaluate_adaptive_answerability, detect_site_capabilities

# Severity deductions for overall ai_readiness_score
SEVERITY_DEDUCTIONS = {
    "critical": 25,
    "high": 10,
    "medium": 4,
    "low": 1
}

# Pillar weight deductions for AI Agent Journey evaluation (Req 10)
JOURNEY_DEDUCTIONS = {
    "critical": 25,
    "high": 15,
    "medium": 8,
    "low": 3
}

PILLAR_TAGS = {
    "reach": {"crawlability", "robots-txt", "noindex", "redirect", "canonical", "broken-link", "http-error", "indexability", "discoverability", "url-hygiene"},
    "read": {"js-render", "thin-content", "machine-readable", "content-disparity", "extractability", "alt-text", "text-content"},
    "understand": {"json-ld", "schema-org", "structured-data", "entity-identity", "entity-disambiguation", "entity-name", "page-title", "heading-structure", "h1-tag", "meta-description"},
    "trust": {"freshness", "stale-date", "contradiction", "author-attribution", "canonical-conflict", "identity-drift", "price-conflict", "schema-conflict", "consistency"},
    "navigate": {"internal-linking", "dead-end", "navigation", "broken-link", "depth", "anchor-text"},
    "act": {"cta", "value-proposition", "contact-page", "social-links"}
}

# Regex patterns for fact checking
EMAIL_REGEX = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b')
PHONE_REGEX = re.compile(r'\b(?:\+?\d{1,3}[-.\s]?)?\(?\d{2,4}\)?[-.\s]?\d{3,4}[-.\s]?\d{3,4}\b')
PRICE_REGEX = re.compile(r'(?:[\$€£]\s*\d+(?:\.\d{2})?|\b\d+(?:\.\d{2})?\s*(?:USD|EUR|GBP)\b)')


def compute_summary(findings: list[dict], snapshot: dict | None = None) -> dict:
    """
    Compute the summary block from a list of deduplicated findings.
    Retains strict schema compatibility while adding journey scores.
    """
    counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    by_category = {"discoverability": 0, "engagement": 0}

    for f in findings:
        sev = f.get("severity", "low")
        if sev in counts:
            counts[sev] += 1

        cat = f.get("category", "discoverability")
        if cat in by_category:
            by_category[cat] += 1

    score = max(
        0,
        100
        - counts["critical"] * SEVERITY_DEDUCTIONS["critical"]
        - counts["high"] * SEVERITY_DEDUCTIONS["high"]
        - counts["medium"] * SEVERITY_DEDUCTIONS["medium"]
        - counts["low"] * SEVERITY_DEDUCTIONS["low"]
    )

    journey_scores = compute_agent_journey_scores(findings)

    return {
        "total_findings": len(findings),
        "critical": counts["critical"],
        "high": counts["high"],
        "medium": counts["medium"],
        "low": counts["low"],
        "ai_readiness_score": score,
        "by_category": by_category,
        "agent_journey_scores": journey_scores
    }


def compute_agent_journey_scores(findings: list[dict]) -> dict:
    """
    Evaluate AI Agent Journey across 6 pillars: Reach, Read, Understand, Trust, Navigate, Act. (Req 10)
    """
    deductions = {pillar: 0 for pillar in PILLAR_TAGS}

    for f in findings:
        sev = f.get("severity", "low")
        cost = JOURNEY_DEDUCTIONS.get(sev, 3)
        tags = set(f.get("tags", []))
        check_id = f.get("check_id", "")
        cat = f.get("category", "")

        # Map to pillars
        matched_pillars = set()
        for pillar, pillar_tag_set in PILLAR_TAGS.items():
            if tags & pillar_tag_set:
                matched_pillars.add(pillar)

        # Fallback category mapping if tags didn't hit
        if not matched_pillars:
            if cat == "discoverability":
                matched_pillars.add("reach")
            elif cat == "engagement":
                matched_pillars.add("act")

        for p in matched_pillars:
            deductions[p] += cost

    scores = {}
    for pillar in PILLAR_TAGS:
        scores[pillar] = max(0, 100 - deductions[pillar])

    overall = round(sum(scores.values()) / len(scores))
    scores["overall_journey_score"] = overall
    return scores


def evaluate_agent_answerability(snapshot: dict, findings: list[dict] | None = None) -> list[dict]:
    """
    Determine whether critical brand questions can be answered by an AI Agent from crawled content. (Req 11 & Phase 10B)
    Uses adaptive capability detection, Page Importance prioritization, and evidence-driven matching.
    Returns list of evaluated questions with Supported, Weakly supported, Conflicting, or Not found.
    """
    return evaluate_adaptive_answerability(snapshot, findings)


def get_journey_pillar_explanations(findings: list[dict]) -> dict:
    """
    Provide evaluator-readable deduction breakdowns for each of the 6 Agent Journey pillars.
    Grounded in concrete snapshot findings.
    """
    scores = compute_agent_journey_scores(findings)
    explanations = {}

    for pillar, pillar_tag_set in PILLAR_TAGS.items():
        contributing = []
        pillar_deduction = 0
        for f in findings:
            sev = f.get("severity", "low")
            cost = JOURNEY_DEDUCTIONS.get(sev, 3)
            tags = set(f.get("tags", []))
            cat = f.get("category", "")

            matched = bool(tags & pillar_tag_set)
            if not matched:
                if not any(tags & pset for pset in PILLAR_TAGS.values()):
                    if cat == "discoverability" and pillar == "reach":
                        matched = True
                    elif cat == "engagement" and pillar == "act":
                        matched = True

            if matched:
                pillar_deduction += cost
                contributing.append({
                    "id": f.get("id", ""),
                    "title": f.get("title", ""),
                    "severity": sev,
                    "deduction": cost,
                    "tags": sorted(list(tags))
                })

        explanations[pillar] = {
            "score": scores.get(pillar, 100),
            "deduction_total": pillar_deduction,
            "contributing_findings": contributing
        }

    return explanations


def compute_top_priorities(findings: list[dict], limit: int = 5) -> list[dict]:
    """
    Multi-factor prioritization using Impact x Reach x Confidence (Req 14).
    Enforces deterministic multi-tier tie-breaking:
    (-priority_score, severity_rank, -affected_pages_count, id).
    """
    impact_weights = {"critical": 40, "high": 25, "medium": 10, "low": 4}
    confidence_weights = {"high": 1.0, "medium": 0.8, "low": 0.6}
    severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}

    scored_findings = []
    for f in findings:
        sev = f.get("severity", "low")
        conf = f.get("confidence", "medium")
        reach = len(f.get("affected_urls", []))

        base_impact = impact_weights.get(sev, 10)
        conf_factor = confidence_weights.get(conf, 0.8)
        reach_factor = min(1.8, 1.0 + reach * 0.1)

        priority_score = round(base_impact * conf_factor * reach_factor, 1)

        action_summary = ""
        action_val = f.get("suggested_action")
        effort = "medium"
        priority = sev
        if isinstance(action_val, dict):
            action_summary = action_val.get("summary", "")
            effort = action_val.get("effort", "medium")
            priority = action_val.get("priority", sev)
        elif isinstance(action_val, str):
            action_summary = action_val

        scored_findings.append({
            "id": f.get("id") or "",
            "title": f.get("title") or "",
            "category": f.get("category") or "discoverability",
            "severity": sev,
            "confidence": conf,
            "priority": priority,
            "effort": effort,
            "affected_pages_count": reach,
            "suggested_action": action_summary,
            "priority_score": priority_score
        })

    # Deterministic multi-tier sort:
    # 1. -priority_score (descending)
    # 2. severity_rank (critical=0, high=1, medium=2, low=3)
    # 3. -affected_pages_count (descending)
    # 4. id (lexicographical ascending)
    scored_findings.sort(
        key=lambda x: (
            -x["priority_score"],
            severity_order.get(x["severity"], 3),
            -x["affected_pages_count"],
            str(x["id"])
        )
    )

    top = []
    for idx, item in enumerate(scored_findings[:limit]):
        item["priority_rank"] = idx + 1
        top.append(item)

    return top


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True, help="Path to deduplicated_findings.json")
    p.add_argument("--output", default="summary.json")
    args = p.parse_args()

    try:
        with open(args.input, encoding="utf-8") as f:
            data = json.load(f)
        findings = data.get("findings", data) if isinstance(data, dict) else data
    except Exception as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        sys.exit(1)

    summary = compute_summary(findings)

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)

    print(f"[OK] Score: {summary['ai_readiness_score']}/100 "
          f"(C:{summary['critical']} H:{summary['high']} "
          f"M:{summary['medium']} L:{summary['low']}) → {args.output}",
          file=sys.stderr)
