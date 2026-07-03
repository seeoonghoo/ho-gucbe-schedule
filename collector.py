import logging
import os
import sqlite3
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import db
import gcube_cli
import kube
import workload_template

logger = logging.getLogger(__name__)

TARGET_TIERS = ("tier2", "tier3")


def determine_run_context() -> tuple[str, str]:
    """Determine the check date and scheduled run slot, in KST.

    Reads the current time in Asia/Seoul and derives the check_date and
    run_time values used to tag every check recorded during this run.

    Returns:
        (check_date, run_time): check_date as "YYYY-MM-DD", run_time as a
        zero-padded hour string (e.g. "00", "12").
    """
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    return now.strftime("%Y-%m-%d"), f"{now.hour:02d}"


def _find_ser_for_cleanup(description: str) -> str | None:
    """Best-effort SER lookup used only when find_workload_ser itself raised
    (as opposed to timing out gracefully), so we can still attempt cleanup
    of a workload that may have registered successfully.

    Args:
        description: The probe workload's description label, matched as a
            substring against each workload's DESCRIPTION_COLUMN value.

    Returns:
        The SER_COLUMN value of the first matching workload found, or None
        if none matched or the lookup itself failed.
    """
    try:
        for row in gcube_cli.list_workloads():
            if description in row.get(gcube_cli.DESCRIPTION_COLUMN, ""):
                return row.get(gcube_cli.SER_COLUMN)
    except Exception:
        logger.exception("정리용 SER 조회 실패: description=%s", description)
    return None


def _wait_for_pod(ser: str, timeout: int = 600, interval: int = 5) -> tuple[str | None, str | None]:
    """Poll kube.find_pod_by_ser until the pod appears or timeout elapses.

    Starting a workload is asynchronous — the pod doesn't necessarily exist the
    instant `gcube workload start` returns, so this retries like find_workload_ser does.

    Args:
        ser: The workload's SER identifier (see find_workload_ser).
        timeout: Maximum number of seconds to keep polling before giving up.
        interval: Number of seconds to sleep between polling attempts.

    Returns:
        (namespace, pod_name) of the matching pod, or (None, None) if no pod
        appeared before the timeout elapsed.
    """
    deadline = time.monotonic() + timeout
    while True:
        namespace, pod_name = kube.find_pod_by_ser(ser)
        if pod_name is not None:
            return namespace, pod_name
        if time.monotonic() >= deadline:
            return None, None
        time.sleep(interval)


def _normalize_gpu_name(gpu_name: str) -> str:
    """Normalize a GPU_NAME for matching against K8s node inventory labels.

    gcube's GPU_NAME is human-readable (e.g. "RTX 5090"), while a node's GPU
    label value is lowercase with no spaces (e.g. "rtx5090") - this puts
    GPU_NAME into that same form for the inventory lookup in process_gpu.

    Args:
        gpu_name: GPU_NAME as returned by gcube_cli.list_gpus().

    Returns:
        gpu_name lowercased with all spaces removed.
    """
    return gpu_name.lower().replace(" ", "")


