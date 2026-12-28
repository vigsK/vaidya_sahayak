"""The product is Vaidya Sahayak: no file may still carry the old name or the previous owner's, in its path or text."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OLD = re.compile(r"voice[ _-]?mitra|apoorv|(वॉइस|वॉयस|वाइस|वोइस) ?मित्र", re.IGNORECASE)
SKIP_DIRS = {"node_modules", ".venv", ".next"}


def project_files() -> list[str]:
    """What Git tracks or would add, so ignored files (.env, build output) are never read."""
    listed = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                            cwd=ROOT, capture_output=True, check=True).stdout.decode()
    this = Path(__file__).resolve().relative_to(ROOT).as_posix()
    return [name for name in listed.split("\0")
            if name and name != this and not name.startswith("docs/superpowers/")
            and Path(name).name != ".env" and not SKIP_DIRS & set(Path(name).parts) and (ROOT / name).is_file()]


def test_no_file_carries_the_old_name():
    files = project_files()
    assert "README.md" in files  # an empty listing must not pass

    found = []
    for name in files:
        data = (ROOT / name).read_bytes()
        text = "" if b"\0" in data else data.decode(errors="replace")
        if OLD.search(name) or OLD.search(text):
            found.append(name)

    assert not found, "Old name in:\n" + "\n".join(found)
