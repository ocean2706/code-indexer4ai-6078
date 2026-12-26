"""Build-system metadata extractor (Autoconf, Maven, Gradle, Cargo, CMake, Meson)."""

import re
from pathlib import Path

BUILD_FILENAMES = {
    "configure.ac": "autoconf",
    "configure.in": "autoconf",
    "Makefile.am": "automake",
    "Makefile": "make",
    "pom.xml": "maven",
    "build.gradle": "gradle",
    "build.gradle.kts": "gradle",
    "Cargo.toml": "cargo",
    "CMakeLists.txt": "cmake",
    "meson.build": "meson",
}


def extract_build_file(base_root: Path, file_path: Path) -> list[tuple[str, str, str, str]]:
    """Return list of (rel_path, tool, kind, name) rows."""
    tool = BUILD_FILENAMES.get(file_path.name)
    if not tool:
        return []
    rel = str(file_path.relative_to(base_root))
    text = file_path.read_text(encoding="utf-8", errors="replace")
    rows: list[tuple[str, str, str, str]] = []

    if tool == "autoconf":
        for m in re.finditer(r"PKG_CHECK_MODULES\(\s*\[?[^\],]+,\s*\[?([^\]\)]+)", text):
            rows.append((rel, tool, "pkg_config", m.group(1).strip()[:120]))
        for m in re.finditer(r"AC_CHECK_LIB\(\s*\[?([^,\]]+)", text):
            rows.append((rel, tool, "lib", m.group(1).strip()))
    elif tool == "maven":
        for m in re.finditer(r"<artifactId>([^<]+)</artifactId>", text):
            rows.append((rel, tool, "artifact", m.group(1).strip()))
        for m in re.finditer(r"<module>([^<]+)</module>", text):
            rows.append((rel, tool, "module", m.group(1).strip()))
    elif tool == "cargo":
        for m in re.finditer(r"(?m)^([A-Za-z0-9_-]+)\s*=", text):
            rows.append((rel, tool, "key_or_dep", m.group(1).strip()))
    elif tool == "cmake":
        for m in re.finditer(r"(?:find_package|add_executable|add_library)\(\s*([^\s\)]+)", text):
            rows.append((rel, tool, "target_or_pkg", m.group(1).strip()))
    elif tool == "gradle":
        for m in re.finditer(r"(?:implementation|api|compileOnly)\s*\(?['\"]([^'\"]+)['\"]", text):
            rows.append((rel, tool, "dep", m.group(1).strip()))
    elif tool == "meson":
        for m in re.finditer(r"dependency\(\s*['\"]([^'\"]+)['\"]", text):
            rows.append((rel, tool, "dep", m.group(1).strip()))

    return rows
