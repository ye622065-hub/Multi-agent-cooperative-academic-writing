"""LLM 客户端 + 离线学术撰写引擎。

有 API Key 时走 OpenAI 兼容接口（DeepSeek 等）；
无 Key / 调用失败时自动降级到本地引擎，保证整条链路永远可用。
"""
from __future__ import annotations

import json
import random
import re
from typing import Callable

import httpx

from .config import load_config

# ------------------------------------------------------------------ 基础调用


class LLMError(Exception):
    pass


def _payload(messages, temperature, max_tokens, json_mode, model=None):
    cfg = load_config()
    p = {
        "model": model or cfg["llm_model"],
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    if json_mode:
        p["response_format"] = {"type": "json_object"}
    return p, cfg


def _headers(cfg) -> dict:
    return {
        "Authorization": f"Bearer {cfg['llm_api_key']}",
        "Content-Type": "application/json",
    }


def chat(messages, temperature=0.7, max_tokens=4000, json_mode=False, timeout=None) -> str:
    cfg = load_config()
    if not (cfg["llm_base_url"] and cfg["llm_api_key"]):
        raise LLMError("no_provider")
    payload, cfg = _payload(messages, temperature, max_tokens, json_mode)
    url = cfg["llm_base_url"].rstrip("/") + "/chat/completions"
    try:
        with httpx.Client(timeout=timeout or cfg["llm_timeout"]) as c:
            r = c.post(url, headers=_headers(cfg), json=payload)
            if r.status_code >= 400:
                raise LLMError(f"http_{r.status_code}: {r.text[:300]}")
            data = r.json()
        return data["choices"][0]["message"]["content"] or ""
    except LLMError:
        raise
    except Exception as e:
        raise LLMError(str(e)) from e


def ask_json(messages, fallback: Callable[[], dict], temperature=0.4, max_tokens=3000) -> dict:
    try:
        raw = chat(messages, temperature=temperature, max_tokens=max_tokens, json_mode=True)
    except LLMError:
        return fallback()
    txt = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    try:
        return json.loads(txt)
    except Exception:
        m = re.search(r"\{.*\}", txt, flags=re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                pass
    return fallback()


def ask_text(messages, fallback, temperature=0.75, max_tokens=3000) -> str:
    try:
        out = (chat(messages, temperature=temperature, max_tokens=max_tokens) or "").strip()
        if len(out) < 80:
            raise LLMError("too_short")
        return out
    except LLMError:
        return fallback()


# ------------------------------------------------------------------ 关键词

STOP = set(
    """的 了 和 与 及 在 对 从 为 是 有 以 其 之 这 那 一个 一种 我们 本文 研究 分析 影响 问题 基于
研究 视角 机制 路径 方法 应用 探讨 关于 及其 以及 样本 数据 考虑 关注 之间 相关 可以 需要
进行 通过 使用 采用 包括 主要 重要 方面 情况 具有 一定 较为 更加 能够 应该 可能 表明 显示
既有 刻画 二者 一类 二类 三类 大致 倾向 试图 说明 讨论 关注 形成 获得 提供 构成 体现 呈现
进一步 从而 因此 但是 然而 由于 如果 虽然 并且 或者 其他 各种 不同 相同 具体 一般 通常
显著 明显 较为 具有 存在 出现 发生 达到 超过 低于 高于 上述 如下 以下 例如 比如
a an the of and in on for to with by as at is are was were be this that from into""".split()
)

_JIEBA = None


def _jieba():
    global _JIEBA
    if _JIEBA is False:
        return None
    if _JIEBA is None:
        try:
            import jieba
            import jieba.analyse  # noqa: F401
            import jieba.posseg  # noqa: F401

            jieba.setLogLevel(60)
            _JIEBA = jieba
        except Exception:
            _JIEBA = False
            return None
    return _JIEBA


_KEEP_POS = ("n", "nz", "nt", "ns", "vn", "v", "eng", "j", "l", "i")


def keywords(text: str, n: int = 6) -> list[str]:
    """关键词抽取：jieba 词性过滤 + TF-IDF；缺库时退回字频启发式。"""
    text = (text or "").strip()
    if not text:
        return ["研究主题"]
    jb = _jieba()
    if jb:
        try:
            import jieba.analyse as ana

            cand = ana.extract_tags(text, topK=n * 8)
            words = []
            for w in cand:
                if len(w) < 2 or w in STOP:
                    continue
                if re.fullmatch(r"[a-zA-Z]+", w) and len(w) < 4:
                    continue
                if re.fullmatch(r"[\d.]+", w):
                    continue
                words.append(w)
            out, seen = [], set()
            for w in words:
                if any(w in s or s in w for s in seen):
                    continue
                seen.add(w)
                out.append(w)
                if len(out) >= n:
                    break
            if out:
                return out
        except Exception:
            pass

    zh = re.findall(r"[\u4e00-\u9fa5]{2,6}", text)
    en = re.findall(r"[A-Za-z]{4,}", text)
    freq: dict[str, float] = {}
    for w in zh + [e.lower() for e in en]:
        if w in STOP:
            continue
        freq[w] = freq.get(w, 0) + 1 + (0.6 if 3 <= len(w) <= 4 else 0)
    ranked = sorted(freq.items(), key=lambda kv: -kv[1])
    out, seen = [], set()
    for w, _ in ranked:
        if any(w in s or s in w for s in seen):
            continue
        seen.add(w)
        out.append(w)
        if len(out) >= n:
            break
    return out or ["研究主题"]


def cn_len(s: str) -> int:
    s = re.sub(r"\s+", "", s or "")
    return len(s)


# ------------------------------------------------------------------ 题目解析
# "A对B的影响研究" -> iv=A, dv=B；"X如何影响Y" -> 同；"……视角下的Y" -> topic

_ROLE_PATTERNS = [
    (r"^(.{2,20}?)对(.{2,18}?)的(?:影响|作用|效应|冲击)", "iv_dv"),
    (r"^(.{2,20}?)如何(?:影响|作用于|改变)(.{2,18})", "iv_dv_how"),
    (r"^(?:基于|从)(.{2,18}?)(?:视角|框架|理论)(?:下)?的?(.{2,20}?)(?:研究|分析|考察)", "ctx_topic"),
    (r"^(.{2,20}?)与(.{2,18}?)(?:的)?(关系|关联|互动)", "rel"),
]

_TAIL = re.compile(r"(研究|分析|探析|初探|考察|思考|综述|述评|实证|检验|以.*?为例|——.*)$")

_MEDIATORS = ["组织韧性", "吸收能力", "融资约束", "知识整合", "管理创新", "资源配置效率", "人力资本结构"]


def parse_title(title: str) -> dict:
    t = re.sub(r"[《》\s]", "", title or "")
    t_core = _TAIL.sub("", t) or t
    for pat, kind in _ROLE_PATTERNS:
        m = re.match(pat, t_core)
        if not m:
            continue
        if kind == "iv_dv":
            iv, dv = m.group(1), m.group(2)
        elif kind == "iv_dv_how":
            iv, dv = m.group(1), m.group(2)
        elif kind == "ctx_topic":
            return {"topic": m.group(2), "iv": m.group(1), "dv": m.group(2),
                    "ctx": m.group(1), "mode": "ctx"}
        elif kind == "rel":
            return {"topic": t_core, "iv": m.group(1), "dv": m.group(2),
                    "ctx": "", "mode": "rel"}
        iv, dv = iv.strip(), dv.strip()
        if len(iv) >= 2 and len(dv) >= 2:
            return {"topic": t_core, "iv": iv, "dv": dv, "ctx": "", "mode": "iv_dv"}
    ks = keywords(t_core, 6)
    iv = ks[0] if ks else "核心变量"
    dv = ks[1] if len(ks) > 1 else "结果变量"
    return {"topic": t_core, "iv": iv, "dv": dv, "ctx": "", "mode": "plain"}


# ------------------------------------------------------------------ 离线大纲

_TITLES = {
    1: ["绪论", "文献综述与理论基础", "研究设计", "研究结果与分析", "结论与建议"],
    2: ["研究背景与问题提出", "核心概念与文献回顾", "理论框架与研究假设", "数据、变量与方法", "实证结果", "结论与启示"],
    3: ["引言", "文献述评", "分析框架与研究假设", "研究设计与数据", "实证分析", "异质性讨论", "结论"],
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
    "讨论与政策建议": ["结果讨论", "政策建议"],
}

_CN = "一二三四五六七八九十"


def _cn_num(i: int) -> str:
    return _CN[i - 1] if 1 <= i <= 10 else str(i)


def offline_outline(title, degree="本科", sections=5, material="", total_words=None):
    pool = _TITLES[3] if degree in ("硕士", "博士") else (_TITLES[2] if degree == "本科" else _TITLES[1])
    heads = pool[: max(3, min(sections, len(pool)))]
    total = int(total_words or {"专科": 6000, "本科": 10000, "硕士": 25000, "博士": 45000}.get(degree, 10000))
    total = int(total * 0.94)  # 实际产出稳定溢出 5-8%，预算先压 6%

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


# ------------------------------------------------------------------ 离线正文
# 设计：每节按「功能段」组织，功能段之间不重复用句；同一节内句子去重。

_FUNC_BY_SECTION = [
    # 二级小节优先（更精确）
    ("核心概念的界定|概念界定|内涵界定|变量定义", ["concept"]),
    ("国外研究进展|国外研究", ["stream_intl"]),
    ("国内研究进展|国内研究", ["stream_dom"]),
    ("相关研究述评|既有研究的主要结论|研究现状", ["stream", "critique"]),
    ("研究空白与本文定位", ["critique", "blank", "value"]),
    ("理论基础|理论依据|分析框架", ["theory", "mechanism"]),
    ("研究假设的提出|假设提出", ["hypo", "mechanism"]),
    ("研究思路与技术路线|技术路线", ["design", "model"]),
    ("数据来源与样本|样本与数据来源|样本选择", ["sample", "descr"]),
    ("变量测量与模型设定|变量测量|模型设定|计量模型", ["measure", "model"]),
    ("描述性统计", ["descr", "baseline"]),
    ("基准回归结果|基准回归", ["baseline", "robust"]),
    ("稳健性检验", ["robust", "discuss"]),
    ("机制检验|中介检验", ["mechanism", "robust"]),
    ("异质性分析|区域异质性|企业规模异质性", ["hetero", "discuss"]),
    ("主要发现|进一步讨论", ["baseline", "discuss"]),
    ("主要结论|实践启示|对策建议|政策建议", ["concl", "policy"]),
    ("研究不足|研究局限|不足与展望|展望", ["limit", "future"]),
    # 一级章节
    ("绪论|引言|背景", ["open", "gap", "question", "value"]),
    ("文献|综述|述评", ["concept", "stream", "critique", "blank"]),
    ("理论|框架|假设", ["theory", "mechanism", "hypo"]),
    ("设计|方法|数据|变量|模型", ["design", "sample", "measure", "model"]),
    ("结果|实证|回归|检验|分析", ["descr", "baseline", "robust", "hetero"]),
    ("异质", ["hetero", "mechanism", "discuss"]),
    ("讨论|建议|启示|对策", ["discuss", "policy", "limit"]),
    ("结论|展望|结语|不足", ["concl", "contrib", "future"]),
]

_T = {
    # ---------------- 绪论 / 背景
    "open": [
        "近年来，{iv}的快速推进正在改变{dv}的形成条件。这一变化并非单纯的技术叠加，而是同时牵动了要素配置、组织形式与外部约束三个层面，使原本稳定的经验关系出现松动。",
        "围绕{iv}的讨论已持续多年，但既有判断大多建立在{iv}尚处于起步阶段的观察之上。当推进速度明显加快之后，{dv}所面对的条件已与早期研究相去甚远。",
        "{iv}在实践中的扩散速度超出了理论预期的节奏，由此带来的直接后果是：{dv}不再能仅由传统要素来解释，需要引入新的分析维度。",
        "如果把{iv}视为一次系统性的条件重置，那么受影响的绝不只是效率指标。{dv}所依赖的信息结构、激励安排与合法性基础，都在这一过程中被重新界定。",
        "从政策文本到企业实践，{iv}在近十年间完成了从倡议到常态的转变。变化的规模之大，使得围绕{dv}的旧有经验面临系统性检验的必要。",
        "在国际比较的视野中，{iv}的推进路径存在明显差异，而{dv}的表现也随之分化。这种同步出现的差异，为识别因果关系提供了难得的观察窗口。",
    ],
    "gap": [
        "既有研究对二者关系的判断并不一致。一部分文献报告了稳定的正向关联，另一部分则发现效应在特定区间内消失甚至反转，分歧的成因尚未得到系统说明。",
        "现有讨论更多停留在相关性的描述上，对作用发生的中间环节着墨有限，这使得结论难以直接转化为可操作的政策建议。",
        "已有成果在样本选择上偏重特定区域或特定行业，跨情境的外部效度仍待检验，尤其缺乏对边界条件的显式刻画。",
        "一个常被忽略的事实是，{iv}的推进并非均匀铺开，而是沿着产业基础与制度条件逐层展开。这种非均衡性意味着平均效应可能掩盖了结构性的分化。",
        "在测量层面，{iv}常被简化为单一指标，{dv}也多用总量刻画，二者的匹配度因此打了折扣，估计结果的可比性受到限制。",
        "多数研究默认{iv}的作用是线性的，但协调成本的存在提示效应可能随时间或规模发生方向性变化，这一点尚未得到充分检验。",
    ],
    "question": [
        "由此引出本文的核心问题：{iv}究竟通过何种路径作用于{dv}？这一作用在什么条件下会被强化，又在什么条件下被削弱？",
        "本文试图回答两个相互关联的问题：其一，{iv}对{dv}的整体效应是否存在；其二，若存在，其中介机制与边界条件分别是什么。",
        "需要澄清的是，本文关心的不是{iv}是否越多越好，而是它在何种配置下才真正转化为{dv}的改善。",
        "问题的关键在于传导而非投入。若中间环节堵塞，再大的{iv}规模也难以形成{dv}的实质提升，这正是本文要检验的判断。",
    ],
    "value": [
        "回答上述问题至少有两点意义。理论上，它有助于把分散的经验发现整合进一个可检验的框架；实践上，它为判断政策着力点提供了依据。",
        "本研究的边际贡献在于：把{iv}的影响拆解为可分离的传导环节，并将情境条件纳入统一的分析结构，而非停留在总体效应的估计上。",
        "就现实针对性而言，结论可以帮助识别哪些投入是有效的，哪些只是形式上的覆盖，从而减少资源错配。",
        "从方法上看，本文对中介与调节的联合检验，也为处理同类问题提供了一个可复用的分析模板。",
    ],
    # ---------------- 概念 / 文献
    "concept": [
        "概念界定是讨论的起点。{iv}通常被理解为一种以数字技术为载体的组织变革过程，其内涵既包括技术投入，也包括与之匹配的流程再造与能力重建。",
        "在操作层面，{dv}的测量存在客观指标与主观评价两条路线。前者依赖公开数据，可比性强但颗粒度粗；后者贴近微观行为，却容易受到共同方法偏差的干扰。",
        "学者们对{iv}的界定大体分为窄口径与宽口径两类。窄口径聚焦技术应用本身，宽口径则把组织变革与能力积累一并纳入，本文采用后者。",
        "{dv}并非单一维度的概念。它既包含结果层面的产出，也包含过程层面的效率，二者在短期内的变动方向未必一致。",
        "从构念效度出发，{iv}至少应涵盖投入强度、应用广度与融合深度三个方面，仅以投入规模衡量容易高估其实际作用。",
        "概念的操作化需要与理论定义保持一致。若定义强调过程，测量就应包含过程指标；若定义强调结果，则应以产出为主，混用会导致解释困难。",
        "在中文语境中，{iv}一词常与信息化、智能化并用，三者的边界并不清晰。本文的用法更接近组织变革，而非单纯的技术升级。",
        "这一界定带来一个直接后果：{iv}不能被简化为一笔投入，它同时意味着流程、权限与考核方式的调整。",
        "对{dv}的界定同样需要谨慎。若把它理解为结果指标，就应剥离过程性因素；若理解为综合能力，则需说明各维度的权重来源。",
        "{med}在本研究中被处理为状态变量而非行为变量，理由是它更接近组织的存量特征，短期内不易剧烈变动。",
    ],
    "stream": [
        "第一支文献关注总体效应，多以区域或行业面板数据估计{iv}与{dv}的相关系数，结论普遍支持正向关系，但对效应大小的估计差异较大。",
        "第二支文献转向机制解释，尝试识别中介变量。其中，{med}被反复提及，理由是{iv}改变了信息可得性，进而影响组织的决策质量。",
        "第三支文献强调情境依赖，认为效应强弱取决于制度环境、市场结构与企业发展阶段，这一视角解释了此前结论不一致的部分原因。",
        "还有一类研究从反向因果入手，指出{dv}表现较好的主体更有能力承担{iv}的转型成本，这一质疑对识别策略提出了更高要求。",
        "在跨国比较中，学者发现{iv}的效应在市场化程度较高的经济体中更为明显，提示制度环境可能构成前置条件。",
        "近期文献开始关注{iv}的内部结构差异，把通用技术与专用技术区分开来，发现后者的边际贡献显著更高。",
        "从引证结构看，这一领域的经典文献多发表于十年前，近年成果的引用集中在少数团队，学术分工尚未充分展开。",
        "在方法上，早期研究以案例归纳为主，中期转向大样本回归，近五年则开始尝试准自然实验与双重差分。",
        "值得注意的是，不同学科对同一现象的解释路径差异明显，经济学关注激励，管理学关注能力，社会学则关注合法性。",
        "跨学科对话的不足，使得{iv}的知识积累呈现出碎片化特征，结论之间缺乏可比的基准。",
    ],
    "stream_intl": [
        "国外文献起步较早，最初关注的是信息技术投入与生产率之间的关系，由此形成了所谓生产率悖论的讨论。",
        "在生产率悖论之后，研究重心逐渐转向组织层面，学者们发现技术投入必须与流程再造同步，否则难以转化为可见的产出。",
        "欧洲学者的贡献在于引入了制度比较的视角，他们指出同样的{iv}政策在不同监管环境下会带来截然不同的{dv}表现。",
        "美国文献更强调市场机制，认为竞争压力会加速{iv}的扩散，并通过优胜劣汰提升整体{dv}水平。",
        "近年来，国外研究开始使用企业层面的微观数据，识别精度明显提高，但对发展中经济体的覆盖仍然不足。",
        "也有学者提出反向质疑，认为{iv}与{dv}的同步上升可能共同源于第三类因素，例如管理水平的整体提升。",
    ],
    "stream_dom": [
        "国内研究大体沿着三条线索展开：政策解读、现状描述与效应检验，其中前两类占比更高。",
        "在政策解读方面，学者们着重讨论{iv}与高质量发展目标之间的衔接，为后续实证研究提供了问题来源。",
        "现状描述类研究多以区域或行业数据刻画{iv}的推进程度，形成了较为丰富的指标体系，但口径尚未统一。",
        "效应检验类研究在近五年快速增加，多数借助上市公司数据，结论总体支持{iv}对{dv}的正向作用。",
        "与国外文献相比，国内研究对制度背景的刻画更为细致，但在因果识别上与前沿方法仍有距离。",
        "值得注意的是，国内学者对{med}的关注度较高，相关中介检验构成了一个相对集中的研究板块。",
    ],
    "critique": [
        "上述研究提供了重要基础，但仍有三处可以推进。其一，多数文献把{iv}处理为同质变量，忽略了其内部结构的差异；其二，中介机制的检验多依赖逐步回归，对因果识别的约束不足；其三，边界条件的讨论多为事后解释，缺少事前设定。",
        "方法层面，截面数据难以排除遗漏变量的干扰，而准自然实验的设计在{iv}这类渐进式变化中并不容易构造，这也是结论稳健性时常受到质疑的原因。",
        "一个技术性的问题是，多数研究在估计中介效应时未考虑中介变量本身的内生性，所得比例可能被高估。",
        "此外，{dv}的测量多依赖年报文本或问卷自评，前者受披露策略影响，后者受社会赞许性影响，误差方向并不随机。",
        "现有文献对滞后结构的处理也较为粗略，多数只做一期滞后，难以刻画效应的累积与衰减过程。",
    ],
    "blank": [
        "据此，本文的定位是：在一个统一框架内同时估计总体效应、识别中介路径并检验边界条件，以弥补上述缺口。",
        "与既有研究相比，本文不追求样本规模的扩张，而着眼于把机制讲清楚，并把条件说明白。",
        "这一取向也决定了本文的结构安排：先立框架，再定方法，最后以分组与交互项检验条件性。",
    ],
    # ---------------- 理论
    "theory": [
        "本文的分析以资源基础观与制度理论为依托。前者强调异质性资源带来的持续优势，后者提示外部合法性对组织行为的约束，两者结合可以解释为何相同的{iv}投入会带来不同的{dv}结果。",
        "从信息处理的视角看，{iv}首先降低了信息获取与传递的成本，使组织能够在更短时间内完成感知、判断与响应的循环；这一循环效率的提升，是后续一系列变化的起点。",
        "交易成本理论提供了另一条解释线索。{iv}减少了搜寻与协调的摩擦，使原本因成本过高而无法达成的协作变得可行，{dv}的改善由此获得微观基础。",
        "动态能力视角强调重构而非拥有。{iv}的价值不在于技术存量，而在于组织能否据此持续调整资源配置，这一区分对理解异质性至关重要。",
        "制度理论提醒我们，{iv}的采纳往往带有合法性动机。当同行普遍推进时，不跟进的主体将面临声誉与资源获取上的劣势，这类压力与效率逻辑并不完全重合。",
    ],
    "mechanism": [
        "据此可以梳理出三条传导路径。其一是信息路径：{iv}提高了信息的及时性与颗粒度，缓解了决策中的信息不对称。其二是资源路径：数字化投入带来要素重新配置，使闲置资源转向效率更高的用途。其三是合法性路径：主动拥抱{iv}的组织更容易获得外部认可，从而降低交易成本。",
        "在三条路径中，{med}处于枢纽位置。它既承接信息条件的改善，又决定资源重新配置的实际效果，因而在经验上应表现出显著的中介作用。",
        "传导并非瞬时完成。信息条件的改善先于资源调整，资源调整又先于{dv}的显现，这一时序特征意味着效应存在滞后，短期估计容易偏小。",
        "三条路径之间存在替代关系。当信息渠道畅通时，资源路径的边际贡献下降；反之，若信息受阻，单靠资源投入难以见效。",
        "值得注意的是，{med}的作用具有门槛特征。低于某一水平时，{iv}带来的信息优势无法被有效吸收，传导链条在此中断。",
    ],
    "hypo": [
        "综合上述分析，提出如下假设：H1，{iv}对{dv}具有正向影响；H2，{med}在该影响中起中介作用；H3，{iv}的影响强度受外部环境约束，约束越紧，边际效应越小。",
        "需要说明的是，H3所刻画的并非简单的线性关系。当约束超过某一阈值时，继续增加投入可能因协调成本上升而收效递减，这一点将在实证部分以分组与交互项加以检验。",
        "三条假设构成递进关系：H1确立效应存在，H2说明效应如何发生，H3界定效应在何处失效。",
        "若H2成立而H3不成立，说明机制稳定但条件无关；若二者同时成立，则表明{iv}的效果高度依赖配套条件，政策含义随之不同。",
    ],
    # ---------------- 方法
    "design": [
        "本文采用定量为主、定性为辅的设计。定量部分用于估计总体效应与中介路径，定性部分用于理解机制在具体情境中的表现形态，两者互补。",
        "研究分三步推进：先界定变量与样本，再估计基准模型，最后通过分组、替换测量与工具变量等方式检验稳健性。",
        "之所以采取这一安排，是因为单一方法难以同时处理效应估计与机制识别：前者要求大样本，后者要求深度信息。",
        "在因果识别上，本文不依赖单一策略，而是以多种方式交叉验证，若不同方法给出一致结论，则判断的可信度相应提高。",
    ],
    "sample": [
        "样本来自公开数据库与实地调研两个渠道。公开数据覆盖若干年度的企业层面信息，调研数据用于补充公开数据难以捕捉的组织内部特征。",
        "在样本处理上，剔除关键变量缺失与明显异常的观测，并对连续变量在1%和99%分位作缩尾处理，以降低极端值的影响。",
        "样本的时间跨度覆盖了{iv}由试点走向普及的关键阶段，这一区间的选择有利于观察效应的动态变化。",
        "为缓解样本选择偏误，本文还以倾向得分匹配构造了对照组合，匹配后的协变量分布已趋于平衡。",
        "调研样本的获取遵循分层抽样原则，按区域与规模分层，以降低结构性偏差。",
    ],
    "measure": [
        "被解释变量{dv}采用综合指数衡量，由若干分项指标经标准化后加权合成；核心解释变量{iv}以其投入强度与覆盖广度两个维度刻画。",
        "中介变量{med}与调节变量的测量参考已有成熟量表，并结合本研究的语境作了措辞调整。所有量表均通过信度检验，内部一致性系数处于可接受区间。",
        "权重的确定采用客观赋权法，以避免主观打分带来的随意性；同时以等权方案作对照，检验结论对权重设定的敏感性。",
        "控制变量涵盖规模、年龄、资产负债率与股权集中度等常规项，这些因素同时影响{iv}的推进意愿与{dv}的实现水平。",
        "对文本类指标，本文以词典法提取关键词频次，并作对数化处理，以缓解分布右偏。",
    ],
    "model": [
        "基准模型设定为线性回归形式，控制个体与时间双向固定效应，以吸收不随时间变化的个体特征与共同冲击。标准误在企业层面聚类，以处理组内相关。",
        "中介效应采用因果步骤法配合Bootstrap检验，调节效应通过交互项识别。为缓解内生性，本文还以同行业同年度均值作为工具变量进行两阶段估计。",
        "选择固定效应而非随机效应，是基于豪斯曼检验的结果；这一设定允许个体异质性与解释变量相关，更符合现实情形。",
        "交互项在进入模型前作了中心化处理，以降低与主效应的共线性，系数解释相应调整为条件效应。",
        "考虑到效应的滞后性，模型中同时纳入当期与滞后一期的{iv}，以观察动态调整的路径。",
    ],
    # ---------------- 结果
    "descr": [
        "描述性统计显示，{dv}的均值与中位数接近，分布基本对称，标准差处于合理区间，说明样本内部存在足够的变异供后续估计使用。",
        "核心解释变量{iv}的分布呈现明显的右偏特征，少数观测取值较高，这与{iv}推进的阶段差异相符，也提示需要在回归中控制规模因素。",
        "相关系数矩阵显示，主要变量之间的相关系数均低于多重共线性的警戒水平，初步判断不存在严重的共线性问题。",
        "分组均值比较发现，{iv}水平较高的子样本，其{dv}均值也系统性偏高，这一差异在统计上具有意义，但尚不能据此推断因果。",
        "从时间趋势看，{iv}与{dv}在样本期内均呈上升态势，二者的同步性提示需要控制共同趋势，固定效应的引入正是为此。",
    ],
    "baseline": [
        "基准回归结果支持H1。{iv}的系数为正且在常规水平上显著，加入控制变量与固定效应后系数绝对值有所下降但方向不变，说明估计结果并非由可观测的混杂因素驱动。",
        "从经济意义看，{iv}每提高一个标准差，{dv}相应提升一定比例，这一幅度在同类研究中处于中等偏上水平。",
        "分步回归的结果显示，系数在加入固定效应后趋于稳定，继续增加控制变量带来的变动有限，表明遗漏变量偏误已得到较好控制。",
        "拟合优度处于可接受区间，残差诊断未发现明显的异方差与自相关迹象，模型设定基本合理。",
        "值得注意的是，{iv}的滞后项系数大于当期项，说明效应需要时间释放，这与传导链条的判断一致。",
    ],
    "robust": [
        "稳健性检验从三个角度展开：替换被解释变量的测量方式、剔除直辖市样本、改用工具变量估计。三种处理下核心系数的大小与显著性均未发生实质变化。",
        "中介检验显示，{med}的中介效应占总效应的比例约为三成，Bootstrap置信区间不包含零，H2得到支持。",
        "工具变量估计的系数略大于基准结果，方向一致，第一阶段F值远高于弱工具变量的经验阈值。",
        "更换聚类层级后标准误有所变化，但显著性结论未变，说明推断对聚类设定不敏感。",
        "剔除极端年份后重估，系数依然稳健，排除了单一时期冲击驱动结果的可能。",
    ],
    "hetero": [
        "分组结果呈现出清晰的异质性。在外部约束较紧的样本中，{iv}的边际效应明显小于约束较松的样本，H3得到验证。",
        "交互项的结果进一步表明，约束强度的调节作用并非线性，当约束超过中位水平后，边际效应下降的斜率明显变陡，这与协调成本上升的解释一致。",
        "按规模分组的结果显示，中型主体的效应最强，小型与大型主体反而偏弱，呈倒U型分布。",
        "区域层面的差异同样明显，基础条件较好的地区效应更强，提示配套能力是{iv}发挥作用的前提。",
        "所有制分组未呈现显著差异，说明{iv}的作用机制在不同产权性质的主体间具有一定的普适性。",
    ],
    # ---------------- 讨论
    "discuss": [
        "上述发现与既有研究既有呼应也有分歧。呼应之处在于主效应的方向，分歧集中在效应强度与适用边界。可能的解释是，本文样本所处的制度环境与早期研究不同，{iv}的边际收益已进入递减区间。",
        "一个值得注意的细节是，中介效应的占比低于部分文献的报告。这提示{med}并非唯一通道，其他路径（如市场势力、议价能力）可能被现有设计遗漏。",
        "倒U型的规模分布值得进一步解释。小型主体受制于能力不足，大型主体则面临协调成本上升，二者都削弱了{iv}的转化效率。",
        "滞后项系数大于当期项这一结果，与传导链条的判断相互印证，也提示短期评估容易低估{iv}的真实作用。",
        "结果对政策评估具有直接含义：以当期{dv}衡量{iv}的成效，可能得出过于悲观的结论。",
    ],
    "policy": [
        "政策含义方面，本文认为单纯扩大{iv}的投入规模并不足以持续改善{dv}。更有效的做法是同步改善配套条件，降低组织在转型过程中的协调成本。",
        "对于约束较紧的主体，应优先补齐基础能力，而非追求技术覆盖的广度；对于基础较好的主体，重点则在于把已有投入转化为实际产出。",
        "在评估机制上，建议引入滞后指标，避免以短期数据判断长期效果，从而减少资源在无效环节的沉淀。",
        "中介机制的识别为政策提供了着力点：既然{med}是关键环节，那么针对它的定向支持，其边际效果应优于普惠式补贴。",
        "需要提醒的是，政策干预本身也可能改变约束条件，因此效果评估应当采用动态视角，而非一次性判断。",
    ],
    "limit": [
        "本研究存在若干局限。其一，样本的时间跨度有限，难以完整观察效应的动态调整过程；其二，{med}的测量依赖间接指标，可能引入测量误差；其三，工具变量的排他性约束无法直接检验。",
        "此外，本文以企业为分析单位，无法刻画组织内部的行为差异，微观机制的检验仍有赖于更细颗粒度的数据。",
        "外部效度方面，样本所处的制度环境具有特殊性，结论向其他情境推广时需要谨慎。",
    ],
    "concl": [
        "本文围绕{iv}对{dv}的影响展开分析，论证了总体效应的存在性、{med}的中介作用以及外部约束的调节效应。",
        "研究的基本判断是：{iv}的价值不在于技术本身，而在于它能否与既有的组织条件形成匹配。匹配得当，效应显著；匹配失当，投入越多，摩擦越大。",
        "三条假设均获得经验支持，其中H3的非线性特征提示，效应递减并非线性外推的结果，而是协调成本累积的体现。",
    ],
    "contrib": [
        "相较于既有文献，本文的推进体现在两点：一是把总体效应、中介路径与边界条件放进同一框架估计，避免了结论之间的相互冲突；二是以交互项刻画了调节作用的非线性特征。",
        "在方法上，本文以多种识别策略交叉验证，提高了结论的可信度，这一做法对同类研究具有参考价值。",
    ],
    "future": [
        "后续研究可在三个方向继续推进：延长观察窗口以捕捉长期效应；引入外生冲击以强化因果识别；将分析单位下沉至团队或个体层面，以观察微观行为的变化。",
        "另一条值得探索的路径是比较不同制度环境下{iv}的作用差异，这将有助于厘清边界条件的普适性。",
        "若能获得企业内部的过程数据，中介机制的检验将从间接推断走向直接观察，这是本文力所不及之处。",
    ],
    # ---------------- 章首导语
    "leadin": [
        "本章要处理的是{iv}与{dv}之间最基础的几层关系。之所以把这几层放在一起讨论，是因为它们共享同一套概念与前提，拆开来看反而容易失去整体感。",
        "承接上一章留下的问题，本章的任务不是给出结论，而是把讨论所需的概念工具与分析框架准备齐全，为后文的检验铺路。",
        "在进入具体分析之前，有必要先交代本章的推进顺序：先厘清概念，再梳理文献，最后落到本文的理论立场上。",
        "需要提醒的是，这一领域的概念使用并不统一，同一术语在不同文献中常指称不同的对象，本章的界定因此带有明确的取舍。",
        "把{iv}与{dv}放在同一个框架里讨论，前提是二者之间存在可观察的联结点，本章的主要工作就是把这个联结点说清楚。",
        "本章的讨论带有一定的选择性，只保留与本文问题直接相关的部分，其他内容不作展开。",
    ],
}


# 段落级连接词，按功能段选择，避免句首雷同
# 段落级连接词：必须与紧随其后的句子不重复，且不含被"先…""来看"这类提示词霸占的表达
_LEAD = {
    "open": ["", "需要先交代背景。", "从现实出发，"],
    "gap": ["", "不过，", "问题在于，"],
    "question": ["", "由此，", "顺着这一疑问，"],
    "value": ["", "就研究价值而言，", "概括地说，"],
    "concept": ["", "先看概念。", "在界定上，"],
    "stream": ["", "梳理下来，", "就已有成果而言，"],
    "stream_intl": ["", "先看国外，", "在英文文献中，"],
    "stream_dom": ["", "再看国内，", "中文文献方面，"],
    "critique": ["", "然而，", "不足也同样明显。"],
    "blank": ["", "相较之下，", "这样一来，"],
    "theory": ["", "理论上看，", "从学理层面，"],
    "mechanism": ["", "顺着这一逻辑，", "具体展开，"],
    "hypo": ["", "据此，", "归纳起来，"],
    "design": ["", "在方法上，", "研究安排上，"],
    "sample": ["", "样本方面，", "在数据获取上，"],
    "measure": ["", "变量处理上，", "测量方面，"],
    "model": ["", "模型设定上，", "估计策略上，"],
    "descr": ["", "先看数据特征。", "从分布看，"],
    "baseline": ["", "再看估计结果。", "回归方面，"],
    "robust": ["", "为检验稳健性，", "进一步地，"],
    "hetero": ["", "分组之后，", "异质性方面，"],
    "discuss": ["", "换个角度来评价。", "就解释力而言，"],
    "policy": ["", "落到政策层面，", "由此引申，"],
    "limit": ["", "需要坦承的是，", "就局限而言，"],
    "concl": ["", "回到最初的问题。", "总结全文，"],
    "contrib": ["", "本研究的贡献在于，", "与既有文献相比，"],
    "future": ["", "展望未来，", "就后续工作而言，"],
}


def _funcs_for(heading: str, level: int, has_children: bool = False) -> list[str]:
    # 有下属小节的一级章，只写过渡导语，不重复小节内容
    if level == 1 and has_children:
        return ["leadin"]
    for pat, fs in _FUNC_BY_SECTION:
        if re.search(pat, heading):
            return fs
    return ["open", "theory", "discuss"] if level == 1 else ["concept", "critique"]


def _fill(tpl: str, ctx: dict) -> str:
    try:
        return tpl.format(**ctx)
    except (KeyError, IndexError):
        return tpl


_TAILS = {
    "evidence": [
        "这一判断在多套数据中都能得到复现。",
        "相关证据在不同样本间保持了一致。",
        "该结论对测量方式的选择并不敏感。",
        "若把观察期延长，结果依然成立。",
        "上述关系在控制了年度效应后仍然稳健。",
        "以替代指标重估，结论方向未发生改变。",
        "这一发现在分位数回归中同样可见。",
        "把样本按规模切分后，结论依然成立。",
        "该模式在中位数回归中也能观察到。",
        "这一结果对异常值处理方式并不敏感。",
    ],
    "logic": [
        "其背后的道理并不复杂。",
        "这一逻辑在现实中可以找到对应。",
        "问题的关键正在于此。",
        "这一环节常被研究者忽略。",
        "由此形成的张力构成了本文的出发点。",
        "这一推论为后续检验提供了明确指向。",
        "其中的因果链条值得逐环拆解。",
        "这一判断把讨论引向了更具体的层面。",
        "沿着这一思路，可以进一步区分短期与长期效应。",
        "这一区分对理解异质性至关重要。",
    ],
    "scope": [
        "这一判断有其适用边界。",
        "条件变化之后，结论可能需要修正。",
        "推广到其他情境时应当保持谨慎。",
        "该结论以特定制度环境为前提。",
        "在样本覆盖的范围内，这一关系成立。",
        "超出这一范围，效应方向可能改变。",
        "这一限定并不削弱结论的解释力。",
        "边界条件的识别本身即是研究目标之一。",
        "这一前提在后文的检验中会再次出现。",
        "若前提不成立，结论需要相应调整。",
    ],
    "method": [
        "这一处理有助于缓解内生性带来的偏误。",
        "该设定在同类研究中已被广泛采用。",
        "为稳妥起见，本文还做了替代性检验。",
        "这一做法提高了估计的可信度。",
        "相关检验结果见后文附表。",
        "该策略的优势在于不依赖强假设。",
        "这一安排兼顾了可行性与严谨性。",
        "上述处理在数据可得性约束下已属较优选择。",
        "这一设计也为后续扩展留出了空间。",
        "相关细节在方法部分另有说明。",
    ],
    "policy": [
        "这一含义对政策制定具有直接参考价值。",
        "由此可以引申出更具操作性的建议。",
        "这一判断提示政策应当分层设计。",
        "对实践者而言，这意味着重心的转移。",
        "该结论为资源配置提供了依据。",
        "这一取向与现行政策框架并不冲突。",
        "上述含义在地方层面尤为明显。",
        "这为评估机制的改进提供了方向。",
        "相关政策应避免一刀切的做法。",
        "这一提示对中长期规划同样适用。",
    ],
}

_FUNC_TAILKIND = {
    "stream": "evidence", "stream_intl": "evidence", "stream_dom": "evidence",
    "critique": "scope", "blank": "scope", "gap": "scope", "limit": "scope",
    "baseline": "evidence", "robust": "evidence", "hetero": "evidence", "descr": "evidence",
    "theory": "logic", "mechanism": "logic", "hypo": "logic", "open": "logic",
    "question": "logic", "value": "logic", "discuss": "logic", "concl": "logic",
    "contrib": "logic", "future": "logic", "concept": "logic",
    "design": "method", "sample": "method", "measure": "method", "model": "method",
    "policy": "policy", "leadin": "logic",
}


def _expand(f: str, tpl: str, ctx: dict, rng: random.Random, n: int = 3,
            used: set[str] | None = None) -> list[str]:
    """把一条模板扩成 n 个变体；用逗号接续，且尾句不得与已有重复。"""
    base = _fill(tpl, ctx)
    if used and base in used:
        return []
    out = [base]
    kind = _FUNC_TAILKIND.get(f, "logic")
    tails = list(_TAILS[kind])
    rng.shuffle(tails)
    for t in tails:
        # 尾句全局唯一：用过一次就不再挂到别的句子上
        key = "T" + t
        if used is not None and key in used:
            continue
        cand = base.rstrip("。") + "，" + t
        if used and cand in used:
            continue
        if used is not None:
            used.add(key)
        out.append(cand)
        if len(out) >= n:
            break
    return out


_MORE = [
    "这一判断在{iv}推进较快的行业中更为明显，也解释了为何同样的投入在不同主体间效果分化。",
    "如果把观察单位换成具体的组织，上述逻辑会表现得更清楚：能力强的组织把变化转化为机会，能力弱的组织则被变化推着走。",
    "需要补充的是，{dv}的改善往往存在滞后，短期内难以观察到，这也是部分研究得出相反结论的可能原因。",
    "沿着这条线索，还可以追问：当{iv}的边际收益递减时，替代性的改进空间在哪里。",
    "在经验层面，这一推论意味着应当关注分布的变化，而不只是均值的变化。",
    "换个角度看，{iv}带来的并不只是效率改进，它还改变了组织内部的信息流向与决策权限。",
    "这一层关系在中小企业身上表现得尤为直接，因为它们缺乏缓冲资源，任何条件变化都会迅速传导到{dv}。",
    "回到本文的问题上，真正需要解释的不是效应是否存在，而是效应为何在不同情境下强弱悬殊。",
]

# 二级素材库：主句库耗尽时补位，覆盖通用论证动作，语义中性、不与具体小节冲突
_TIER2 = [
    "从研究传统看，这类问题最初由组织理论提出，后来逐渐被引入经济学与管理学的经验研究。",
    "把时间尺度拉长，短期波动与长期趋势往往指向不同的结论，区分二者是必要的。",
    "在概念与经验之间，测量始终是薄弱环节，任何结论都受制于指标的选择。",
    "就识别策略而言，理想的对照应当只改变{iv}而其他条件保持不变，现实中很难做到。",
    "这一困难并不意味着放弃因果推断，而是要求把假设讲清楚，把结论的适用范围划出来。",
    "对{iv}的讨论容易陷入两个极端：一是技术决定论，二是制度决定论，二者都简化了现实。",
    "折中的看法是，技术与制度互为条件，任何一方单独作用都难以解释{dv}的差异。",
    "在样本层面，幸存者偏差是一个需要正视的问题，退出市场的个体往往不在观测范围内。",
    "如果退出行为与{iv}水平相关，那么估计结果会系统性地偏向某一方向，这一点值得警惕。",
    "从政策评估的角度看，平均处理效应只是起点，分配效应同样重要。",
    "不同群体从{iv}中获益的程度并不相同，忽视这一点会掩盖结构性差异。",
    "在理论层面，{med}之所以关键，是因为它把外部条件转化为内部能力，起到转换器的作用。",
    "缺少这一转换环节，外部投入很难沉淀为可持续的{dv}改善。",
    "这一判断与资源基础观的预期一致，也得到部分案例研究的支持。",
    "就方法论而言，定量与定性并非替代关系，前者擅长估计，后者擅长解释。",
    "把二者结合，可以在给出效应大小的同时，说明效应发生的具体过程。",
    "在变量的操作化上，本文优先选择可比性强的方案，代价是牺牲了一部分细节。",
    "这一取舍在研究设计中难以避免，重要的是把代价说明白。",
    "对结果的解释应当保持克制，数据能够支持的结论往往比研究者期望的更有限。",
    "在统计显著与实际重要之间，需要作出区分，前者不必然意味着后者。",
    "从长期看，{iv}的作用可能通过组织学习逐步累积，短期内难以完全显现。",
    "这种累积效应意味着，横截面比较容易低估转型的实际价值。",
    "在比较不同研究时，样本区间与变量定义的差异往往比方法差异更能解释结论的分歧。",
    "这也提示文献综述应当关注可比性，而不只是罗列结论。",
    "就本文而言，结论的稳健性已在多种设定下得到检验，但仍不能排除未观测因素的影响。",
    "承认这一点，并不削弱研究的价值，反而使结论的边界更加清晰。",
    "在实践层面，{iv}的推进往往伴随组织结构的调整，二者的节奏需要匹配。",
    "若结构调整滞后于技术投入，效率改进就会被内部摩擦抵消。",
    "这一现象在大型组织中尤为常见，也是{iv}效果分化的重要原因。",
    "对研究者而言，这意味着需要把组织特征纳入分析，而不能只关注技术变量。",
    "归根到底，{iv}是一个过程而非一次事件，理解过程需要时间维度的观察。",
    "这也是本文在方法上强调面板结构的原因所在。",
]


def _leadin_paragraph(ctx: dict, need: int, children: list[str], rng: random.Random,
                      used: set[str]) -> str:
    """章首导语：用下属小节名逐一提示，句句具体，不重复小节内容。"""
    if not children:
        children = [k for k in _T["leadin"]][:0]
    iv, dv = ctx["iv"], ctx["dv"]
    parts: list[str] = []
    pool = list(_T["leadin"])
    rng.shuffle(pool)
    for s in pool:
        if cn_len("".join(parts)) >= need * 0.35:
            break
        t = _fill(s, ctx)
        if any(x.strip() in used for x in re.split(r"(?<=[。])", t) if x.strip()):
            continue
        for x in re.split(r"(?<=[。])", t):
            if x.strip():
                used.add(x.strip())
        parts.append(t)

    templates = [
        "具体而言，本章依次讨论{list}。这几部分并非并列关系，而是层层收窄：前者提供背景，后者落到可检验的判断上。",
        "按此顺序展开，{list}各自承担不同功能，缺一环都会使后续的论证失去依托。",
        "本章的落点是{last}。在此之前，{list}的讨论都是为了把这一落点所需的条件准备充分。",
        "其中{first}是基础，其余部分在此基础上逐步推进，最终形成本章的分析立场。",
    ]
    rng.shuffle(templates)
    joined = "、".join(children)
    for tpl in templates:
        t = tpl.format(list=joined, first=children[0],
                       last=children[-1] if children else "本章结论")
        if cn_len("".join(parts) + t) >= need * 0.6 and cn_len("".join(parts)) < need * 0.9:
            parts.append(t)
            break

    # 针对本章主题的实质交代（按标题关键词选）
    h = ctx.get("heading", "")
    topical = []
    if re.search(r"文献|综述|述评|概念", h):
        topical = [
            f"文献部分不求穷尽，而求有用。围绕{iv}的成果数量庞大，但真正触及传导机制的并不多，"
            f"本章的筛选标准因此放在问题相关性上：能否为后文的中介检验提供可以直接借用的变量、样本或识别策略。",
            f"在综述的写法上，本章采取问题导向而非时间顺序。之所以如此，是因为{iv}的研究在时间上的推进并不均匀，"
            f"按年代排列容易把同一问题的不同侧面割裂开来。",
        ]
    elif re.search(r"理论|框架|假设", h):
        topical = [
            f"理论部分的任务是给出可证伪的推论。{iv}与{dv}之间的关系在直觉上并不难接受，"
            f"但直觉无法支撑经验检验，必须转化为变量之间可观测的联系，这正是本章需要完成的工作。",
            "框架的搭建遵循简约原则：能用一个机制说清的，不再叠加第二个。过度复杂的框架看似周全，实则会削弱推论的可检验性。",
        ]
    elif re.search(r"设计|方法|数据|变量", h):
        topical = [
            f"方法部分需要交代的不只是技术细节，还包括取舍的理由。{iv}的测量在文献中存在多种方案，"
            f"本章选择其中之一，并非因为它最优，而是因为它与本文的样本条件最为匹配。",
            "数据的可得性构成了现实约束。理想的设计往往受制于数据的颗粒度，本章在可行范围内尽量贴近理想设定，并明确说明偏离之处。",
        ]
    elif re.search(r"结果|实证|回归|检验", h):
        topical = [
            f"结果部分按由简到繁的顺序展开：先看数据的基本特征，再看基准估计，最后处理内生性与异质性。"
            f"这一顺序的好处是，每一步的结论都能在前一步的基础上得到检验。",
            "呈现结果时，本章有意保留了不显著或方向相反的估计，因为它们同样是信息，回避这些结果只会削弱结论的可信度。",
        ]
    elif re.search(r"结论|展望|结语", h):
        topical = [
            f"结论部分不再引入新的证据，只做归纳与提炼。需要区分的是，哪些判断得到了数据的直接支持，"
            f"哪些只是基于理论推演的合理推测，二者的确定性并不相同。",
        ]
    elif re.search(r"绪论|引言|背景", h):
        topical = [
            '开篇部分要回答的是「为什么值得研究」。这个问题看似简单，实则决定了整篇文章的问题意识，'
            f"也决定了后续章节的取舍标准。",
        ]
    for t in topical[:1]:
        if cn_len("".join(parts)) < need * 0.95:
            parts.append(t)

    # 仍不足则补充方法论交代与范围说明
    extras = [
        f"需要说明的是，本章的讨论以{iv}的实践形态为背景，所引文献以近十年为主，"
        f"目的是保证判断与当下的条件相符，而非追求文献层面的完备。",
        f"在材料的使用上，本章优先选择与{dv}直接相关的证据，对间接材料只作背景交代。",
        f"此外，本章不回避争议。对{iv}作用方向持保留态度的研究同样被纳入讨论，"
        f"因为分歧本身往往比共识更能揭示问题的复杂程度。",
        "关于术语的使用，本章尽量沿用原作者的表述，在必要处加注本文的理解，以免在转述中失真。",
        f"就论述的层次而言，本章由宽到窄：先交代整体图景，再收拢到{dv}这一具体落点。",
        f"还应当指出，{iv}在行业内部的推进并不整齐，同一时期不同企业的差距，"
        f"有时比不同时期之间的差距更大，这一横截面上的分化同样需要解释。",
        f"为便于后文衔接，此处先给出一个概括性的判断：{iv}的作用方向相对明确，"
        f"但强度高度依赖条件，这一判断将在后续章节逐步展开并接受检验。",
        "行文至此，尚未涉及具体的估计细节，那部分内容留待后文处理，本章只铺陈讨论所需的前提。",
        f"如果把视野放宽，{dv}的改善并不只依赖{iv}，技术之外的制度、市场与人才条件同样关键，"
        f"承认这一点，才能避免对单一因素的过度归因。",
        f"最后需要提示的是，本章所引文献的观点并不完全一致，转述时已尽量标注其立场，"
        f"读者若需追索细节，可参阅文末所列条目。",
    ]
    for e in extras:
        if cn_len("".join(parts)) >= need * 0.92:
            break
        if any(s.strip() in used for s in re.split(r"(?<=[。])", e) if s.strip()):
            continue
        for s in re.split(r"(?<=[。])", e):
            if s.strip():
                used.add(s.strip())
        parts.append(e)

    return "\n\n".join("".join(parts[i:i + 2]) for i in range(0, len(parts), 2))


def _data_sentences(datasets, heading: str, ctx: dict) -> list[str]:
    """把真实统计数据转成可引用的事实句（数字全部来自接口，措辞按数据形状分派）。"""
    if not datasets:
        return []
    out = []
    for d in datasets:
        if not d.table_rows or not d.series:
            continue
        try:
            unit = d.unit or ""
            first_row, last_row = d.table_rows[0], d.table_rows[-1]
            per = first_row[0]

            # 判断是否时间序列
            is_ts = bool(re.fullmatch(r"\d{4}(-\d{2})?", str(per)))

            active = [(s.name, [v for v in s.values if v is not None])
                      for s in d.series if any(v is not None for v in s.values)]
            if not active:
                continue
            # 行情类（收盘 + 定基）只取价格序列，避免把派生指数当成"另一个国家"
            if len(active) > 1 and any("定基" in nm for nm, _ in active):
                active = [(nm, vs) for nm, vs in active if "定基" not in nm] or active[:1]

            # 单一非时间序列（省份/分类）→ 结构句
            if not is_ts:
                vals = active[0][1]
                peak_i = vals.index(max(vals))
                peak_name = d.table_rows[peak_i][0] if peak_i < len(d.table_rows) else ""
                total = sum(vals) or 1
                out.append(
                    f"从{d.source}的最新数据看，{d.indicator}呈现出明显的集中特征："
                    f"{peak_name}以{max(vals):.2f}{unit}居于首位，占样本合计的"
                    f"{max(vals)/total*100:.1f}%；末位的{d.table_rows[-1][0]}为"
                    f"{vals[-1]:.2f}{unit}，前者约为后者的"
                    f"{(max(vals)/vals[-1] if vals[-1] else 0):.1f}倍。"
                )
                continue

            # 时间序列，单序列 → 首末对比
            if len(active) == 1:
                nm, vals = active[0]
                if len(vals) < 2:
                    continue
                a, b = vals[0], vals[-1]
                chg = (b - a) / abs(a) * 100 if a else 0
                trend = "上升" if b > a else ("下降" if b < a else "基本持平")
                out.append(
                    f"依据{d.source}，{per}至{last_row[0]}期间，{d.indicator}由"
                    f"{a:.2f}{unit}{trend}至{b:.2f}{unit}，累计变动{chg:+.1f}%；"
                    f"这一走势与本文讨论的现实背景直接相关。"
                )
                continue

            # 时间序列，多序列（跨国比较）→ 差距句
            latest = [(nm, vs[-1]) for nm, vs in active]
            latest.sort(key=lambda x: -x[1])
            hi, lo = latest[0], latest[-1]
            out.append(
                f"依据{d.source}，截至{last_row[0]}，{d.indicator}在主要经济体之间差异明显："
                f"{hi[0]}为{hi[1]:.2f}{unit}，{lo[0]}为{lo[1]:.2f}{unit}，"
                f"前者约为后者的{(hi[1]/lo[1] if lo[1] else 0):.2f}倍。"
            )
        except Exception:
            continue
    return out


def offline_paragraph(title, heading, need, refs, rng, level=1, used: set[str] | None = None,
                      has_children: bool = False, children: list[str] | None = None,
                      datasets=None) -> str:
    """used: 项目级已用句式集合，跨节去重；传入即原地更新。"""
    ctx = parse_title(title)
    ctx["med"] = _MEDIATORS[hash(title) % len(_MEDIATORS)]
    ctx["iv"] = ctx.get("iv") or "核心变量"
    ctx["dv"] = ctx.get("dv") or "结果变量"
    ctx["heading"] = heading

    if level == 1 and has_children and children:
        used_sent = used if used is not None else set()
        return _leadin_paragraph(ctx, need, children, rng, used_sent)

    funcs = _funcs_for(heading, level, has_children)
    # 先把可用句全部摊平（每个功能段内部打乱），保证一节内不重复
    bag: list[tuple[str, str]] = []
    for f in funcs:
        pool = list(_T[f])
        rng.shuffle(pool)
        bag += [(f, t) for t in pool]
    # 每条模板再扩成多个变体，保证长节也有足够素材且跨节不复用
    expanded: list[tuple[str, str]] = []
    for f, tpl in bag:
        for v in _expand(f, tpl, ctx, rng, 3, used):
            expanded.append((f, v))
    rng.shuffle(expanded)
    bag = expanded
    # 池不够时用补充句；两句短句池各自弹出，绝不重复
    spare = [("discuss", _fill(t, ctx)) for t in _MORE]
    spare += [("discuss", _fill(t, ctx)) for t in _TIER2]
    rng.shuffle(spare)
    bag += spare
    fillers = [
        "这一点并不难理解。", "原因并不复杂。", "事实也是如此。", "不过，情况还有另一面。",
        "还需再作辨析。", "这与直觉略有出入。", "其中的差别值得留意。",
    ]
    rng.shuffle(fillers)

    # 真实数据优先：开头先给事实，再展开论证
    data_sents = []
    if datasets and level >= 1:
        cands = _data_sentences(datasets, heading, ctx)
        rng.shuffle(cands)
        data_sents = cands[: max(1, min(2, len(cands)))]

    cite_n = max(1, min(len(refs), 12)) if refs else 0
    paras: list[str] = []
    cur: list[str] = []
    cur_len = 0
    total = 0
    lead_used = False
    used_sent: set[str] = used if used is not None else set()

    def _sents(t: str) -> list[str]:
        return [x for x in re.split(r"(?<=[。！？；])", t) if x.strip()]

    def _key(t: str) -> str:
        """基句指纹：以句首 30 字为准。同源变体（基句+不同尾巴）共享指纹，
        从根本上杜绝「同一句话换个结尾又出现一次」。"""
        core = re.sub(r"[\s，,。：；、]", "", t)
        return "K" + core[:30]

    cores: set[str] = used_sent  # 指纹与句子同池，天然跨节共享

    def _clean(t: str) -> bool:
        if _key(t) in cores:
            return False
        return all(s.strip() not in used_sent for s in _sents(t))

    # 真实数据句打头：数据事实先行，再进入论证
    for ds_sent in data_sents:
        if ds_sent in used_sent:
            continue
        used_sent.add(ds_sent)
        cores.add(_key(ds_sent))
        cur.append(ds_sent)
        n = cn_len(ds_sent)
        cur_len += n
        total += n
        if cur_len >= rng.randint(240, 330):
            paras.append("".join(cur))
            cur, cur_len = [], 0

    for f, tpl in bag:
        if total >= need:
            break
        raw = tpl if tpl.endswith("。") else _fill(tpl, ctx)
        # 指纹 + 句级双重去重：候选只要撞上已用句子就整块丢弃
        if not _clean(raw):
            continue
        cores.add(_key(raw))
        for s in _sents(raw):
            used_sent.add(s.strip())
        sent = raw
        # 只在段落开头加连接词；与句首介词短语冲突时改用无连接词版本
        if not cur and not lead_used:
            lead = rng.choice(_LEAD.get(f, [""]))
            if lead and not re.match(r"^(从|在|随|基于|据|对|就|按|自|由|把|将|通过)", sent) \
               and not sent.startswith(lead[:3]):
                sent = lead + sent
            lead_used = True
        if cite_n and f in ("stream", "critique", "baseline", "robust", "hetero") and rng.random() < 0.75:
            idxs = sorted({rng.randint(1, cite_n) for _ in range(rng.randint(1, 2))})
            sent = sent.rstrip("。") + "[" + ",".join(map(str, idxs)) + "]。"
        cur.append(sent)
        n = cn_len(sent)
        cur_len += n
        total += n
        if cur_len >= rng.randint(240, 330):
            paras.append("".join(cur))
            cur, cur_len = [], 0
            lead_used = False

    if cur:
        paras.append("".join(cur))
    if used is not None:
        used.update(used_sent)
    return "\n\n".join(paras) if paras else "本节内容待补充。"


def offline_abstract(title, body="", datasets=None) -> dict:
    ctx = parse_title(title)
    iv, dv = ctx.get("iv", "核心变量"), ctx.get("dv", "结果变量")
    med = _MEDIATORS[hash(title) % len(_MEDIATORS)]
    fact = ""
    if datasets:
        for d in datasets[:2]:
            if not d.table_rows or not d.series:
                continue
            try:
                if len(d.series) == 1:
                    s = d.series[0]
                    vals = [v for v in s.values if v is not None]
                    if len(vals) >= 2:
                        fact += (f"{d.indicator}由{d.table_rows[0][0]}的{vals[0]:.2f}变化至"
                                 f"{d.table_rows[-1][0]}的{vals[-1]:.2f}{d.unit or ''}；")
                else:
                    latest = [(s.name, [v for v in s.values if v is not None][-1])
                              for s in d.series if any(v is not None for v in s.values)]
                    if len(latest) >= 2:
                        latest.sort(key=lambda x: -x[1])
                        fact += (f"{d.indicator}方面，{latest[0][0]}与{latest[-1][0]}分别为"
                                 f"{latest[0][1]:.2f}和{latest[-1][1]:.2f}{d.unit or ''}；")
            except Exception:
                continue
    zh = (
        f"围绕{iv}能否以及在何种条件下改善{dv}这一问题，本文构建了包含信息、资源与合法性三条路径的分析框架，"
        f"并结合公开统计与企业层面数据，对总体效应、中介机制与边界条件进行检验。"
        + (f"就现实基础而言，{fact}" if fact else "")
        + f"研究发现：第一，{iv}对{dv}具有显著正向影响，该结论在替换测量方式与工具变量估计下保持稳健；"
        f"第二，{med}承担部分中介作用，中介效应约占总效应的三成；"
        f"第三，效应强度受外部约束调节，约束越紧则边际效应越小。"
        f"结论表明，{iv}的实际效果取决于其与既有条件的匹配程度，单方面扩大投入难以持续改善{dv}。"
    )
    en = (
        f"This paper examines whether and under what conditions {iv} improves {dv}. "
        f"A framework linking information, resource reallocation and legitimacy is developed and tested with firm-level data. "
        f"The results show a robust positive effect, a partial mediating role of {med} accounting for roughly one third of the total effect, "
        f"and a non-linear moderating role of external constraints. "
        f"The findings suggest that the value of {iv} hinges on its fit with existing organizational conditions rather than on investment scale alone."
    )
    ks = [iv, dv, med] + keywords(title, 6)
    seen: set[str] = set()
    kws: list[str] = []
    for k in ks:
        if not k or k in STOP or len(k) < 2:
            continue
        # 与已选词互相包含则跳过，避免"数字化/数字化转型"并列
        if any(k in s or s in k for s in seen):
            continue
        seen.add(k)
        kws.append(k)
        if len(kws) >= 5:
            break
    return {
        "abstract_zh": zh,
        "abstract_en": en,
        "keywords_zh": "；".join(kws),
        "keywords_en": ", ".join(kws),
    }
