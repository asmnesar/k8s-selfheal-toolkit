"""Executes the actual remediation: delete the pod and record why."""
import logging

from kubernetes import client
from kubernetes.client.rest import ApiException

from metrics import remediation_total

logger = logging.getLogger("selfheal.remediator")

RECOVERABLE_REASONS = {"CrashLoopBackOff", "ImagePullBackOff"}


def remediate(core_api: client.CoreV1Api, pod, reason: str) -> None:
    namespace = pod.metadata.namespace
    name = pod.metadata.name

    _emit_event(core_api, pod, reason)

    try:
        core_api.delete_namespaced_pod(name=name, namespace=namespace)
        logger.info("deleted pod %s/%s (reason=%s)", namespace, name, reason)
        remediation_total.labels(namespace=namespace, reason=reason).inc()
    except ApiException as err:
        if err.status == 404:
            # Pod already gone (someone else deleted it, or it churned
            # again before we got here) — not an error worth surfacing.
            logger.info("pod %s/%s already gone, nothing to do", namespace, name)
            return
        raise


def _emit_event(core_api: client.CoreV1Api, pod, reason: str) -> None:
    """
    Writes a standard Kubernetes Event on the pod so `kubectl describe pod`
    shows exactly why the controller acted — this is the difference between
    "self-healing" and "mysteriously restarting things", operationally.
    """
    event = client.CoreV1Event(
        metadata=client.V1ObjectMeta(generate_name="selfheal-"),
        involved_object=client.V1ObjectReference(
            kind="Pod",
            name=pod.metadata.name,
            namespace=pod.metadata.namespace,
            uid=pod.metadata.uid,
        ),
        reason="SelfHealRemediation",
        message=f"selfheal-controller deleted pod due to {reason}; owning controller will recreate it",
        type="Normal",
        source=client.V1EventSource(component="selfheal-controller"),
        first_timestamp=None,
    )
    try:
        core_api.create_namespaced_event(namespace=pod.metadata.namespace, body=event)
    except ApiException as err:
        # Event emission failing shouldn't block the actual remediation —
        # log it and move on.
        logger.warning("failed to emit event for %s/%s: %s", pod.metadata.namespace, pod.metadata.name, err)
