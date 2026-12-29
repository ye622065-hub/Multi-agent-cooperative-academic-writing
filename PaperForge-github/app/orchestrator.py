"""多代理编排：把论文任务拆成若干「子代理任务包」，供外部 agent（含本会话的子代理）分工执行。

设计动机
    后端 Python 无法自己"开对话"，真正的多智能体分工发生在 agent 层。
    因此这里只做两件事：
      1) build_tasks()  —— 按大纲把写作任务切成若干互不重叠的任务包，每包含标题、
                          目标字数、所属章节、可用文献编号、写作约束，可单独派给一个 agent；
      2) merge_results() —— 把各 agent 返回的「### 标题 + 正文」合并回章节，校验缺失与重复。

典型用法
    tasks = build_tasks(project_id, group_size=3)
    # 每个 task 交给一个独立 agent（并行），各自产出 markdown
    merge_results(project_id, [result1, result2, ...])
    # 然后调用 /export 导出 Word
"""
from __future__ import annotations

import json
import re

from . import db, scholar


def _project_brief(proj: dict, refs: list[dict]) -> dict:
    return {
        "title": proj.get("title", ""),
        "discipline": "计算机科学与技术" if _is_cs(proj) else "综合",
        "paradigm": "engineering" if _is_cs(proj) else "empirical",
        "degree": proj.get("degree", "本科"),
        "words": proj.get("words", 10000),
        "material_hint": (proj.get("material") or "")[:1200],
        "references": [
            {"no": i, "cite": f"{r.get('authors','')}. {r.get('title','')}"
                             f"[{'D' if r.get('kind') == '学位论文' else 'J'}]. "
                             f"{r.get('source','')}, {r.get('year','')}."}
            for i, r in enumerate(refs, 1)
        ],
    }


def _is_cs(proj: dict) -> bool:
    from . import cs_paper
    return cs_paper.is_cs_topic(proj.get("title", ""), proj.get("material", ""))


def build_tasks(project_id: str, group_size: int = 3) -> list[dict]:
    """把章节按顺序切成若干组，每组构成一个子代理任务包。

    规则：章首导语跟随它下辖的第一个小节，不单独成包；每包不超过 group_size 节。
    """
    proj = db.get_project(project_id)
    if not proj:
        raise ValueError("项目不存在")
    secs = db.list_sections(project_id)
    if not secs:
        raise ValueError("请先生成大纲")
    refs = db.list_references(project_id, selected_only=True)
    brief = _project_brief(proj, refs)

    # 分组：一级章导语与其首个小节合并
    items: list[list[dict]] = []
    i = 0
    while i < len(secs):
        cur = [secs[i]]
        if secs[i]["level"] == 1 and i + 1 < len(secs) and secs[i + 1]["level"] == 2:
            cur.append(secs[i + 1])
            i += 2
        else:
            i += 1
        items.append(cur)

    tasks: list[dict] = []
    for gi in range(0, len(items), group_size):
        group = items[gi: gi + group_size]
        nodes = [n for g in group for n in g]
        ref_from = gi + 1
        ref_to = min(len(refs), ref_from + group_size * 4)
        ref_slice = brief["references"][ref_from - 1: ref_to]
        tasks.append({
            "task_id": f"T{len(tasks)+1}",
            "role": "章节撰稿人",
            "brief": {k: v for k, v in brief.items() if k != "references"},
            "sections": [
                {
                    "id": n["id"],
                    "heading": n["heading"],
                    "level": n["level"],
                    "words": n["target_words"],
                }
                for n in nodes
            ],
            "word_budget": sum(n["target_words"] for n in nodes),
            "allowed_refs": ref_slice,
            "prompt": _task_prompt(brief, nodes, ref_slice),
            "output_format": (
                "严格按「### 标题」开头逐节输出，标题与给定 heading 一字不差；"
                "不要开场白、不要结尾总结、不要 Markdown 列表。"
            ),
        })
    return tasks


