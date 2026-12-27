"""五阶段多代理流水线。

阶段划分与责任边界（每一阶段都是一个独立对话，产出结构化结果交给下一阶段）：

    ① plan        选题与大纲规划师  ── 研究缺口、创新点、技术路线、章节树
    ② literature  文献情报员        ── 按大纲逐章检索真实文献、去重、分配引用编号
    ③ write       章节撰稿人        ── 分片写作（可多代理并行），每片一份专属提示词
    ④ review      审稿人            ── 字数/引用/重复/术语/一致性检查，输出问题清单
    ⑤ merge       统合编辑          ── 按清单返修、统一术语、回填、排版导出

设计要点
    · 阶段之间只通过结构化 JSON 交接，避免自由文本造成的信息丢失；
    · 每个阶段都可以单独重跑，不必从前一阶段开始；
    · 后端不调用模型，只负责组装提示词、校验产物、落库。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import db, scholar

STAGES = [
    {
        "key": "plan",
        "role": "选题与大纲规划师",
        "emoji": "🧭",
        "duty": "判定学科范式，找出研究缺口与创新点，产出技术路线与章节树",
        "output": "research_plan",
        "desc": "输出 research_plan.json：discipline / paradigm / gap / innovations / "
                "technical_route / chapters",
    },
    {
        "key": "literature",
        "role": "文献情报员",
        "emoji": "📚",
        "duty": "按章节主题拆分检索式，检索真实文献，去重并按章分配引用编号",
        "output": "references",
        "desc": "输出 references.json：queries / screened[] / allocation{章节: [编号]}",
    },
    {
        "key": "write",
        "role": "章节撰稿人",
        "emoji": "✍",
        "duty": "按任务包分片写作，每片一份独立提示词，可多代理并行",
        "output": "chapters_md",
        "desc": "输出 markdown：逐节以「### 标题」开头",
    },
    {
        "key": "review",
        "role": "审稿人",
        "emoji": "🔍",
        "duty": "检查字数偏差、引用越界、段落重复、术语与架构描述一致性",
        "output": "review_issues",
        "desc": "输出 issues[]：type / section / detail / fix",
    },
    {
        "key": "merge",
        "role": "统合编辑",
        "emoji": "🧩",
        "duty": "按清单返修、统一术语、合并成稿并导出排版文件",
        "output": "final_doc",
        "desc": "执行返修与导出，产出 docx",
    },
]


def stage_list() -> list[dict]:
    return [{"key": s["key"], "role": s["role"], "emoji": s["emoji"],
             "duty": s["duty"], "output": s["output"]} for s in STAGES]


# ------------------------------------------------------------------ ① 规划
def _scrub(text: str) -> str:
    """清洗素材中的隐私字段（学号、电话、邮箱），避免随提示词外发。"""
    t = str(text or "")
    t = re.sub(r"1[3-9]\d{9}", "[电话]", t)
    t = re.sub(r"\b\d{10}\b", "[学号]", t)
    t = re.sub(r"[\w.\-]+@[\w.\-]+\.\w+", "[邮箱]", t)
    t = re.sub(r"(姓\s*名|学\s*号|联系电话|E-mail|导师).{0,40}?(?=\n|$)", "", t)
    return t


def build_plan_prompt(project_id: str) -> dict:
    """大纲规划阶段：让代理先想清楚"为什么写、写什么、怎么组织"，再给章节树。"""
    proj = db.get_project(project_id)
    if not proj:
        raise ValueError("项目不存在")
    from .config import DEGREE_PROFILES
    prof = DEGREE_PROFILES.get(proj.get("degree", "本科"), DEGREE_PROFILES["本科"])
    material = _scrub((proj.get("material") or "").strip())[:2500] or "（未提供）"

    prompt = f"""你是论文流水线的第一阶段——选题与大纲规划师。在动笔之前，先把这篇论文想清楚。

【题目】{proj.get('title', '')}
【文体】{proj.get('doc_type', '毕业初稿')}
【学历层次】{proj.get('degree', '本科')}
【目标字数】{proj.get('words', 10000)}
【用户提供的素材与思路】
{material}

【你的任务】按顺序完成四件事，输出 JSON：

1. 判定学科与范式：discipline（学科）、paradigm（只能是 engineering / empirical / review 之一）。
   engineering 指系统、算法、软件开发类；empirical 指需要数据检验变量关系的；review 指综述梳理类。

