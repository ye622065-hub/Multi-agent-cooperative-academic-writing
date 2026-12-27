"""论文生成引擎：真实数据与真实文献驱动的大纲、正文、摘要、材料规划。

两条写作路径：
  · 社科实证路径（默认）：假设—回归—检验，句库见 llm.py
  · 计算机研发路径：设计取舍—实现细节—实验验证，句库见 cs_paper.py

材料（图/表/公式/代码）由 plan_materials 按小节语义分派，
数字一律来自 datasource 的真实接口，公式与代码可执行、可核验。
"""
from __future__ import annotations

import random
import re

from . import charts, cs_paper, datasource, docprofiles, generic_text, llm, packs, scholar
from .config import DEGREE_PROFILES, llm_ready

SYS_WRITER = (
    "你是一位中文写作专家，熟悉学位论文、期刊论文以及开题报告、任务书、实践报告等"
    "各类文种的写作规范。文字严谨、克制、有信息密度，避免空话套话。"
    "你只使用给定的真实文献编号与真实统计数据，绝不编造数字或文献。"
)

SYS_OUTLINE = (
    "你是结构设计专家，熟悉学位论文、期刊论文以及开题报告、任务书、实践报告等文种的"
    "写作规范，能设计层级清晰、字数分配合理的大纲，并指出每节应有的材料类型。"
)


def _ready() -> bool:
    return llm_ready()


def is_cs(project: dict) -> bool:
    return cs_paper.is_cs_topic(project.get("title", ""), project.get("material", ""))


def _ctx(project: dict, refs: list[dict], datasets: list | None = None) -> str:
    prof = DEGREE_PROFILES.get(project.get("degree", "本科"), DEGREE_PROFILES["本科"])
    material = (project.get("material") or "").strip()[:3000] or "（未提供，请依据题目判断研究情境）"
    ref_txt = scholar.ref_context_block(refs, 20) or "（暂无文献，正文不要使用角标）"
    data_txt = ""
    if datasets:
        lines = []
        for i, d in enumerate(datasets, 1):
            sample = ""
            if d.table_rows:
                head = " | ".join(d.table_header)
                body = "；".join(" | ".join(r) for r in d.table_rows[-3:])
                sample = f"\n   最近数据：{head} → {body}"
            lines.append(f"[数据{i}] {d.source}｜{d.indicator}（单位：{d.unit or '见口径'}）{sample}")
        data_txt = "\n".join(lines)
    doc_extra = docprofiles.fields_text(project)
    return (
        f"文章标题：{project.get('title','')}\n"
        f"文体：{project.get('doc_type','毕业初稿')}\n"
        f"语言：{project.get('language','中文')}\n"
        f"学历层次：{project.get('degree','本科')}（深度：{prof['depth']}）\n"
        f"目标总字数：{project.get('words',10000)}\n"
        + (f"{doc_extra}\n" if doc_extra else "")
        + f"研究素材：\n{material}\n\n"
        f"真实文献（编号即角标，只能用这些编号）：\n{ref_txt}\n\n"
        f"真实统计数据（写作只能引用这里的数字）：\n{data_txt or '（暂无）'}"
    )


# ------------------------------------------------------------------ 材料规划
MATERIAL_HINTS = {
    "data": r"描述性|统计|样本|变量|测度|指标|现状|特征|分布|结构|实验|对比|消融",
    "image": r"趋势|演变|时序|动态|比较|差异|实证|回归|关系|影响|机制|架构|设计|系统|退化|鲁棒",
    "formula": r"模型|设定|方法|计量|估计|测度|指数|效应|假设|注意|损失|姿态|融合",
    "code": r"方法|数据|处理|检验|估计|稳健|实现|构建|采集|预处理",
}


def plan_materials(heading: str, level: int) -> list[str]:
    m = []
    for kind, pat in MATERIAL_HINTS.items():
        if re.search(pat, heading):
            m.append(kind)
    if level == 1:
        m = [x for x in m if x in ("image", "formula")]
    return m[:2]


# ------------------------------------------------------------------ 社科大纲
_TITLES = {
    1: ["绪论", "文献综述与理论基础", "研究设计", "研究结果与分析", "结论与建议"],
    2: ["研究背景与问题提出", "核心概念与文献回顾", "理论框架与研究假设",
        "数据、变量与方法", "实证结果", "结论与启示"],
    3: ["引言", "文献述评", "分析框架与研究假设", "研究设计与数据",
        "实证分析", "异质性讨论", "结论"],
}