def _task_prompt(brief: dict, nodes: list[dict], refs: list[dict]) -> str:
    sec_lines = "\n".join(
        f"{n['heading']}（约 {n['target_words']} 字，{'章首导语' if n['level']==1 else '小节'}）"
        for n in nodes
    )
    ref_lines = "\n".join(f"[{r['no']}] {r['cite']}" for r in refs) or "（无）"
    return f"""你是一篇{brief['degree']}毕业论文的章节撰稿代理，独立负责以下章节。

【论文题目】{brief['title']}
【学科与范式】{brief['discipline']} / {brief['paradigm']}{'（工程研发类，不写社科回归）' if brief['paradigm'] == 'engineering' else '（按学科规范写作，论证要有依据）'}
【全文目标字数】{brief['words']}
【课题背景】{brief['material_hint'] or '（见题目）'}

【你负责的章节与目标字数】
{sec_lines}

【可引用的真实文献（编号即角标，只能使用这些编号，并尽量分散）】
{ref_lines}

【写作要求】
1. 学术中文，严谨克制；避免「首先/其次/最后」「随着…的发展」「综上所述」等模板句。
2. 句子长短错落，不要每句同样长度；每节 2-4 个自然段。
3. 章首导语只写过渡与总起，不展开小节内容，不复述小节标题。
4. 引用用方括号编号，只能取上面列出的编号。
5. 不编造具体实验数值；需要数值处用定性表述或注明待实验填充。
6. 不使用 Markdown 标题符号以外的格式，不分点罗列。

【输出格式】逐节输出，每节以「### 标题」开头。
"""


def merge_results(project_id: str, results: list[str]) -> dict:
    """把各代理返回的 markdown 合并进章节，返回校验报告。

    匹配规则：以「### 标题」为界，标题归一化后与章节 heading 比对（允许去掉空格与序号差异）。
    """
    secs = db.list_sections(project_id)
    index = {_norm(s["heading"]): s for s in secs}

    filled, missing, unknown = [], [], []
    for md in results:
        for heading, body in _split_sections(md):
            s = index.get(_norm(heading))
            if not s:
                # 尝试模糊匹配（去掉编号前缀）
                k2 = _norm(re.sub(r"^[\d\.一二三四五六七八九十、\s]+", "", heading))
                s = next((v for k, v in index.items()
                          if _norm(re.sub(r"^[\d\.一二三四五六七八九十、\s]+", "", v["heading"])) == k2), None)
            if not s:
                unknown.append(heading)
                continue
            body = body.strip()
            if len(body) < 30:
                continue
            db.update_section(s["id"], {"content": body, "status": "done"})
            filled.append({"heading": s["heading"], "words": len(re.sub(r"\s", "", body))})

    done = {f["heading"] for f in filled}
    for s in secs:
        if s["heading"] not in done and not (s.get("content") or "").strip():
            missing.append(s["heading"])

    total = len(re.sub(r"\s", "", "".join(
        (s.get("content") or "") for s in db.list_sections(project_id))))
    return {
        "filled": len(filled),
        "detail": filled,
        "missing": missing,
        "unknown_headings": unknown,
        "total_chars": total,
    }


def _norm(h: str) -> str:
    return re.sub(r"[\s　]+", "", str(h or "")).replace("、", "、")


def _split_sections(md: str) -> list[tuple[str, str]]:
    """按 ### 标题切分 markdown。"""
    out: list[tuple[str, str]] = []
    cur_h, buf = None, []
    for line in str(md or "").split("\n"):
        m = re.match(r"^\s*#{2,4}\s*(.+?)\s*$", line)
        if m:
            if cur_h:
                out.append((cur_h, "\n".join(buf)))
            cur_h, buf = m.group(1).strip(), []
        else:
            if cur_h is not None:
                buf.append(line)
    if cur_h:
        out.append((cur_h, "\n".join(buf)))
    return out


def export_tasks(project_id: str, path: str, group_size: int = 3) -> str:
    """把任务包导出为 JSON 文件，便于分发给外部 agent。"""
    tasks = build_tasks(project_id, group_size)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"project_id": project_id, "tasks": tasks}, f, ensure_ascii=False, indent=2)
    return path


# ------------------------------------------------------------------ 统合校验
# 多代理并行写作最容易出现的问题：各写各的，术语、架构、口径彼此打架。
# 这里做机器可查的几类一致性检查，输出给「统合代理」逐条处理。

_TERM_PAIRS = [
    ("抬头率", ["抬头比例", "抬头占比", "抬头概率"]),
    ("边缘", ["端侧", "本地端", "边缘侧"]),          # 允许混用但需统一表述
    ("YOLO12n", ["YOLO12", "YOLOv12", "yolo12n"]),
    ("C3k2_star", ["C3K2_star", "C3k2star", "C3k2-star"]),
    ("ATFL", ["Atfl", "atfl"]),
]

