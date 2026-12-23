"""Request-local storage. Root-level files are legacy CLI data only."""
from contextvars import ContextVar
from pathlib import Path
from uuid import UUID

owner = ContextVar("owner", default=None)


def directory(base):
    root = Path(base).resolve()
    uid = owner.get()
    if uid is None:
        return root
    target = root / "accounts" / UUID(str(uid)).hex
    if target.resolve() != target:
        raise ValueError("Invalid workspace")
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    return target


def member(base, filename):
    parent = directory(base)
    path = parent / filename
    if path.parent != parent or path.resolve() != path or path.is_symlink():
        raise ValueError("Invalid workspace file")
    return path
