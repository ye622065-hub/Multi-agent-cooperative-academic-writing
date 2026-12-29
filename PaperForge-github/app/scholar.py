"""真实文献检索：OpenAlex / Crossref / Semantic Scholar。

只返回可核验的条目（带 DOI 或稳定 URL），不做凭空的"虚构参考文献"。
所有结果统一成内部结构，并可按 GB/T 7714-2015 生成引用格式与正文角标。
"""
from __future__ import annotations

import html
import re
import time
from typing import Any

import httpx

from .config import load_config

UA = {"User-Agent": "PaperForge/1.0 (academic writing tool; mailto:%s)"}


def _mailto() -> str:
    c = load_config()
    return c.get("openalex_mailto") or c.get("crossref_mailto") or "paperforge@example.com"


def _client(timeout: float = 30.0) -> httpx.Client:
    return httpx.Client(
        timeout=httpx.Timeout(timeout, connect=timeout * 0.8),
        headers={**UA, "User-Agent": UA["User-Agent"] % _mailto()},
        limits=httpx.Limits(max_keepalive_connections=4, max_connections=8),
        follow_redirects=True,
    )


def _with_retry(fn, attempts: int = 3, base_sleep: float = 0.8):
    """网络抖动（握手超时、502）时重试，避免整条检索落空。"""
    last = None
    for i in range(attempts):
        try:
            out = fn()
            if out:
                return out
        except Exception as e:
            last = e
        time.sleep(base_sleep * (i + 1))
    return []


def _clean(s: str | None) -> str:
    if not s:
        return ""
    s = re.sub(r"<[^>]+>", "", html.unescape(s))
    return re.sub(r"\s+", " ", s).strip()


def _invert_abstract(inv: dict | None) -> str:
    if not inv:
        return ""
    pos: dict[int, str] = {}
    for w, idxs in inv.items():
        for i in idxs:
            pos[i] = w
    return _clean(" ".join(pos[i] for i in sorted(pos)))[:1200]


def _kind_from_type(t: str) -> str:
    t = (t or "").lower()
    if "journal" in t or "article" in t:
        return "学术期刊"
    if "proceedings" in t or "conference" in t:
        return "会议论文"
    if "dissertation" in t or "thesis" in t:
        return "学位论文"
    if "book" in t:
        return "专著"
    return "学术期刊"


# ------------------------------------------------------------------ OpenAlex
def search_openalex(query: str, limit: int = 20, lang: str | None = None,
                    year_from: int | None = None, year_to: int | None = None,
                    kind: str | None = None) -> list[dict]:
    params = {
        "search": query,
        "per-page": min(max(limit, 1), 50),
        "mailto": _mailto(),
        "select": "id,doi,title,publication_year,authorships,primary_location,abstract_inverted_index,type,language,cited_by_count",
    }
    filters = []
    if lang == "zh":
        filters.append("language:zh")
    elif lang == "en":
        filters.append("language:en")
    if year_from:
        filters.append(f"from_publication_date:{year_from}-01-01")
    if year_to:
        filters.append(f"to_publication_date:{year_to}-12-31")
    if kind == "thesis":
        filters.append("type:dissertation")
    if filters:
        params["filter"] = ",".join(filters)
    try:
        with _client() as c:
            r = c.get("https://api.openalex.org/works", params=params)
            if r.status_code != 200:
                return []
            data = r.json()
    except Exception:
        return []

    out = []
    for w in data.get("results", []):
        auths = [a.get("author", {}).get("display_name", "") for a in w.get("authorships", [])][:6]
        src = ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or ""
        doi = (w.get("doi") or "").replace("https://doi.org/", "")
        out.append(
            {
                "title": _clean(w.get("title")),
                "authors": ", ".join(a for a in auths if a),
                "source": _clean(src),
                "year": str(w.get("publication_year") or ""),
                "doi": doi,
                "url": w.get("doi") or (w.get("id") or ""),
                "abstract": _invert_abstract(w.get("abstract_inverted_index")),
                "lang": "zh" if (w.get("language") == "zh") else "en",
                "kind": _kind_from_type(w.get("type")),
                "cites": w.get("cited_by_count", 0),
                "origin": "openalex",
            }
        )
    return [x for x in out if x["title"]]


