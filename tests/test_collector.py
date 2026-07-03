from unittest.mock import MagicMock

import collector
import db
import gcube_cli
import kube


def test_process_gpu_records_all_matching_nodes_and_updates_the_landed_one(tmp_path, monkeypatch):
    conn = db.init_db(str(tmp_path / "test.db"))

    monkeypatch.setattr(gcube_cli, "register_workload", lambda path: None)
    monkeypatch.setattr(
        gcube_cli, "find_workload_ser", lambda description, timeout=60, interval=5: "SER123"
    )
    calls = []
    monkeypatch.setattr(gcube_cli, "start_workload", lambda ser: calls.append(("start", ser)))
    monkeypatch.setattr(gcube_cli, "stop_workload", lambda ser: calls.append(("stop", ser)))
    deleted = []
    monkeypatch.setattr(
        gcube_cli, "delete_workload", lambda ser: (deleted.append(ser), calls.append(("delete", ser)))
    )

    monkeypatch.setattr(kube, "find_pod_by_ser", lambda ser: ("default", "pod-abc"))
    monkeypatch.setattr(
        kube, "get_pod_info", lambda ns, name: {"node_name": "node-1", "required_price": "1000"}
    )

    row = {"CODE": "023", "GPU_NAME": "RTX 5090", "TIER": "tier2"}
    node_inventory = {
        "node-1": {"gpu": "RTX 5090", "price": "1000"},
        "node-2": {"gpu": "RTX 5090", "price": "1000"},
        "node-3": {"gpu": "V100", "price": "500"},  # different GPU, must be ignored
    }

    collector.process_gpu(row, node_inventory, "2026-07-02", "00", str(tmp_path), conn)

    rows = {r["node_name"]: r for r in db.get_checks(conn, "2026-07-02")}
    assert set(rows.keys()) == {"node-1", "node-2"}  # only RTX 5090 nodes, "node-3" untouched
    assert rows["node-1"]["is_valid"] == 1
    assert rows["node-1"]["price"] == "1000"
    assert rows["node-2"]["is_valid"] is None  # same GPU, but not the tested node
    assert rows["node-2"]["price"] == "1000"  # known from inventory at insert time
    assert deleted == ["SER123"]
    assert calls == [("start", "SER123"), ("stop", "SER123"), ("delete", "SER123")]


def test_process_gpu_records_mismatch_on_landed_node(tmp_path, monkeypatch):
    conn = db.init_db(str(tmp_path / "test.db"))
    monkeypatch.setattr(gcube_cli, "register_workload", lambda path: None)
    monkeypatch.setattr(
        gcube_cli, "find_workload_ser", lambda description, timeout=60, interval=5: "SER999"
    )
    calls = []
    monkeypatch.setattr(gcube_cli, "start_workload", lambda ser: calls.append(("start", ser)))
    monkeypatch.setattr(gcube_cli, "stop_workload", lambda ser: calls.append(("stop", ser)))
    monkeypatch.setattr(gcube_cli, "delete_workload", lambda ser: calls.append(("delete", ser)))
    monkeypatch.setattr(kube, "find_pod_by_ser", lambda ser: ("default", "pod-xyz"))
    monkeypatch.setattr(
        kube, "get_pod_info", lambda ns, name: {"node_name": "node-2", "required_price": "1000"}
    )

    row = {"CODE": "099", "GPU_NAME": "RTX 3070", "TIER": "tier3"}
    node_inventory = {"node-2": {"gpu": "RTX 3070", "price": "2000"}}

    collector.process_gpu(row, node_inventory, "2026-07-02", "12", str(tmp_path), conn)

    results = db.get_checks(conn, "2026-07-02")
    assert len(results) == 1
    assert results[0]["node_name"] == "node-2"
    assert results[0]["is_valid"] == 0
    assert results[0]["price"] == "2000"
    assert calls == [("start", "SER999"), ("stop", "SER999"), ("delete", "SER999")]


def test_process_gpu_skips_entirely_when_no_matching_nodes(tmp_path, monkeypatch):
    # If no K8s node currently carries this GPU's label, there's nothing to
    # verify — process_gpu must not register/start any workload, and must
    # not write any DB rows.
    conn = db.init_db(str(tmp_path / "test.db"))
    register_calls = []
    monkeypatch.setattr(gcube_cli, "register_workload", lambda path: register_calls.append(path))

    row = {"CODE": "023", "GPU_NAME": "RTX 5090", "TIER": "tier2"}
    node_inventory = {"node-1": {"gpu": "V100", "price": "500"}}  # no RTX 5090 nodes

    collector.process_gpu(row, node_inventory, "2026-07-02", "00", str(tmp_path), conn)

    assert db.get_checks(conn, "2026-07-02") == []
    assert register_calls == []


