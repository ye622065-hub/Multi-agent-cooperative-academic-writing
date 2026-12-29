"""SQLite 持久层：项目、大纲、文献、正文、任务记录。"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from typing import Any

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    doc_type TEXT NOT NULL,
    title TEXT NOT NULL,
    material TEXT DEFAULT '',
    language TEXT DEFAULT '中文',
    degree TEXT DEFAULT '本科',
    words INTEGER DEFAULT 10000,
    want_chart INTEGER DEFAULT 1,
    school_template TEXT DEFAULT '',
    status TEXT DEFAULT 'draft',
    outline TEXT DEFAULT '[]',
    meta TEXT DEFAULT '{}',
    created_at REAL,
    updated_at REAL
);
CREATE TABLE IF NOT EXISTS references_ (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    title TEXT DEFAULT '',
    authors TEXT DEFAULT '',
    source TEXT DEFAULT '',
    year TEXT DEFAULT '',
    doi TEXT DEFAULT '',
    url TEXT DEFAULT '',
    abstract TEXT DEFAULT '',
    lang TEXT DEFAULT 'zh',
    kind TEXT DEFAULT '学术期刊',
    selected INTEGER DEFAULT 1,
    origin TEXT DEFAULT 'search',
    raw TEXT DEFAULT '{}',
    sort_key INTEGER,
    created_at REAL
);
CREATE INDEX IF NOT EXISTS idx_ref_project ON references_(project_id);
CREATE TABLE IF NOT EXISTS sections (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    idx INTEGER,
    level INTEGER DEFAULT 1,
    heading TEXT,
    target_words INTEGER DEFAULT 800,
    materials TEXT DEFAULT '[]',
    content TEXT DEFAULT '',
    status TEXT DEFAULT 'pending',
    updated_at REAL
);
CREATE INDEX IF NOT EXISTS idx_sec_project ON sections(project_id);
CREATE TABLE IF NOT EXISTS uploads (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    filename TEXT,
    stored TEXT,
    size INTEGER,
    created_at REAL
);
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    kind TEXT,
    status TEXT DEFAULT 'running',
    progress INTEGER DEFAULT 0,
    message TEXT DEFAULT '',
    result TEXT DEFAULT '{}',
    created_at REAL,
    updated_at REAL
);
CREATE TABLE IF NOT EXISTS activities (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    stage TEXT DEFAULT '',
    actor TEXT DEFAULT '',
    action TEXT DEFAULT '',
    detail TEXT DEFAULT '',
    payload TEXT DEFAULT '{}',
    created_at REAL
);
CREATE INDEX IF NOT EXISTS idx_act_project ON activities(project_id);
"""


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


@contextmanager
def db():
    c = _conn()
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init_db() -> None:
    with db() as c:
        c.executescript(SCHEMA)
        # 轻量迁移：旧库补列
        cols = {r[1] for r in c.execute("PRAGMA table_info(sections)").fetchall()}
        if "materials" not in cols:
            c.execute("ALTER TABLE sections ADD COLUMN materials TEXT DEFAULT '[]'")
        rcols = {r[1] for r in c.execute("PRAGMA table_info(references_)").fetchall()}
        if "sort_key" not in rcols:
            c.execute("ALTER TABLE references_ ADD COLUMN sort_key INTEGER")


def uid() -> str:
    return uuid.uuid4().hex[:16]


def now() -> float:
    return time.time()


# ---------- projects ----------
def create_project(data: dict) -> dict:
    pid = uid()
    t = now()
    row = {
        "id": pid,
        "doc_type": data.get("doc_type", "毕业初稿"),
        "title": data.get("title", "").strip(),
        "material": data.get("material", ""),
        "language": data.get("language", "中文"),
        "degree": data.get("degree", "本科"),
        "words": int(data.get("words", 10000)),
        "want_chart": int(bool(data.get("want_chart", True))),
        "school_template": data.get("school_template", ""),
        "status": "draft",
        "outline": "[]",
        "meta": json.dumps(data.get("meta", {}), ensure_ascii=False),
        "created_at": t,
        "updated_at": t,
    }
    with db() as c:
        c.execute(
            f"INSERT INTO projects ({','.join(row)}) VALUES ({','.join('?' * len(row))})",
            tuple(row.values()),
        )
    return get_project(pid)


