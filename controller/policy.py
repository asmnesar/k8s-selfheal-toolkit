"""
Rate limiting for remediation attempts.

The key design decision here: rate limit by *workload identity*, not pod
name. Pod names churn on every restart (a Deployment's ReplicaSet gives
each new pod a fresh random suffix), so limiting by pod name never
actually throttles a crash-looping workload — every restart looks like a
brand new pod that's never been remediated before.

Instead we key off (namespace, owner_kind, owner_name) pulled from
metadata.ownerReferences, which is stable across restarts.
"""
import time
from collections import defaultdict, deque
from dataclasses import dataclass

MAX_ATTEMPTS_PER_HOUR = 3
WINDOW_SECONDS = 60 * 60


@dataclass(frozen=True)
class WorkloadKey:
    namespace: str
    owner_kind: str
    owner_name: str


class RateLimiter:
    def __init__(self, max_attempts: int = MAX_ATTEMPTS_PER_HOUR, window_seconds: int = WINDOW_SECONDS):
        self._max_attempts = max_attempts
        self._window_seconds = window_seconds
        self._attempts: dict[WorkloadKey, deque] = defaultdict(deque)

    def allow(self, key: WorkloadKey, now: float | None = None) -> bool:
        now = now if now is not None else time.time()
        attempts = self._attempts[key]

        # Drop attempts outside the sliding window.
        while attempts and now - attempts[0] > self._window_seconds:
            attempts.popleft()

        if len(attempts) >= self._max_attempts:
            return False

        attempts.append(now)
        return True

    def attempts_in_window(self, key: WorkloadKey, now: float | None = None) -> int:
        now = now if now is not None else time.time()
        attempts = self._attempts[key]
        while attempts and now - attempts[0] > self._window_seconds:
            attempts.popleft()
        return len(attempts)


def workload_key_from_pod(pod) -> WorkloadKey:
    """
    pod: kubernetes.client.V1Pod

    Falls back to treating the pod itself as the workload if it has no
    owner reference (bare pods, which are rare but do exist, e.g. debug
    pods someone kubectl-run'd directly).
    """
    owner_refs = pod.metadata.owner_references or []
    if not owner_refs:
        return WorkloadKey(pod.metadata.namespace, "Pod", pod.metadata.name)

    owner = owner_refs[0]
    owner_name = owner.name
    # ReplicaSet-owned pods really belong to the Deployment, not the RS.
    # RS names are "{deployment}-{hash}", so strip the trailing hash
    # segment to group by the actual Deployment.
    if owner.kind == "ReplicaSet" and "-" in owner_name:
        owner_name = owner_name.rsplit("-", 1)[0]
        owner_kind = "Deployment"
    else:
        owner_kind = owner.kind

    return WorkloadKey(pod.metadata.namespace, owner_kind, owner_name)
