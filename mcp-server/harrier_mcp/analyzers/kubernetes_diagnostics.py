from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from harrier_mcp.models.evidence import EvidenceItem, EvidenceSeverity


KubernetesWarningCode = Literal[
    "NOT_CONFIGURED",
    "CONTEXT_MISSING",
    "PERMISSION_DENIED",
    "NOT_FOUND",
    "API_ERROR",
]
PodRole = Literal["driver", "executor", "submitter", "unknown"]

IMAGE_PULL_REASONS = {
    "ErrImagePull",
    "ImagePullBackOff",
    "ImageInspectError",
    "InvalidImageName",
    "RegistryUnavailable",
}


class KubernetesPodClient(Protocol):
    def list_namespaced_pod(self, namespace: str, **kwargs):
        """Return pods in a namespace using the Kubernetes CoreV1Api shape."""


class KubernetesWarning(BaseModel):
    code: KubernetesWarningCode
    message: str
    operation: str | None = None
    recoverable: bool = True


class KubernetesContainerDiagnostics(BaseModel):
    name: str
    ready: bool | None = None
    restart_count: int = 0
    state: str | None = None
    reason: str | None = None
    message: str | None = None
    last_state_reason: str | None = None
    exit_code: int | None = None
    image: str | None = None
    oom_killed: bool = False
    image_pull_failure: bool = False


class KubernetesPodDiagnostics(BaseModel):
    name: str
    namespace: str
    role: PodRole = "unknown"
    phase: str | None = None
    reason: str | None = None
    message: str | None = None
    node_name: str | None = None
    restart_count: int = 0
    pending_reason: str | None = None
    unschedulable: bool = False
    evicted: bool = False
    failed: bool = False
    oom_killed: bool = False
    image_pull_failure: bool = False
    labels: dict[str, str] = Field(default_factory=dict)
    containers: list[KubernetesContainerDiagnostics] = Field(default_factory=list)


class KubernetesDiagnosticsResult(BaseModel):
    pods: list[KubernetesPodDiagnostics] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    warnings: list[KubernetesWarning] = Field(default_factory=list)


def create_kubernetes_core_v1_client(cluster_name: str | None = None) -> KubernetesPodClient | None:
    try:
        from kubernetes import client as kubernetes_client
        from kubernetes import config as kubernetes_config
    except ImportError:
        if shutil.which("kubectl"):
            return KubectlPodClient(context=cluster_name)
        return None

    try:
        kubernetes_config.load_incluster_config()
    except Exception:
        try:
            kubernetes_config.load_kube_config(context=cluster_name)
        except Exception:
            if shutil.which("kubectl"):
                return KubectlPodClient(context=cluster_name)
            return None

    return kubernetes_client.CoreV1Api()


class KubectlPodClient:
    def __init__(self, context: str | None = None) -> None:
        self._context = context

    def list_namespaced_pod(self, namespace: str, **kwargs):
        label_selector = kwargs.get("label_selector")
        command = ["kubectl"]
        if self._context:
            command.extend(["--context", self._context])
        command.extend(["get", "pods", "-n", namespace, "-o", "json"])
        if label_selector:
            command.extend(["-l", str(label_selector)])

        try:
            output = subprocess.check_output(command, stderr=subprocess.PIPE, text=True)
        except subprocess.CalledProcessError:
            if not self._context:
                raise
            fallback = ["kubectl", "get", "pods", "-n", namespace, "-o", "json"]
            if label_selector:
                fallback.extend(["-l", str(label_selector)])
            output = subprocess.check_output(fallback, stderr=subprocess.PIPE, text=True)

        return json.loads(output).get("items", [])


