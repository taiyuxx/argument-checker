# SPDX-License-Identifier: Zlib
"""One local database. Atomic compare-and-swap protects concurrent UI and MCP sessions."""

import hashlib
import json
import os
import re
import sqlite3
import tempfile
import time
from contextlib import closing, contextmanager
from pathlib import Path

from .formal_logic import require
from .formal_seal import digest


def home():
    p = Path(os.environ.get("FLP_HOME") or Path.home() / ".formal-logic-proof").expanduser()
    p.mkdir(mode=0o700, parents=True, exist_ok=True)
    return p.resolve()


def report_root():
    folder = home() / "reports"
    folder.mkdir(mode=0o700, exist_ok=True)
    require(folder.resolve().parent == home(), "Unexpected reports folder")
    return folder


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".flp-", delete=False) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


@contextmanager
def connect():
    with closing(sqlite3.connect(home() / "cases.sqlite3", timeout=6)) as db:
        db.row_factory = sqlite3.Row
        db.execute(
            "CREATE TABLE IF NOT EXISTS cases (id TEXT PRIMARY KEY,title TEXT,rev INTEGER,stage TEXT,edited INTEGER,body TEXT,checksum TEXT)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS holdings (hash TEXT PRIMARY KEY,url TEXT,title TEXT,added INTEGER,body BLOB,kind TEXT)"
        )
        with db:
            yield db


def load(id):
    require(isinstance(id, str) and re.fullmatch(r"[a-f0-9]{24}", id or ""), "Invalid case ID")
    with connect() as db:
        row = db.execute("SELECT body,checksum FROM cases WHERE id=?", (id,)).fetchone()
    require(row is not None, "Unknown case")
    s = json.loads(row["body"])
    require(s.get("id") == id and digest(s) == row["checksum"], "Local case changed; check your backup")
    return s


def write(s):
    before = s["rev"]
    s["rev"] = before + 1
    content = json.dumps(s, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    require(len(content.encode("utf8")) <= 24 * 1024 * 1024, "Case size limit; use shorter excerpts")
    vals = (
        s["topic"],
        s["rev"],
        s["phase"],
        int(time.time_ns() // 1000000),
        content,
        digest(s),
        s["id"],
    )
    with connect() as db:
        if before == 0:
            db.execute(
                "INSERT INTO cases(title,rev,stage,edited,body,checksum,id) VALUES(?,?,?,?,?,?,?)", vals
            )
        else:
            q = db.execute(
                "UPDATE cases SET title=?,rev=?,stage=?,edited=?,body=?,checksum=? WHERE id=? and rev=?",
                vals + (before,),
            )
            require(q.rowcount == 1, "Stale revision. Reload the case before making changes.")
    return s


def recent(limit=60):
    with connect() as db:
        return [
            dict(r)
            for r in db.execute(
                "SELECT id,title,rev,stage,edited FROM cases ORDER BY edited DESC LIMIT ?",
                (max(1, min(250, int(limit))),),
            )
        ]


def put_original(raw, url, title, kind):
    h = hashlib.sha256(raw).hexdigest()
    with connect() as db:
        db.execute(
            "INSERT OR IGNORE INTO holdings VALUES(?,?,?,?,?,?)",
            (h, url, title, int(time.time()), raw, kind),
        )
    return h


def original(h):
    with connect() as db:
        v = db.execute("SELECT * FROM holdings WHERE hash=?", (h,)).fetchone()
    require(v and hashlib.sha256(v["body"]).hexdigest() == h, "Original is unavailable or has changed")
    return dict(v)


def find(query=""):
    query = str(query).strip().lower()
    with connect() as db:
        rows = db.execute(
            "SELECT hash,title,url,added,length(body) AS bytes,kind FROM holdings WHERE instr(lower(title),?) OR instr(lower(url),?) OR hash=? ORDER BY added DESC LIMIT 40",
            (query, query, query),
        ).fetchall()
        return [dict(x) for x in rows]


def safe_name(s):
    title = (
        re.sub(r'[\x00-\x1f<>:"/\\|?*\u202a-\u202e]', "_", s["topic"]).strip(" .")[:64]
        or "Investigation"
    )
    return title + "-" + s["id"][:8] + "-r" + str(s["rev"])
