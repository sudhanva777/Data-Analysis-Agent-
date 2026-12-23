"""Exercise the real local process guard without starting a database or binding ports."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

from dotenv import dotenv_values
import psutil
import pytest

import launcher


def test_private_environment_is_created_once(tmp_path, monkeypatch, capsys):
    shutil.copyfile(launcher.ROOT / ".env.example", tmp_path / ".env.example")
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    launcher.prepare_environment()
    env = tmp_path / ".env"
    key = dotenv_values(env, interpolate=False)["JWT_SECRET_KEY"]
    assert len(key) >= 32
    assert key not in capsys.readouterr().out
    with env.open("a", encoding="utf8") as f:
        f.write("\n# local settings\n")
    launcher.prepare_environment()
    assert env.read_text(encoding="utf8").endswith("# local settings\n")


def test_frontend_does_not_inherit_backend_secrets(monkeypatch):
    names = {"JWT_SECRET_KEY", "GROQ_API_KEY", "DATABASE_URL", "DIRECT_DATABASE_URL", "PGPASSWORD"}
    for name in names:
        monkeypatch.setenv(name, "placeholder")
    assert not names.intersection(launcher.frontend_environment())


def test_stop_validates_identity_before_termination(tmp_path, monkeypatch):
    folder = tmp_path / "path with spaces"
    folder.mkdir()
    monkeypatch.setattr(launcher, "STATE", folder)
    state = folder / "backend.json"
    command = [sys.executable, "-c", "import time; time.sleep(60)"]
    with subprocess.Popen(command, cwd=folder) as child:
        try:
            process = psutil.Process(child.pid)
            record = dict(pid=child.pid, created=process.create_time(), args=process.cmdline())
            state.write_text(json.dumps(record), encoding="utf8")
            # Even a valid PID, creation time and matching process arguments in a
            # foreign record cannot authorize terminating a different command.
            with pytest.raises(SystemExit, match="Could not safely stop"):
                launcher.stop()
            assert child.poll() is None
            monkeypatch.setattr(launcher, "services", lambda: {"backend": (record["args"], Path(folder), None)})
            launcher.stop()
            assert child.poll() is not None
            assert not state.exists()
        finally:
            if child.poll() is None:
                child.terminate()