class KubernetesDiagnosticsCollector:
    def __init__(
        self,
        client: KubernetesPodClient | Any | None = None,
        client_factory: Callable[[str | None], KubernetesPodClient | Any | None] = (
            create_kubernetes_core_v1_client
        ),
        *,
        max_pods: int = 200,
    ) -> None:
        self._client = client
        self._client_factory = client_factory
        self._max_pods = max_pods

    def inspect_pods(
        self,
        *,
        cluster_name: str | None,
        namespace: str | None,
        job_run_id: str,
        virtual_cluster_id: str | None = None,
    ) -> KubernetesDiagnosticsResult:
        if not namespace:
            return KubernetesDiagnosticsResult(
                warnings=[
                    KubernetesWarning(
                        code="CONTEXT_MISSING",
                        message="Kubernetes diagnostics skipped: target namespace is not known.",
                        operation="InspectPods",
                    )
                ]
            )

        client = self._client_for(cluster_name)
        if client is None:
            return KubernetesDiagnosticsResult(
                warnings=[
                    KubernetesWarning(
                        code="NOT_CONFIGURED",
                        message=(
                            "Kubernetes diagnostics skipped: no Kubernetes client or readable "
                            "cluster config is available."
                        ),
                        operation="InspectPods",
                    )
                ]
            )

        try:
            raw_pods = self._candidate_pods(
                client,
                namespace=namespace,
                job_run_id=job_run_id,
                virtual_cluster_id=virtual_cluster_id,
            )
        except Exception as error:
            return KubernetesDiagnosticsResult(
                warnings=[_warning_from_kubernetes_error(error, "ListNamespacedPod")]
            )

        pods = [_pod_diagnostics(pod, namespace=namespace) for pod in raw_pods]
        return KubernetesDiagnosticsResult(
            pods=pods,
            evidence=_evidence_from_pods(
                pods,
                cluster_name=cluster_name,
                namespace=namespace,
            ),
        )

    def _client_for(self, cluster_name: str | None) -> KubernetesPodClient | Any | None:
        return self._client or self._client_factory(cluster_name)

    def _candidate_pods(
        self,
        client: KubernetesPodClient | Any,
        *,
        namespace: str,
        job_run_id: str,
        virtual_cluster_id: str | None,
    ) -> list[Any]:
        pods: list[Any] = []
        seen: set[str] = set()
        selectors = [f"emr-containers.amazonaws.com/job.id={job_run_id}"]
        if virtual_cluster_id:
            selectors.append(f"emr-containers.amazonaws.com/virtual-cluster-id={virtual_cluster_id}")

        for selector in selectors:
            for pod in self._list_pods(client, namespace=namespace, label_selector=selector):
                key = _pod_key(pod)
                if key not in seen:
                    pods.append(pod)
                    seen.add(key)

        if pods:
            return pods[: self._max_pods]

        for pod in self._list_pods(client, namespace=namespace, label_selector=None):
            if not _pod_matches_target(
                pod,
                job_run_id=job_run_id,
                virtual_cluster_id=virtual_cluster_id,
            ):
                continue
            key = _pod_key(pod)
            if key not in seen:
                pods.append(pod)
                seen.add(key)

        return pods[: self._max_pods]

    def _list_pods(
        self,
        client: KubernetesPodClient | Any,
        *,
        namespace: str,
        label_selector: str | None,
    ) -> list[Any]:
        kwargs: dict[str, Any] = {"namespace": namespace, "limit": self._max_pods}
        if label_selector:
            kwargs["label_selector"] = label_selector
        try:
            response = client.list_namespaced_pod(**kwargs)
        except TypeError:
            kwargs.pop("limit", None)
            response = client.list_namespaced_pod(**kwargs)
        return list(_value(response, "items") or response or [])


def _pod_diagnostics(pod: Any, *, namespace: str) -> KubernetesPodDiagnostics:
    metadata = _value(pod, "metadata")
    status = _value(pod, "status")
    spec = _value(pod, "spec")
    name = str(_value(metadata, "name") or "unknown")
    labels = _string_dict(_value(metadata, "labels") or {})
    containers = [
        _container_diagnostics(item)
        for item in [
            *_list_value(status, "init_container_statuses", "initContainerStatuses"),
            *_list_value(status, "container_statuses", "containerStatuses"),
        ]
    ]
    restart_count = sum(container.restart_count for container in containers)
    phase = _string_or_none(_value(status, "phase"))
    reason = _string_or_none(_value(status, "reason"))
    message = _string_or_none(_value(status, "message"))
    pending_reason, unschedulable = _pending_reason(status)
    evicted = _contains("evicted", reason, message) or reason == "Evicted"
    oom_killed = any(container.oom_killed for container in containers)
    image_pull_failure = any(container.image_pull_failure for container in containers)

    return KubernetesPodDiagnostics(
        name=name,
        namespace=namespace,
        role=_pod_role(name, labels),
        phase=phase,
        reason=reason,
        message=message,
        node_name=_string_or_none(_value(spec, "node_name") or _value(spec, "nodeName")),
        restart_count=restart_count,
        pending_reason=pending_reason,
        unschedulable=unschedulable,
        evicted=evicted,
        failed=phase == "Failed",
        oom_killed=oom_killed,
        image_pull_failure=image_pull_failure,
        labels=labels,
        containers=containers,
    )


