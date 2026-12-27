"""通用小工具后端：格式排版 / 数据分析 / 科研绘图 / AI PPT。

每个函数只依赖传入的数据与模板，不绑定任何具体学校/期刊。
"""
from __future__ import annotations

import io
import re
import uuid

from .config import CHART_DIR, DATA_DIR

TOOL_DIR = DATA_DIR / "tool_out"
TOOL_DIR.mkdir(parents=True, exist_ok=True)


def _uid() -> str:
    return uuid.uuid4().hex[:12]


# ------------------------------------------------------------------ 格式排版
def format_docx(title: str, body: str, template: str = "通用",
                authors: str = "", affiliation: str = "",
                abstract: str = "", keywords: str = "") -> dict:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt

    from .exporter import _set_cjk
    from .templates import get_template

    cfg = get_template(template)
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.top_margin = sec.bottom_margin = Cm(2.54)
    sec.left_margin = sec.right_margin = Cm(3.17)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_cjk(p.add_run(title), cfg.get("title_font", "黑体"),
             float(cfg.get("title_size", 22)), True)

    if authors:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_cjk(p.add_run(authors), "楷体", 12)
    if affiliation:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_cjk(p.add_run(affiliation), "宋体", 9)

    if abstract:
        p = doc.add_paragraph()
        p.paragraph_format.line_spacing = 1.5
        _set_cjk(p.add_run("摘  要："), "黑体", 9, True)
        _set_cjk(p.add_run(abstract.strip()), "宋体", 9)
    if keywords:
        p = doc.add_paragraph()
        p.paragraph_format.line_spacing = 1.5
        _set_cjk(p.add_run("关键词："), "黑体", 9, True)
        _set_cjk(p.add_run(keywords.strip()), "宋体", 9)

    body_font = cfg.get("body_font", "宋体")
    size = float(cfg.get("size", 12))
    indent = float(cfg.get("indent", 2))
    line = float(cfg.get("line", 1.5))

    for raw in (body or "").splitlines():
        s = raw.strip()
        if not s:
            continue
        if s.startswith("## "):
            p = doc.add_paragraph()
            _set_cjk(p.add_run(s[3:].strip()), "黑体", 12, True)
        elif s.startswith("# "):
            p = doc.add_paragraph()
            _set_cjk(p.add_run(s[2:].strip()), "黑体", 14, True)
        else:
            p = doc.add_paragraph()
            p.paragraph_format.line_spacing = line
            p.paragraph_format.first_line_indent = Pt(size * indent)
            _set_cjk(p.add_run(s), body_font, size)

    name = f"format_{_uid()}.docx"
    doc.save(str(TOOL_DIR / name))
    return {"file": name, "download": f"/api/tools/file/{name}",
            "template": cfg.get("name", template),
            "paragraphs": len([x for x in (body or "").splitlines() if x.strip()])}


# ------------------------------------------------------------------ CSV 解析
def _read_csv(text: str):
    import pandas as pd

    text = (text or "").lstrip("\ufeff").strip()
    if not text:
        raise ValueError("数据为空")
    try:
        return pd.read_csv(io.StringIO(text))
    except Exception:
        return pd.read_csv(io.StringIO(text), sep=None, engine="python")


# ------------------------------------------------------------------ 数据分析
def analyze_csv(csv_text: str) -> dict:
    import pandas as pd

    df = _read_csv(csv_text)
    if df.empty:
        raise ValueError("数据为空")
    num = df.select_dtypes(include="number")
    stats = []
    for c in num.columns:
        s = num[c].dropna()
        if s.empty:
            continue
        stats.append({
            "col": str(c), "n": int(s.count()),
            "mean": round(float(s.mean()), 3), "std": round(float(s.std()), 3),
            "min": round(float(s.min()), 3),
            "median": round(float(s.median()), 3),
            "max": round(float(s.max()), 3),
        })
    corr = None
    if len(num.columns) >= 2:
        cm = num.corr(numeric_only=True)
        corr = {
            "columns": [str(c) for c in cm.columns],
            "matrix": [[None if pd.isna(v) else round(float(v), 2) for v in row]
                       for row in cm.values],
        }
    pv = df.head(8)
    preview = {
        "columns": [str(c) for c in df.columns],
        "rows": [["" if pd.isna(v) else str(v) for v in row]
                 for row in pv.itertuples(index=False, name=None)],
    }
    missing = {str(c): int(df[c].isna().sum()) for c in df.columns}
    return {
        "rows": int(df.shape[0]), "cols": int(df.shape[1]),
        "columns": [str(c) for c in df.columns],
        "preview": preview, "describe": stats,
        "corr": corr, "missing": missing,
        "numeric_columns": [str(c) for c in num.columns],
    }