_ARCH_CLAIMS = [
    (r"推理[^。]{0,12}放在云端", "架构矛盾：本文主张实时推理在边缘，此处写成云端"),
    # 只在「原始视频 + 上传/回传」且中间不含否定词时才判冲突
    (r"原始视频(?![^。]{0,12}(不|勿|禁止|避免))[^。]{0,10}(上传|回传)",
     "与隐私设计冲突：原文要求原始视频不出教室"),
]


def consistency_check(project_id: str, refs: list[dict] | None = None) -> dict:
    """检查跨章节一致性，返回问题清单供统合代理修正。"""
    secs = db.list_sections(project_id)
    refs = refs if refs is not None else db.list_references(project_id, selected_only=True)
    issues: list[dict] = []

    def hit(s: dict, v: str) -> bool:
        """术语命中：ASCII 术语按词边界判定，避免 YOLO12 命中 YOLO12n。"""
        c = s.get("content") or ""
        if re.fullmatch(r"[A-Za-z0-9_\-]+", v):
            return bool(re.search(rf"(?<![A-Za-z0-9_]){re.escape(v)}(?![A-Za-z0-9_])", c))
        return v in c

    # 1. 术语变体
    for canon, variants in _TERM_PAIRS:
        for v in variants:
            if v == canon:
                continue
            hits = [s["heading"] for s in secs if hit(s, v)]
            if hits:
                issues.append({"type": "术语", "detail": f"「{v}」应为「{canon}」",
                               "sections": hits[:4]})

    # 2. 架构描述冲突
    for pat, msg in _ARCH_CLAIMS:
        if not msg:
            continue
        for s in secs:
            if re.search(pat, s.get("content") or ""):
                issues.append({"type": "架构", "detail": msg, "sections": [s["heading"]]})

    # 3. 段落重复（跨章节抄袭式重复）
    seen: dict[str, str] = {}
    for s in secs:
        for p in (s.get("content") or "").split("\n"):
            key = re.sub(r"[\s，。；、]", "", p)[:40]
            if len(key) < 25:
                continue
            if key in seen and seen[key] != s["heading"]:
                issues.append({"type": "重复", "detail": f"《{seen[key]}》与《{s['heading']}》有重复段落",
                               "sections": [seen[key], s["heading"]]})
            else:
                seen[key] = s["heading"]

    # 4. 引用覆盖
    body = "".join((s.get("content") or "") for s in secs)
    cited = {int(x) for x in re.findall(r"\[(\d{1,2})\]", body)}
    bad = sorted(c for c in cited if c < 1 or c > len(refs))
    uncited = [i for i in range(1, len(refs) + 1) if i not in cited]
    if bad:
        issues.append({"type": "引用", "detail": f"角标越界：{bad}（共 {len(refs)} 篇）", "sections": []})
    if len(uncited) > len(refs) * 0.3:
        issues.append({"type": "引用", "detail": f"未引用文献较多：{uncited[:10]}", "sections": []})

    # 5. 缺章 / 过短
    empty = [s["heading"] for s in secs if len(re.sub(r"\s", "", s.get("content") or "")) < 80]
    if empty:
        issues.append({"type": "完整性", "detail": "以下章节内容过短或为空", "sections": empty})

    total = len(re.sub(r"\s", "", body))
    return {
        "total_chars": total,
        "cited": len(cited - set(bad)),
        "refs": len(refs),
        "issues": issues,
        "ok": not issues,
    }


def fix_terms(project_id: str) -> int:
    """把术语变体统一为正名，返回修改的章节数。

    注意：替换必须避免「短名是长名前缀」的情况（YOLO12 是 YOLO12n 的前缀），
    因此对纯 ASCII 术语用带边界的正则，只在词尾不再接字母数字时替换。
    """
    secs = db.list_sections(project_id)
    n = 0
    for s in secs:
        c0 = s.get("content") or ""
        c1 = c0
        for canon, variants in _TERM_PAIRS:
            for v in variants:
                if v == canon:
                    continue
                if re.fullmatch(r"[A-Za-z0-9_\-]+", v):
                    # 词边界：后面不能再接字母数字，避免 YOLO12 -> YOLO12nn
                    c1 = re.sub(rf"(?<![A-Za-z0-9_]){re.escape(v)}(?![A-Za-z0-9_])", canon, c1)
                else:
                    c1 = c1.replace(v, canon)
        if c1 != c0:
            db.update_section(s["id"], {"content": c1})
            n += 1
    return n
