# k8s-selfheal-toolkit

A small controller that watches for pods stuck in `CrashLoopBackOff` or
`ImagePullBackOff` and attempts a bounded, rate-limited remediation before
paging a human. Ships as a Helm chart with Prometheus alerting rules and a
Grafana dashboard.

## Why

Most of the pod failures I've dealt with on-call fall into a handful of
repeating patterns: a node had a transient DNS blip, a sidecar didn't come
up in time, a deploy raced a config reload. All of these are "just restart
it and it's fine" 80% of the time — but writing a cron job that blindly
restarts crashing pods is how you turn a small problem into an outage,
because now you're masking a real failure and hammering the API server.

This controller tries to split the difference: remediate automatically,
but with strict rate limits and backoff, and always emit an event + metric
so the automatic fix is visible, not silent.

## How it decides what to do

`controller/watcher.py` runs a Kubernetes watch on Pod events (using the
official `kubernetes` client's watch stream, not polling). When a pod
enters `CrashLoopBackOff`:

1. Check `controller/policy.py` — has this exact pod been remediated more
   than `MAX_ATTEMPTS_PER_HOUR` times in the last hour? If so, back off and
   just emit a `SelfHealSuppressed` event instead of acting again.
2. If under the limit, delete the pod (letting its controller — Deployment/
   StatefulSet/etc — recreate it) and record the attempt with a timestamp
   in an in-memory sliding window keyed by pod UID's owner reference, not
   the pod name (pod names change on every recreate, owner reference
   doesn't).
3. Emit a Kubernetes Event on the object plus a Prometheus counter
   (`selfheal_remediation_total`) so this shows up in dashboards/alerts
   instead of disappearing into a log line no one reads.

## The part that was actually hard

Rate-limiting "this workload" rather than "this pod" is the crux of it —
pod names are ephemeral (`app-7d9f8b6-x2k9p` becomes `app-7d9f8b6-m4nq1`
on every restart), so a naive `dict[pod_name] = count` resets the counter
every single crash loop and never actually throttles anything. The fix
was keying the rate limiter off `(namespace, owner_kind, owner_name)`
pulled from `pod.metadata.owner_references`, which stays stable across
restarts. See `controller/policy.py::_workload_key`.

## Repo layout

```
controller/            Python controller (kubernetes client + watch loop)
  watcher.py            Watch stream + failure detection
  policy.py              Rate limiting / backoff decision logic
  remediator.py           Pod deletion + event emission
  metrics.py              Prometheus counters/histograms, exposed on :8080/metrics
  tests/
helm/selfheal/          Helm chart: RBAC, Deployment, ServiceMonitor
monitoring/             Prometheus alert rules + Grafana dashboard JSON
manifests/              Raw manifests for kind/minikube smoke testing without Helm
```

## Running it locally against kind

```bash
kind create cluster --name selfheal-dev
kubectl apply -f manifests/rbac.yaml
kubectl apply -f manifests/deployment.yaml
kubectl apply -f manifests/crashloop-demo.yaml   # deploys a pod that intentionally crash-loops
kubectl logs -f deploy/selfheal-controller
```

## Installing via Helm

```bash
helm install selfheal ./helm/selfheal \
  --set rateLimits.maxAttemptsPerHour=3 \
  --namespace kube-system
```

## Limitations

- Only handles `CrashLoopBackOff` and `ImagePullBackOff` right now. OOMKilled
  loops need a different response (bump memory limits, not just restart) and
  aren't handled yet — restarting an OOMKilled pod without changing limits
  just recreates the same failure.
- Single-replica controller. For a real production rollout you'd want
  leader election (client-go supports this, the Python client's story here
  is weaker) so a second replica doesn't double-remediate.
