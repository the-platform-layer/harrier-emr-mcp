import json
import sys
from types import SimpleNamespace

from harrier_mcp.analyzers.kubernetes_diagnostics import (
    KubectlPodClient,
    KubernetesDiagnosticsCollector,
    create_kubernetes_core_v1_client,
)
from harrier_mcp.analyzers.log_classifier import classify_evidence


def test_kubernetes_diagnostics_without_client_is_recoverable_warning():
    result = KubernetesDiagnosticsCollector(client_factory=lambda cluster_name: None).inspect_pods(
        cluster_name="analytics-dev",
        namespace="emr-jobs",
        virtual_cluster_id="vc-1234567890abcdef0",
        job_run_id="job-run-123",
    )

    assert result.evidence == []
    assert result.warnings[0].code == "NOT_CONFIGURED"


def test_kubernetes_diagnostics_extracts_pod_status_and_findings():
    client = FakeCoreV1Client(
        [
            pod(
                "spark-job-run-123-driver",
                labels={"spark-role": "driver"},
                phase="Failed",
                reason="Error",
                containers=[
                    container("spark-kubernetes-driver", terminated={"reason": "Error", "exitCode": 1})
                ],
            ),
            pod(
                "spark-job-run-123-exec-1",
                labels={"spark-role": "executor"},
                phase="Failed",
                reason="Evicted",
                message="The node was low on resource: memory.",
                containers=[container("executor", terminated={"reason": "Error", "exitCode": 137})],
            ),
            pod(
                "spark-job-run-123-exec-2",
                labels={"spark-role": "executor"},
                phase="Pending",
                conditions=[
                    {
                        "type": "PodScheduled",
                        "status": "False",
                        "reason": "Unschedulable",
                        "message": "0/3 nodes are available: insufficient memory.",
                    }
                ],
                containers=[container("executor", waiting={"reason": "ContainerCreating"})],
            ),
            pod(
                "spark-job-run-123-exec-3",
                labels={"spark-role": "executor"},
                phase="Pending",
                containers=[container("executor", waiting={"reason": "ImagePullBackOff"})],
            ),
            pod(
                "spark-job-run-123-exec-4",
                labels={"spark-role": "executor"},
                phase="Running",
                containers=[
                    container(
                        "executor",
                        running={},
                        last_terminated={"reason": "OOMKilled", "exitCode": 137},
                        restart_count=1,
                    )
                ],
            ),
        ]
    )

    result = KubernetesDiagnosticsCollector(client=client).inspect_pods(
        cluster_name="analytics-dev",
        namespace="emr-jobs",
        virtual_cluster_id="vc-1234567890abcdef0",
        job_run_id="job-run-123",
    )

    assert result.warnings == []
    assert len(result.pods) == 5
    assert result.pods[4].restart_count == 1
    assert result.pods[4].oom_killed is True

    categories = {finding.category for finding in classify_evidence(result.evidence).findings}
    assert categories >= {
        "EKS_DRIVER_POD_FAILED",
        "EKS_EXECUTOR_POD_EVICTED",
        "EKS_POD_PENDING",
        "EKS_IMAGE_PULL_FAILURE",
        "EXECUTOR_OOM",
    }


def test_kubectl_pod_client_parses_json(monkeypatch):
    calls = []

    def fake_check_output(command, stderr, text):
        calls.append(command)
        return json.dumps(
            {
                "items": [
                    pod(
                        "spark-job-run-123-driver",
                        labels={"spark-role": "driver"},
                        phase="Pending",
                        containers=[
                            container(
                                "spark-kubernetes-driver",
                                waiting={"reason": "ImagePullBackOff"},
                            )
                        ],
                    )
                ]
            }
        )

    monkeypatch.setattr("subprocess.check_output", fake_check_output)

    pods = KubectlPodClient(context="arn:aws:eks:region:acct:cluster/demo").list_namespaced_pod(
        "emr-jobs",
        label_selector="emr-containers.amazonaws.com/job.id=job-run-123",
    )

    assert pods[0]["metadata"]["name"] == "spark-job-run-123-driver"
    assert calls[0][:3] == ["kubectl", "--context", "arn:aws:eks:region:acct:cluster/demo"]
    assert "-l" in calls[0]


def test_client_factory_falls_back_to_kubectl_when_python_package_missing(monkeypatch):
    monkeypatch.setitem(sys.modules, "kubernetes", None)
    monkeypatch.setattr("shutil.which", lambda binary: "/usr/bin/kubectl" if binary == "kubectl" else None)

    client = create_kubernetes_core_v1_client("analytics-dev")

    assert isinstance(client, KubectlPodClient)


class FakeCoreV1Client:
    def __init__(self, pods):
        self.pods = pods
        self.calls = []

    def list_namespaced_pod(self, namespace, **kwargs):
        self.calls.append({"namespace": namespace, **kwargs})
        return SimpleNamespace(items=self.pods)


def pod(
    name,
    *,
    labels,
    phase,
    reason=None,
    message=None,
    conditions=None,
    containers=None,
):
    labels = {
        **labels,
        "emr-containers.amazonaws.com/job.id": "job-run-123",
    }
    return {
        "metadata": {
            "name": name,
            "namespace": "emr-jobs",
            "uid": f"uid-{name}",
            "labels": labels,
        },
        "spec": {"nodeName": "ip-10-0-0-1"},
        "status": {
            "phase": phase,
            "reason": reason,
            "message": message,
            "conditions": conditions or [],
            "containerStatuses": containers or [],
        },
    }


def container(
    name,
    *,
    waiting=None,
    running=None,
    terminated=None,
    last_terminated=None,
    restart_count=0,
):
    state = {}
    if waiting is not None:
        state["waiting"] = waiting
    if running is not None:
        state["running"] = running
    if terminated is not None:
        state["terminated"] = terminated
    return {
        "name": name,
        "ready": False,
        "restartCount": restart_count,
        "state": state,
        "lastState": {"terminated": last_terminated} if last_terminated else {},
    }
