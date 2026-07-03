import gcube_cli

GPU_LIST_OUTPUT = """
┏━━━━━━┳━━━━━━━━━━┳━━━━━━━┓
┃ CODE ┃ GPU_NAME ┃ TIER  ┃
┡━━━━━━╇━━━━━━━━━━╇━━━━━━━┩
│ 014  │ V100     │ tier1 │
│ 023  │ RTX 5090 │ tier2 │
│ 099  │ RTX 3070 │ tier3 │
└──────┴──────────┴───────┘
"""


class FakeResult:
    def __init__(self, stdout):
        self.stdout = stdout


def test_list_gpus_parses_output(monkeypatch):
    monkeypatch.setattr(gcube_cli.subprocess, "run", lambda *a, **k: FakeResult(GPU_LIST_OUTPUT))

    rows = gcube_cli.list_gpus()

    assert [r["GPU_NAME"] for r in rows] == ["V100", "RTX 5090", "RTX 3070"]
    assert rows[1]["TIER"] == "tier2"


def test_configure_token_calls_gcube_configure(monkeypatch):
    calls = []
    monkeypatch.setattr(
        gcube_cli.subprocess, "run",
        lambda cmd, **k: calls.append(cmd) or FakeResult(""),
    )

    gcube_cli.configure_token("secret-token")

    assert calls[0] == ["gcube", "configure", "set", "--token", "secret-token"]


def test_register_workload_calls_gcube_register(monkeypatch):
    calls = []
    monkeypatch.setattr(
        gcube_cli.subprocess, "run",
        lambda cmd, **k: calls.append(cmd) or FakeResult(""),
    )

    gcube_cli.register_workload("/tmp/RTX_5090_workload.yaml")

    assert calls[0] == ["gcube", "workload", "register", "-f", "/tmp/RTX_5090_workload.yaml"]


def test_delete_workload_calls_gcube_delete(monkeypatch):
    calls = []
    monkeypatch.setattr(
        gcube_cli.subprocess, "run",
        lambda cmd, **k: calls.append((cmd, k)) or FakeResult(""),
    )

    gcube_cli.delete_workload("SER123")

    cmd, kwargs = calls[0]
    assert cmd == ["gcube", "workload", "delete", "SER123"]
    assert kwargs.get("input") == "y\n"


def test_stop_workload_calls_gcube_stop(monkeypatch):
    calls = []
    monkeypatch.setattr(
        gcube_cli.subprocess, "run",
        lambda cmd, **k: calls.append((cmd, k)) or FakeResult(""),
    )

    gcube_cli.stop_workload("SER123")

    cmd, kwargs = calls[0]
    assert cmd == ["gcube", "workload", "stop", "SER123"]
    assert kwargs.get("input") == "y\n"


def test_start_workload_calls_gcube_start(monkeypatch):
    calls = []
    monkeypatch.setattr(
        gcube_cli.subprocess, "run",
        lambda cmd, **k: calls.append(cmd) or FakeResult(""),
    )

    gcube_cli.start_workload("SER123")

    assert calls[0] == ["gcube", "workload", "start", "SER123"]


def test_find_workload_ser_retries_until_description_matches(monkeypatch):
    monkeypatch.setattr(gcube_cli.time, "sleep", lambda seconds: None)

    calls = {"count": 0}

    def fake_list_workloads():
        calls["count"] += 1
        if calls["count"] < 2:
            return [{"SER": "OTHER", "DESCRIPTION": "unrelated"}]
        return [{"SER": "SER123", "DESCRIPTION": "RTX 5090-probe-2026-07-02-00"}]

    monkeypatch.setattr(gcube_cli, "list_workloads", fake_list_workloads)

    ser = gcube_cli.find_workload_ser("RTX 5090-probe-2026-07-02-00", timeout=30, interval=1)

    assert ser == "SER123"
    assert calls["count"] == 2


def test_find_workload_ser_returns_none_on_timeout(monkeypatch):
    monkeypatch.setattr(gcube_cli.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(gcube_cli, "list_workloads", lambda: [])

    ser = gcube_cli.find_workload_ser("never-found", timeout=0, interval=1)

    assert ser is None
