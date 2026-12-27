"""Deterministic multi-format document readers for code-indexer/lexer."""

from __future__ import annotations

import csv
import html.parser
import io
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path


class _HTMLTextExtractor(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._chunks: list[str] = []
        self._skip = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style", "noscript"}:
            self._skip = True

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript"}:
            self._skip = False
        elif tag.lower() in {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip and data.strip():
            self._chunks.append(data.strip() + " ")

    def get_text(self) -> str:
        return "".join(self._chunks).strip()


def read_pdf(path: Path) -> str:
    """Extract text from PDF using pdftotext."""
    res = subprocess.run(
        ["pdftotext", "-layout", str(path), "-"],
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout


def read_docx(path: Path) -> str:
    """Extract text from .docx using stdlib zipfile + ElementTree."""
    with zipfile.ZipFile(path) as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    paragraphs: list[str] = []
    for p in root.iter():
        if p.tag.endswith("}p"):
            texts = [t.text for t in p.iter() if t.tag.endswith("}t") and t.text]
            if texts:
                paragraphs.append("".join(texts))
    return "\n".join(paragraphs)


def read_odt(path: Path) -> str:
    """Extract text from .odt using stdlib zipfile + ElementTree."""
    with zipfile.ZipFile(path) as zf:
        xml_bytes = zf.read("content.xml")
    root = ET.fromstring(xml_bytes)
    lines: list[str] = []
    for elem in root.iter():
        if elem.tag.endswith("}p") or elem.tag.endswith("}h"):
            text = "".join(elem.itertext()).strip()
            if text:
                lines.append(text)
    return "\n".join(lines)


def read_xlsx(path: Path) -> str:
    """Extract text from .xlsx using stdlib zipfile + ElementTree."""
    with zipfile.ZipFile(path) as zf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.iter():
                if si.tag.endswith("}si"):
                    shared_strings.append("".join(si.itertext()))

        rows_out: list[str] = []
        sheet_names = sorted(
            n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
        )
        for sname in sheet_names:
            s_root = ET.fromstring(zf.read(sname))
            for row in s_root.iter():
                if row.tag.endswith("}row"):
                    vals: list[str] = []
                    for c in row:
                        if c.tag.endswith("}c"):
                            t = c.attrib.get("t")
                            v_elem = next((ch for ch in c if ch.tag.endswith("}v")), None)
                            if v_elem is not None and v_elem.text is not None:
                                if t == "s":
                                    idx = int(v_elem.text)
                                    vals.append(shared_strings[idx] if idx < len(shared_strings) else v_elem.text)
                                else:
                                    vals.append(v_elem.text)
                    if vals:
                        rows_out.append(" | ".join(vals))
    return "\n".join(rows_out)


def read_html(path: Path) -> str:
    parser = _HTMLTextExtractor()
    parser.feed(path.read_text(encoding="utf-8", errors="replace"))
    return parser.get_text()


def read_xml(path: Path) -> str:
    root = ET.fromstring(path.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(t.strip() for t in root.itertext() if t.strip())


def read_csv(path: Path) -> str:
    buf = io.StringIO()
    with path.open("r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.reader(f)
        for row in reader:
            if any(cell.strip() for cell in row):
                buf.write(" | ".join(cell.strip() for cell in row) + "\n")
    return buf.getvalue()


def read_document(path: str | Path) -> str:
    """Read any supported text/document file into plain text."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".pdf":
        return read_pdf(p)
    if ext == ".docx":
        return read_docx(p)
    if ext == ".odt":
        return read_odt(p)
    if ext in {".xlsx", ".xls"}:
        return read_xlsx(p)
    if ext in {".html", ".htm"}:
        return read_html(p)
    if ext == ".xml":
        return read_xml(p)
    if ext == ".csv":
        return read_csv(p)
    return p.read_text(encoding="utf-8", errors="replace")