def test_process_gpu_leaves_inventory_rows_null_on_registration_timeout(tmp_path, monkeypatch):
    conn = db.init_db(str(tmp_path / "test.db"))
    monkeypatch.setattr(gcube_cli, "register_workload", lambda path: None)
    monkeypatch.setattr(
        gcube_cli, "find_workload_ser", lambda description, timeout=60, interval=5: None
    )
    started, stopped, deleted = [], [], []
    monkeypatch.setattr(gcube_cli, "start_workload", lambda ser: started.append(ser))
    monkeypatch.setattr(gcube_cli, "stop_workload", lambda ser: stopped.append(ser))
    monkeypatch.setattr(gcube_cli, "delete_workload", lambda ser: deleted.append(ser))

    row = {"CODE": "023", "GPU_NAME": "RTX 5090", "TIER": "tier2"}
    node_inventory = {"node-1": {"gpu": "RTX 5090", "price": "1000"}}

    collector.process_gpu(row, node_inventory, "2026-07-02", "00", str(tmp_path), conn)

    results = db.get_checks(conn, "2026-07-02")
    assert len(results) == 1
    assert results[0]["node_name"] == "node-1"
    assert results[0]["is_valid"] is None
    assert started == []
    assert stopped == []
    assert deleted == []


def test_process_gpu_leaves_inventory_rows_null_when_node_not_yet_scheduled(tmp_path, monkeypatch):
    conn = db.init_db(str(tmp_path / "test.db"))
    monkeypatch.setattr(gcube_cli, "register_workload", lambda path: None)
    monkeypatch.setattr(
        gcube_cli, "find_workload_ser", lambda description, timeout=60, interval=5: "SER555"
    )
    started, stopped, deleted = [], [], []
    monkeypatch.setattr(gcube_cli, "start_workload", lambda ser: started.append(ser))
    monkeypatch.setattr(gcube_cli, "stop_workload", lambda ser: stopped.append(ser))
    monkeypatch.setattr(gcube_cli, "delete_workload", lambda ser: deleted.append(ser))
    monkeypatch.setattr(kube, "find_pod_by_ser", lambda ser: ("default", "pod-pending"))
    monkeypatch.setattr(
        kube, "get_pod_info", lambda ns, name: {"node_name": None, "required_price": "1000"}
    )

    row = {"CODE": "023", "GPU_NAME": "RTX 5090", "TIER": "tier2"}
    node_inventory = {"node-1": {"gpu": "RTX 5090", "price": "1000"}}

    collector.process_gpu(row, node_inventory, "2026-07-02", "00", str(tmp_path), conn)

    results = db.get_checks(conn, "2026-07-02")
    assert len(results) == 1
    assert results[0]["node_name"] == "node-1"
    assert results[0]["is_valid"] is None
    assert started == ["SER555"]
    assert stopped == ["SER555"]
    assert deleted == ["SER555"]


def test_process_gpu_inserts_fallback_row_when_landed_node_not_in_inventory(tmp_path, monkeypatch):
    # Edge case: the pod lands on a node that wasn't in the pre-run inventory
    # snapshot (e.g. a node that became Ready after list_ready_gpu_nodes() ran).
    # There's no pre-inserted row to update, so a new one must be inserted.
    conn = db.init_db(str(tmp_path / "test.db"))
    monkeypatch.setattr(gcube_cli, "register_workload", lambda path: None)
    monkeypatch.setattr(
        gcube_cli, "find_workload_ser", lambda description, timeout=60, interval=5: "SER321"
    )
    monkeypatch.setattr(gcube_cli, "start_workload", lambda ser: None)
    monkeypatch.setattr(gcube_cli, "stop_workload", lambda ser: None)
    monkeypatch.setattr(gcube_cli, "delete_workload", lambda ser: None)
    monkeypatch.setattr(kube, "find_pod_by_ser", lambda ser: ("default", "pod-new"))
    monkeypatch.setattr(
        kube, "get_pod_info", lambda ns, name: {"node_name": "node-brand-new", "required_price": "1000"}
    )
    monkeypatch.setattr(kube, "get_node_price", lambda node_name: "1000")

    row = {"CODE": "023", "GPU_NAME": "RTX 5090", "TIER": "tier2"}
    node_inventory = {"node-1": {"gpu": "RTX 5090", "price": "1000"}}  # doesn't include node-brand-new

    collector.process_gpu(row, node_inventory, "2026-07-02", "00", str(tmp_path), conn)

    rows = {r["node_name"]: r for r in db.get_checks(conn, "2026-07-02")}
    assert set(rows.keys()) == {"node-1", "node-brand-new"}
    assert rows["node-1"]["is_valid"] is None  # untouched inventory row
    assert rows["node-brand-new"]["is_valid"] == 1  # fallback-inserted, real result


