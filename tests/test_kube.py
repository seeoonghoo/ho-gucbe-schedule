import json
from unittest.mock import MagicMock

import kube

NODES_JSON = json.dumps({
    "items": [
        {
            "metadata": {
                "name": "node-1",
                "labels": {"data-alliance.com/gpu": "RTX 5090", "data-alliance.com/price": "1000"},
            },
            "status": {"conditions": [{"type": "Ready", "status": "True"}]},
        },
        {
            "metadata": {"name": "node-2", "labels": {}},
            "status": {"conditions": [{"type": "Ready", "status": "True"}]},
        },
        {
            "metadata": {"name": "node-3", "labels": {"data-alliance.com/gpu": "V100"}},
            "status": {"conditions": [{"type": "Ready", "status": "False"}]},
        },
    ]
})

PODS_JSON = json.dumps({
    "items": [
        {"metadata": {"name": "gcube-ser123-abcde", "namespace": "gcube-workloads"}},
        {"metadata": {"name": "other-pod", "namespace": "default"}},
    ]
})

POD_JSON = json.dumps({
    "spec": {
        "nodeName": "node-1",
        "affinity": {
            "nodeAffinity": {
                "requiredDuringSchedulingIgnoredDuringExecution": {
                    "nodeSelectorTerms": [
                        {
                            "matchExpressions": [
                                {"key": "data-alliance.com/price", "operator": "In", "values": ["1000"]}
                            ]
                        }
                    ]
                }
            }
        },
    }
})

NODE_JSON = json.dumps({"metadata": {"labels": {"data-alliance.com/price": "1000"}}})


def test_list_ready_gpu_nodes_filters_not_ready_and_unlabeled(monkeypatch):
    monkeypatch.setattr(kube.subprocess, "run", lambda *a, **k: MagicMock(stdout=NODES_JSON))

    result = kube.list_ready_gpu_nodes()

    assert result == {"node-1": {"gpu": "RTX 5090", "price": "1000"}}


def test_find_pod_by_ser_matches_substring_in_name(monkeypatch):
    monkeypatch.setattr(kube.subprocess, "run", lambda *a, **k: MagicMock(stdout=PODS_JSON))

    namespace, name = kube.find_pod_by_ser("ser123")

    assert namespace == "gcube-workloads"
    assert name == "gcube-ser123-abcde"


def test_find_pod_by_ser_returns_none_when_not_found(monkeypatch):
    monkeypatch.setattr(kube.subprocess, "run", lambda *a, **k: MagicMock(stdout=PODS_JSON))

    namespace, name = kube.find_pod_by_ser("nope")

    assert namespace is None
    assert name is None


def test_get_pod_info_extracts_node_and_required_price(monkeypatch):
    monkeypatch.setattr(kube.subprocess, "run", lambda *a, **k: MagicMock(stdout=POD_JSON))

    info = kube.get_pod_info("gcube-workloads", "gcube-ser123-abcde")

    assert info == {"node_name": "node-1", "required_price": "1000"}


def test_get_node_price_reads_label(monkeypatch):
    monkeypatch.setattr(kube.subprocess, "run", lambda *a, **k: MagicMock(stdout=NODE_JSON))

    assert kube.get_node_price("node-1") == "1000"