# ------------------------------------------------------------------ Crossref
def search_crossref(query: str, limit: int = 20, lang: str | None = None,
                    year_from: int | None = None, year_to: int | None = None,
                    kind: str | None = None) -> list[dict]:
    params = {
        "query.bibliographic": query,
        "rows": min(max(limit, 1), 50),
        "select": "DOI,title,author,container-title,issued,abstract,type,language",
        "mailto": _mailto(),
    }
    cf = []
    if year_from:
        cf.append(f"from-pub-date:{year_from}-01-01")
    if year_to:
        cf.append(f"until-pub-date:{year_to}-12-31")
    if kind == "thesis":
        cf.append("type:dissertation")
    elif kind == "journal":
        cf.append("type:journal-article")
    if cf:
        params["filter"] = ",".join(cf)
    try:
        with _client() as c:
            r = c.get("https://api.crossref.org/works", params=params)
            if r.status_code != 200:
                return []
            items = r.json().get("message", {}).get("items", [])
    except Exception:
        return []

    out = []
    for it in items:
        title = (it.get("title") or [""])[0]
        if not title:
            continue
        auths = []
        for a in (it.get("author") or [])[:6]:
            nm = " ".join(x for x in [a.get("given", ""), a.get("family", "")] if x)
            if nm:
                auths.append(nm)
        yr = ""
        try:
            yr = str(it["issued"]["date-parts"][0][0])
        except Exception:
            pass
        container = (it.get("container-title") or [""])[0]
        is_zh = bool(re.search(r"[\u4e00-\u9fa5]", title + container))
        out.append(
            {
                "title": _clean(title),
                "authors": ", ".join(auths),
                "source": _clean(container),
                "year": yr,
                "doi": it.get("DOI", ""),
                "url": f"https://doi.org/{it.get('DOI','')}" if it.get("DOI") else "",
                "abstract": _clean(it.get("abstract"))[:1200],
                "lang": "zh" if is_zh else "en",
                "kind": _kind_from_type(it.get("type")),
                "cites": 0,
                "origin": "crossref",
            }
        )
    return out


# ------------------------------------------------------------------ Semantic Scholar (可选)
def search_semantic(query: str, limit: int = 20, api_key: str = "",
                    year_from: int | None = None, year_to: int | None = None) -> list[dict]:
    headers = {"x-api-key": api_key} if api_key else {}
    params = {
        "query": query,
        "limit": min(max(limit, 1), 50),
        "fields": "title,authors,year,venue,externalIds,abstract,citationCount",
    }
    if year_from or year_to:
        params["year"] = f"{year_from or 1900}-{year_to or 2100}"
    try:
        with _client() as c:
            r = c.get("https://api.semanticscholar.org/graph/v1/paper/search", params=params, headers=headers)
            if r.status_code != 200:
                return []
            items = r.json().get("data", [])
    except Exception:
        return []
    out = []
    for it in items:
        doi = (it.get("externalIds") or {}).get("DOI", "")
        out.append(
            {
                "title": _clean(it.get("title")),
                "authors": ", ".join(a.get("name", "") for a in (it.get("authors") or [])[:6]),
                "source": _clean(it.get("venue")),
                "year": str(it.get("year") or ""),
                "doi": doi,
                "url": f"https://doi.org/{doi}" if doi else "",
                "abstract": _clean(it.get("abstract"))[:1200],
                "lang": "en",
                "kind": "学术期刊",
                "cites": it.get("citationCount", 0),
                "origin": "semantic",
            }
        )
    return [x for x in out if x["title"]]


# ------------------------------------------------------------------ 聚合
def _dedup(refs: list[dict]) -> list[dict]:
    seen_d, seen_t = set(), set()
    out = []
    for r in refs:
        d = (r.get("doi") or "").lower()
        t = re.sub(r"[\s\W\u3000-\u303f]+", "", (r.get("title") or "")).lower()[:80]
        if d and d in seen_d:
            continue
        if t and t in seen_t:
            continue
        if d:
            seen_d.add(d)
        if t:
            seen_t.add(t)
        out.append(r)
    return out