def test_process_gpu_recovers_ser_and_continues_when_find_workload_ser_raises(tmp_path, monkeypatch):
    # If a step after register_workload raises (rather than find_workload_ser
    # returning None gracefully on timeout), process_gpu must not (a) leak a
    # live/billing workload by skipping cleanup, or (b) propagate the
    # exception and kill main()'s loop over the remaining GPUs. The
    # pre-inserted inventory rows must remain untouched (still NULL).
    conn = db.init_db(str(tmp_path / "test.db"))
    monkeypatch.setattr(gcube_cli, "register_workload", lambda path: None)

    def raise_ser(description, timeout=60, interval=5):
        raise RuntimeError("transient CLI failure")

    monkeypatch.setattr(gcube_cli, "find_workload_ser", raise_ser)
    monkeypatch.setattr(
        gcube_cli,
        "list_workloads",
        lambda: [{"SER": "SER777", "DESCRIPTION": "RTX 5090-probe-2026-07-02-00"}],
    )
    started, stopped, deleted = [], [], []
    monkeypatch.setattr(gcube_cli, "start_workload", lambda ser: started.append(ser))
    monkeypatch.setattr(gcube_cli, "stop_workload", lambda ser: stopped.append(ser))
    monkeypatch.setattr(gcube_cli, "delete_workload", lambda ser: deleted.append(ser))

    row = {"CODE": "023", "GPU_NAME": "RTX 5090", "TIER": "tier2"}
    node_inventory = {"node-1": {"gpu": "RTX 5090", "price": "1000"}}

    collector.process_gpu(row, node_inventory, "2026-07-02", "00", str(tmp_path), conn)  # must not raise

    results = db.get_checks(conn, "2026-07-02")
    assert len(results) == 1
    assert results[0]["node_name"] == "node-1"
    assert results[0]["is_valid"] is None
    assert started == []
    assert stopped == ["SER777"]
    assert deleted == ["SER777"]


def test_main_dedupes_gpu_rows_by_name_and_filters_tiers(monkeypatch):
    monkeypatch.setenv("GCUBE_TOKEN", "test-token")
    # main() calls conn.close() unconditionally at the end, so init_db must
    # return something that supports .close() rather than None.
    mock_conn = MagicMock()
    monkeypatch.setattr(collector.db, "init_db", lambda path: mock_conn)
    monkeypatch.setattr(collector.kube, "list_ready_gpu_nodes", lambda: {})
    monkeypatch.setattr(collector.gcube_cli, "configure_token", lambda token: None)
    monkeypatch.setattr(
        collector.gcube_cli,
        "list_gpus",
        lambda: [
            {"CODE": "017", "GPU_NAME": "T4", "TIER": "tier1"},
            {"CODE": "023", "GPU_NAME": "RTX 5090", "TIER": "tier2"},
            {"CODE": "024", "GPU_NAME": "RTX 5090", "TIER": "tier2"},  # duplicate name, same tier
            {"CODE": "099", "GPU_NAME": "RTX 3070", "TIER": "tier3"},
        ],
    )
    processed = []
    monkeypatch.setattr(
        collector,
        "process_gpu",
        lambda row, inv, cd, rt, wd, conn: processed.append(row["GPU_NAME"]),
    )

    collector.main()

    # tier1 excluded; RTX 5090 appears only once (first CODE "023" wins) despite two rows
    assert processed == ["RTX 5090", "RTX 3070"]
    mock_conn.close.assert_called_once()


def test_wait_for_pod_retries_until_pod_found(monkeypatch):
    # Starting a workload is asynchronous (like registration), so the pod may
    # not exist on the first lookup. _wait_for_pod must retry, sleeping
    # `interval` seconds between attempts, until find_pod_by_ser succeeds.
    monkeypatch.setattr(collector.time, "sleep", lambda seconds: None)

    calls = {"count": 0}

    def fake_find_pod_by_ser(ser):
        calls["count"] += 1
        if calls["count"] < 3:
            return None, None
        return "default", "pod-abc"

    monkeypatch.setattr(kube, "find_pod_by_ser", fake_find_pod_by_ser)

    namespace, pod_name = collector._wait_for_pod("SER123", timeout=30, interval=1)

    assert (namespace, pod_name) == ("default", "pod-abc")
    assert calls["count"] == 3


def test_wait_for_pod_returns_none_on_timeout(monkeypatch):
    monkeypatch.setattr(collector.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(kube, "find_pod_by_ser", lambda ser: (None, None))

    namespace, pod_name = collector._wait_for_pod("SER123", timeout=0, interval=1)

    assert (namespace, pod_name) == (None, None)


def test_determine_run_context_returns_kst_date_and_hour(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    fixed_now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=ZoneInfo("Asia/Seoul"))
    monkeypatch.setattr(
        collector, "datetime",
        type("FixedDatetime", (), {"now": staticmethod(lambda tz=None: fixed_now)}),
    )

    check_date, run_time = collector.determine_run_context()

    assert check_date == "2026-07-02"
    assert run_time == "12"
