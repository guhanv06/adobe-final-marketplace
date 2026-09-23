#!/usr/bin/env python3
"""
runtime_guard.py — Centralized monotonic runtime enforcement and deadline tracker
for the Brand AI-Readiness Audit marketplace (Phase 10D).

Guarantees that a complete audit respects a global monotonic deadline (default 300s)
with defined sub-budgets, graceful skill degradation, stage duration tracking,
and partial report generation.
"""

import time
from typing import Optional, Dict, List, Any

# Centralized runtime configuration
DEFAULT_GLOBAL_TIMEOUT = 300.0  # 5 minutes maximum for complete audit

# Suggested sub-budgets (sum to 300s; serve as guidance, not independent permission to exceed global deadline)
SUB_BUDGETS = {
    "crawl": 180.0,
    "analysis": 60.0,
    "aggregation": 30.0,
    "report": 10.0,
    "reserve": 20.0,
}


class AuditRuntimeTracker:
    """
    Tracks audit lifecycle using a monotonic clock (time.monotonic()).
    Enforces the global deadline across crawling, skill analysis, aggregation,
    and report generation.
    """

    def __init__(self, timeout: float = DEFAULT_GLOBAL_TIMEOUT, start_time: Optional[float] = None):
        self.timeout = float(timeout)
        self.start_time = float(start_time) if start_time is not None else time.monotonic()
        self.deadline = self.start_time + self.timeout
        self.timeout_hit = False

        # Stage duration tracking (in monotonic seconds)
        self._stage_starts: Dict[str, float] = {}
        self.stage_durations: Dict[str, float] = {
            "crawl": 0.0,
            "analysis": 0.0,
            "aggregation": 0.0,
            "report": 0.0,
            "total": 0.0,
        }

        # Status tracking for audit skills: list of dicts:
        # {"skill": str, "status": "completed|timed_out|failed|unavailable", "duration_seconds": float, "error": str}
        self.skills_status: List[Dict[str, Any]] = []

    def get_elapsed_time(self) -> float:
        """Return total elapsed seconds since audit started using monotonic clock."""
        return time.monotonic() - self.start_time

    def get_remaining_time(self) -> float:
        """
        Return remaining seconds before global deadline.
        Returns 0.0 if deadline has already expired.
        """
        remaining = self.deadline - time.monotonic()
        if remaining <= 0.0:
            self.timeout_hit = True
            return 0.0
        return remaining

    def is_deadline_exceeded(self) -> bool:
        """True if current monotonic time is at or beyond global deadline."""
        if time.monotonic() >= self.deadline:
            self.timeout_hit = True
            return True
        return self.timeout_hit

    def get_effective_timeout(self, requested_timeout: float, stage_budget: Optional[float] = None) -> float:
        """
        Calculate effective timeout bounded strictly by remaining global monotonic time.
        Never returns a timeout larger than remaining global time.
        """
        remaining = self.get_remaining_time()
        effective = min(requested_timeout, remaining)
        if stage_budget is not None and stage_budget > 0:
            effective = min(effective, stage_budget)
        return max(0.0, effective)

    def can_proceed(self, min_seconds_required: float = 1.0) -> bool:
        """Return True if at least min_seconds_required remain before deadline."""
        return self.get_remaining_time() >= min_seconds_required

    def start_stage(self, stage_name: str) -> None:
        """Record the monotonic start timestamp for a stage."""
        self._stage_starts[stage_name] = time.monotonic()

    def end_stage(self, stage_name: str) -> float:
        """
        Record monotonic completion of a stage and store its elapsed duration.
        Returns the duration of the stage in seconds.
        """
        start = self._stage_starts.get(stage_name, self.start_time)
        duration = round(time.monotonic() - start, 3)
        self.stage_durations[stage_name] = duration
        if self.is_deadline_exceeded():
            self.timeout_hit = True
        return duration

    def record_skill_status(
        self,
        skill: str,
        status: str,
        duration_seconds: float,
        error: str = ""
    ) -> None:
        """
        Record execution status for an individual audit skill.
        Status must be one of: 'completed', 'timed_out', 'failed', 'unavailable'.
        Error message is sanitized to avoid dumping stack traces into user-facing outputs.
        """
        valid_statuses = {"completed", "timed_out", "failed", "unavailable"}
        cleaned_status = status if status in valid_statuses else "failed"

        # Sanitize error: keep first line / short summary, no multiline tracebacks
        sanitized_error = ""
        if error:
            lines = [l.strip() for l in error.strip().splitlines() if l.strip()]
            sanitized_error = lines[-1] if lines else ""
            if len(sanitized_error) > 200:
                sanitized_error = sanitized_error[:197] + "..."

        if cleaned_status == "timed_out":
            self.timeout_hit = True

        self.skills_status.append({
            "skill": skill,
            "status": cleaned_status,
            "duration_seconds": round(float(duration_seconds), 3),
            "error": sanitized_error
        })

    def get_runtime_info(self) -> Dict[str, Any]:
        """
        Return structured runtime metadata for inclusion in final report run_info.
        """
        elapsed = round(self.get_elapsed_time(), 2)
        self.stage_durations["total"] = elapsed
        is_partial = self.is_deadline_exceeded() or self.timeout_hit

        return {
            "global_timeout_seconds": self.timeout,
            "elapsed_seconds": elapsed,
            "timeout_reached": is_partial,
            "status": "partial" if is_partial else "completed",
            "stage_durations": {k: round(v, 2) for k, v in self.stage_durations.items()},
            "skills_status": self.skills_status,
        }
