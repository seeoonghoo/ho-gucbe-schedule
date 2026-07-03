import db


def test_init_db_creates_table(tmp_path):
    conn = db.init_db(str(tmp_path / "test.db"))
    cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='checks'")
    assert cur.fetchone() is not None


def test_insert_and_get_checks_by_date(tmp_path):
    conn = db.init_db(str(tmp_path / "test.db"))

    db.insert_check(conn, "2026-07-02", "00", "tier2", "node-1", "RTX 5090", "1000", 1)
    db.insert_check(conn, "2026-07-02", "12", "tier3", "node-2", "RTX 3070", "70", 0)
    db.insert_check(conn, "2026-07-01", "12", "tier2", "node-1", "RTX 5090", "1000", None)

    today_rows = db.get_checks(conn, "2026-07-02")
    assert len(today_rows) == 2
    assert today_rows[0]["gpu"] == "RTX 5090"
    assert today_rows[0]["is_valid"] == 1
    assert today_rows[1]["is_valid"] == 0

    all_rows = db.get_checks(conn)
    assert len(all_rows) == 3


def test_get_dates_returns_distinct_dates_desc(tmp_path):
    conn = db.init_db(str(tmp_path / "test.db"))
    db.insert_check(conn, "2026-07-01", "00", "tier2", "node-1", "RTX 5090", "1000", 1)
    db.insert_check(conn, "2026-07-02", "00", "tier2", "node-1", "RTX 5090", "1000", 1)
    db.insert_check(conn, "2026-07-02", "12", "tier3", "node-2", "RTX 3070", "70", 1)

    assert db.get_dates(conn) == ["2026-07-02", "2026-07-01"]


def test_update_check_result_updates_matching_row_only(tmp_path):
    conn = db.init_db(str(tmp_path / "test.db"))

    db.insert_check(conn, "2026-07-02", "00", "tier2", "node-1", "RTX 5090", None, None)
    db.insert_check(conn, "2026-07-02", "00", "tier2", "node-2", "RTX 5090", None, None)

    db.update_check_result(conn, "2026-07-02", "00", "RTX 5090", "node-1", "1000", 1)

    rows = {row["node_name"]: row for row in db.get_checks(conn, "2026-07-02")}
    assert rows["node-1"]["price"] == "1000"
    assert rows["node-1"]["is_valid"] == 1
    assert rows["node-2"]["price"] is None
    assert rows["node-2"]["is_valid"] is None


def test_update_check_result_is_scoped_to_check_date_and_run_time(tmp_path):
    conn = db.init_db(str(tmp_path / "test.db"))

    db.insert_check(conn, "2026-07-01", "00", "tier2", "node-1", "RTX 5090", None, None)
    db.insert_check(conn, "2026-07-02", "00", "tier2", "node-1", "RTX 5090", None, None)

    db.update_check_result(conn, "2026-07-02", "00", "RTX 5090", "node-1", "1000", 1)

    old_row = db.get_checks(conn, "2026-07-01")[0]
    new_row = db.get_checks(conn, "2026-07-02")[0]
    assert old_row["is_valid"] is None
    assert new_row["is_valid"] == 1
