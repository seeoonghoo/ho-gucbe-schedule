import subprocess
import time

from rich_table_parser import parse_rich_table

# 실제 클러스터에서 `gcube workload list` 실행 후 컬럼명이 다르면 이 두 값만 수정하면 된다.
SER_COLUMN = "SER"
DESCRIPTION_COLUMN = "DESCRIPTION"


def configure_token(token: str) -> None:
    """Configure the gcube CLI's auth token.

    Runs `gcube configure set --token <token>`.

    Args:
        token: The API token to store for subsequent gcube CLI calls.
    """
    subprocess.run(
        ["gcube", "configure", "set", "--token", token], check=True, capture_output=True, text=True
    )


def list_gpus() -> list[dict]:
    """List available GPU types and their tiers from the gcube platform.

    Runs `gcube gpu list` and parses its Rich-formatted table output.

    Returns:
        A list of row dicts (see parse_rich_table), one per GPU type,
        keyed by the table's column headers (e.g. "CODE", "GPU_NAME",
        "TIER").
    """
    result = subprocess.run(["gcube", "gpu", "list"], check=True, capture_output=True, text=True)
    return parse_rich_table(result.stdout)


def register_workload(yaml_path: str) -> None:
    """Register a new workload with the gcube platform.

    Runs `gcube workload register -f <yaml_path>`. Registration is
    asynchronous; use find_workload_ser to poll for the resulting SER.

    Args:
        yaml_path: Filesystem path to the workload YAML file (see
            workload_template.write_workload_yaml).
    """
    subprocess.run(
        ["gcube", "workload", "register", "-f", yaml_path], check=True, capture_output=True, text=True
    )


def list_workloads() -> list[dict]:
    """List currently registered workloads.

    Runs `gcube workload list` and parses its Rich-formatted table output.

    Returns:
        A list of row dicts (see parse_rich_table), one per workload,
        keyed by the table's column headers (expected to include
        SER_COLUMN and DESCRIPTION_COLUMN).
    """
    result = subprocess.run(["gcube", "workload", "list"], check=True, capture_output=True, text=True)
    return parse_rich_table(result.stdout)


def find_workload_ser(description: str, timeout: int = 60, interval: int = 5) -> str | None:
    """Poll `gcube workload list` until a workload with a matching description appears.

    Workload registration is asynchronous, so the workload may not appear
    immediately after register_workload returns. This polls list_workloads
    repeatedly, sleeping interval seconds between attempts, until either a
    match is found or timeout seconds have elapsed since the first attempt.

    Args:
        description: Substring to match against each workload's
            DESCRIPTION_COLUMN value.
        timeout: Maximum number of seconds to keep polling before giving up.
        interval: Number of seconds to sleep between polling attempts.

    Returns:
        The SER_COLUMN value of the first matching workload found, or None
        if no match appeared before the timeout elapsed.
    """
    deadline = time.monotonic() + timeout
    while True:
        for row in list_workloads():
            if description in row.get(DESCRIPTION_COLUMN, ""):
                return row.get(SER_COLUMN)
        if time.monotonic() >= deadline:
            return None
        time.sleep(interval)


def start_workload(ser: str) -> None:
    """Start a registered gcube workload so it actually gets scheduled onto a node.

    Runs `gcube workload start <ser>`. Registering a workload only creates its
    definition; nothing gets scheduled onto Kubernetes until it is started.

    Args:
        ser: The workload's SER identifier, as returned by find_workload_ser.
    """
    subprocess.run(
        ["gcube", "workload", "start", ser], check=True, capture_output=True, text=True
    )


def stop_workload(ser: str) -> None:
    """Stop a running gcube workload, automatically confirming the CLI's interactive prompt.

    Runs `gcube workload stop <ser>`. The real CLI prompts
    "Stop workload '<ser>'? [y/N]: " on stdin, so "y\\n" is piped in via
    input= to avoid hanging when run non-interactively.

    Args:
        ser: The workload's SER identifier (see find_workload_ser).
    """
    subprocess.run(
        ["gcube", "workload", "stop", ser],
        check=True, capture_output=True, text=True, input="y\n",
    )


def delete_workload(ser: str) -> None:
    """Delete a gcube workload, automatically confirming the CLI's interactive prompt.

    Runs `gcube workload delete <ser>`. The real CLI prompts
    "Delete workload '<ser>'? This cannot be undone. [y/N]: " on stdin, so
    "y\\n" is piped in via input= to avoid hanging when run non-interactively.

    Args:
        ser: The workload's SER identifier (see find_workload_ser).
    """
    subprocess.run(
        ["gcube", "workload", "delete", ser],
        check=True, capture_output=True, text=True, input="y\n",
    )
