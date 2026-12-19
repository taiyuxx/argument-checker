# SPDX-License-Identifier: Zlib
"""Read only a file supplied by the user or the exact bytes of a prior local import."""

import base64
import json
import os
import subprocess
import sys
from io import BytesIO
from pathlib import Path

from . import store
from .formal_logic import desc, require

LIM = 24 * 1024 * 1024


def pdf_page(raw, start, end):
    require(raw.startswith(b"%PDF-") and b"%%EOF" in raw[-8192:], "Not a complete PDF")
    require(1 <= start <= end <= start + 11, "Read at most twelve consecutive pages")
    run = Path(__file__).with_name("pdf_worker.py")
    proc = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", str(run), str(start), str(end)],
        input=raw,
        capture_output=True,
        timeout=28,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    require(
        proc.returncode == 0, "PDF text unavailable. Try another range or an accessible text edition."
    )
    return json.loads(proc.stdout)


def worker(start, end):
    if os.name == "posix" and sys.platform.startswith("linux"):
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (900 << 20, 900 << 20))
        resource.setrlimit(resource.RLIMIT_CPU, (22, 23))
    from pypdf import PdfReader

    raw = sys.stdin.buffer.read(LIM + 1)
    require(len(raw) <= LIM, "File too large")
    pdf = PdfReader(BytesIO(raw), strict=False)
    require(not pdf.is_encrypted, "Encrypted PDF")
    n = len(pdf.pages)
    require(1 <= start <= end <= start + 11 and start <= n, "Bad range")
    title = " ".join(str(pdf.metadata.title or "").split())[:480] if pdf.metadata else ""
    pages = []
    for page in range(start, min(n, end) + 1):
        v = pdf.pages[page - 1].extract_text() or ""
        require(len(v) <= 120000, "Unusually large page")
        pages.append((page, v.strip()))
    print(json.dumps(dict(title=title, pages=pages, total=n), ensure_ascii=True))


def extract(item):
    require(
        isinstance(item, dict)
        and set(item) <= {"title", "data", "hash", "start", "end"}
        and bool(item.get("data")) != bool(item.get("hash")),
        "Choose one local document or an existing import.",
    )
    h = item.get("hash")
    if h:
        require(isinstance(h, str) and len(h) == 64, "Invalid local document ID")
        record = store.original(h)
        raw, kind, name = record["body"], record["kind"], record["title"]
        require(kind in ("pdf", "txt"), "Only PDF and UTF-8 text are supported")
    else:
        require(isinstance(item["data"], str), "Expected file contents")
        raw = base64.b64decode(item["data"], validate=True)
        require(0 < len(raw) <= LIM, "Import limit is 24 MiB")
        kind = "pdf" if raw.startswith(b"%PDF-") else "txt"
        name = desc(item.get("title", "Local document"), "name", 300)
        if kind == "txt":
            require(
                b"\x00" not in raw and len(raw) <= 2 * 1024 * 1024,
                "Select a PDF or UTF-8 text up to 2 MiB",
            )
    start = int(item.get("start") or 1)
    require(start >= 1, "Start from page or line 1")
    if kind == "pdf":
        end = int(item.get("end") or start)
        result = pdf_page(raw, start, end)
        rows, total = result["pages"], result["total"]
        name = result["title"] or name
        require(any(v.strip() for k, v in rows), "The selected PDF pages have no readable text.")
        end = min(end, total)
        level = f"PDF 第{start}至第{end}页 / {total}"
        passage = "\n".join(f"第{k}页\n{v}" for k, v in rows)
    else:
        parts = raw.decode("utf-8-sig").splitlines()
        total = len(parts)
        end = min(int(item.get("end") or (start + 19)), total)
        require(start <= end <= start + 149, "Select 1–150 lines")
        level = f"文本 第{start}至第{end}行 / {total}"
        passage = "\n".join(parts[start - 1 : end])
    require(0 < len(passage.strip()) <= 78000, "Select a shorter, non-empty range")
    return dict(
        title=name[:480],
        level=level,
        text=passage,
        raw_hash=h or store.put_original(raw, "", name, kind),
        format=kind,
        total=total,
        start=start,
        end=end,
        bytes=len(raw),
    )
