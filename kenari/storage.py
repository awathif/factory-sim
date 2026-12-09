"""Prepare project-relative runtime storage and import older local records once."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[1]


def runtime_path(variable, default, legacy, *, sqlite=False, root=ROOT):
    configured = root / os.getenv(variable, default)
    old = root / legacy
    default_path = root / default
    path = default_path if configured.resolve() == old.resolve() else configured
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.resolve() == default_path.resolve() and old.is_file() and not path.exists():
        temporary = path.with_name(path.name + '.migrating')
        try:
            if sqlite:
                with closing(sqlite3.connect(old.as_uri() + '?mode=ro', uri=True)) as source:
                    with closing(sqlite3.connect(temporary)) as target:
                        source.backup(target)
            else:
                temporary.write_bytes(old.read_bytes())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return path
