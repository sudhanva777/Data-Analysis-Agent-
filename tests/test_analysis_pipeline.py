"""Offline end-to-end computations and explicit, simulated provider failures."""
from io import BytesIO
import os
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import httpx
import pandas as pd
import pytest
from groq import APITimeoutError, RateLimitError

from src import analysis_service as service
from src import code_generator
from src.cache_store import get_cached, make_dataset_cache_key
from src.config import AnalysisUnavailable
from src.data_cleaner import clean_dataset
from src.data_loader import load_dataset
from src.local_analysis import local_analysis
from src.sandbox import run_code
from src.sqlite_logging import fetch_logs, log_interaction, path
from src.workspace import member, owner


@pytest.fixture(autouse=True)
def private_workspace(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("ENABLE_PLANNER", raising=False)
    token = owner.set(uuid4())
    try:
        yield
    finally:
        owner.reset(token)


def test_workflow_and_persistent_replay():
    contents = b"Product,Quantity,Price\nLaptop,2,50000\nMouse,5,500\nKeyboard,3,1000\n"
    service.upload_dataset_file("sales.csv", contents)
    def ask(question):
        return service.answer_question("sales.csv", question)

    assert ask("What is the total revenue?")["table"]["rows"] == [{"Revenue": 105500}]
    assert ask("Which product has the highest revenue?")["table"]["rows"] == [
        {"Product": "Laptop", "Revenue": 100000}
    ]
    chart = ask("Generate a bar chart.")
    assert chart["chart_data"]["data"][0] == {"name": "Laptop", "value": 100000}
    assert member("outputs", Path(chart["chart_url"]).name).read_bytes().startswith(b"\x89PNG")
    other = owner.set(uuid4())
    try:
        assert service.fetch_history()["count"] == 0
        assert service.list_datasets() == []
        assert service._chart_url(chart["chart_url"]) is None
        service.upload_dataset_file("sales.csv", b"Product,Quantity,Price\nMouse,1,5\n")
        assert ask("Total revenue")["table"]["rows"] == [{"Revenue": 5}]
        assert service.get_dataset_profile("sales.csv")["dimensions"]["rows"] == 1
    finally:
        owner.reset(other)
    replay = service.fetch_history()["logs"][0]
    for key in ("answer", "chart_url", "chart_data", "table", "analysis_plan"):
        assert replay[key] == chart[key]
    assert service.get_dataset_profile("sales.csv")["dimensions"]["rows"] == 3


def test_excel_questions_and_cleaned_copies():
    workbook = BytesIO()
    df = pd.DataFrame({"Department": ["IT", "HR", "IT", "Sales"],
                       "Salary": [50000, 40000, 60000, 45000]})
    df.to_excel(workbook, index=False)
    service.upload_dataset_file("staff.xlsx", workbook.getvalue())
    result = service.answer_question("staff.xlsx", "What is the average salary in IT?")
    assert result["table"]["rows"] == [{"Salary": 55000}]
    comparison = service.answer_question("staff.xlsx", "Show department-wise salary comparison.")
    assert comparison["chart_data"]["data"] == [
        {"name": "HR", "value": 40000}, {"name": "IT", "value": 55000}, {"name": "Sales", "value": 45000}
    ]
    assert local_analysis("Compare maximum salary by department", df) is None
    assert local_analysis("Which product has the highest revenue?", df.assign(Revenue=1)) is None
    cleaned = [service.clean_dataset_file("staff.xlsx", ["trim_whitespace"])["cleaned_dataset_id"]
               for _ in range(2)]
    assert len(set(cleaned)) == 2
    for copy in cleaned:
        assert service.get_dataset_details(copy)["record_count"] == 4
    assert member("data", "staff.xlsx").read_bytes() == workbook.getvalue()


def test_missing_values_and_safe_cleaning():
    service.upload_dataset_file("test.csv", b"Department,Salary\nIT,12\nHR,\nIT,18\n")
    summary = service.answer_question("test.csv", "Identify missing values.")
    assert summary["table"]["rows"][1] == {"Column": "Salary", "Missing": 1}
    copy = service.clean_dataset_file("test.csv", ["handle_missing"])["cleaned_dataset_id"]
    assert service.get_dataset_details(copy)["preview"]["rows"][1]["Salary"] == 15
    assert service.get_dataset_details("test.csv")["null_cells"] == 1
    with pytest.raises(ValueError, match="Unsupported cleaning"):
        service.clean_dataset_file("test.csv", ["unknown"])
    source = pd.DataFrame({"Amount": ["€1,200", "£3"], "Note": ["=1+1", "ok"],
                           "Date": ["unknown", "2024-03-01"]})
    cleaned = clean_dataset(source, "x" * 165 + ".xlsx", ["normalize_currencies", "fix_date_formats"])
    df = load_dataset(service.get_dataset_path(cleaned["cleaned_dataset_id"]))
    assert df.Amount.tolist() == [1200, 3]
    assert df.Note.iloc[0] == "=1+1"
    assert df.Date.iloc[0] == "unknown"


def test_snapshot_survives_same_size_replacement():
    service.upload_dataset_file("sales.csv", b"Sales\n1\n")
    target = member("data", "sales.csv")
    assert get_cached(make_dataset_cache_key(str(target)))["profile"]["dimensions"]["rows"] == 1
    old = target.stat()
    replacement = member("data", "replacement.csv")
    replacement.write_bytes(b"Sales\n9\n")
    os.utime(replacement, ns=(old.st_atime_ns, old.st_mtime_ns))
    os.replace(replacement, target)
    assert service.get_dataset_profile("sales.csv")["columns"]["Sales"]["stats"]["mean"] == 9


def test_history_size_and_file_lifetime():
    log_interaction("file", "question", None, "summary", None, "ok", "success", None, 0,
                    replay={"table": {"rows": ["x" * 70000]}, "analysis_plan": {"intent": "test"}})
    row = fetch_logs()[0]
    assert row["table"] is None
    assert row["analysis_plan"] == {"intent": "test"}
    path().rename(path().with_name("closed.db"))


def test_missing_provider_but_local_still_works():
    service.upload_dataset_file("q.csv", b"Quantity\n4\n8\n15\n")
    with pytest.raises(AnalysisUnavailable, match="GROQ_API_KEY"):
        service.answer_question("q.csv", "Find the median quantity")
    assert service.answer_question("q.csv", "Total quantity")["table"]["rows"] == [{"Quantity": 27}]


@pytest.mark.parametrize("timeout, expected_status, retry", [(True, 504, None), (False, 429, 17)])
def test_simulated_provider_errors_redacted(monkeypatch, timeout, expected_status, retry):
    provider = MagicMock()
    request = httpx.Request("POST", "https://example.invalid/")
    response = httpx.Response(429, request=request, headers={"retry-after": "17"})
    error = (APITimeoutError(request) if timeout
             else RateLimitError("sensitive provider detail", response=response, body=None))
    provider.chat.completions.create.side_effect = error
    monkeypatch.setattr(code_generator, "client", provider)
    service.upload_dataset_file("q.csv", b"Quantity\n4\n8\n15\n")
    with pytest.raises(AnalysisUnavailable) as failed:
        service.answer_question("q.csv", "Find the median quantity")
    assert failed.value.status_code == expected_status
    assert failed.value.retry_after == retry
    assert "sensitive provider detail" not in str(failed.value)
    assert "sensitive provider detail" not in str(service.fetch_history())
    provider.chat.completions.create.assert_called_once()


def test_sandbox_chart_uses_only_server_path():
    df = pd.DataFrame({"Name": ["A", "B"], "Units": [4, 5]})
    out = run_code("result = df\nplt.savefig('ignored.png')\nchart_path = 'ignored.png'", df)
    assert out["error"] is None
    assert not Path("ignored.png").exists()
    assert Path(out["chart_path"]).parent == member("outputs", "unused.png").parent
    assert run_code("result = 3", df)["error"]
    assert run_code("result = df[['Name', 'Name']]", df)["error"]
    with pytest.raises(ValueError, match="named options"):
        run_code("result = df['Name'].value_counts(False)", df)