def get_project(pid: str) -> dict | None:
    with db() as c:
        r = c.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    return _project_row(r) if r else None


def _project_row(r: sqlite3.Row) -> dict:
    d = dict(r)
    for k in ("outline", "meta"):
        try:
            d[k] = json.loads(d.get(k) or "[]")
        except Exception:
            d[k] = [] if k == "outline" else {}
    return d


def list_projects(limit: int = 50) -> list[dict]:
    with db() as c:
        rows = c.execute(
            "SELECT * FROM projects ORDER BY updated_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [_project_row(r) for r in rows]


def update_project(pid: str, patch: dict) -> dict | None:
    if not patch:
        return get_project(pid)
    fields, vals = [], []
    for k, v in patch.items():
        if k in ("outline", "meta") and not isinstance(v, str):
            v = json.dumps(v, ensure_ascii=False)
        fields.append(f"{k}=?")
        vals.append(v)
    fields.append("updated_at=?")
    vals.append(now())
    vals.append(pid)
    with db() as c:
        c.execute(f"UPDATE projects SET {','.join(fields)} WHERE id=?", tuple(vals))
    return get_project(pid)


def delete_project(pid: str) -> None:
    with db() as c:
        c.execute("DELETE FROM projects WHERE id=?", (pid,))
        c.execute("DELETE FROM references_ WHERE project_id=?", (pid,))
        c.execute("DELETE FROM sections WHERE project_id=?", (pid,))


# ---------- references ----------
def add_reference(pid: str, ref: dict) -> dict:
    rid = ref.get("id") or uid()
    with db() as c:
        c.execute(
            """INSERT OR REPLACE INTO references_
            (id,project_id,title,authors,source,year,doi,url,abstract,lang,kind,selected,origin,raw,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                rid,
                pid,
                ref.get("title", ""),
                ref.get("authors", ""),
                ref.get("source", ""),
                str(ref.get("year", "")),
                ref.get("doi", ""),
                ref.get("url", ""),
                ref.get("abstract", ""),
                ref.get("lang", "zh"),
                ref.get("kind", "学术期刊"),
                int(ref.get("selected", 1)),
                ref.get("origin", "search"),
                json.dumps(ref.get("raw", {}), ensure_ascii=False),
                now(),
            ),
        )
    return get_reference(rid)


def get_reference(rid: str) -> dict | None:
    with db() as c:
        r = c.execute("SELECT * FROM references_ WHERE id=?", (rid,)).fetchone()
    return dict(r) if r else None


def list_references(pid: str, selected_only: bool = False) -> list[dict]:
    """按 sort_key（若已设置）排序，使文后文献表与正文引用编号【n】一致。

    sort_key 为空时退回创建时间顺序，保持既有行为。
    """
    q = "SELECT * FROM references_ WHERE project_id=?"
    if selected_only:
        q += " AND selected=1"
    q += " ORDER BY COALESCE(sort_key, 9999) ASC, created_at ASC"
    with db() as c:
        rows = c.execute(q, (pid,)).fetchall()
    return [dict(r) for r in rows]


def set_reference_selected(rid: str, selected: bool) -> None:
    with db() as c:
        c.execute("UPDATE references_ SET selected=? WHERE id=?", (int(selected), rid))


def delete_reference(rid: str) -> None:
    with db() as c:
        c.execute("DELETE FROM references_ WHERE id=?", (rid,))


# ---------- sections ----------
def replace_sections(pid: str, outline: list[dict]) -> list[dict]:
    with db() as c:
        c.execute("DELETE FROM sections WHERE project_id=?", (pid,))
        for i, node in enumerate(outline):
            mats = node.get("materials")
            c.execute(
                """INSERT INTO sections
                (id,project_id,idx,level,heading,target_words,materials,content,status,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (
                    uid(),
                    pid,
                    i,
                    int(node.get("level", 1)),
                    node.get("heading", ""),
                    int(node.get("words", node.get("target_words", 800))),
                    json.dumps(mats if isinstance(mats, list) else [], ensure_ascii=False),
                    node.get("content", ""),
                    node.get("status", "pending"),
                    now(),
                ),
            )
    return list_sections(pid)


def list_sections(pid: str) -> list[dict]:
    with db() as c:
        rows = c.execute(
            "SELECT * FROM sections WHERE project_id=? ORDER BY idx ASC", (pid,)
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["materials"] = json.loads(d.get("materials") or "[]")
        except Exception:
            d["materials"] = []
        out.append(d)
    return out


def update_section(sid: str, patch: dict) -> None:
    if not patch:
        return
    fields = [f"{k}=?" for k in patch]
    vals = list(patch.values()) + [now(), sid]
    with db() as c:
        c.execute(
            f"UPDATE sections SET {','.join(fields)},updated_at=? WHERE id=?", tuple(vals)
        )


# ---------- jobs ----------
def create_job(pid: str, kind: str) -> dict:
    jid = uid()
    with db() as c:
        c.execute(
            "INSERT INTO jobs (id,project_id,kind,status,progress,message,result,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (jid, pid, kind, "running", 0, "排队中", "{}", now(), now()),
        )
    return get_job(jid)


def get_job(jid: str) -> dict | None:
    with db() as c:
        r = c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    if not r:
        return None
    d = dict(r)
    try:
        d["result"] = json.loads(d["result"] or "{}")
    except Exception:
        d["result"] = {}
    return d


def update_job(jid: str, **patch) -> None:
    if "result" in patch and not isinstance(patch["result"], str):
        patch["result"] = json.dumps(patch["result"], ensure_ascii=False)
    fields = [f"{k}=?" for k in patch]
    vals = list(patch.values()) + [now(), jid]
    with db() as c:
        c.execute(
            f"UPDATE jobs SET {','.join(fields)},updated_at=? WHERE id=?", tuple(vals)
        )


# ---------- activities ----------
def log_activity(pid: str, stage: str, actor: str, action: str,
                 detail: str = "", payload: dict | None = None) -> dict:
    """记录一次代理动作，供界面实时展示「谁在干什么」。"""
    i = uid()
    with db() as c:
        c.execute(
            "INSERT INTO activities (id,project_id,stage,actor,action,detail,payload,created_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (i, pid, stage, actor, action, detail,
             json.dumps(payload or {}, ensure_ascii=False), now()),
        )
    return {"id": i, "stage": stage, "actor": actor, "action": action,
            "detail": detail, "created_at": now()}


def list_activities(pid: str, limit: int = 200) -> list[dict]:
    with db() as c:
        rows = c.execute(
            "SELECT * FROM activities WHERE project_id=? ORDER BY created_at ASC LIMIT ?",
            (pid, limit),
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["payload"] = json.loads(d.get("payload") or "{}")
        except Exception:
            d["payload"] = {}
        out.append(d)
    return out


# ---------- uploads ----------
def add_upload(pid: str, filename: str, stored: str, size: int) -> dict:
    with db() as c:
        c.execute(
            "INSERT INTO uploads (id,project_id,filename,stored,size,created_at) VALUES (?,?,?,?,?,?)",
            (i, pid, filename, stored, size, now()),
        )
    return {"id": i, "filename": filename, "stored": stored, "size": size}


def list_uploads(pid: str) -> list[dict]:
    with db() as c:
        rows = c.execute(
            "SELECT * FROM uploads WHERE project_id=? ORDER BY created_at ASC", (pid,)
        ).fetchall()
    return [dict(r) for r in rows]