def process_gpu(
    row: dict,
    node_inventory: dict,
    check_date: str,
    run_time: str,
    work_dir: str,
    conn: sqlite3.Connection,
) -> None:
    """Verify node-affinity pricing for one GPU model by probing a live workload.

    Every K8s node whose GPU label matches this GPU model is recorded as an
    inventory row up front (price taken from its known node_inventory
    label, is_valid=NULL/untested), regardless of whether the probe
    workload below succeeds — this reflects "which nodes currently carry
    this GPU, at what price" independently of the verification outcome.
    Exactly one probe workload is registered per GPU model (not per node):
    it generates a probe workload YAML, registers it with gcube, waits for
    it to appear (via SER), starts it (registering a workload does not
    schedule it — only `gcube workload start` does), waits for the
    resulting pod to appear, and compares the pod's required price
    (from its nodeAffinity) against the actual price of the node it landed
    on. Only the inventory row for that one landed node is updated with the
    real result; every other node sharing this GPU model is left as
    is_valid=NULL ("recorded, but not the node tested this run").

    Registration timeout (SER never appears), "pod not found", "pod not yet
    scheduled to a node", and any other unexpected error all leave the
    pre-inserted inventory rows untouched (still NULL) rather than writing
    anything further — there's nothing more specific to record when the
    verification itself never completed. A check is only ever recorded as
    valid/invalid (is_valid 1 or 0) when both the required and actual price
    are known and comparable; if either is None, the comparison is
    meaningless and the row is left/updated as incomplete instead of
    silently comparing None == None as a false match.

    The registered workload is stopped then deleted afterward in every case
    where a SER was obtained (including on these early-return paths and on
    unexpected errors, via best-effort recovery), so no live GPU workload is
    left running (cost control). Each of stop/delete is attempted
    independently — a failure in one does not prevent the other. A failure
    for one GPU is caught and logged here rather than propagated, so it does
    not block verification of the remaining GPU tiers in main()'s loop.

    Args:
        row: One GPU row from gcube_cli.list_gpus(), with "CODE", "GPU_NAME",
            "TIER" keys.
        node_inventory: Node inventory from kube.list_ready_gpu_nodes(),
            filtered here to the nodes matching this GPU model.
        check_date: Date the check was run, as "YYYY-MM-DD".
        run_time: Scheduled run time, "00" or "12" (KST).
        work_dir: Directory to write the probe workload YAML file into.
        conn: Open sqlite3 connection (see db.init_db).
    """
    gpu_name = row["GPU_NAME"]
    code = row["CODE"]
    tier = row["TIER"]

    matching_nodes = {
        name: info
        for name, info in node_inventory.items()
        if info.get("gpu") == _normalize_gpu_name(gpu_name)
    }
    if not matching_nodes:
        logger.info("gpu=%s에 매칭되는 노드가 없어 워크로드 배포를 스킵합니다", gpu_name)
        return

    description = f"{gpu_name}-probe-{check_date}-{run_time}"
    os.makedirs(work_dir, exist_ok=True)
    yaml_path = os.path.join(work_dir, workload_template.workload_filename(gpu_name))
    workload_template.write_workload_yaml(yaml_path, gpu_code=code, description=description)

    ser = None
    try:
        for node_name, info in matching_nodes.items():
            db.insert_check(
                conn, check_date, run_time, tier, node_name, gpu_name, info.get("price"), None
            )

        gcube_cli.register_workload(yaml_path)
        ser = gcube_cli.find_workload_ser(description)
        if ser is None:
            return

        gcube_cli.start_workload(ser)
        namespace, pod_name = _wait_for_pod(ser)
        if pod_name is None:
            return

        pod_info = kube.get_pod_info(namespace, pod_name)
        node_name = pod_info["node_name"]
        if node_name is None:
            return

        required_price = pod_info["required_price"]
        actual_price = (matching_nodes.get(node_name) or {}).get("price") or kube.get_node_price(
            node_name
        )

        if required_price is None or actual_price is None:
            is_valid = None
        else:
            is_valid = 1 if required_price == actual_price else 0

        if node_name in matching_nodes:
            db.update_check_result(conn, check_date, run_time, gpu_name, node_name, actual_price, is_valid)
        else:
            db.insert_check(conn, check_date, run_time, tier, node_name, gpu_name, actual_price, is_valid)
    except Exception:
        logger.exception(
            "gcube 워크로드 검증 실패: gpu=%s tier=%s description=%s", gpu_name, tier, description
        )
        if ser is None:
            ser = _find_ser_for_cleanup(description)
    finally:
        if ser:
            try:
                gcube_cli.stop_workload(ser)
            except Exception:
                logger.exception("워크로드 정지 실패: ser=%s description=%s", ser, description)
            try:
                gcube_cli.delete_workload(ser)
            except Exception:
                logger.exception("워크로드 삭제 실패: ser=%s description=%s", ser, description)


def main() -> None:
    """Entry point for the scheduled verification run (Kubernetes CronJob).

    Reads configuration from environment variables (GCUBE_TOKEN required;
    DB_PATH and WORK_DIR optional), inventories ready GPU nodes, lists
    tier2/tier3 GPUs from gcube, dedupes them by GPU_NAME (first CODE seen
    wins, since a probe workload is only ever registered once per GPU
    model), and runs process_gpu for each remaining GPU, recording results
    to the SQLite database.
    """
    logging.basicConfig(level=logging.INFO)

    token = os.environ["GCUBE_TOKEN"]
    db_path = os.environ.get("DB_PATH", "/data/gcube.db")
    work_dir = os.environ.get("WORK_DIR", "/tmp")

    check_date, run_time = determine_run_context()
    conn = db.init_db(db_path)

    node_inventory = kube.list_ready_gpu_nodes()
    gcube_cli.configure_token(token)
    gpu_rows = gcube_cli.list_gpus()
    unique_targets: dict[str, dict] = {}
    for r in gpu_rows:
        if r.get("TIER") in TARGET_TIERS and r["GPU_NAME"] not in unique_targets:
            unique_targets[r["GPU_NAME"]] = r
    targets = list(unique_targets.values())

    for row in targets:
        process_gpu(row, node_inventory, check_date, run_time, work_dir, conn)

    conn.close()


if __name__ == "__main__":
    main()