2. 找研究缺口：gap 用 2-3 句话说明"已有工作做到了哪一步、还差什么"，必须具体，
   不要写"研究尚不深入"这种空话。要用到素材里提到的技术细节。

3. 提炼创新点：innovations 给出 3-5 条，每条一句话，说清"做了什么 + 解决了什么问题"。
   如果是工程类，创新点应落在结构改进、系统设计、工程取舍上，而非"首次提出"这类空泛表述。

4. 设计技术路线：technical_route 给出 4-6 步，说明从输入到输出的处理链条，
   每步一句，要能对应到后面章节的小节。

5. 设计章节树：chapters 数组，每项 {{"level":1或2,"heading":"一、绪论","words":字数,"materials":["image"]}}
   - 一级章若含子节，其 words 只覆盖章首导语（250-350 字）
   - words 之和 = {proj.get('words', 10000)}
   - materials 取值 data / image / formula / code，表示该节需要配的数据表 / 图 / 公式 / 代码
   - 结构必须符合你在第 1 步判定的范式

输出格式（严格 JSON，不要 markdown 代码块）：
{{"discipline":"...","paradigm":"...","gap":"...","innovations":["...","..."],
"technical_route":["...","..."],
"chapters":[{{"level":1,"heading":"一、绪论","words":300,"materials":["image"]}}]}}
"""
    return {
        "stage": "plan",
        "role": "选题与大纲规划师",
        "prompt": prompt,
        "brief": {
            "title": proj.get("title", ""),
            "degree": proj.get("degree", "本科"),
            "words": proj.get("words", 10000),
            "material_hint": material[:800],
        },
    }


def apply_plan(project_id: str, plan: dict) -> dict:
    """把规划结果落库：meta 存缺口与创新点，chapters 写入 sections。"""
    proj = db.get_project(project_id)
    meta = proj.get("meta") or {}
    meta["plan"] = {
        "discipline": plan.get("discipline", ""),
        "paradigm": plan.get("paradigm", ""),
        "gap": plan.get("gap", ""),
        "innovations": plan.get("innovations") or [],
        "technical_route": plan.get("technical_route") or [],
    }
    db.update_project(project_id, {"meta": meta})

    chapters = plan.get("chapters") or []
    if not chapters:
        # 只更新规划洞察（研究缺口/创新点/技术路线），不动已有大纲与正文
        return {"sections": 0, "total_words": 0,
                "note": "仅更新规划洞察，未改动章节结构"}

    target = int(proj.get("words") or 10000)
    nodes = []
    for n in chapters:
        if not isinstance(n, dict) or not str(n.get("heading", "")).strip():
            continue
        mats = n.get("materials") if isinstance(n.get("materials"), list) else []
        nodes.append({
            "level": 1 if int(n.get("level", 1)) == 1 else 2,
            "heading": re.sub(r"^#+\s*", "", str(n["heading"]).strip()),
            "words": max(150, min(int(n.get("words", 600) or 600), 3000)),
            "materials": [m for m in mats if m in ("data", "image", "formula", "code")][:2],
            "content": "", "status": "pending",
        })
    cur = sum(n["words"] for n in nodes)
    if cur and abs(cur - target) / target > 0.1:
        k = target / cur
        for n in nodes:
            n["words"] = max(150, int(n["words"] * k))

    secs = db.replace_sections(project_id, nodes)
    db.update_project(project_id, {"outline": nodes, "status": "outline"})
    return {"sections": len(secs), "total_words": sum(n["words"] for n in nodes)}


# ------------------------------------------------------------------ ② 文献
def build_literature_prompt(project_id: str) -> dict:
    """文献阶段：按章节主题拆检索式，检索、去重、按章分配编号。"""
    proj = db.get_project(project_id)
    secs = db.list_sections(project_id)
    if not secs:
        raise ValueError("请先完成规划阶段（生成大纲）")
    meta = proj.get("meta") or {}
    plan = meta.get("plan") or {}

    topics = "\n".join(
        f"{i}. {s['heading']}（目标 {s['target_words']} 字）"
        for i, s in enumerate(secs, 1) if s["level"] == 2
    )
    prompt = f"""你是论文流水线的第二阶段——文献情报员。