# ------------------------------------------------------------------ 科研绘图
def plot_csv(csv_text: str, x: str = "", ys=None, kind: str = "line",
             title: str = "", xlabel: str = "", ylabel: str = "") -> dict:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import pandas as pd

    from . import charts  # noqa: F401  确保中文字体已设置

    df = _read_csv(csv_text)
    if df.empty:
        raise ValueError("数据为空")
    xcol = (x or "").strip()
    if xcol and xcol not in df.columns:
        raise ValueError(f"x 列不存在：{xcol}")
    if isinstance(ys, str):
        ys = [v.strip() for v in re.split(r"[,，]", ys) if v.strip()]
    ycols = [c for c in (ys or []) if c in df.columns]
    if not ycols:
        ycols = [str(c) for c in df.columns
                 if str(c) != xcol and pd.api.types.is_numeric_dtype(df[c])]
    if not ycols:
        raise ValueError("没有可绘制的数值列，请在 Y 列里指定")

    fig, ax = plt.subplots(figsize=(6.4, 4.0))
    xv = df[xcol] if xcol else range(len(df))
    for c in ycols:
        if kind == "bar":
            ax.bar(range(len(df)) if not xcol else xv, df[c], label=str(c))
        elif kind == "scatter":
            ax.scatter(xv, df[c], s=14, label=str(c))
        else:
            ax.plot(xv, df[c], label=str(c), linewidth=1.6)
    if len(ycols) > 1 or kind == "bar":
        ax.legend(fontsize=8)
    ax.set_title(title or "")
    ax.set_xlabel(xlabel or (xcol or "行号"))
    ax.set_ylabel(ylabel or "")
    ax.grid(alpha=0.3, linestyle="--")
    if not xcol:
        ax.tick_params(axis="x", labelsize=8)
    fig.tight_layout()
    name = f"plot_{_uid()}.png"
    fig.savefig(CHART_DIR / name, dpi=300)
    plt.close(fig)
    return {"url": f"/api/charts/{name}", "name": name,
            "x": xcol or "(行号)", "ys": ycols, "kind": kind}


# ------------------------------------------------------------------ AI PPT
def _parse_slides(text: str):
    text = (text or "").strip()
    if not text:
        return []
    blocks = [b for b in re.split(r"\n\s*\n", text) if b.strip()]
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    slides = []
    if any("|" in l for l in lines):
        for l in lines:
            if "|" in l:
                t, bs = l.split("|", 1)
                bullets = [x.strip() for x in re.split(r"[;；]", bs) if x.strip()]
                slides.append((t.strip(), bullets))
            elif l.startswith(("-", "•", "·")) and slides:
                slides[-1][1].append(re.sub(r"^[-•·*\d.、]+\s*", "", l).strip())
            else:
                slides.append((l.lstrip("#").strip(), []))
    elif len(blocks) > 1:
        for b in blocks:
            bl = [l.strip() for l in b.splitlines() if l.strip()]
            if not bl:
                continue
            title = bl[0].lstrip("#").strip()
            bullets = [re.sub(r"^[-•·*\d.、]+\s*", "", l).strip() for l in bl[1:]]
            slides.append((title, [x for x in bullets if x]))
    else:
        for l in lines:
            slides.append((l.lstrip("#").strip(), []))
    return slides


def make_pptx(title: str, slides_text: str, subtitle: str = "") -> dict:
    from pptx import Presentation
    from pptx.util import Inches, Pt

    slides = _parse_slides(slides_text)
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = title
    if subtitle and len(s.placeholders) > 1:
        s.placeholders[1].text = subtitle

    for t, bullets in slides:
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = t
        if bullets:
            tf = s.placeholders[1].text_frame
            tf.text = bullets[0]
            for b in bullets[1:]:
                p = tf.add_paragraph()
                p.text = b
            for p in tf.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(20)

    name = f"ppt_{_uid()}.pptx"
    prs.save(str(TOOL_DIR / name))
    return {"file": name, "download": f"/api/tools/file/{name}",
            "slides": 1 + len(slides)}