def _container_diagnostics(container: Any) -> KubernetesContainerDiagnostics:
    state = _value(container, "state")
    last_state = _value(container, "last_state") or _value(container, "lastState")
    state_name, reason, message, exit_code = _container_state(state)
    last_state_name, last_reason, _, last_exit_code = _container_state(last_state)
    reason_values = {value for value in (reason, last_reason) if value}
    return KubernetesContainerDiagnostics(
        name=str(_value(container, "name") or "unknown"),
        ready=_value(container, "ready"),
        restart_count=int(_value(container, "restart_count") or _value(container, "restartCount") or 0),
        state=state_name or last_state_name,
        reason=reason,
        message=message,
        last_state_reason=last_reason,
        exit_code=exit_code if exit_code is not None else last_exit_code,
        image=_string_or_none(_value(container, "image")),
        oom_killed="OOMKilled" in reason_values,
        image_pull_failure=bool(reason_values.intersection(IMAGE_PULL_REASONS)),
    )


def _container_state(state: Any) -> tuple[str | None, str | None, str | None, int | None]:
    if state is None:
        return None, None, None, None

    waiting = _value(state, "waiting")
    if waiting is not None:
        return (
            "waiting",
            _string_or_none(_value(waiting, "reason")),
            _string_or_none(_value(waiting, "message")),
            None,
        )

    terminated = _value(state, "terminated")
    if terminated is not None:
        return (
            "terminated",
            _string_or_none(_value(terminated, "reason")),
            _string_or_none(_value(terminated, "message")),
            _value(terminated, "exit_code") or _value(terminated, "exitCode"),
        )

    if _value(state, "running") is not None:
        return "running", None, None, None
    return None, None, None, None


def _pending_reason(status: Any) -> tuple[str | None, bool]:
    for condition in _list_value(status, "conditions"):
        condition_type = _value(condition, "type")
        condition_status = str(_value(condition, "status") or "")
        reason = _string_or_none(_value(condition, "reason"))
        message = _string_or_none(_value(condition, "message"))
        if condition_type == "PodScheduled" and condition_status.lower() == "false":
            return reason or message or "PodScheduled=False", reason == "Unschedulable"
    return None, False


def _evidence_from_pods(
    pods: list[KubernetesPodDiagnostics],
    *,
    cluster_name: str | None,
    namespace: str,
) -> list[EvidenceItem]:
    evidence: list[EvidenceItem] = []
    next_index = 1
    for pod in pods:
        source_uri = _source_uri(cluster_name, namespace, pod.name)

        if pod.image_pull_failure:
            evidence.append(
                _evidence(
                    next_index,
                    source_uri=source_uri,
                    severity="high",
                    signal=(
                        f"EKS image pull failure: pod {pod.name} role={pod.role} has "
                        f"container waiting reason {_container_reasons(pod)}."
                    ),
                    excerpt=_pod_excerpt(pod),
                )
            )
            next_index += 1

        if pod.role == "driver" and (pod.failed or pod.oom_killed):
            evidence.append(
                _evidence(
                    next_index,
                    source_uri=source_uri,
                    severity="critical",
                    signal=(
                        f"EKS driver pod failed: pod {pod.name} phase={pod.phase} "
                        f"reason={pod.reason or _container_reasons(pod)}."
                    ),
                    excerpt=_pod_excerpt(pod),
                )
            )
            next_index += 1

        if pod.role == "executor" and pod.evicted:
            evidence.append(
                _evidence(
                    next_index,
                    source_uri=source_uri,
                    severity="high",
                    signal=(
                        f"EKS executor pod evicted: pod {pod.name} phase={pod.phase} "
                        f"reason={pod.reason or 'Evicted'}."
                    ),
                    excerpt=_pod_excerpt(pod),
                )
            )
            next_index += 1

        if pod.role == "executor" and pod.oom_killed:
            evidence.append(
                _evidence(
                    next_index,
                    source_uri=source_uri,
                    severity="critical",
                    signal=(
                        f"Executor pod container terminated OOMKilled: pod {pod.name} "
                        f"restart_count={pod.restart_count}."
                    ),
                    excerpt=_pod_excerpt(pod),
                )
            )
            next_index += 1

        if pod.phase == "Pending" or pod.unschedulable:
            evidence.append(
                _evidence(
                    next_index,
                    source_uri=source_uri,
                    severity="high" if pod.unschedulable else "medium",
                    signal=(
                        f"EKS pod pending: pod {pod.name} role={pod.role} phase={pod.phase} "
                        f"pending_reason={pod.pending_reason or pod.reason or 'unknown'}."
                    ),
                    excerpt=_pod_excerpt(pod),
                )
            )
            next_index += 1

    return evidence


