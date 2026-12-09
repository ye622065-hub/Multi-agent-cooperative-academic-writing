"""上传文件解析：从 docx / doc / txt 中抽取正文与要点，用于"AI 投喂"。"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path


def _clean(t: str) -> str:
    t = re.sub(r"[ \t\u3000]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def read_docx(path: str | Path) -> str:
    from docx import Document

    doc = Document(str(path))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for t in doc.tables:
        for row in t.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return _clean("\n".join(parts))


def read_doc_legacy(path: str | Path) -> str:
    """老式 .doc：优先用 Word COM（Windows），失败则退回二进制粗提。"""
    p = Path(path)
    try:
        import win32com.client  # type: ignore

        word = win32com.client.Dispatch("Word.Application")
        word.Visible = False
        d = word.Documents.Open(str(p.resolve()))
        txt = d.Content.Text
        d.Close(False)
        word.Quit()
        return _clean(txt)
    except Exception:
        pass
    try:
        raw = p.read_bytes()
        # 粗提取 UTF-16LE 可读片段
        try:
            txt = raw.decode("utf-16-le", errors="ignore")
        except Exception:
            txt = raw.decode("gbk", errors="ignore")
        chunks = re.findall(r"[\u4e00-\u9fa5A-Za-z0-9，。；：、（）()《》%\.\-]{12,}", txt)
        return _clean("\n".join(chunks[:400]))
    except Exception:
        return ""


def read_any(path: str | Path) -> str:
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".docx":
        return read_docx(p)
    if suffix == ".doc":
        return read_doc_legacy(p)
    if suffix in (".txt", ".md"):
        for enc in ("utf-8", "gbk", "utf-16"):
            try:
                return _clean(p.read_text(enc))
            except Exception:
                continue
    if suffix in (".pdf",):
        try:
            import pypdf  # type: ignore

            r = pypdf.PdfReader(str(p))
            return _clean("\n".join((pg.extract_text() or "") for pg in r.pages))
        except Exception:
            return ""
    return ""


def extract_keypoints(text: str, limit: int = 40) -> list[str]:
    """抽取"结构要点"：章节标题、研究目标、方法等。"""
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    out = []
    for l in lines:
        if len(l) < 6:
            continue
        if re.match(r"^[一二三四五六七八九十]+[、\.]", l) or re.match(r"^（[一二三四五六七八九十]+）", l) \
           or re.match(r"^\d+[\.、]", l) or re.match(r"^第[一二三四五六七八九十\d]+[章节]", l):
            out.append(l[:80])
        elif any(k in l for k in ("研究目标", "研究内容", "研究方法", "研究意义", "创新点", "技术路线", "预期成果")):
            out.append(l[:120])
        if len(out) >= limit:
            break
    return out


def summarize_for_prompt(text: str, budget: int = 3000) -> str:
    """把上传文档压成给模型看的素材块：保留结构要点 + 首尾正文。"""
    if not text:
        return ""
    kp = extract_keypoints(text)
    head = text[: int(budget * 0.55)]
    tail = text[-int(budget * 0.2):] if len(text) > budget else ""
    block = ""
    if kp:
        block += "【文档结构要点】\n" + "\n".join(kp) + "\n\n"
    block += "【正文摘录】\n" + head
    if tail:
        block += "\n……\n" + tail
    return block[:budget]