_SUBS = {
    "文献综述与理论基础": ["核心概念的界定", "相关研究述评", "理论基础"],
    "核心概念与文献回顾": ["核心概念的界定", "国外研究进展", "国内研究进展"],
    "文献述评": ["概念界定与测量", "既有研究的主要结论", "研究空白与本文定位"],
    "理论框架与研究假设": ["理论依据", "研究假设的提出"],
    "研究设计": ["研究思路与技术路线", "数据来源与样本选择", "变量测量与模型设定"],
    "数据、变量与方法": ["数据来源与样本", "变量测量", "模型设定"],
    "研究设计与数据": ["样本与数据来源", "变量定义", "计量模型"],
    "实证结果与分析": ["描述性统计", "基准回归结果", "稳健性检验"],
    "实证结果": ["描述性统计", "基准回归", "异质性分析"],
    "实证分析": ["描述性统计", "基准回归结果", "机制检验"],
    "异质性讨论": ["区域异质性", "企业规模异质性"],
    "研究结果与分析": ["描述性统计", "主要发现", "进一步讨论"],
    "结论与展望": ["主要结论", "政策建议", "研究不足与展望"],
    "结论与启示": ["主要结论", "实践启示", "研究局限"],
    "结论与建议": ["主要结论", "对策建议", "研究不足"],
}

_CN = "一二三四五六七八九十"


def _cn_num(i: int) -> str:
    return _CN[i - 1] if 1 <= i <= 10 else str(i)


def offline_outline(title, degree="本科", sections=5, material="", total_words=None):
    pool = _TITLES[3] if degree in ("硕士", "博士") else (_TITLES[2] if degree == "本科" else _TITLES[1])
    heads = pool[: max(3, min(sections, len(pool)))]
    total = int(total_words or {"专科": 6000, "本科": 10000, "硕士": 25000, "博士": 45000}.get(degree, 10000))
    total = int(total * 0.94)

    plan = [(h, _SUBS.get(h, [])[: 1 if degree == "专科" else 3]) for h in heads]
    weights = []
    for h, subs in plan:
        w = 0.8 if any(k in h for k in ("绪论", "引言", "结论", "展望")) else 1.0
        w += 0.16 * len(subs)
        weights.append(w)
    ssum = sum(weights) or 1

    outline = []
    for i, ((h, subs), w) in enumerate(zip(plan, weights)):
        chap = int(total * w / ssum)
        node = {"level": 1, "heading": f"{_cn_num(i+1)}、{h}", "words": chap}
        if not subs:
            outline.append(node)
            continue
        lead = max(320, int(chap * 0.14))
        per = max(300, int((chap - lead) / len(subs)))
        node["words"] = lead
        outline.append(node)
        for j, sub in enumerate(subs):
            outline.append({"level": 2, "heading": f"（{_cn_num(j+1)}）{sub}", "words": per})
    return outline


def _as_int(v, default: int) -> int:
    """模型返回的 words/level 可能是 "1200字" 之类，安全转 int。"""
    try:
        if isinstance(v, bool):
            return default
        m = re.search(r"-?\d+", str(v))
        return int(m.group(0)) if m else default
    except Exception:
        return default


def _clean_outline(outline, target: int) -> list[dict] | None:
    clean = []
    for n in outline or []:
        if not isinstance(n, dict) or not str(n.get("heading", "")).strip():
            continue
        mats = n.get("materials") if isinstance(n.get("materials"), list) else []
        clean.append({
            "level": 1 if _as_int(n.get("level", 1), 1) == 1 else 2,
            "heading": re.sub(r"^#+\s*", "", str(n["heading"]).strip()),
            "words": max(150, min(_as_int(n.get("words", 800), 800) or 800, target)),
            "materials": [m for m in mats if m in ("data", "image", "formula", "code")][:2],
            "content": "", "status": "pending",
        })
    if not clean:
        return None
    cur = sum(n["words"] for n in clean)
    if cur and abs(cur - target) / target > 0.08:
        k = target * 0.96 / cur
        for n in clean:
            n["words"] = max(150, min(int(n["words"] * k), 2000))
    return clean


