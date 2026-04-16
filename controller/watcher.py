"""
Watch loop: streams Pod events from the API server and hands anything in
a recoverable failure state off to the policy + remediator.

Uses the watch API rather than polling on a timer — polling every N
seconds means failures sit unaddressed for up to N seconds and wastes API
server capacity on clusters with a lot of pods. The watch stream pushes
changes as they happen and reconnects automatically on stream drops
(the kubernetes client's `watch.Watch` handles the 410 Gone / resourceVersion
resync dance for us).
"""
import logging
import time

from kubernetes import client, watch

from policy import RateLimiter, workload_key_from_pod
from remediator import RECOVERABLE_REASONS, remediate
from metrics import remediation_suppressed_total

logger = logging.getLogger("selfheal.watcher")


def _failure_reason(pod) -> str | None:
    statuses = (pod.status.container_statuses or []) + (pod.status.init_container_statuses or [])
    for status in statuses:
        waiting = status.state.waiting if status.state else None
        if waiting and waiting.reason in RECOVERABLE_REASONS:
            return waiting.reason
    return None


def run(core_api: client.CoreV1Api, rate_limiter: RateLimiter, namespace: str | None = None) -> None:
    w = watch.Watch()
    kwargs = {"namespace": namespace} if namespace else {}
    stream = (
        w.stream(core_api.list_namespaced_pod, **kwargs)
        if namespace
        else w.stream(core_api.list_pod_for_all_namespaces)
    )

    for event in stream:
        pod = event["object"]
        reason = _failure_reason(pod)
        if reason is None:
            continue

        key = workload_key_from_pod(pod)
        if rate_limiter.allow(key):
            remediate(core_api, pod, reason)
        else:
            logger.warning(
                "suppressing remediation for %s/%s (%s): rate limit hit for workload %s",
                pod.metadata.namespace, pod.metadata.name, reason, key,
            )
            remediation_suppressed_total.labels(
                namespace=key.namespace, workload=key.owner_name
            ).inc()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    from kubernetes import config
    from metrics import start_metrics_server

    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()

    start_metrics_server(8080)
    core_api = client.CoreV1Api()
    rate_limiter = RateLimiter()

    logger.info("selfheal-controller starting watch loop")
    while True:
        try:
            run(core_api, rate_limiter)
        except Exception:
            logger.exception("watch stream dropped, reconnecting in 5s")
            time.sleep(5)


if __name__ == "__main__":
    main()
