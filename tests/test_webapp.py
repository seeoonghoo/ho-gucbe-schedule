from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

import db
import webapp


def test_index_defaults_to_todays_kst_date_when_date_param_omitted(tmp_path, monkeypatch):
    db_path = str(tmp_path / "test.db")
    monkeypatch.setenv("DB_PATH", db_path)
    today = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d")

    conn = db.init_db(db_path)
    db.insert_check(conn, today, "00", "tier2", "node-1", "RTX 5090", "1000", 1)
    conn.close()

    client = TestClient(webapp.app)
    response = client.get("/")

    assert response.status_code == 200
    assert "RTX 5090" in response.text
    assert today in response.text


def test_index_shows_todays_checks(tmp_path, monkeypatch):
    db_path = str(tmp_path / "test.db")
    monkeypatch.setenv("DB_PATH", db_path)

    conn = db.init_db(db_path)
    db.insert_check(conn, "2026-07-02", "00", "tier2", "node-1", "RTX 5090", "1000", 1)
    db.insert_check(conn, "2026-07-02", "12", "tier3", "node-2", "RTX 3070", "70", 0)
    conn.close()

    client = TestClient(webapp.app)
    response = client.get("/", params={"date": "2026-07-02"})

    assert response.status_code == 200
    assert "RTX 5090" in response.text
    assert "RTX 3070" in response.text
    assert "적합" in response.text
    assert "부적합" in response.text


def test_index_shows_no_data_message_when_empty(tmp_path, monkeypatch):
    db_path = str(tmp_path / "test.db")
    monkeypatch.setenv("DB_PATH", db_path)
    db.init_db(db_path)

    client = TestClient(webapp.app)
    response = client.get("/", params={"date": "2026-07-02"})

    assert response.status_code == 200
    assert "데이터 없음" in response.text


def test_healthz_returns_ok():
    client = TestClient(webapp.app)
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