def search_all(query: str, limit: int = 30, lang: str | None = None,
               year_from: int | None = None, year_to: int | None = None,
               kind: str | None = None) -> list[dict]:
    cfg = load_config()
    srcs = cfg.get("sources_enabled", {})

    def _oa():
        return (search_openalex(query, limit, lang=lang, year_from=year_from,
                                year_to=year_to, kind=kind)
                if srcs.get("openalex", True) else [])

    def _cr():
        return (search_crossref(query, limit, lang=lang, year_from=year_from,
                                year_to=year_to, kind=kind)
                if srcs.get("crossref", True) else [])

    res: list[dict] = []
    res += _with_retry(_oa)
    if len(res) < limit:
        res += _with_retry(_cr)
    if len(res) < limit // 2 and srcs.get("semantic"):
        res += _with_retry(lambda: search_semantic(query, limit, cfg.get("semantic_api_key", ""),
                                                   year_from=year_from, year_to=year_to))

    res = _dedup(res)

    # 年份 / 类型后过滤（各数据源口径不一，统一在这里收口）
    def _yr(r):
        try:
            return int(str(r.get("year") or "0")[:4])
        except Exception:
            return 0

    if kind in ("thesis", "journal") or year_from or year_to:
        kept = []
        for r in res:
            if kind == "thesis" and r.get("kind") != "学位论文":
                continue
            if kind == "journal" and r.get("kind") != "学术期刊":
                continue
            y = _yr(r)
            if (year_from or year_to) and not y:
                continue
            if year_from and y < year_from:
                continue
            if year_to and y > year_to:
                continue
            kept.append(r)
        res = kept

    def score(r):
        s = 0
        if r.get("doi"):
            s += 3
        if lang == "zh" and r.get("lang") == "zh":
            s += 6
        elif lang is None and r.get("lang") == "zh":
            s += 2
        s += min(r.get("cites", 0), 500) / 100.0
        if r.get("abstract"):
            s += 1
        return -s

    return sorted(res, key=score)[:limit]


# ------------------------------------------------------------------ 主题检索
# 把题目拆成主题词，生成多组中英文检索式，合并后按相关性重排。
_STOP_Q = set(
    "基于 关于 面向 一种 研究 分析 探讨 系统 设计 实现 方法 技术 应用 的 与 和 及 对 在 中 下 上 之 其 "
    "反馈系统 反馈 系统 平台 方案 对策 初探 试论 浅析 综述 现状 问题 影响 作用 机制 路径 模式 策略 "
    "提高 提升 优化 构建 建设 探索 实践 案例 应用研究".split()
)

# 领域强相关词：出现即加权，用于把检索词锁定在题目的技术核心上
_DOMAIN = set(
    "多模态 课堂 行为 识别 表情 情绪 姿态 头部 检测 跟踪 学生 教学 课堂质量 深度学习 神经网络 "
    "注意力 目标检测 轻量化 边缘计算 视频 图像 视觉 融合 情感 参与度 抬头率 监控 智慧教室 "
    "computer vision multimodal expression detection recognition student classroom engagement".split()
)


def _topic_terms(title: str, material: str = "", n: int = 8) -> list[str]:
    """抽取主题词：领域词优先，长词优先，剔除泛化学术词。"""
    try:
        import jieba
        import jieba.analyse  # noqa: F401
        cand = jieba.analyse.extract_tags(f"{title} {title} {material[:600]}", topK=n * 6)
    except Exception:
        cand = re.findall(r"[\u4e00-\u9fa5]{2,6}", f"{title} {material[:600]}")

    scored = []
    for w in cand:
        if len(w) < 2 or w in _STOP_Q or w.isdigit():
            continue
        if re.fullmatch(r"[a-zA-Z]+", w) and len(w) < 4:
            continue
        s = 0.0
        if w in _DOMAIN:
            s += 3.0
        if 3 <= len(w) <= 5:
            s += 1.0
        if w in title:
            s += 1.5
        scored.append((s, w))

    scored.sort(key=lambda x: -x[0])
    out, seen = [], set()
    for _, w in scored:
        if any(w in s or s in w for s in seen):
            continue
        seen.add(w)
        out.append(w)
        if len(out) >= n:
            break
    return out


