"""Local setup, start and stop. Only operate on processes created by this checkout."""
import errno
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent
FRONT = ROOT / "frontend"
STATE = ROOT / ".runtime"
APP = "http://127.0.0.1:5173"
PYTHON = sys.executable


def frontend_environment():
    env = os.environ.copy()
    for key in ("DATABASE_URL", "DIRECT_DATABASE_URL", "GROQ_API_KEY", "JWT_SECRET_KEY",
                "PGPASSWORD", "PGPASSFILE"):
        env.pop(key, None)
    return env


def require_tools():
    if sys.version_info < (3, 10):
        raise SystemExit("Install Python 3.12 and recreate .venv.")
    if not shutil.which("node") or not shutil.which("npm.cmd" if os.name == "nt" else "npm"):
        raise SystemExit("Install Node 22.12+ with npm. Reopen the terminal.")
    ver = subprocess.check_output(["node", "-p", "process.versions.node"], text=True)
    if tuple(map(int, ver.strip().split(".")[:2])) < (22, 12):
        raise SystemExit("Use Node 22.12 or later.")
    for folder in ("data", "logs", "outputs", ".runtime"):
        (ROOT / folder).mkdir(exist_ok=True)


def prepare_environment():
    import secrets
    env = ROOT / ".env"
    if not env.exists():
        template = (ROOT / ".env.example").read_text(encoding="utf8")
        with open(env, "x", encoding="utf8",
                  opener=lambda path, flags: os.open(path, flags, 0o600)) as file:
            file.write(template.replace("JWT_SECRET_KEY=\n", "JWT_SECRET_KEY=" + secrets.token_hex(32) + "\n"))
        print("Created .env with a private signing key. Configure DATABASE_URL in the backend .env.")


def setup():
    require_tools()
    prepare_environment()
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    for command, folder in (([PYTHON, "-m", "pip", "install", "-r", "requirements-dev.txt"], ROOT),
                            ([PYTHON, "-m", "pip", "check"], ROOT),
                            ([npm, "ci", "--no-audit", "--no-fund"], FRONT)):
        if subprocess.call(command, cwd=folder, env=frontend_environment()):
            raise SystemExit("Dependency installation or validation failed. Check network and installed versions.")
    validate()


def validate():
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", interpolate=False)
    if not os.getenv("DATABASE_URL", "").strip():
        raise SystemExit("Set DATABASE_URL in .env for your test branch. See DATABASE_SETUP.md.")
    if not os.getenv("GROQ_API_KEY"):
        print("Groq is disabled. Only local analytics will be available.")
    if os.getenv("VITE_API_BASE_URL") or any(
        path.is_file() and "VITE_API_BASE_URL" in path.read_text(encoding="utf8")
        for path in FRONT.glob(".env*") if path.name != ".env.example"
    ):
        print("Check the OS environment and frontend/.env files. Leave VITE_API_BASE_URL blank for the local proxy.")
    from check_db import main
    if main():
        raise SystemExit("Database checks failed. Follow DATABASE_SETUP.md. No migrations were executed.")
    try:
        from src.services.auth import get_secret_key
        get_secret_key()
    except Exception:
        raise SystemExit("Check JWT_SECRET_KEY and Python dependencies. Run setup.bat.") from None
    print("Configuration and schema checks passed.")


def services():
    return {
        "backend": ([PYTHON, "-m", "uvicorn", "api:app", "--host", "127.0.0.1", "--port", "8000",
                     "--no-access-log", "--no-proxy-headers"], ROOT, "http://127.0.0.1:8000/api/ready"),
        "frontend": ([shutil.which("node"), str(FRONT / "node_modules" / "vite" / "bin" / "vite.js"),
                      "--host", "127.0.0.1", "--port", "5173", "--strictPort"], FRONT, APP + "/api/ready"),
    }


