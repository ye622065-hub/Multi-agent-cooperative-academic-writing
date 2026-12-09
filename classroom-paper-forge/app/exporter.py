"""Word 导出：按学校模板规范排版（标题黑体、正文宋体小四、1.5 倍行距、三线表、图注）。"""
from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from .config import EXPORT_DIR

TEMPLATES = {
    "通用": {"title_font": "黑体", "body_font": "宋体", "size": 12, "line": 1.5, "indent": 2},
    "法学": {"title_font": "黑体", "body_font": "仿宋", "size": 12, "line": 1.5, "indent": 2},
    "理工": {"title_font": "黑体", "body_font": "宋体", "size": 12, "line": 1.5, "indent": 2},
    "经管": {"title_font": "黑体", "body_font": "宋体", "size": 12, "line": 1.5, "indent": 2},
}


def _set_cjk(run, font: str, size: float | None = None, bold: bool | None = None):
    run.font.name = font
    run._element.rPr.rFonts.set(qn("w:eastAsia"), font)
    if size:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold


def _body(p, cfg, first_indent=True):
    p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    p.paragraph_format.space_after = Pt(0)
    if first_indent:
        p.paragraph_format.first_line_indent = Pt(cfg["size"] * cfg["indent"])


def build_docx(project: dict, sections: list[dict], refs: list[dict], abstract: dict,
               charts_map: dict, tables_map: dict, formulas: dict | None = None,
               codes: dict | None = None, datasets: list | None = None) -> str:
    """按学校模板排版导出。charts/tables/formulas/codes 以 "节序_编号" 为键。"""
    formulas = formulas or {}
    codes = codes or {}
    cfg = TEMPLATES.get(project.get("school_template") or "通用", TEMPLATES["通用"])
    doc = Document()

    # 页面
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.top_margin = sec.bottom_margin = Cm(2.54)
    sec.left_margin = sec.right_margin = Cm(3.17)

    style = doc.styles["Normal"]
    style.font.name = cfg["body_font"]
    style.font.size = Pt(cfg["size"])
    style.element.rPr.rFonts.set(qn("w:eastAsia"), cfg["body_font"])

    # 封面标题
    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    t.paragraph_format.space_before = Pt(24)
    t.paragraph_format.space_after = Pt(18)
    _set_cjk(t.add_run(project.get("title", "")), cfg["title_font"], 22, True)

    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_cjk(sub.add_run(f"{project.get('degree','本科')}{project.get('doc_type','毕业论文')}"), cfg["title_font"], 14)

    # 摘要
    doc.add_paragraph()
    h = doc.add_paragraph()
    _set_cjk(h.add_run("摘  要"), cfg["title_font"], 15, True)
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p = doc.add_paragraph()
    _body(p, cfg)
    _set_cjk(p.add_run(abstract.get("abstract_zh", "")), cfg["body_font"], cfg["size"])

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    _set_cjk(p.add_run("关键词："), cfg["title_font"], cfg["size"], True)
    _set_cjk(p.add_run(abstract.get("keywords_zh", "")), cfg["body_font"], cfg["size"])

    # 英文摘要
    doc.add_page_break()
    h = doc.add_paragraph()
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_cjk(h.add_run("Abstract"), cfg["title_font"], 15, True)
    p = doc.add_paragraph()
    _body(p, cfg)
    _set_cjk(p.add_run(abstract.get("abstract_en", "")), "Times New Roman", cfg["size"])
    p = doc.add_paragraph()
    _set_cjk(p.add_run("Keywords: "), "Times New Roman", cfg["size"], True)
    _set_cjk(p.add_run(abstract.get("keywords_en", "")), "Times New Roman", cfg["size"])

    # 目录
    doc.add_page_break()
    h = doc.add_paragraph()
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_cjk(h.add_run("目  录"), cfg["title_font"], 15, True)
    for s in sections:
        if not s.get("content"):
            continue
        p = doc.add_paragraph()
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
        # 目录缩进随层级递增：一级 0，二级 24pt，三级 48pt
        lv = int(s.get("level") or 1)
        if lv >= 3:
            p.paragraph_format.left_indent = Pt(48)
        elif lv == 2:
            p.paragraph_format.left_indent = Pt(24)
        _set_cjk(p.add_run(s["heading"]), cfg["body_font"], cfg["size"])

    # 正文
    doc.add_page_break()
    for i, s in enumerate(sections):
        if not s.get("content"):
            continue
        hp = doc.add_paragraph()
        hp.paragraph_format.space_before = Pt(14 if s["level"] == 1 else 10)
        hp.paragraph_format.space_after = Pt(8 if s["level"] == 1 else 6)
        if s["level"] == 1:
            hp.alignment = WD_ALIGN_PARAGRAPH.LEFT
            _set_cjk(hp.add_run(s["heading"]), cfg["title_font"], 15, True)
        else:
            hp.paragraph_format.left_indent = Pt(0)
            _set_cjk(hp.add_run(s["heading"]), cfg["title_font"], 13, True)

        for para in [x for x in re.split(r"\n\s*\n", s["content"]) if x.strip()]:
            p = doc.add_paragraph()
            _body(p, cfg)
            # 上标化引用角标 [1,2]
            txt = re.sub(r"\s*\n\s*", "", para).strip()
            for seg in re.split(r"(\[\d+(?:[,\-]\d+)*\])", txt):
                if not seg:
                    continue
                run = p.add_run(seg)
                _set_cjk(run, cfg["body_font"], cfg["size"])
                if re.fullmatch(r"\[\d+(?:[,\-]\d+)*\]", seg):
                    run.font.superscript = True

        # ---- 本节材料：图 / 表 / 公式 / 代码
        for bucket_key, bucket in (("chart", charts_map), ("table", tables_map),
                                   ("formula", formulas), ("code", codes)):
            for k, m in sorted(bucket.items()):
                if not str(k).startswith(f"{i}_"):
                    continue
                try:
                    if bucket_key == "chart":
                        if m.get("path") and Path(m["path"]).exists():
                            ip = doc.add_paragraph()
                            ip.alignment = WD_ALIGN_PARAGRAPH.CENTER
                            ip.add_run().add_picture(m["path"], width=Cm(14))
                        cp = doc.add_paragraph()
                        cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
                        _set_cjk(cp.add_run(m.get("caption", "")), cfg["body_font"], 10.5)
                        if m.get("note"):
                            np_ = doc.add_paragraph()
                            np_.alignment = WD_ALIGN_PARAGRAPH.LEFT
                            _set_cjk(np_.add_run(m["note"]), cfg["body_font"], 9)

                    elif bucket_key == "table":
                        cap = doc.add_paragraph()
                        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                        cap.paragraph_format.space_before = Pt(8)
                        _set_cjk(cap.add_run(m.get("caption", "")), cfg["body_font"], 10.5)
                        _add_three_line_table(doc, m, cfg)
                        if m.get("note"):
                            np_ = doc.add_paragraph()
                            _set_cjk(np_.add_run(m["note"]), cfg["body_font"], 9)

                    elif bucket_key == "formula":
                        if m.get("path") and Path(m["path"]).exists():
                            fp = doc.add_paragraph()
                            fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
                            fp.add_run().add_picture(m["path"], width=Cm(8.5))
                        mp = doc.add_paragraph()
                        mp.alignment = WD_ALIGN_PARAGRAPH.LEFT
                        _body(mp, cfg)
                        _set_cjk(mp.add_run(m.get("meaning", "")), cfg["body_font"], cfg["size"])

                    elif bucket_key == "code":
                        cp = doc.add_paragraph()
                        cp.paragraph_format.space_before = Pt(8)
                        _set_cjk(cp.add_run(m.get("caption", "")), cfg["body_font"], 10.5)
                        for line in str(m.get("code", "")).split("\n"):
                            lp = doc.add_paragraph()
                            lp.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
                            lp.paragraph_format.space_after = Pt(0)
                            lp.paragraph_format.left_indent = Pt(18)
                            r = lp.add_run(line or " ")
                            r.font.name = "Consolas"
                            r.font.size = Pt(9)
                            r._element.rPr.rFonts.set(qn("w:eastAsia"), cfg["body_font"])
                except Exception:
                    continue

    # 参考文献
    doc.add_page_break()
    h = doc.add_paragraph()
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_cjk(h.add_run("参考文献"), cfg["title_font"], 15, True)
    from .scholar import format_gbt7714

    for i, r in enumerate(refs, 1):
        p = doc.add_paragraph()
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
        p.paragraph_format.space_after = Pt(3)
        p.paragraph_format.first_line_indent = Pt(0)
        _set_cjk(p.add_run(format_gbt7714(r, i)), cfg["body_font"], 10.5)

    out = EXPORT_DIR / f"{project['id']}.docx"
    doc.save(out)
    return str(out)


