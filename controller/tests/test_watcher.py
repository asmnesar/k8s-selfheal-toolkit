import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from types import SimpleNamespace
from watcher import _failure_reason


def _pod_with_waiting_reason(reason):
    return SimpleNamespace(
        status=SimpleNamespace(
            container_statuses=[
                SimpleNamespace(state=SimpleNamespace(waiting=SimpleNamespace(reason=reason)))
            ],
            init_container_statuses=[],
        )
    )


def test_detects_crashloop():
    pod = _pod_with_waiting_reason("CrashLoopBackOff")
    assert _failure_reason(pod) == "CrashLoopBackOff"


def test_ignores_unrelated_waiting_reason():
    pod = _pod_with_waiting_reason("ContainerCreating")
    assert _failure_reason(pod) is None


def test_no_container_statuses_returns_none():
    pod = SimpleNamespace(status=SimpleNamespace(container_statuses=None, init_container_statuses=None))
    assert _failure_reason(pod) is None
