"""Build-system metadata extractor (Autoconf, Maven, Gradle, Cargo, CMake, Meson, AOSP, Mozilla, Kernel, BSD, Bazel, Nix, Python, Node, Go)."""

import json
import re
from pathlib import Path

BUILD_FILENAMES = {
    "configure.ac": "autoconf",
    "configure.in": "autoconf",
    "Makefile.am": "automake",
    "Makefile": "make",
    "BSDmakefile": "bsdmake",
    "Kbuild": "kbuild",
    "Kconfig": "kconfig",
    "pom.xml": "maven",
    "build.xml": "ant",
    "ivy.xml": "ivy",
    "build.gradle": "gradle",
    "build.gradle.kts": "gradle",
    "Cargo.toml": "cargo",
    "CMakeLists.txt": "cmake",
    "meson.build": "meson",
    "Android.bp": "soong",
    "Android.mk": "ndk_make",
    "moz.build": "mozbuild",
    "moz.configure": "mozconfigure",
    "BUILD": "bazel",
    "BUILD.bazel": "bazel",
    "WORKSPACE": "bazel",
    "build.ninja": "ninja",
    "SConstruct": "scons",
    "flake.nix": "nix",
    "default.nix": "nix",
    "pyproject.toml": "python",
    "setup.py": "python",
    "requirements.txt": "python_reqs",
    "Pipfile": "python",
    "package.json": "npm",
    "pnpm-workspace.yaml": "pnpm",
    "turbo.json": "turborepo",
    "next.config.js": "nextjs",
    "next.config.mjs": "nextjs",
    "next.config.ts": "nextjs",
    "vite.config.js": "vite",
    "vite.config.ts": "vite",
    "webpack.config.js": "webpack",
    "tsconfig.json": "typescript",
    "go.mod": "gomod",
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
    elif tool == "ant":
        for m in re.finditer(r"<target\s+[^>]*name=[\"']([^\"']+)[\"']", text):
            rows.append((rel, tool, "target", m.group(1).strip()))
        for m in re.finditer(r"<taskdef\s+[^>]*name=[\"']([^\"']+)[\"']", text):
            rows.append((rel, tool, "taskdef", m.group(1).strip()))
    elif tool == "ivy":
        for m in re.finditer(r"<dependency\s+[^>]*name=[\"']([^\"']+)[\"']", text):
            rows.append((rel, tool, "dep", m.group(1).strip()))
    elif tool in ("cargo", "python"):
        for m in re.finditer(r"(?m)^([A-Za-z0-9_-]+)\s*=", text):
            rows.append((rel, tool, "key_or_dep", m.group(1).strip()))
    elif tool == "python_reqs":
        for line in text.splitlines():
            line = line.split("#", 1)[0].strip()
            if line and not line.startswith("-"):
                pkg = re.split(r"[=<>!~\[\s]", line, 1)[0].strip()
                if pkg:
                    rows.append((rel, tool, "dep", pkg))
    elif tool == "cmake":
        for m in re.finditer(r"(?:find_package|add_executable|add_library)\(\s*([^\s\)]+)", text):
            rows.append((rel, tool, "target_or_pkg", m.group(1).strip()))
    elif tool == "gradle":
        for m in re.finditer(r"(?:implementation|api|compileOnly)\s*\(?['\"]([^'\"]+)['\"]", text):
            rows.append((rel, tool, "dep", m.group(1).strip()))
    elif tool == "meson":
        for m in re.finditer(r"dependency\(\s*['\"]([^'\"]+)['\"]", text):
            rows.append((rel, tool, "dep", m.group(1).strip()))
    elif tool == "soong":
        for m in re.finditer(r"name:\s*\"([^\"]+)\"", text):
            rows.append((rel, tool, "module", m.group(1).strip()))
    elif tool == "kconfig":
        for m in re.finditer(r"(?m)^(?:menu)?config\s+([A-Za-z0-9_]+)", text):
            rows.append((rel, tool, "config", m.group(1).strip()))
    elif tool == "bazel":
        for m in re.finditer(r"name\s*=\s*\"([^\"]+)\"", text):
            rows.append((rel, tool, "target", m.group(1).strip()))
    elif tool == "gomod":
        for m in re.finditer(r"(?m)^\s*([a-zA-Z0-9.\-_/]+)\s+v[0-9]", text):
            rows.append((rel, tool, "dep", m.group(1).strip()))
    elif tool == "npm":
        try:
            pkg = json.loads(text)
            for section in ("dependencies", "devDependencies", "peerDependencies"):
                for dep in (pkg.get(section) or {}):
                    rows.append((rel, tool, section, dep))
            for script in (pkg.get("scripts") or {}):
                rows.append((rel, tool, "script", script))
        except Exception:
            pass

    return rows
