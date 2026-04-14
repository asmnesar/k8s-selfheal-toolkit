"""Prometheus metrics exposed on :8080/metrics for scraping."""
from prometheus_client import Counter, Histogram, start_http_server

remediation_total = Counter(
    "selfheal_remediation_total",
    "Number of remediation actions taken, by namespace and reason.",
    ["namespace", "reason"],
)

remediation_suppressed_total = Counter(
    "selfheal_remediation_suppressed_total",
    "Remediations skipped because the workload hit its rate limit.",
    ["namespace", "workload"],
)

remediation_latency_seconds = Histogram(
    "selfheal_remediation_latency_seconds",
    "Time from detecting a failure to issuing the remediation action.",
)


def start_metrics_server(port: int = 8080) -> None:
    start_http_server(port)