【题目】{proj.get('title', '')}
【学科与范式】{plan.get('discipline', '')} / {plan.get('paradigm', '')}
【研究缺口】{plan.get('gap', '（见大纲）')}
【创新点】{'；'.join(plan.get('innovations') or []) or '（见大纲）'}

【需要文献支撑的章节】
{topics}

【你的任务】
1. 针对上面每个章节主题，各生成 1-2 条中文检索式（要具体到技术名词，不要"研究进展"这类泛词）；
2. 另外生成 2-3 条英文检索式（计算机视觉/教育技术方向的英文文献覆盖更好）；
3. 给出筛选标准：什么样的文献该保留、什么样的该剔除；
4. 给出引用分配建议：哪些编号建议用在哪些章节。

输出格式（严格 JSON，不要 markdown 代码块）：
{{"queries":["中文检索式1","中文检索式2","english query"],
"screened":{{"keep":"保留标准","drop":"剔除标准"}},
"allocation":{{"3":"[1,2,3]","4":"[4,5]"}}}}
其中 allocation 的键是章节序号（从1开始，对应上面列表的顺序），值是建议引用的文献编号。
"""
    return {
        "stage": "literature",
        "role": "文献情报员",
        "prompt": prompt,
        "topics": [s["heading"] for s in secs if s["level"] == 2],
    }


def run_literature_search(project_id: str, queries: list[str], limit: int = 30,
                          respect_user_selection: bool = True) -> dict:
    """按代理给出的检索式真实检索，去重后入库。

    关键约束（用户已选文献时不得擅自扩充）：
      · 若项目里已有用户选中/导入的文献（selected=1），默认不再自动补充；
      · 确需补充时，新入库条目一律 selected=0（未选中），由用户决定是否启用；
      · 返回 skipped 原因，避免"我明明选好了，它又塞进来一堆"。
    """
    selected = [r for r in db.list_references(project_id, selected_only=True)]
    if respect_user_selection and len(selected) >= 8:
        return {
            "added": 0, "total": len(db.list_references(project_id)),
            "skipped": True,
            "reason": f"已有 {len(selected)} 篇用户选定的文献，未自动补充。"
                      f"如需扩充，请显式传 respect_user_selection=false。",
        }

    existing = {re.sub(r"\W", "", r.get("title", ""))[:60]
                for r in db.list_references(project_id)}
    added, added_ids = 0, []
    for q in [str(x) for x in (queries or []) if str(x).strip()][:8]:
        try:
            items = scholar.search_all(q, limit=max(8, limit // 2), lang=None)
        except Exception:
            items = []
        for it in items:
            k = re.sub(r"\W", "", it.get("title", ""))[:60]
            if not k or k in existing:
                continue
            existing.add(k)
            rec = db.add_reference(project_id, {**it, "origin": it.get("origin", "agent")})
            # 新条目默认不选中，避免污染用户已定的引用表
            db.set_reference_selected(rec["id"], False)
            added_ids.append(rec["id"])
            added += 1
        if added >= limit:
            break

    return {
        "added": added,
        "added_ids": added_ids,
        "total": len(db.list_references(project_id)),
        "note": "新增条目均已标记为未选中，需在文献清单里手动勾选后才会参与引用",
    }


# ------------------------------------------------------------------ ③ 写作
def build_write_prompt(project_id: str) -> dict:
    """写作阶段：把章节切成任务包，每包一份提示词。"""
    from .orchestrator import build_tasks
    tasks = build_tasks(project_id, group_size=3)
    proj = db.get_project(project_id)
    meta = proj.get("meta") or {}
    plan = meta.get("plan") or {}
    for t in tasks:
        t["stage"] = "write"
        t["role"] = "章节撰稿人"
        t["innovations"] = plan.get("innovations") or []
        t["gap"] = plan.get("gap", "")
    return {"stage": "write", "role": "章节撰稿人", "tasks": tasks,
            "count": len(tasks),
            "total_words": sum(t["word_budget"] for t in tasks)}


# ------------------------------------------------------------------ ④ 审稿
def build_review_prompt(project_id: str) -> dict:
    from .orchestrator import consistency_check
    proj = db.get_project(project_id)
    secs = db.list_sections(project_id)
    refs = db.list_references(project_id, selected_only=True)
    chk = consistency_check(project_id, refs)
    brief = "\n".join(
        f"- {s['heading']}：目标 {s['target_words']} 字，实写 "
        f"{len(re.sub(chr(92) + 's', '', s.get('content') or ''))} 字"
        for s in secs
    )
    prompt = f"""你是论文流水线的第四阶段——审稿人。