def _add_three_line_table(doc, tb: dict, cfg):
    """按数据列数生成三线表，列宽自动分配，首列左对齐。"""
    header = tb.get("header") or []
    rows = tb.get("rows") or []
    if not header:
        return
    ncol = len(header)
    t = doc.add_table(rows=1, cols=ncol)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = True

    def put(cell, text, bold=False, align=WD_ALIGN_PARAGRAPH.CENTER):
        cell.text = ""
        pp = cell.paragraphs[0]
        pp.alignment = align
        pp.paragraph_format.space_after = Pt(1)
        pp.paragraph_format.space_before = Pt(1)
        _set_cjk(pp.add_run(str(text)), cfg["title_font"] if bold else cfg["body_font"],
                 9.5, bold)

    for j, h in enumerate(header):
        put(t.rows[0].cells[j], h, bold=True)
    for row in rows:
        cells = t.add_row().cells
        for j in range(ncol):
            v = row[j] if j < len(row) else ""
            put(cells[j], v, align=WD_ALIGN_PARAGRAPH.LEFT if j == 0
                else WD_ALIGN_PARAGRAPH.CENTER)
    _three_line(t)


def _three_line(table):
    """设置三线表边框。"""
    from docx.oxml import OxmlElement

    tbl = table._tbl
    tblPr = tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge, sz in (("top", 12), ("bottom", 12)):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), str(sz))
        el.set(qn("w:color"), "000000")
        borders.append(el)
    for edge in ("left", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "none")
        el.set(qn("w:sz"), "0")
        borders.append(el)
    tblPr.append(borders)
    # 表头下横线
    for cell in table.rows[0].cells:
        tcPr = cell._tc.get_or_add_tcPr()
        tcB = OxmlElement("w:tcBorders")
        bot = OxmlElement("w:bottom")
        bot.set(qn("w:val"), "single")
        bot.set(qn("w:sz"), "6")
        bot.set(qn("w:color"), "000000")
        tcB.append(bot)
        tcPr.append(tcB)