def gen_outline(project: dict, refs: list[dict], datasets: list | None = None) -> list[dict]:
    prof = DEGREE_PROFILES.get(project.get("degree", "本科"), DEGREE_PROFILES["本科"])
    target = int(project.get("words") or prof["words"])
    doc_type = project.get("doc_type", "毕业初稿")

    # 非“毕业初稿”文种：用该文种的专属骨架兜底；模型可用时按骨架细化
    doc_base = docprofiles.build_outline(doc_type, target)
    if doc_base:
        for n in doc_base:
            n["materials"] = plan_materials(n["heading"], n["level"])
            n["content"] = ""
            n["status"] = "pending"
        if _ready():
            skeleton = "\n".join(("  " * (n["level"] - 1)) + n["heading"] for n in doc_base)
            msgs = [
                {"role": "system", "content": SYS_OUTLINE},
                {"role": "user", "content": (
                    _ctx(project, refs, datasets)
                    + f"\n\n请按「{doc_type}」文种细化下面的大纲骨架：保留一级章节的主题、顺序与数量，"
                    "可细化或补充二级标题，并按目标字数分配 words。\n"
                    + skeleton
                    + "\n\n严格输出 JSON："
                    '{"outline":[{"level":1,"heading":"一、...","words":1200,"materials":["image"]}]}\n'
                    f"words 之和约等于 {target}；materials 从 data/image/formula/code 中选 0-2 项。"
                )},
            ]
            try:
                data = llm.ask_json(msgs, lambda: {"outline": doc_base}, temperature=0.4)
                refined = _clean_outline(data.get("outline") if isinstance(data, dict) else None, target)
                if refined:
                    for n in refined:
                        n["materials"] = plan_materials(n["heading"], n["level"])
                    return refined
            except Exception:
                pass
        return doc_base

    # 计算机研发类：专用结构，不套用社科模板
    if is_cs(project):
        base = cs_paper.cs_outline(project.get("title", ""), project.get("degree", "本科"), target)
        for n in base:
            n["materials"] = cs_paper.cs_materials(n["heading"], n["level"])
            n["content"] = ""
            n["status"] = "pending"
        return base

    fallback = (lambda: offline_outline(
        project.get("title", ""), project.get("degree", "本科"), prof["sections"],
        project.get("material", ""), target,
    )) if packs.econ_topic(project) else (
        lambda: generic_text.outline(project.get("degree", "本科"), prof["sections"], target))
    msgs = [
        {"role": "system", "content": SYS_OUTLINE},
        {"role": "user", "content": _ctx(project, refs, datasets) + "\n\n请设计大纲，严格输出 JSON："
         '{"outline":[{"level":1,"heading":"一、绪论","words":1500,"materials":["image","formula"]}]}\n'
         f"要求：一级标题 {prof['sections']} 个左右，可含二级标题；words 之和约等于 {target}；"
         "materials 从 data/image/formula/code 中选 0-2 项。"},
    ]
    try:
        data = llm.ask_json(msgs, lambda: {"outline": fallback()}, temperature=0.5)
        clean = _clean_outline(data.get("outline") if isinstance(data, dict) else None, target)
        if clean:
            return clean
    except Exception:
        pass
    return fallback()


