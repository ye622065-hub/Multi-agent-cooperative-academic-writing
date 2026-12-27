"""文种（doc_type）档案：每个文种有自己的输入字段、大纲骨架与提示词补充。

后端用 get_profile()/fields_text()/build_outline()，前端用同源接口 /api/docprofiles。
毕业初稿沿用原有（理工/社科）大纲逻辑；其余文种使用下列专属骨架。
"""
from __future__ import annotations

F = lambda k, label, ph="", multi=False: {  # noqa: E731
    "key": k, "label": label, "placeholder": ph, "multiline": multi}

PROFILES = {
    "毕业初稿": {
        "desc": "毕业论文初稿（沿用原有理工/社科大纲）",
        "fields": [
            F("major", "专业", "如：计算机科学与技术"),
            F("advisor", "指导教师", ""),
            F("school_req", "学校/学院要求", "格式、章节、查重等要求", True),
        ],
        "outline": None,
    },
    "开题报告": {
        "desc": "开题报告：选题依据、研究内容、技术路线、进度与成果",
        "fields": [
            F("major", "专业"),
            F("advisor", "指导教师"),
            F("basis", "选题依据与研究意义", "研究背景、国内外现状、研究意义", True),
            F("content", "研究内容", "拟研究的主要内容（可分行）", True),
            F("method", "研究方法与技术路线", "", True),
            F("schedule", "进度安排", "如：第1-2周 文献调研；第3-6周 实验……"),
            F("expected", "预期成果", "如：论文1篇、系统1套"),
        ],
        "outline": [
            ("一、选题依据与研究意义", ["研究背景", "国内外研究现状", "研究意义"]),
            ("二、研究内容与拟解决的关键问题", ["主要研究内容", "拟解决的关键问题", "创新点"]),
            ("三、研究方法与技术路线", ["研究方法", "技术路线", "可行性分析"]),
            ("四、研究进度安排", []),
            ("五、预期成果", []),
        ],
    },
    "课程文章": {
        "desc": "课程论文：引言—理论—分析—结论",
        "fields": [
            F("course", "课程名称"),
            F("teacher", "任课教师"),
            F("requirement", "课程/评分要求", "", True),
        ],
        "outline": [
            ("一、引言", ["研究背景", "问题提出"]),
            ("二、文献综述与理论基础", ["核心概念界定", "相关研究述评"]),
            ("三、研究设计", ["研究思路与方法", "数据来源与变量"]),
            ("四、结果与分析", ["主要发现", "讨论"]),
            ("五、结论", ["主要结论", "研究不足"]),
        ],
    },
    "文献综述": {
        "desc": "文献综述：概念—现状—评述—展望",
        "fields": [
            F("scope", "综述主题范围"),
            F("span", "时间跨度", "如：2018—2025"),
            F("count", "拟综述文献数量", "如：40"),
            F("dims", "综述维度/分类", "如：行为识别、状态感知、教学反馈"),
        ],
        "outline": [
            ("一、引言", ["综述背景", "综述范围与方法"]),
            ("二、概念界定与理论基础", ["核心概念", "理论视角"]),
            ("三、研究现状", ["国外研究进展", "国内研究进展", "热点与趋势"]),
            ("四、研究评述", ["主要贡献", "不足与争议"]),
            ("五、结论与展望", ["研究空白", "未来方向"]),
        ],
    },
    "期刊文稿": {
        "desc": "期刊论文：引言—相关工作—方法—实验—结论",
        "fields": [
            F("journal", "目标期刊"),
            F("column", "投稿栏目"),
            F("word_limit", "字数上限", "如：8000"),
            F("format_req", "格式要求", "摘要字数、图表、参考文献格式等", True),
        ],
        "outline": [
            ("一、引言", []),
            ("二、相关工作", []),
            ("三、方法", []),
            ("四、实验与分析", []),
            ("五、结论", []),
        ],
    },
    "任务书": {
        "desc": "任务书：来源、目标、内容、进度、成果",
        "fields": [
            F("source", "任务来源"),
            F("goal", "任务目标"),
            F("content", "任务内容", "", True),
            F("schedule", "进度安排"),
            F("expected", "预期成果"),
            F("advisor", "指导教师"),
        ],
        "outline": [
            ("一、任务来源与目标", ["任务来源", "任务目标"]),
            ("二、任务内容与要求", ["主要任务", "具体要求"]),
            ("三、进度安排", []),
            ("四、预期成果", []),
        ],
    },
    "实践报告": {
        "desc": "实践报告：概况、内容、问题、收获、总结",
        "fields": [
            F("unit", "实践单位"),
            F("period", "实践时间"),
            F("position", "实践岗位"),
            F("content", "实践内容", "", True),
            F("harvest", "收获与体会", "", True),
        ],
        "outline": [
            ("一、实践概况", ["实践单位", "实践岗位与时间"]),
            ("二、实践内容与过程", ["主要工作", "典型任务"]),
            ("三、问题与对策", ["遇到的问题", "解决办法"]),
            ("四、实践收获", ["专业能力提升", "体会与反思"]),
            ("五、总结与建议", []),
        ],
    },
}

