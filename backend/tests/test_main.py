from fastapi.testclient import TestClient

import run
from app.main import app


def test_estado():
    r = TestClient(app, base_url="http://127.0.0.1").get("/api/estado")
    assert r.status_code == 200
    assert r.json()["estado"] == "ok"


def test_rechaza_otros_hosts():
    r = TestClient(app, base_url="http://web-ajena.example").get("/api/estado")
    assert r.status_code == 400


def test_solo_escucha_en_local():
    assert run.HOST == "127.0.0.1"