# ------------------------------------------------------------------ 正文
def gen_section(project: dict, refs: list[dict], heading: str, need_words: int,
                prev_summary: str = "", level: int = 1,
                child_headings: list[str] | None = None,
                used: set[str] | None = None,
                datasets: list | None = None) -> str:
    cs = is_cs(project)
    pack = packs.pack_of(project)

    def _generic():
        return generic_text.paragraph(
            project.get("title", ""), heading, need_words, refs,
            random.Random(hash(heading) & 0xFFFF), level, used,
            has_children=bool(child_headings), children=child_headings,
            datasets=datasets,
        )

    if cs and pack == "classroom":
        fallback = lambda: cs_paper.cs_paragraph(
            heading, need_words, random.Random(hash(heading) & 0xFFFF), datasets, used, refs,
            level=level, children=child_headings,
        )
    elif pack == "econ":
        fallback = lambda: llm.offline_paragraph(
            project.get("title", ""), heading, need_words, refs,
            random.Random(hash(heading) & 0xFFFF), level, used,
            has_children=bool(child_headings), children=child_headings,
            datasets=datasets,
        )
    else:
        fallback = _generic
    if not _ready():
        return fallback()

    ref_count = max(1, min(len(refs), 20))
    data_hint = _data_hint(datasets)
    child_hint = ""
    if child_headings:
        child_hint = ("\n本节是章首导语，下辖小节：" + "、".join(child_headings) +
                      "。写承上启下的过渡，不展开小节内容。\n")
    style_hint = ""
    doc_hint = docprofiles.writing_hint(project.get("doc_type", "毕业初稿"))
    if cs and not doc_hint:
        style_hint = ("\n文体：计算机系统研发类论文。按「设计取舍—实现细节—实验验证」推进，"
                      "写明模块名、参数与指标口径，不写回归与假设检验。\n")
    if doc_hint:
        style_hint += f"\n文种要求：{doc_hint}\n"
    msgs = [
        {"role": "system", "content": SYS_WRITER},
        {"role": "user", "content": (
            _ctx(project, refs, datasets)
            + f"\n\n前文要点：{prev_summary or '（开篇）'}\n"
            f"\n只写这一节：「{heading}」，目标 {need_words} 字（±15%）。\n"
            + child_hint + style_hint + data_hint
            + "写作要求：\n"
            "1. 直接输出正文，不重复标题，不写「本节将…」；\n"
            "2. 分 2-5 段，每段 150-350 字，段间空行；\n"
            f"3. 引用用方括号编号，编号只能取 1-{ref_count}；\n"
            "4. 引用统计数据时必须使用上文给出的真实数值，不得编造；\n"
            "5. 不用 Markdown 标题、列表符号、加粗。"
        )},
    ]
    return llm.ask_text(msgs, fallback, temperature=0.78,
                        max_tokens=min(4000, need_words * 3))


def _data_hint(datasets: list | None) -> str:
    if not datasets:
        return ""
    lines = ["可引用的真实统计（务必与下文数字一致）："]
    for i, d in enumerate(datasets, 1):
        if d.table_rows and len(d.table_rows) >= 2:
            h = " | ".join(d.table_header)
            lines.append(f"  数据{i}（{d.indicator}）：{h}；首期 " +
                         " | ".join(d.table_rows[0]) + "；末期 " + " | ".join(d.table_rows[-1]))
    return "\n".join(lines) + "\n"


def gen_abstract(project: dict, refs: list[dict], body: str,
                 datasets: list | None = None) -> dict:
    cs = is_cs(project)
    if cs and not _ready():
        return cs_paper.cs_abstract(project.get("title", ""), body, datasets)
    fallback = lambda: (cs_paper.cs_abstract(project.get("title", ""), body, datasets)
                        if cs else llm.offline_abstract(project.get("title", ""), body, datasets))
    msgs = [
        {"role": "system", "content": SYS_WRITER},
        {"role": "user", "content": (
            _ctx(project, refs, datasets)
            + f"\n\n正文节选：\n{body[:5000]}\n\n"
            '输出 JSON：{"abstract_zh":"300字摘要","abstract_en":"English abstract",'
            '"keywords_zh":"词1；词2；词3","keywords_en":"kw1; kw2; kw3"}。'
            "摘要含目的、方法、发现、结论四要素。"
        )},
    ]
    data = llm.ask_json(msgs, lambda: fallback(), temperature=0.5)
    base = fallback()
    for k in ("abstract_zh", "abstract_en", "keywords_zh", "keywords_en"):
        if not str(data.get(k, "")).strip():
            data[k] = base[k]
    return data


# ------------------------------------------------------------------ 降重
REWRITE_SYS = (
    "你是学术文本改写专家。在完全保留原意、数据、引用编号的前提下重构句法，"
    "使字面重合率显著下降，同时保持学术语体严谨。"
)

