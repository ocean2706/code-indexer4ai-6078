"""Fedora RPM man-page discovery and plain-text rendering."""

import os
import re
import subprocess

MAN_RE = re.compile(r"^/usr/share/man/man([0-9][^/]*)/([^/]+?)\.([0-9][^./]*)(?:\.gz|\.xz|\.bz2)?$")


def list_rpm_man_pages() -> list[tuple[str, str, str, str]]:
    """Return (package, section, name, path) for all man pages in installed RPMs."""
    out = subprocess.check_output(
        ["rpm", "-qa", "--qf", "[%{=NAME}\\t%{FILENAMES}\\n]"],
        text=True,
        errors="replace",
    )
    pages, seen = [], set()
    for line in out.splitlines():
        if "\t" not in line:
            continue
        pkg, path = line.split("\t", 1)
        m = MAN_RE.match(path)
        if m and path not in seen and os.path.exists(path):
            seen.add(path)
            sec, name, _ = m.groups()
            pages.append((pkg, sec, name, path))
    return pages


def render_man_page(path: str) -> str:
    env = {**os.environ, "MANWIDTH": "100", "LANG": "C.UTF-8", "MAN_KEEP_FORMATTING": "0"}
    p = subprocess.run(["man", "-l", path], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, timeout=10)
    if p.returncode != 0 or not p.stdout:
        return ""
    col = subprocess.run(["col", "-b"], input=p.stdout, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5)
    return col.stdout.decode("utf-8", errors="replace")
