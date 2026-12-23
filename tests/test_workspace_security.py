import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
from uuid import uuid4

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from api import app
from src.db.postgresql import DATABASE_URL, SessionLocal
from src.models.user import AuthSession
from src.services.auth import cleanup_expired
from src.db.settings import database_url
from src.local_analysis import local_analysis
from src.sandbox import validate_code
from src.workspace import owner, member
from src.services.pdf_generator import _resolve_chart_path, _markup

local = pytest.mark.skipif(os.getenv("QA_TEST_DB") != "1" or DATABASE_URL.host not in ("127.0.0.1","localhost"),
                           reason="Requires disposable local PostgreSQL")


def account():
    c = TestClient(app)
    signup = dict(name="Example User", email=uuid4().hex+"@example.com", password=uuid4().hex)
    response = c.post("/api/auth/register", json=signup)
    assert response.status_code == 201
    c.headers["Authorization"] = "Bearer " + response.json()["token"]["access_token"]
    return c


def test_throttle_and_recovery(monkeypatch):
    import src.auth.limits as limits
    c = TestClient(app)
    t = [1800000000]
    from types import SimpleNamespace
    monkeypatch.setattr(limits, "time", SimpleNamespace(time=lambda: t[0]))
    for path, limit in (("login", 30), ("register", 15)):
        for _ in range(limit):
            assert c.post("/auth/"+path, json={}).status_code == 422
        r = c.post("/api/auth/"+path, json={}, headers={"X-Forwarded-For":"192.0.2.1"})
        assert r.status_code == 429 and int(r.headers["retry-after"]) == 60
        t[0] += 61
        assert c.post("/api/auth/"+path, json={}).status_code == 422


def test_local_computations_without_provider():
    sales = pd.DataFrame({"Product":["Laptop","Mouse","Keyboard"],"Quantity":[2,5,3],"Price":[50000,500,1000]})
    assert local_analysis("What is the total revenue?",sales)["result"].iat[0,0] == 105500
    assert local_analysis("Which product has the highest revenue?",sales)["result"].iat[0,0] == "Laptop"
    sales.loc[0, "Price"] = 50
    assert local_analysis("What is the total revenue?",sales)["result"].iat[0,0] == 5600
    staff = pd.DataFrame({"Department":["IT","HR","IT","Sales"],"Salary":[50000,40000,60000,45000]})
    assert local_analysis("What is the average salary in IT?",staff)["result"].iat[0,0] == 55000
    assert len(local_analysis("Show department-wise salary comparison",staff)["result"]) == 3
    assert local_analysis("Identify missing values",staff)["result"].Missing.sum() == 0


def test_files_and_markup():
    token = owner.set(uuid4())
    try:
        path = member('outputs', 'test.png')
        path.touch()
        assert _resolve_chart_path('/outputs/test.png') == path
        owner.set(uuid4())
        assert _resolve_chart_path('/outputs/test.png') is None
        assert '<' not in _markup('<sample>')
        with pytest.raises(ValueError):
            validate_code("df.to_csv('file.csv')")
    finally:
        owner.reset(token)


def test_matching_neon_urls(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgres://demo-pooler.example.neon.tech/testing")
    monkeypatch.setenv("DIRECT_DATABASE_URL", "postgresql://demo.example.neon.tech/testing")
    assert database_url(migration=True).query["sslmode"] == "require"
    monkeypatch.setenv("DIRECT_DATABASE_URL", "postgresql://demo.example.neon.tech/other")
    with pytest.raises(RuntimeError):
        database_url(migration=True)


@local
def test_two_owners():
    a, b = account(), account()
    Path('data/legacy.csv').write_text("Unassigned\n1")
    assert not a.get("/api/datasets").json()["datasets"]
    raw = b'Product,Quantity,Price\nA,2,4\nB,5,6\n'
    assert a.post('/api/upload', files={'file': ('sales.csv',raw)}).status_code == 200
    assert a.post('/api/upload', files={'file': ('sales.csv', b'\n')}).status_code == 400
    assert a.get('/api/datasets/sales.csv').json()['record_count'] == 2
    for route in ('profile','quality','insights','summary','datasets'):
        assert a.get('/api/'+route+'/sales.csv').status_code == 200
        assert b.get('/'+route+'/sales.csv').status_code == 404
    assert b.delete('/api/datasets/sales.csv').status_code == 404
    assert b.post('/api/clean',json={'dataset_id':'sales.csv'}).status_code == 404
    cleaned = a.post('/api/clean',json={'dataset_id':'sales.csv','operations':['trim_whitespace']})
    assert cleaned.status_code == 200
    assert b.get('/api/datasets/'+cleaned.json()['cleaned_dataset_id']).status_code == 404
    body = {'dataset_id':'sales.csv','question':'Generate a bar chart'}
    assert b.post('/api/query',json=body).status_code == 404
    answer = a.post('/api/query',json=body).json()
    url = answer['chart_url']
    assert a.get(url).content.startswith(b'\x89PNG')
    assert b.get(url).status_code == 404
    pdf = a.post('/api/export/pdf', json={'analysis_result':answer})
    assert pdf.content.startswith(b'%PDF') and b'/Subtype /Image' in pdf.content
    assert b.get('/history').json()['count'] == 0
    assert b.post('/upload',files={'file':('sales.csv',raw.replace(b'A,2',b'C,9'))}).status_code == 200
    for client,expected in [(a,38),(b,66)]:
        result = client.post('/query',json=dict(body,question='What is the total revenue?'))
        assert result.json()['table']['rows'][0]['Revenue'] == expected
    assert b.delete('/datasets/sales.csv').status_code == 200
    assert a.get('/datasets/sales.csv').status_code == 200


@local
def test_expiry():
    a, b = account(), account()
    uid = a.get('/auth/me').json()['id']
    from uuid import UUID
    with SessionLocal() as db:
        session = db.query(AuthSession).filter_by(user_id=UUID(uid)).one()
        sid = session.id
        session.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
        assert a.get('/api/datasets').status_code == 401
        assert cleanup_expired(db) >= 1
        db.commit()
        assert db.query(AuthSession).filter_by(id=sid).count() == 0
    assert b.get('/api/datasets').status_code == 200