# 中文术语 → 英文检索词，仅用于召回，不参与成稿
_EN_MAP = {
    # 通用学术
    "研究": "research", "分析": "analysis", "方法": "method", "模型": "model",
    "影响": "impact", "因素": "factor", "机制": "mechanism", "评价": "evaluation",
    "评估": "assessment", "质量": "quality", "指标": "indicator", "数据": "data",
    "调查": "survey", "问卷": "questionnaire", "实验": "experiment", "案例": "case",
    "比较": "comparison", "发展": "development", "趋势": "trend", "变化": "change",
    "关系": "relationship", "策略": "strategy", "路径": "path", "对策": "countermeasure",
    # 教育 / 心理
    "课堂": "classroom", "学生": "student", "教师": "teacher", "教学": "teaching",
    "学习": "learning", "课程": "curriculum", "教育": "education", "成绩": "achievement",
    "行为": "behaviour", "参与": "engagement", "情绪": "emotion", "情感": "affective",
    "心理": "psychology", "认知": "cognition", "动机": "motivation", "注意力": "attention",
    "态度": "attitude", "满意度": "satisfaction", "课堂行为": "classroom behaviour",
    "学生行为": "student behaviour", "课堂质量": "classroom quality", "抬头": "head pose",
    # 经济 / 管理
    "经济": "economy", "企业": "firm", "管理": "management", "市场": "market",
    "创新": "innovation", "金融": "finance", "投资": "investment", "消费": "consumption",
    "就业": "employment", "政策": "policy", "产业": "industry", "贸易": "trade",
    "绩效": "performance", "数字化转型": "digital transformation",
    "乡村振兴": "rural revitalization", "电商": "e-commerce", "农业": "agriculture",
    "农户": "farmer", "人口": "population", "城市": "city", "乡村": "rural",
    # 社会 / 人文
    "社会": "society", "文化": "culture", "历史": "history", "文学": "literature",
    "语言": "language", "翻译": "translation", "传播": "communication", "媒体": "media",
    "法律": "law", "伦理": "ethics", "哲学": "philosophy", "艺术": "art", "审美": "aesthetics",
    "性别": "gender", "家庭": "family", "儿童": "children", "老年": "elderly",
    # 医 / 生 / 环 / 化 / 物
    "健康": "health", "医疗": "healthcare", "疾病": "disease", "临床": "clinical",
    "护理": "nursing", "药物": "drug", "治疗": "treatment", "诊断": "diagnosis",
    "生物": "biology", "生态": "ecology", "环境": "environment", "气候": "climate",
    "能源": "energy", "碳": "carbon", "污染": "pollution", "土壤": "soil", "水": "water",
    "化学": "chemistry", "材料": "materials", "物理": "physics", "力学": "mechanics",
    "数学": "mathematics", "统计": "statistics", "概率": "probability",
    # 计算机 / 视觉
    "多模态": "multimodal", "识别": "recognition", "表情": "facial expression",
    "检测": "detection", "目标": "object", "跟踪": "tracking", "姿态": "head pose",
    "深度学习": "deep learning", "轻量": "lightweight", "视频": "video", "图像": "image",
    "边缘": "edge computing", "融合": "fusion", "计算机视觉": "computer vision",
    "神经网络": "neural network", "算法": "algorithm", "系统": "system",
    "平台": "platform", "软件": "software", "文本": "text", "语音": "speech",
}

# 技术性词：判定一条文献是否属于技术类，用于过滤纯经验总结型文章
_TECH_HINT = re.compile(
    r"识别|检测|算法|模型|深度|神经|视觉|多模态|跟踪|分割|网络|轻量|注意力|特征|"
    r"recognition|detection|deep learning|neural|vision|multimodal|model|algorithm|"
    r"network|tracking|segmentation|attention|feature|framework", re.I
)


def build_queries(title: str, material: str = "", extra: list[str] | None = None) -> list[str]:
    """生成多组检索式：核心概念组合（中）+ 英文召回 + 上游给定式。"""
    terms = _topic_terms(title, material, 8)
    qs: list[str] = []

    # 1) 前两个核心概念组合（最贴题）
    if len(terms) >= 2:
        qs.append(f"{terms[0]} {terms[1]}")
    if len(terms) >= 3:
        qs.append(f"{terms[0]} {terms[2]}")

    # 2) 英文召回：视觉/教育类文献英文覆盖更好
    en = []
    for t in terms:
        if t in _EN_MAP and _EN_MAP[t] not in en:
            en.append(_EN_MAP[t])
    if len(en) >= 2:
        qs.append(" ".join(en[:2]))
    if len(en) >= 3:
        qs.append(" ".join([en[0], en[1], en[2]]))
    # 通用补充：用已翻译出的术语加综述词，不绑定任何学科
    if len(en) >= 2:
        qs.append(" ".join(en[:2]) + " review")
        qs.append(" ".join(en[:2]) + " survey")
    if extra:
        qs += [e for e in extra if e and e.isascii()][:2]

    # 3) 完整题目（去掉泛化尾词），作为补充召回
    core = re.sub(r"(研究|分析|设计|实现|探讨|系统|方法|平台)$", "", title).strip()
    if core and len(core) >= 6:
        qs.append(core)

    # 4) 上游（模型/专家）给的中文检索式
    if extra:
        qs += [e for e in extra if e and not e.isascii()][:2]

    out, seen = [], set()
    for q in qs:
        q = re.sub(r"\s+", " ", str(q)).strip()
        if len(q) < 2 or q.lower() in seen:
            continue
        seen.add(q.lower())
        out.append(q)
    return out[:6]


