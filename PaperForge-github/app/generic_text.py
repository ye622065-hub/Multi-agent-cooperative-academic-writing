"""学科中立的通用学术兜底。

没有配置大模型（或调用失败）、且选题不属于「经管实证」「课堂行为识别」
这类专用句库时，用这里的通用表达：
- 不预设「变量 / 回归 / 假设」，也不预设「课堂 / 学生 / 抬头率」；
- 只写研究问题、材料与方法、分析与限度、结论与展望这类放之各学科皆通的表述；
- 标题、章节名会带进句子，避免通篇空转。
"""
from __future__ import annotations

import random
import re

_CN = "一二三四五六七八九十"

_TITLES = {
    "专科": [
        ("绪论", ["研究背景与意义", "研究内容与方法"]),
        ("概念与理论基础", ["核心概念界定", "相关研究述评"]),
        ("研究过程与分析", ["研究对象与材料", "分析与讨论"]),
        ("结论", ["主要结论", "不足与展望"]),
    ],
    "本科": [
        ("绪论", ["研究背景与意义", "国内外研究现状", "研究内容与方法"]),
        ("概念与理论基础", ["核心概念界定", "理论基础", "分析框架"]),
        ("研究设计与实施", ["研究思路", "研究对象与资料来源", "研究方法"]),
        ("分析与讨论", ["现状与问题分析", "影响因素分析", "进一步讨论"]),
        ("结论与展望", ["主要结论", "研究不足与展望"]),
    ],
    "硕士": [
        ("绪论", ["研究背景与意义", "国内外研究现状", "研究问题与方法"]),
        ("概念界定与理论基础", ["核心概念", "理论视角", "分析框架"]),
        ("研究设计与实施", ["研究思路与技术路线", "研究对象与资料来源", "研究方法"]),
        ("分析与讨论", ["现状与特征", "因素分析", "机制讨论"]),
        ("结论与展望", ["主要结论", "创新与不足", "未来展望"]),
    ],
}
_TITLES["博士"] = _TITLES["硕士"]

_CN_NUM = _CN


def _cn(i: int) -> str:
    return _CN_NUM[i - 1] if 1 <= i <= 10 else str(i)


def topic_of(title: str) -> str:
    t = (title or "").strip()
    t = re.sub(r"(的)?(研究|分析|探讨|初探|述评|综述|设计|实现|报告)$", "", t).strip()
    return t or (title or "本文主题")


# ------------------------------------------------------------------ 段落
_BANK = {
    "bg": [
        "“{T}”是相关领域讨论较多的问题，其理论内涵与现实指向仍有辨析的空间。",
        "围绕“{T}”，已有研究积累了较为丰富的成果，但概念使用与分析口径并不完全一致。",
        "从研究背景看，“{T}”既涉及理论层面的解释，也与具体实践密切相关。",
        "对“{T}”的讨论需要放在具体情境中展开，脱离语境的一般化判断容易掩盖差异。",
        "“{T}”之所以值得研究，在于它连接了多个层面的问题，单一视角往往难以给出完整说明。",
        "随着相关讨论的推进，“{T}”的研究重心已经由现象描述逐步转向机制与条件的分析。",
    ],
    "gap": [
        "总体来看，既有研究对本问题的讨论仍存在不足：概念界定不够统一，分析框架差异较大，情境化证据也显不足。",
        "已有结论之间的分歧提示，“{T}”的作用条件可能比表面上更复杂，需要更细致的分析。",
        "现有成果为本文提供了基础，但对关键条件的界定仍需进一步讨论。",
        "已有文献多聚焦于某一侧面，对整体图景的把握仍显不足。",
        "同一问题在不同研究中的结论并不一致，这既与方法差异有关，也与对象和情境的差别有关。",
        "因此，对“{T}”的讨论有必要回到问题本身，避免概念泛化。",
    ],
    "lit": [
        "已有文献对“{T}”的讨论大致沿两条线索展开：一条侧重概念与理论解释，另一条侧重经验材料与具体情境。",
        "在理论层面，研究者围绕“{T}”的界定、构成与边界提出了不同看法。",
        "在经验层面，相关研究多借助案例、调查或文本材料展开分析，结论因对象和情境而异。",
        "从研究对象看，既有成果涵盖不同地区、行业与群体，可比性有限。",
        "从研究方法看，定量与定性路径各有所长，也各自受到资料条件的约束。",
        "既有研究在提供分析入口的同时，也留下了继续讨论的空间。",
    ],
    "method": [
        "本文以“{T}”为研究对象，主要采用文献分析、比较分析与案例讨论等方法展开。",
        "研究首先明确核心概念与分析范围，再依据材料说明问题的主要表现，最后归纳结论与启示。",
        "在材料来源上，本文尽可能使用可核验的公开资料与已有研究成果。",
        "为便于讨论，文中先界定研究对象与范围，再说明分析步骤与依据。",
        "具体分析中，本文重视材料之间的相互印证，也注意不同来源之间的差异。",
        "受资料可得性限制，本文的分析以现有材料为据，结论的适用范围以此为准。",
    ],
    "result": [
        "从已有材料看，“{T}”在具体情境中表现出明显差异，不同条件对应的结果并不相同。",
        "上述分析显示，影响“{T}”的因素并非单一，而是多因素共同作用的结果。",
        "这些发现与既有研究既有呼应，也存在差别，差别之处主要源于对象与情境的不同。",
        "需要指出的是，本文的分析仍是初步的，相关判断有待更多材料检验。",
        "就现有证据而言，对“{T}”的判断需要结合具体情境，不宜作笼统结论。",
    ],
    "discuss": [
        "基于前述分析，可以进一步讨论其含义：“{T}”的相关判断需要结合具体情境。",
        "上述讨论也提示，对“{T}”的理解不能停留在静态描述，而应关注其条件与边界。",
        "与既有研究相比，本文更强调对差异与条件的说明，而非给出一般化的结论。",
        "当然，这一判断并不意味着其他解释不成立，具体结论仍有待比较与检验。",
    ],
    "concl": [
        "本文围绕“{T}”展开讨论，主要结论可概括为：概念界定是讨论的前提；“{T}”的表现受多重条件影响；相关判断须结合具体情境。",
        "通过前文分析，“{T}”的基本脉络、主要问题与可能方向得到了较为系统的呈现。",
        "基于上述讨论，本文认为后续工作应在对象界定、材料获取与比较分析上继续推进。",
    ],
    "limit": [
        "本文的不足主要在于资料范围与论证深度：所用材料以公开资料为主，尚缺少更系统的检验。",
        "后续研究可在扩大资料范围、改进分析口径与加强跨案例比较等方面继续推进。",
        "此外，受篇幅所限，本文对个别问题的讨论仍显简略，有待专门研究。",
    ],
}