def _evidence(
    index: int,
    *,
    source_uri: str,
    severity: EvidenceSeverity,
    signal: str,
    excerpt: str,
) -> EvidenceItem:
    return EvidenceItem(
        id=f"ev-k8s-{index:03d}",
        source="kubernetes",
        source_uri=source_uri,
        severity=severity,
        signal=signal,
        excerpt=excerpt,
        redacted=True,
    )


def _pod_role(name: str, labels: dict[str, str]) -> PodRole:
    role_text = " ".join(
        value.lower()
        for value in [
            name,
            labels.get("spark-role"),
            labels.get("spark.kubernetes.io/role"),
            labels.get("emr-containers.amazonaws.com/component"),
            labels.get("emr-containers.amazonaws.com/job.type"),
        ]
        if value
    )
    if any(token in role_text for token in ("spark-submit", "submitter", "job-runner")):
        return "submitter"
    if "driver" in role_text:
        return "driver"
    if "executor" in role_text or "-exec-" in role_text:
        return "executor"
    return "unknown"


def _pod_matches_target(
    pod: Any,
    *,
    job_run_id: str,
    virtual_cluster_id: str | None,
) -> bool:
    metadata = _value(pod, "metadata")
    labels = _string_dict(_value(metadata, "labels") or {})
    annotations = _string_dict(_value(metadata, "annotations") or {})
    haystack = " ".join(
        [
            str(_value(metadata, "name") or ""),
            *labels.keys(),
            *labels.values(),
            *annotations.keys(),
            *annotations.values(),
        ]
    )
    return job_run_id in haystack or bool(virtual_cluster_id and virtual_cluster_id in haystack)


def _pod_key(pod: Any) -> str:
    metadata = _value(pod, "metadata")
    return str(_value(metadata, "uid") or _value(metadata, "name") or id(pod))


def _source_uri(cluster_name: str | None, namespace: str, pod_name: str) -> str:
    cluster = cluster_name or "current-context"
    return f"kubernetes://{cluster}/{namespace}/pods/{pod_name}"


def _pod_excerpt(pod: KubernetesPodDiagnostics) -> str:
    container_bits = [
        (
            f"{container.name}: state={container.state or 'unknown'} "
            f"reason={container.reason or container.last_state_reason or 'none'} "
            f"restart_count={container.restart_count}"
        )
        for container in pod.containers
    ]
    return (
        f"pod={pod.name} role={pod.role} phase={pod.phase or 'unknown'} "
        f"reason={pod.reason or 'none'} pending_reason={pod.pending_reason or 'none'} "
        f"node={pod.node_name or 'unassigned'} restarts={pod.restart_count}; "
        f"containers=[{'; '.join(container_bits)}]"
    )


def _container_reasons(pod: KubernetesPodDiagnostics) -> str:
    reasons = [
        value
        for container in pod.containers
        for value in (container.reason, container.last_state_reason)
        if value
    ]
    return ",".join(reasons) or "unknown"


def _warning_from_kubernetes_error(error: Exception, operation: str) -> KubernetesWarning:
    status = getattr(error, "status", None) or getattr(error, "status_code", None)
    message = str(getattr(error, "reason", None) or error)
    if status in {401, 403}:
        return KubernetesWarning(code="PERMISSION_DENIED", message=message, operation=operation)
    if status == 404:
        return KubernetesWarning(code="NOT_FOUND", message=message, operation=operation)
    return KubernetesWarning(code="API_ERROR", message=message, operation=operation)


def _value(obj: Any, *path: str) -> Any:
    current = obj
    for key in path:
        if current is None:
            return None
        if isinstance(current, dict):
            current = current.get(key)
        else:
            current = getattr(current, key, None)
    return current


def _list_value(obj: Any, *keys: str) -> list[Any]:
    for key in keys:
        value = _value(obj, key)
        if value is not None:
            return list(value)
    return []


def _string_dict(value: dict[Any, Any]) -> dict[str, str]:
    return {str(key): str(item) for key, item in dict(value).items()}


def _string_or_none(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)


def _contains(needle: str, *values: str | None) -> bool:
    return any(needle.lower() in value.lower() for value in values if value)