_SYN = {
    "显著": ["明显", "较为突出", "在统计上可见"], "影响": ["作用", "效应", "带来的变化"],
    "提高": ["提升", "改善", "增强"], "降低": ["削弱", "压低", "减少"],
    "问题": ["议题", "困境", "待解之处"], "研究": ["考察", "探讨", "分析"],
    "表明": ["显示", "提示", "说明"], "因此": ["据此", "由此", "基于此"],
    "但是": ["然而", "不过", "与之相对"], "重要": ["关键", "不容忽视", "具有实质意义"],
    "方法": ["路径", "进路", "研究策略"], "分析": ["剖析", "解读", "梳理"],
    "通过": ["借助", "经由"], "存在": ["呈现出", "具备", "带有"],
    "机制": ["传导逻辑", "作用路径", "内在机理"], "结论": ["判断", "基本看法", "研究所得"],
    "能够": ["可以", "足以", "有能力"], "需要": ["有待", "尚需", "离不开"],
    "主要": ["大体上", "核心", "居于主导的"], "进一步": ["更深一层", "再往细处看"],
    "相关": ["有关", "对应"], "体现": ["反映", "折射出", "表现为"],
    "促进": ["推动", "带动", "助推"], "制约": ["约束", "限制", "构成障碍"],
    "差异": ["区别", "分化", "不一致"], "作用": ["功能", "效力", "所扮演的角色"],
    "变量": ["指标", "测量项"], "样本": ["观测对象", "数据集合"],
    "理论": ["学理", "理论层面"], "实践": ["现实", "操作层面"],
    "模型": ["网络结构", "模型结构"], "识别": ["判别", "辨识"],
    "检测": ["定位", "检出"], "精度": ["准确程度", "识别水平"],
}

_REORDER = [
    (r"^(.{4,20}?)的(.{2,12}?)对(.{2,16}?)具有(.{2,10}?)影响$", r"\3所受\4影响，与\1之\2密切相关"),
    (r"^(.+?)表明，?(.+)$", r"从\1可以看到，\2"),
    (r"^通过(.+?)，(.+)$", r"\2，其实现有赖于\1"),
    (r"^(.+?)是(.+?)的关键$", r"\2，在很大程度上取决于\1"),
    (r"^基于(.+?)，(.+)$", r"\2；这一判断以\1为依据"),
    (r"^(.+?)有助于(.+)$", r"\2因此获益于\1"),
    (r"^(.+?)导致(.+)$", r"\2的出现，可归因于\1"),
]

_MARK = ["从既有讨论看，", "更具体地说，", "换一个角度看，", "在这一点上，",
         "就实际情形而言，", "承接上文，"]


def _split_clauses(s: str) -> list[str]:
    return [p for p in re.split(r"(?<=[，；：])", s) if p.strip()]


