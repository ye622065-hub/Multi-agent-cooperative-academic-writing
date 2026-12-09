# -*- coding: utf-8 -*-
"""导出指定项目为 Word，并打印质检报告。

用法：
    python tools/export.py <project_id> [输出路径]
    python tools/export.py ecfbc19d6c4a4c37
"""
import os
import re
import shutil
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from app import db, engine, exporter, orchestrator  # noqa: E402


def main() -> int:
    if len(sys.argv) < 2:
        print("用法: python tools/export.py <project_id> [输出路径]")
        return 2
    pid = sys.argv[1]
    proj = db.get_project(pid)
    if not proj:
        print(f"项目不存在: {pid}")
        return 2

    secs = db.list_sections(pid)
    refs = db.list_references(pid, selected_only=True)
    meta = proj.get("meta") or {}
    abstract = meta.get("abstract") or {}

    path = exporter.build_docx(
        proj, secs, refs, abstract,
        meta.get("charts") or {},
        meta.get("tables") or {},
        meta.get("formulas") or {},
        meta.get("codes") or {},
        meta.get("datasets"),
    )

    # ---------- 质检 ----------
    body = "".join(s.get("content") or "" for s in secs)
    chars = len(re.sub(r"\s", "", body))
    cite = sorted({int(x) for x in re.findall(r"\[(\d{1,2})\]", body)})
    aigc = engine.aigc_score(body)
    chk = orchestrator.consistency_check(pid, refs)
    empty = [s["heading"] for s in secs
             if len(re.sub(r"\s", "", s.get("content") or "")) < 80]

    print("=" * 60)
    print(f"题目：{proj.get('title')}")
    print(f"字数：{chars}   章节：{len(secs)}   文献：{len(refs)}（正文引用 {len(cite)}）")
    print(f"图表：图 {len(meta.get('charts') or {})} / 表 {len(meta.get('tables') or {})} "
          f"/ 式 {len(meta.get('formulas') or {})} / 码 {len(meta.get('codes') or {})}")
    print(f"AIGC 倾向：{aigc['score']} ({aigc['level']})   人味密度：{aigc['human_density']}")
    print(f"一致性：{len(chk['issues'])} 个问题")
    for i in chk["issues"]:
        print(f"  - [{i['type']}] {i['detail']}")
    if empty:
        print(f"内容过短的章节：{empty}")
    uncited = [i for i in range(1, len(refs) + 1) if i not in cite]
    if uncited:
        print(f"未引用文献编号：{uncited}")
    print("=" * 60)

    # ---------- 落地 ----------
    if len(sys.argv) >= 3:
        dst = Path(sys.argv[2])
    else:
        dst = BASE / "成果" / f"{proj.get('title','论文')}.docx"
    dst.parent.mkdir(parents=True, exist_ok=True)

    def try_copy(target: Path) -> bool:
        try:
            shutil.copy(path, target)
            return True
        except PermissionError:
            return False

    if try_copy(dst):
        final = dst
    else:
        # 目标被 Word 等程序占用：改写到带时间戳的副本，不覆盖正在编辑的文件
        stamp = __import__("datetime").datetime.now().strftime("%m%d_%H%M")
        final = dst.with_name(f"{dst.stem}_新_{stamp}.docx")
        if try_copy(final):
            print(f"⚠ 原文件被占用（可能正被 Word 打开），已改写到：{final.name}")
            print("  关闭 Word 后删除旧文件即可。")
        else:
            print("✗ 写入失败，请关闭占用该文件的程序后重试")
            return 1

    print(f"已导出：{final}")
    print(f"大小：{os.path.getsize(final)} 字节")
    return 0


if __name__ == "__main__":
    sys.exit(main())
