"""In-process API checks. Inject identities only for the workspace layer tests."""
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from api import app, get_current_user
from src.services.auth import create_access_token, decode_token, hash_password, verify_password
from src.auth.routes import secure_cookie
from src.config import AnalysisUnavailable


def test_password_and_expiry():
    password = uuid4().hex + "é" * 20
    hashed = hash_password(password)
    assert hashed != password and verify_password(password, hashed)
    assert not verify_password(password[:-1], hashed)
    with pytest.raises(ValueError):
        hash_password(password + "a")
    claims = {"sub": str(uuid4()), "jti": str(uuid4())}
    assert decode_token(create_access_token(claims))["jti"] == claims["jti"]
    assert decode_token(create_access_token(claims, timedelta(0))) is None


def test_write_origins_and_cookie_policy(monkeypatch):
    client = TestClient(app)
    for endpoint in ("/api/auth/login", "/auth/register", "/api/auth/logout", "/api/upload"):
        assert client.post(endpoint, headers={"Origin": "https://untrusted.invalid"}).status_code == 403
    assert client.post("/api/auth/login", headers={"Origin": "http://testserver"}, json={}).status_code == 422
    monkeypatch.setenv("COOKIE_SECURE", "false")
    for host, scheme, expected in [("localhost", "http", False), ("localhost", "https", True),
                                   ("app.example.org", "http", True), ("127.0.0.1", "http", False)]:
        assert secure_cookie(SimpleNamespace(url=SimpleNamespace(hostname=host, scheme=scheme))) is expected


@pytest.mark.parametrize("prefix", ["", "/api"])
def test_all_private_routes_fail_closed(prefix):
    client = TestClient(app)
    for path in ("auth/me", "datasets", "datasets/a.csv", "history", "outputs/a.png",
                 "profile/a.csv", "quality/a.csv", "summary/a.csv", "insights/a.csv"):
        assert client.get(prefix + "/" + path).status_code == 401
    for path in ("query", "clean", "export/pdf", "upload"):
        assert client.post(prefix + "/" + path).status_code == 401
    assert client.delete(prefix + "/datasets/a.csv").status_code == 401


def test_workspace_http_contract(monkeypatch):
    first, second = uuid4(), uuid4()
    identity = SimpleNamespace(id=first)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: identity)
    legacy = Path("data/legacy.csv")
    legacy.write_bytes(b"unassigned\n1\n")
    client = TestClient(app)
    assert client.get("/datasets").json()["datasets"] == []
    csv = b"Product,Quantity,Price\nLaptop,2,50000\nMouse,5,500\nKeyboard,3,1000\n"
    assert client.post("/api/upload", files={"file": ("sales.csv", csv)}).status_code == 200
    for path in ("datasets", "profile", "quality", "summary", "insights"):
        result = client.get("/api/" + path + "/sales.csv")
        assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
    body = {"dataset_id": "sales.csv", "question": "Generate a bar chart"}
    chart = client.post("/query", json=body).json()
    url = chart["chart_url"]
    assert client.get(url).content.startswith(b"\x89PNG")
    pdf = {"analysis_result": chart}
    report = client.post("/api/export/pdf", json=pdf)
    assert report.content.startswith(b"%PDF") and b"/Subtype /Image" in report.content
    identity.id = second
    assert client.get("/api/history", params={"user_id": str(first)}).json()["count"] == 0
    assert client.get(url).status_code == client.get("/api" + url).status_code == 404
    assert client.delete("/datasets/sales.csv").status_code == 404
    assert client.post("/api/query", json=dict(body, user_id=str(first))).status_code == 404
    assert client.post("/clean", json={"dataset_id": "sales.csv"}).status_code == 404
    assert b"/Subtype /Image" not in client.post("/export/pdf", json=pdf).content
    identity.id = first
    assert client.get("/history").json()["logs"][0]["table"] == chart["table"]
    assert legacy.read_bytes() == b"unassigned\n1\n"


def test_provider_retry_response(monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: SimpleNamespace(id=uuid4()))

    def unavailable(*args):
        raise AnalysisUnavailable("Provider limited", 429, 17)

    monkeypatch.setattr("api.answer_question", unavailable)
    result = TestClient(app).post("/api/query", json={"dataset_id": "test.csv", "question": "median"})
    assert result.status_code == 429 and result.headers["retry-after"] == "17"