def offline_rewrite(text: str, strength: float = 0.6) -> str:
    rng = random.Random(hash(text[:60]) & 0xFFFF)
    out_paras = []
    for para in [p for p in text.split("\n") if p.strip()]:
        new_sents = []
        for s in [x for x in re.split(r"(?<=[。！？])", para) if x.strip()]:
            core = s.rstrip("。！？")
            endp = s[len(core):] or "。"
            for pat, rep in _REORDER:
                if rng.random() < strength:
                    m = re.match(pat, core)
                    if m:
                        try:
                            core = m.expand(rep)
                        except Exception:
                            pass
                        break
            clauses = _split_clauses(core)
            if len(clauses) >= 3 and rng.random() < strength:
                head, tail = clauses[0], clauses[1:]
                rng.shuffle(tail)
                core = head + "".join(tail)
            elif len(clauses) == 2 and rng.random() < strength * 0.7:
                core = clauses[1].rstrip("，；：") + "，" + clauses[0].rstrip("，；：")
            for _ in range(2):
                for k, vs in _SYN.items():
                    if k in core and rng.random() < strength:
                        core = core.replace(k, rng.choice(vs), 1)
            if rng.random() < strength:
                core = core.replace("本文", rng.choice(["本研究", "笔者", "本项工作", "文章"]))
            if rng.random() < strength * 0.55:
                core = rng.choice(_MARK) + core
            new_sents.append(core + endp)

        merged, i = [], 0
        while i < len(new_sents):
            a = new_sents[i]
            if (i + 1 < len(new_sents) and len(a) < 42
                    and len(new_sents[i + 1]) < 42 and rng.random() < strength):
                merged.append(a.rstrip("。") + "，" + new_sents[i + 1].rstrip("。") + "。")
                i += 2
                continue
            if len(a) > 110 and rng.random() < strength:
                cut = a.find("，", len(a) // 2)
                if cut > 0:
                    merged.append(a[: cut + 1].rstrip("，") + "。")
                    merged.append(a[cut + 1:].lstrip("，"))
                    i += 1
                    continue
            merged.append(a)
            i += 1
        out_paras.append("".join(merged))
    return "\n".join(out_paras)


def rewrite_text(text: str, strength: float = 0.6, mode: str = "降重") -> str:
    if not text.strip():
        return text
    chunks, cur = [], ""
    for para in text.split("\n"):
        if len(cur) + len(para) > 2200:
            chunks.append(cur)
            cur = ""
        cur += para + "\n"
    if cur.strip():
        chunks.append(cur)
    outs = []
    for ch in chunks:
        fb = (lambda ch=ch: offline_rewrite(ch, strength))
        msgs = [{"role": "system", "content": REWRITE_SYS},
                {"role": "user", "content": (
                    f"改写模式：{mode}（强度 {strength:.1f}）。\n"
                    "要求：1) 保留全部 [n] 角标与数字；2) 不增删事实；"
                    "3) 句式重组，避免连续 8 字以上重复；4) 只输出正文。\n\n原文：\n" + ch)}]
        outs.append(llm.ask_text(msgs, fb, temperature=0.85, max_tokens=3000))
    return "\n".join(o.strip() for o in outs if o.strip())


# ------------------------------------------------------------------ AIGC
_AI_TELLS = [
    (r"首先[，,].{0,40}其次[，,].{0,40}(最后|再次)", 9, "机械三段式"),
    (r"其一[，,].{0,80}其二[，,].{0,80}其三", 9, "其一其二其三排比"),
    (r"不仅.{0,20}而且.{0,20}还", 5, "套式递进"),
    (r"综上所述", 6, "总结套语"),
    (r"总而言之|由此可见|不难看出", 4, "总结套语"),
    (r"随着.{0,15}的(不断)?(发展|进步|深入)", 8, "时代背景套话"),
    (r"在当今社会|在如今|新时代背景下", 6, "空泛开场"),
    (r"具有(重要|深远)的?(理论|现实|实践)?意义", 6, "意义空转"),
    (r"为.{0,12}提供了(有力|重要)(的)?(支撑|参考|借鉴)", 5, "价值声明"),
    (r"本文(旨在|试图|力图|致力于)", 4, "意图陈述"),
    (r"不可(忽视|或缺)", 4, "套语"),
    (r"日益(成为|凸显|重要)", 5, "套语"),
    (r"(不仅是|既是).{0,25}(也是|又是)", 4, "对偶套路"),
    (r"一方面.{0,60}另一方面", 5, "两面话结构"),
    (r"值得注意的是", 5, "提示套语"),
    (r"在一定程度上|在某种程度上|从某种意义上", 4, "模糊限定"),
    (r"从而(实现|达到|提升|促进|保障)", 4, "目的套语"),
]

# 「人味」特征：具体数字、举例、口语化转折、第一人称经验、真实困境
_HUMAN_HINTS = [
    (r"\d+(\.\d+)?\s*(%|倍|帧|毫秒|秒|像素|万|个|篇|人|间|年|字)", 1.2, "具体数字"),
    (r"(例如|比如|举个例子|以.{0,8}为例|具体到)", 1.5, "举例"),
    (r"(其实|说白了|反过来|问题在于|麻烦的是|好处是|代价是|难点是)", 1.3, "口语化转折"),
    (r"(我们发现|笔者|实测|试过|跑下来|踩过)", 1.6, "第一人称经验"),
    (r"(坑|折腾|麻烦|绕不开|行不通|吃力不讨好)", 1.0, "真实困境"),
]


def aigc_score(text: str) -> dict:
    """AIGC 倾向评分（0-100，越高越像机器写）。

    三部分构成：套语命中 + 句长/段长机械均匀度 + 「人味」特征缺失。
    """
    t = re.sub(r"\s+", "", text or "")
    if len(t) < 50:
        return {"score": 0, "level": "样本过短", "hits": [], "suggestions": []}

    sents = [s for s in re.split(r"[。！？]", text) if len(s.strip()) > 3]
    hits, raw = [], 0
    for pat, w, name in _AI_TELLS:
        found = re.findall(pat, text)
        if found:
            raw += w * min(len(found), 3)
            hits.append({"pattern": name, "count": len(found)})

    if sents:
        lens = [len(s) for s in sents]
        mean = sum(lens) / len(lens) or 1
        var = sum((x - mean) ** 2 for x in lens) / len(lens)
        cv = (var ** 0.5) / mean
        if cv < 0.30:
            raw += 14
            hits.append({"pattern": "句长过于均匀", "count": 0})
        elif cv < 0.40:
            raw += 6
            hits.append({"pattern": "句长偏均匀", "count": 0})
        long_ratio = sum(1 for x in lens if x > 60) / len(lens)
        if long_ratio > 0.5:
            raw += 10
            hits.append({"pattern": "长句占比过高", "count": round(long_ratio * 100)})

    # 词汇多样性：中文用二字组（bigram）统计，字符集比例对中文长文不适用
    grams = [t[i:i + 2] for i in range(len(t) - 1)]
    ttr = (len(set(grams)) / len(grams)) if grams else 1.0
    if ttr < 0.35:
        raw += 8
        hits.append({"pattern": "用词重复度高", "count": round(ttr, 2)})

    paras = [p for p in text.split("\n") if p.strip()]
    if len(paras) >= 3:
        pl = [len(p) for p in paras]
        pm = sum(pl) / len(pl)
        if pm and all(abs(x - pm) / pm < 0.15 for x in pl):
            raw += 8
            hits.append({"pattern": "段落长度整齐", "count": 0})

    # 「人味」密度：阈值随文档长度分层；样本过短时不参与该项判定
    human = sum(w * len(re.findall(pat, text)) for pat, w, _ in _HUMAN_HINTS)
    density = human / max(1, len(t) / 1000)
    if len(t) >= 800:
        base = 1.2 if len(t) < 3000 else (1.0 if len(t) < 10000 else 0.8)
        if density < base:
            raw += 12
            hits.append({"pattern": "缺少具体细节与人味", "count": round(density, 1)})
        elif density < base * 1.8:
            raw += 5

    score = max(0, min(100, int(raw * 1.75)))
    level = "低" if score < 30 else ("中" if score < 60 else "高")
    sug = []
    if any(h["pattern"] in ("机械三段式", "其一其二其三排比") for h in hits):
        sug.append("拆掉「首先/其次」「其一/其二」的编号骨架，改成按因果或对比推进。")
    if any("句长" in h["pattern"] for h in hits):
        sug.append("插入 1-2 句 10 字以内的短句打断节奏，例如「代价是明显的。」")
    if any(h["pattern"] == "长句占比过高" for h in hits):
        sug.append("超过 60 字的长句拆成两句：一句摆事实，一句下判断。")
    if any(h["pattern"] == "缺少具体细节与人味" for h in hits):
        sug.append("补具体数字、具体场景或反例；没有数字就写实际踩过的坑。")
    if any(h["pattern"] in ("总结套语", "提示套语") for h in hits):
        sug.append("删掉「值得注意的是」「综上所述」，读者不需要被提醒该注意什么。")
    return {"score": score, "level": level, "hits": hits,
            "human_density": round(density, 1), "suggestions": sug}


# ------------------------------------------------------------------ 体检
def structure_report(project: dict, sections: list[dict], refs: list[dict]) -> dict:
    total = sum(llm.cn_len(s.get("content", "")) for s in sections)
    target = int(project.get("words") or 10000)
    by_sec = [{"heading": s["heading"], "words": llm.cn_len(s.get("content", "")),
               "target": s["target_words"]} for s in sections if s.get("content")]
    gaps = [b for b in by_sec if b["target"] and b["words"] < b["target"] * 0.7]
    body = "\n".join(s.get("content", "") for s in sections)
    cited = {int(x) for x in re.findall(r"\[(\d{1,2})\]", body)}
    bad = [c for c in cited if c > len(refs) or c < 1]
    unused = [i for i in range(1, len(refs) + 1) if i not in cited]
    return {
        "total_words": total, "target_words": target,
        "completion": round(total / target * 100, 1) if target else 0,
        "sections": by_sec, "short_sections": [g["heading"] for g in gaps],
        "reference_count": len(refs), "cited_count": len(cited - set(bad)),
        "bad_citations": bad, "uncited_refs": unused[:20],
        "aigc": aigc_score(body),
    }
