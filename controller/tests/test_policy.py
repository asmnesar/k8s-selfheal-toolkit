import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from types import SimpleNamespace
from policy import RateLimiter, WorkloadKey, workload_key_from_pod


def _pod(namespace="default", name="app-7d9f8b6-x2k9p", owner_kind="ReplicaSet", owner_name="app-7d9f8b6"):
    owner_refs = [SimpleNamespace(kind=owner_kind, name=owner_name)] if owner_kind else []
    return SimpleNamespace(
        metadata=SimpleNamespace(namespace=namespace, name=name, owner_references=owner_refs)
    )


def test_rate_limiter_allows_up_to_max():
    rl = RateLimiter(max_attempts=3, window_seconds=3600)
    key = WorkloadKey("default", "Deployment", "app")
    now = 1000.0
    assert rl.allow(key, now=now)
    assert rl.allow(key, now=now + 1)
    assert rl.allow(key, now=now + 2)
    assert not rl.allow(key, now=now + 3)


def test_rate_limiter_window_expires():
    rl = RateLimiter(max_attempts=1, window_seconds=60)
    key = WorkloadKey("default", "Deployment", "app")
    assert rl.allow(key, now=0)
    assert not rl.allow(key, now=30)
    assert rl.allow(key, now=61)  # window has rolled past


def test_workload_key_strips_replicaset_hash():
    pod = _pod(owner_kind="ReplicaSet", owner_name="app-7d9f8b6")
    key = workload_key_from_pod(pod)
    assert key == WorkloadKey("default", "Deployment", "app")


def test_workload_key_stable_across_pod_restarts():
    pod1 = _pod(name="app-7d9f8b6-x2k9p", owner_name="app-7d9f8b6")
    pod2 = _pod(name="app-7d9f8b6-m4nq1", owner_name="app-7d9f8b6")  # different pod name, same RS
    assert workload_key_from_pod(pod1) == workload_key_from_pod(pod2)


def test_bare_pod_uses_pod_name_as_key():
    pod = _pod(owner_kind=None)
    key = workload_key_from_pod(pod)
    assert key == WorkloadKey("default", "Pod", "app-7d9f8b6-x2k9p")