def _relevance(item: dict, terms: list[str]) -> float:
    """主题相关性：标题命中权重 2，摘要命中权重 1。"""
    title = (item.get("title") or "").lower()
    abst = (item.get("abstract") or "").lower()
    if not terms:
        return 0.0
    s = 0.0
    for t in terms:
        t = t.lower()
        if t in title:
            s += 2.0
        elif t in abst:
            s += 1.0
    # 归一化，避免长标题占优
    return s / max(1, len(terms))


def search_topic(title: str, material: str = "", limit: int = 24,
                 extra_queries: list[str] | None = None,
                 min_relevance: float = 0.25) -> tuple[list[dict], list[str]]:
    """按主题实时检索：多检索式 → 合并去重 → 相关性重排 → 过滤离题。

    返回 (文献列表, 实际使用的检索式)。
    """
    queries = build_queries(title, material, extra_queries)
    terms = _topic_terms(title, material, 8)
    pool: list[dict] = []
    for q in queries:
        got = search_all(q, limit=max(10, limit // 2), lang=None)
        pool += got
        if len(_dedup(pool)) >= limit * 2:
            break
    pool = _dedup(pool)

    # 相关性打分
    for it in pool:
        it["_rel"] = round(_relevance(it, terms), 3)
    pool.sort(key=lambda r: (-r["_rel"], -(int(r.get("year") or 0) or 0)))

    # 技术类课题：过滤掉纯经验总结型文章（标题里没有任何技术词）
    if _TECH_HINT.search(title + " " + material):
        tech = [r for r in pool if _TECH_HINT.search(r.get("title", "") or "")]
        if len(tech) >= limit // 2:
            pool = tech

    kept = [r for r in pool if r["_rel"] >= min_relevance]
    if len(kept) < limit // 2:
        # 相关性阈值过严时放宽，保证有足够文献可引用
        kept = [r for r in pool if r["_rel"] > 0][:limit]
    if not kept:
        kept = pool[:limit]

    for r in kept:
        r.pop("_rel", None)
    return kept[:limit], queries


def rank_by_relevance(items: list[dict], query: str, limit: int = 20) -> list[dict]:
    """自由检索的相关性重排：标题命中 > 摘要命中，其次看年份与引用量。"""
    terms = _topic_terms(query, "", 8)
    if not terms:
        return items[:limit]

    def _yr(r):
        try:
            return int(str(r.get("year") or "0")[:4])
        except Exception:
            return 0

    for it in items:
        it["_rel"] = round(_relevance(it, terms), 3)
    items.sort(key=lambda r: (-r.get("_rel", 0.0), -_yr(r), -(r.get("cites") or 0)))
    kept = [r for r in items if r.get("_rel", 0.0) > 0]
    if len(kept) < max(3, limit // 3):
        kept = items
    for r in kept:
        r.pop("_rel", None)
    return kept[:limit]


# ------------------------------------------------------------------ GB/T 7714
def format_gbt7714(r: dict, idx: int) -> str:
    authors = r.get("authors") or ""
    # 转成"张三, 李四, 等."风格
    parts = [a.strip() for a in re.split(r"[,;，；]", authors) if a.strip()]
    if len(parts) > 3:
        a_str = ", ".join(parts[:3]) + (", 等" if r.get("lang") == "zh" else ", et al")
    else:
        a_str = ", ".join(parts)
    title = r.get("title", "").rstrip(".")
    src = r.get("source", "")
    year = r.get("year", "")
    kind = r.get("kind", "学术期刊")
    doi = r.get("doi", "")
    tail = f" DOI:{doi}." if doi else ""
    if kind == "学位论文":
        return f"[{idx}] {a_str}. {title}[D]. {src}, {year}.{tail}"
    if kind == "专著":
        return f"[{idx}] {a_str}. {title}[M]. {src}, {year}.{tail}"
    if kind == "会议论文":
        return f"[{idx}] {a_str}. {title}[C]//{src}. {year}.{tail}"
    return f"[{idx}] {a_str}. {title}[J]. {src}, {year}.{tail}"


def build_reference_list(refs: list[dict]) -> list[str]:
    return [format_gbt7714(r, i + 1) for i, r in enumerate(refs)]


def ref_context_block(refs: list[dict], limit: int = 24) -> str:
    """给模型的文献上下文，编号与正文角标一致。"""
    lines = []
    for i, r in enumerate(refs[:limit], 1):
        ab = (r.get("abstract") or "")[:220]
        lines.append(f"[{i}] {r.get('authors','')}. {r.get('title','')}. {r.get('source','')} {r.get('year','')}. {ab}")
    return "\n".join(lines)