def stop(started=None):
    import psutil
    skipped = []
    for label in ("frontend", "backend"):
        if started is not None and label not in started:
            continue
        file = STATE / (label + ".json")
        if not file.exists():
            continue
        try:
            info = json.loads(file.read_text(encoding="utf8"))
            if started is not None and info != started[label]:
                continue
            proc = psutil.Process(info["pid"])
            command, folder, _ = services()[label]
            if proc.create_time() != info["created"]:
                # A reused PID means our original service has already exited.
                file.unlink()
                print("Cleared stale record for", label)
                continue
            if (info["args"] != command or proc.cmdline() != command
                    or Path(proc.cwd()).resolve() != folder):
                skipped.append(label)
                continue
            targets = proc.children(recursive=True) + [proc]
            for item in reversed(targets):
                try:
                    item.terminate()
                except psutil.NoSuchProcess:
                    pass
            _, alive = psutil.wait_procs(targets, timeout=6)
            if alive:
                skipped.append(label)
                continue
        except psutil.NoSuchProcess:
            pass
        except (KeyError, OSError, TypeError, ValueError, psutil.Error):
            skipped.append(label)
            continue
        file.unlink(missing_ok=True)
        print("Stopped", label)
    if skipped:
        raise SystemExit("Could not safely stop " + ", ".join(skipped) + ". Inspect .runtime locally.")
    if started is None:
        print("No recorded project services remain.")


def start():
    import psutil
    require_tools()
    validate()
    if os.getenv("COOKIE_SECURE", "true").lower() != "false":
        raise SystemExit("Use COOKIE_SECURE=false only for local HTTP, or run through HTTPS.")
    for port in (5173, 8000):
        with socket.socket() as probe:
            probe.settimeout(5)
            # A closed connection can linger in TIME_WAIT. Only a listener is busy.
            status = probe.connect_ex(("127.0.0.1", port))
            if status == 0:
                raise SystemExit(f"Port {port} is busy. Use stop.bat for this project or free the port.")
            if status != errno.ECONNREFUSED and status != getattr(errno, "WSAECONNREFUSED", None):
                raise SystemExit(f"Cannot check loopback port {port} (socket error {status}). Check local network access.")
    vite = FRONT / "node_modules" / "vite" / "bin" / "vite.js"
    if not vite.is_file():
        raise SystemExit("Run setup.bat first.")
    if any((STATE / (name + ".json")).exists() for name in services()):
        raise SystemExit("Run stop.bat to clear previous launch records first.")
    # Never send local readiness probes through an inherited HTTP proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    started = {}
    try:
        for name, (command, cwd, check) in services().items():
            print("Starting", name, flush=True)
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            child_env = frontend_environment() if name == "frontend" else os.environ.copy()
            with (STATE / (name + ".log")).open("ab") as out:
                child = subprocess.Popen(command, cwd=cwd, env=child_env, stdin=subprocess.DEVNULL,
                                         stdout=out, stderr=out, creationflags=flags)
            try:
                proc = psutil.Process(child.pid)
                record = dict(pid=child.pid, created=proc.create_time(), args=command)
                with (STATE / (name + ".json")).open("x", encoding="utf8") as stream:
                    json.dump(record, stream)
                started[name] = record
            except (Exception, KeyboardInterrupt):
                child.terminate()
                raise
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                if child.poll() is not None:
                    raise RuntimeError(name)
                try:
                    with opener.open(check, timeout=3) as result:
                        if json.load(result).get("status") == "ready":
                            break
                except (OSError, ValueError):
                    pass
                time.sleep(1)
            else:
                raise RuntimeError(name)
        print(f"Ready at {APP} - use stop.bat when finished.")
        if not os.getenv("QA_NO_BROWSER"):
            webbrowser.open(APP)
    except (Exception, KeyboardInterrupt):
        stop(started)
        raise SystemExit("Startup failed. Inspect local .runtime logs. Do not share raw logs.") from None


if __name__ == "__main__":
    os.chdir(ROOT)
    try:
        {"setup": setup, "start": start, "stop": stop}[sys.argv[1]]()
    except ImportError:
        raise SystemExit("Python dependencies are missing or incompatible. Run setup.bat.") from None
    except (OSError, subprocess.CalledProcessError):
        raise SystemExit("A local command or file failed. Check Python, Node, npm and project folder permissions.") from None