WRITING_HINTS = {
    "毕业初稿": "",
    "开题报告": (
        "按开题报告体例写作：围绕选题依据、研究内容、研究方法与技术路线、进度安排、"
        "预期成果展开；事实明确、计划可执行，避免空泛评价。"),
    "课程文章": (
        "按课程论文体例写作：问题明确、论证连贯、引用规范，结合作业要求，"
        "不写成研究报告或教材。"),
    "文献综述": (
        "按文献综述体例写作：以主题或问题为线索梳理研究，比较不同观点与方法，"
        "指出研究空白与趋势；避免逐篇罗列作者结论。"),
    "期刊文稿": (
        "按期刊论文体例写作：摘要精炼，问题聚焦，方法交代清楚，结果具体，严格按目标字数控制。"),
    "任务书": (
        "按任务书体例写作：条目化、务实，写清任务来源、目标、内容、进度与预期成果，语言简洁。"),
    "实践报告": (
        "按实践报告体例写作：第一人称叙述实践经历，交代单位、岗位、时间、具体工作、"
        "遇到的问题与收获，不写成学术论文。"),
}


def writing_hint(doc_type: str | None) -> str:
    return WRITING_HINTS.get(doc_type or "毕业初稿", "")


_CN = "一二三四五六七八九十"


def _cn(i: int) -> str:
    return _CN[i - 1] if 1 <= i <= 10 else str(i)


def get_profile(doc_type: str | None) -> dict:
    return PROFILES.get(doc_type or "毕业初稿") or PROFILES["毕业初稿"]


def fields_text(project: dict) -> str:
    """把项目 meta.doc_fields 按中文标签拼成一段，供提示词使用。"""
    meta = project.get("meta")
    if not isinstance(meta, dict):
        return ""
    vals = meta.get("doc_fields") or {}
    if not isinstance(vals, dict):
        return ""
    prof = get_profile(project.get("doc_type"))
    lines = []
    for f in prof.get("fields", []):
        v = str(vals.get(f["key"]) or "").strip()
        if v:
            lines.append(f"{f['label']}：{v}")
    return "\n".join(lines)


def build_outline(doc_type: str, total_words: int) -> list[dict] | None:
    """按文种骨架生成大纲节点（字数按权重分配）。"""
    prof = PROFILES.get(doc_type or "")
    plan = prof.get("outline") if prof else None
    if not plan:
        return None
    total = int((total_words or 6000) * 0.94)
    weights = []
    for h, subs in plan:
        w = 0.8 if any(k in h for k in ("引言", "绪论", "结论", "总结", "展望", "评述")) else 1.0
        w += 0.16 * len(subs)
        weights.append(w)
    ssum = sum(weights) or 1
    nodes: list[dict] = []
    for i, ((h, subs), w) in enumerate(zip(plan, weights)):
        chap = int(total * w / ssum)
        nodes.append({"level": 1, "heading": h, "words": chap, "materials": []})
        if subs:
            lead = max(320, int(chap * 0.14))
            per = max(300, int((chap - lead) / len(subs)))
            nodes[-1]["words"] = lead
            for j, sub in enumerate(subs):
                nodes.append({"level": 2, "heading": f"（{_cn(j + 1)}）{sub}",
                              "words": per, "materials": []})
    return nodes
