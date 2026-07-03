import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    check_date TEXT NOT NULL,
    run_time TEXT NOT NULL,
    tier TEXT NOT NULL,
    node_name TEXT,
    gpu TEXT NOT NULL,
    price TEXT,
    is_valid INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
)
"""


def init_db(db_path: str) -> sqlite3.Connection:
    """Open (creating if needed) the SQLite database at db_path and ensure the
    checks table exists.

    Args:
        db_path: Filesystem path to the SQLite database file. Parent
            directories are created automatically if missing.

    Returns:
        An open sqlite3.Connection with the checks table schema applied.
    """
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(SCHEMA)
    conn.commit()
    return conn


def insert_check(
    conn: sqlite3.Connection,
    check_date: str,
    run_time: str,
    tier: str,
    node_name: str | None,
    gpu: str,
    price: str | None,
    is_valid: int | None,
) -> None:
    """Insert one verification check result into the checks table.

    Args:
        conn: Open sqlite3 connection (see init_db).
        check_date: Date the check was run, as "YYYY-MM-DD".
        run_time: Scheduled run time, "00" or "12" (KST).
        tier: GPU tier label being checked (e.g. "tier2", "tier3").
        node_name: Name of the node the pod landed on, if known.
        gpu: GPU model string (e.g. "RTX 5090").
        price: Configured price for this tier, as a string.
        is_valid: Result of the check: 1 = 적합 (node affinity matched,
            valid), 0 = 부적합 (node affinity mismatched, invalid), or
            None = 등록실패 (check could not be completed, e.g. the pod
            never registered before the check timed out).
    """
    conn.execute(
        "INSERT INTO checks (check_date, run_time, tier, node_name, gpu, price, is_valid) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (check_date, run_time, tier, node_name, gpu, price, is_valid),
    )
    conn.commit()


def get_checks(conn: sqlite3.Connection, check_date: str | None = None) -> list[dict]:
    """Fetch check rows, optionally filtered to a single date.

    Args:
        conn: Open sqlite3 connection (see init_db).
        check_date: If given, only rows for this "YYYY-MM-DD" date are
            returned, ordered by run_time then gpu. If omitted, all rows
            are returned, ordered by check_date descending, then run_time,
            then gpu.

    Returns:
        A list of row dicts (column name -> value), one per matching check.
        Each dict includes is_valid, where 1 = 적합/valid, 0 = 부적합/invalid,
        and None = 등록실패/couldn't complete the check.
    """
    if check_date:
        cur = conn.execute(
            "SELECT * FROM checks WHERE check_date = ? ORDER BY run_time, gpu",
            (check_date,),
        )
    else:
        cur = conn.execute("SELECT * FROM checks ORDER BY check_date DESC, run_time, gpu")
    columns = [d[0] for d in cur.description]
    return [dict(zip(columns, row)) for row in cur.fetchall()]


def get_dates(conn: sqlite3.Connection) -> list[str]:
    """List the distinct dates that have at least one recorded check.

    Args:
        conn: Open sqlite3 connection (see init_db).

    Returns:
        Distinct check_date values ("YYYY-MM-DD"), sorted descending
        (most recent first).
    """
    cur = conn.execute("SELECT DISTINCT check_date FROM checks ORDER BY check_date DESC")
    return [row[0] for row in cur.fetchall()]


def update_check_result(
    conn: sqlite3.Connection,
    check_date: str,
    run_time: str,
    gpu: str,
    node_name: str,
    price: str | None,
    is_valid: int | None,
) -> None:
    """Fill in the real verification result for one previously-inserted row.

    Used after a probe workload's pod placement is discovered, to update
    the price/is_valid columns for the one node (among possibly several
    same-GPU nodes already recorded via insert_check as an inventory
    snapshot) that actually hosted the test workload this run. Other rows
    for the same GPU/run are left untouched (still is_valid=NULL, meaning
    "recorded, but not the one actually tested this run").

    Args:
        conn: Open sqlite3 connection (see init_db).
        check_date: Date the check was run, as "YYYY-MM-DD".
        run_time: Scheduled run time, "00" or "12" (KST).
        gpu: GPU model string (e.g. "RTX 5090"), must match the row's gpu.
        node_name: Name of the node whose row should be updated.
        price: Actual price label value read from the node.
        is_valid: 1 = 적합, 0 = 부적합, None = 등록실패/비교 불가.
    """
    conn.execute(
        "UPDATE checks SET price = ?, is_valid = ? "
        "WHERE check_date = ? AND run_time = ? AND gpu = ? AND node_name = ?",
        (price, is_valid, check_date, run_time, gpu, node_name),
    )
    conn.commit()
