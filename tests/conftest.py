"""Keep test files, rate counters and audit logs out of the operator's workspace."""
import os
import secrets
import pytest

# Tests never use the operator's JWT key or send questions to an external API.
# Only the explicit database suite may load a real connection from the checkout.
os.environ["JWT_SECRET_KEY"] = secrets.token_hex(32)
os.environ["GROQ_API_KEY"] = ""
if os.environ.get("QA_TEST_DB") != "1":
    os.environ["PGHOSTADDR"] = ""
    os.environ["PGSERVICE"] = ""
    os.environ["DATABASE_URL"] = "postgresql://offline.invalid/qa_unit_tests"
    os.environ["DIRECT_DATABASE_URL"] = ""


@pytest.fixture(autouse=True)
def isolated_files(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for name in ("logs", "data", "outputs"):
        (tmp_path / name).mkdir()
