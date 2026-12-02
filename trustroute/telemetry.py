"""Fixed-cardinality, process-local inference telemetry."""
import json
import logging
from bisect import bisect_left
from datetime import datetime, timezone
from threading import Lock

LOGGER = logging.getLogger("trustroute.inference")
BUCKETS_MS = (10, 50, 100, 500, 1000, 5000, 30000)
COUNTERS = (
    "total_requests", "successful_requests", "authentication_failures",
    "policy_blocked_requests", "local_acceptance", "escalation_attempts",
    "rate_limit_rejections", "queue_saturation_rejections", "admission_deadlines",
    "queue_wait_rejections", "budget_reservations", "budget_denials",
    "hosted_success", "hosted_failure", "provider_errors", "retries", "provider_timeouts",
)
COST_FIELDS = (
    "actual_hosted_usd", "estimated_hosted_usd", "local_infrastructure_usd",
    "cache_savings_usd",
)


class Metrics:
    def __init__(self):
        self.workload = None
        self._lock = Lock()
        self._counts = dict.fromkeys(COUNTERS, 0)
        self._latencies = [0] * (len(BUCKETS_MS) + 1)
        self._queue_latencies = self._latencies.copy()
        self._escalation_latencies = self._latencies.copy()
        self._costs = dict.fromkeys(COST_FIELDS)

    def record_charge(self, estimate, actual):
        with self._lock:
            for key, value in (("estimated_hosted_usd", estimate), ("actual_hosted_usd", actual)):
                if value is not None:
                    self._costs[key] = (self._costs[key] or 0) + value

    def record(self, event):
        outcome = event["outcome"]
        with self._lock:
            self._counts["rate_limit_rejections"] += outcome == "rate_limited"
            self._counts["queue_saturation_rejections"] += outcome == "queue_saturated"
            self._counts["admission_deadlines"] += outcome == "admission_deadline"
            self._counts["queue_wait_rejections"] += outcome == "queue_wait_expired"
            if "queue_wait_ms" in event:
                self._queue_latencies[bisect_left(BUCKETS_MS, event["queue_wait_ms"])] += 1
            self._counts["budget_reservations"] += event.get("budget_reservations", 0)
            self._counts["budget_denials"] += outcome == "budget_exhausted"
            self._counts["hosted_success"] += event.get("hosted_outcome") == "success"
            self._counts["hosted_failure"] += event.get("hosted_outcome") == "failure"
            if "escalation_latency_ms" in event:
                self._escalation_latencies[bisect_left(BUCKETS_MS, event["escalation_latency_ms"])] += 1
            self._counts["total_requests"] += 1
            self._counts["successful_requests"] += outcome == "success"
            self._counts["authentication_failures"] += outcome == "unauthorized"
            self._counts["policy_blocked_requests"] += outcome == "policy_blocked"
            self._counts["local_acceptance"] += outcome == "success" and event["tier"] == "slm"
            self._counts["escalation_attempts"] += event["escalated"] is True
            self._counts["provider_errors"] += event["provider_failure"] is not None
            self._counts["retries"] += event["retry_count"]
            self._counts["provider_timeouts"] += event["timeout_count"]
            self._latencies[bisect_left(BUCKETS_MS, event["latency_ms"])] += 1

    def snapshot(self):
        """Internal counters, disjoint latency buckets and optional USD totals."""
        with self._lock:
            return {
                "counts": self._counts.copy(),
                "latency_ms": {"upper_bounds": BUCKETS_MS, "counts": tuple(self._latencies)},
                "queue_wait_ms": {"upper_bounds": BUCKETS_MS, "counts": tuple(self._queue_latencies)},
                "active_inference": self.workload.active if self.workload else 0,
                "waiting_requests": self.workload.waiting if self.workload else 0,
                "escalation_latency_ms": {"upper_bounds": BUCKETS_MS, "counts": tuple(self._escalation_latencies)},
                "cost_usd": self._costs.copy(),
            }


def emit(event):
    try:
        LOGGER.info(json.dumps({"timestamp": datetime.now(timezone.utc).isoformat(), **event}))
    except Exception:
        # A failing handler must not change the inference response.
        pass