_ROLE_BY_HEADING = [
    (r"绪论|引言|背景|问题提出|研究意义", ["bg", "gap", "lit"]),
    (r"文献|综述|述评|研究现状|理论基础|概念|理论", ["lit", "gap", "bg"]),
    (r"研究设计|研究思路|研究方法|方法|技术路线|研究对象|资料来源|数据|样本|测度", ["method", "bg"]),
    (r"结果|分析|发现|讨论|实证|实验|检验", ["result", "discuss", "method"]),
    (r"结论|总结|对策|建议|展望|不足|局限", ["concl", "limit", "discuss"]),
]


def _roles_for(heading: str) -> list[str]:
    for pat, roles in _ROLE_BY_HEADING:
        if re.search(pat, heading or ""):
            return roles
    return ["bg", "discuss", "result"]


def paragraph(title: str, heading: str, need, refs=None, rng=None, level: int = 1,
              used: set[str] | None = None, has_children: bool = False,
              children: list[str] | None = None, datasets=None) -> str:
    """签名与 llm.offline_paragraph 对齐，便于 engine 直接替换。"""
    rng = rng or random.Random(0)
    used = used if used is not None else set()
    T = topic_of(title)

    if level == 1 and has_children and children:
        ch = "、".join(children[:8])
        lead = f"本章围绕“{T}”展开，依次讨论{ch}。"
        extra = [
            "各节之间按问题—材料—分析—结论的顺序推进，前一节为后一节提供必要的铺垫。",
            "以下先交代基本概念与研究范围，再结合材料展开具体分析，最后作简要归纳。",
        ]
        if lead not in used:
            used.add(lead)
        out = lead
        total = len(lead)
        for s in extra:
            if need and total >= need:
                break
            if s not in used:
                used.add(s)
                out += s
                total += len(s)
        paras = [out]
        return "\n\n".join(paras)

    funcs = _roles_for(heading)
    pool: list[str] = []
    for f in funcs:
        for tpl in _BANK.get(f, []):
            s = tpl.format(T=T)
            if s not in used and s not in pool:
                pool.append(s)
    # 不够时用其他类的句子补齐
    for f, arr in _BANK.items():
        if f in funcs:
            continue
        for tpl in arr:
            s = tpl.format(T=T)
            if s not in used and s not in pool:
                pool.append(s)
    rng.shuffle(pool)
    if used:
        # 池中句子全用过时，允许重复但换行，避免空文本
        pass

    chosen: list[str] = []
    total = 0
    need = int(need or 800)
    for s in pool:
        if total >= need:
            break
        chosen.append(s)
        used.add(s)
        total += len(s)
    if not chosen:
        unchosen = [tpl.format(T=T) for arr in _BANK.values() for tpl in arr]
        rng.shuffle(unchosen)
        chosen = unchosen[: max(2, need // 60)]
        total = sum(len(x) for x in chosen)

    # 每 2~3 句成段
    paras = []
    cur: list[str] = []
    for s in chosen:
        cur.append(s)
        if len(cur) >= 3:
            paras.append("".join(cur))
            cur = []
    if cur:
        paras.append("".join(cur))
    return "\n\n".join(paras)


# ------------------------------------------------------------------ 大纲
def outline(degree: str = "本科", sections: int = 5, total_words: int = 8000) -> list[dict]:
    plan = _TITLES.get(degree, _TITLES["本科"])
    if sections and sections < len(plan):
        plan = plan[: max(3, sections)]
    total = int((total_words or 8000) * 0.94)
    weights = []
    for h, subs in plan:
        w = 0.8 if any(k in h for k in ("绪论", "引言", "结论", "展望")) else 1.0
        w += 0.16 * len(subs)
        weights.append(w)
    ssum = sum(weights) or 1
    nodes: list[dict] = []
    for i, ((h, subs), w) in enumerate(zip(plan, weights)):
        chap = int(total * w / ssum)
        nodes.append({"level": 1, "heading": f"{_cn(i + 1)}、{h}", "words": chap})
        if subs:
            lead = max(300, int(chap * 0.14))
            per = max(280, int((chap - lead) / len(subs)))
            nodes[-1]["words"] = lead
            for j, sub in enumerate(subs):
                nodes.append({"level": 2, "heading": f"（{_cn(j + 1)}）{sub}", "words": per})
    return nodes
