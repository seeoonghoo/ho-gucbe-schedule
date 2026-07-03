import json
import subprocess

GPU_LABEL = "data-alliance.com/gpu"
PRICE_LABEL = "data-alliance.com/price"


def list_ready_gpu_nodes() -> dict:
    """List GPU-labeled nodes that are currently Ready, with their labels.

    Runs `kubectl get nodes -o json` and filters to nodes carrying the
    GPU_LABEL that also report a Ready condition of status "True". Nodes
    missing the GPU label, or present but not Ready, are excluded.

    Returns:
        Dict mapping node name -> {"gpu": <GPU_LABEL value>,
        "price": <PRICE_LABEL value, or None if absent>}.
    """
    result = subprocess.run(
        ["kubectl", "get", "nodes", "-o", "json"], check=True, capture_output=True, text=True
    )
    data = json.loads(result.stdout)
    inventory = {}
    for item in data.get("items", []):
        labels = item.get("metadata", {}).get("labels", {})
        if GPU_LABEL not in labels:
            continue
        conditions = item.get("status", {}).get("conditions", [])
        is_ready = any(c.get("type") == "Ready" and c.get("status") == "True" for c in conditions)
        if not is_ready:
            continue
        name = item["metadata"]["name"]
        inventory[name] = {"gpu": labels[GPU_LABEL], "price": labels.get(PRICE_LABEL)}
    return inventory


def find_pod_by_ser(ser: str) -> tuple[str | None, str | None]:
    """Find the pod created for a gcube workload by its SER identifier.

    Runs `kubectl get pods -A -o json` and returns the first pod whose name
    contains ser as a substring.

    Args:
        ser: The workload's SER identifier (e.g. "ser123"), matched as a
            substring against pod names across all namespaces.

    Returns:
        (namespace, name) of the matching pod, or (None, None) if no pod
        name contains ser.
    """
    result = subprocess.run(
        ["kubectl", "get", "pods", "-A", "-o", "json"], check=True, capture_output=True, text=True
    )
    data = json.loads(result.stdout)
    for item in data.get("items", []):
        name = item["metadata"]["name"]
        namespace = item["metadata"]["namespace"]
        if ser in name:
            return namespace, name
    return None, None


def get_pod_info(namespace: str, name: str) -> dict:
    """Read a pod's actual node placement and its required price affinity.

    Runs `kubectl get pod <name> -n <namespace> -o json` and extracts the
    node the pod was scheduled onto, plus the PRICE_LABEL value required by
    the pod's nodeAffinity (requiredDuringSchedulingIgnoredDuringExecution),
    if one was set.

    Args:
        namespace: Namespace the pod lives in (see find_pod_by_ser).
        name: Name of the pod (see find_pod_by_ser).

    Returns:
        Dict with "node_name" (str or None) and "required_price"
        (str or None, the first PRICE_LABEL value found in the pod's
        nodeAffinity match expressions).
    """
    result = subprocess.run(
        ["kubectl", "get", "pod", name, "-n", namespace, "-o", "json"],
        check=True, capture_output=True, text=True,
    )
    data = json.loads(result.stdout)
    spec = data.get("spec", {})
    node_name = spec.get("nodeName")
    required_price = None
    node_affinity = spec.get("affinity", {}).get("nodeAffinity", {})
    terms = node_affinity.get("requiredDuringSchedulingIgnoredDuringExecution", {}).get(
        "nodeSelectorTerms", []
    )
    for term in terms:
        for expr in term.get("matchExpressions", []):
            if expr.get("key") == PRICE_LABEL and expr.get("values"):
                required_price = expr["values"][0]
    return {"node_name": node_name, "required_price": required_price}


def get_node_price(node_name: str) -> str | None:
    """Read a node's price label directly, as a fallback lookup.

    Runs `kubectl get node <node_name> -o json` and returns the PRICE_LABEL
    value from its metadata labels.

    Args:
        node_name: Name of the node to inspect.

    Returns:
        The node's PRICE_LABEL value, or None if the label is absent.
    """
    result = subprocess.run(
        ["kubectl", "get", "node", node_name, "-o", "json"], check=True, capture_output=True, text=True
    )
    data = json.loads(result.stdout)
    return data.get("metadata", {}).get("labels", {}).get(PRICE_LABEL)