【题目】{proj.get('title', '')}
【成稿情况】
{brief}

【机器检查已发现的问题】
{json.dumps(chk['issues'], ensure_ascii=False, indent=1) if chk['issues'] else '（无）'}

【你的任务】以严格审稿人的身份，逐项检查并给出可执行的修改意见：
1. 字数：实写是否明显偏离目标（超过 ±30% 要指出）；
2. 引用：角标编号是否越界，是否存在"列了却未引"的文献，引用是否集中在少数几篇；
3. 重复：是否有跨章节重复的整句或整段；
4. 一致性：术语是否统一（如 YOLO12n 不要混写 YOLO12），架构描述是否前后矛盾；
5. 逻辑：章节之间是否有断点，创新点是否在正文中被真正论证。

输出格式（严格 JSON，不要 markdown 代码块）：
{{"verdict":"pass 或 revise",
"issues":[{{"type":"字数|引用|重复|术语|一致性|逻辑","section":"章节名",
"detail":"问题描述","fix":"具体怎么改"}}],
"summary":"一句话总评"}}
"""
    return {"stage": "review", "role": "审稿人", "prompt": prompt,
            "machine_check": chk}


# ------------------------------------------------------------------ ⑤ 统合
def build_merge_prompt(project_id: str) -> dict:
    from .orchestrator import consistency_check
    secs = db.list_sections(project_id)
    refs = db.list_references(project_id, selected_only=True)
    chk = consistency_check(project_id, refs)
    prompt = f"""你是论文流水线的第五阶段——统合编辑。前四个阶段的产物都在你这里汇总。

【待处理的一致性问题】
{json.dumps(chk['issues'], ensure_ascii=False, indent=1) if chk['issues'] else '（无）'}

【章节清单】
{chr(10).join('- ' + s['heading'] + '（' + str(len(re.sub(chr(92)+'s','',s.get('content') or ''))) + ' 字）' for s in secs)}

【你的任务】
1. 统一术语与专有名词写法；
2. 消除跨章节重复表述；
3. 检查章节间的过渡是否自然，必要时在章首补一句承接；
4. 确认创新点在正文中确有对应论证；
5. 输出修改后的完整正文（逐节以「### 标题」开头），或指出需要返修的章节。

若问题很少，直接返回 {{"action":"export","note":"..."}}；
若需返修，返回 {{"action":"revise","sections":{{"章节名":"修改后的正文"}}}}。
"""
    return {"stage": "merge", "role": "统合编辑", "prompt": prompt,
            "machine_check": chk, "can_export": chk["ok"]}


# ------------------------------------------------------------------ 全流程
def pipeline_manifest(project_id: str) -> dict:
    """一次给出五个阶段的当前状态，供前端渲染流水线看板。"""
    from .orchestrator import consistency_check
    proj = db.get_project(project_id)
    meta = proj.get("meta") or {}
    secs = db.list_sections(project_id)
    refs = db.list_references(project_id, selected_only=True)
    chk = consistency_check(project_id, refs)
    written = sum(1 for s in secs if len(re.sub(r"\s", "", s.get("content") or "")) > 80)

    status = {
        "plan": "done" if (meta.get("plan") and secs) else ("ready" if proj else "blocked"),
        "literature": "done" if len(refs) >= 8 else ("partial" if refs else "ready"),
        "write": "done" if secs and written >= len(secs) * 0.9 else
                 (f"{written}/{len(secs)}" if written else "ready"),
        "review": "done" if chk["ok"] else (f"{len(chk['issues'])} 项待修" if secs else "ready"),
        "merge": "ready" if chk["ok"] else "blocked",
    }
    return {
        "project_id": project_id,
        "title": proj.get("title", ""),
        "stages": [{**s, "status": status.get(s["key"], "ready")} for s in STAGES],
        "stats": {
            "sections": len(secs),
            "written": written,
            "refs": len(refs),
            "chars": chk["total_chars"],
            "issues": len(chk["issues"]),
        },
    }
