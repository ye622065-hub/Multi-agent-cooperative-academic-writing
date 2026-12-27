"""问卷设计：按研究主题生成可直接发放的问卷初稿。

配置了大模型时先走 LLM 生成；未配置或失败时用本地模板生成（离线可用）。
"""
from __future__ import annotations

from . import llm

DEFAULT_DIMS = ["认知与态度", "行为投入", "影响因素", "评价与期待"]

POOLS = {
    "认知与态度": [
        "我了解“{topic}”的相关内容。",
        "我认为“{topic}”与我的学习（工作）密切相关。",
        "我关注“{topic}”方面的最新信息。",
        "我对“{topic}”持积极态度。",
        "我能够说出“{topic}”的主要内容。",
        "我身边的人大多了解“{topic}”。",
    ],
    "行为投入": [
        "我会主动参与与“{topic}”相关的活动。",
        "我在“{topic}”上投入了较多时间。",
        "遇到与“{topic}”相关的问题，我会主动寻求解决办法。",
        "我会与同学（同事）讨论“{topic}”。",
        "我能坚持完成“{topic}”相关的任务。",
        "遇到困难时，我仍愿意继续尝试与“{topic}”相关的做法。",
    ],
    "影响因素": [
        "老师（领导）的支持会影响我参与“{topic}”。",
        "同伴的态度会影响我对“{topic}”的投入。",
        "资源条件会影响我参与“{topic}”。",
        "评价与激励机制会影响我参与“{topic}”的积极性。",
        "任务难度会影响我参与“{topic}”的意愿。",
        "及时反馈会影响我在“{topic}”上的表现。",
    ],
    "评价与期待": [
        "我对当前“{topic}”的开展情况满意。",
        "我认为当前“{topic}”仍有改进空间。",
        "我希望获得更多关于“{topic}”的指导。",
        "我愿意向他人推荐与“{topic}”相关的做法。",
        "我相信“{topic}”未来会得到更广泛的关注。",
        "我对“{topic}”的未来发展有信心。",
    ],
}

GENERIC = [
    "我对“{topic}”中的“{dim}”有自己的看法。",
    "我认为“{dim}”是“{topic}”的重要方面。",
    "我在“{dim}”方面有较多体会。",
    "“{dim}”会影响我参与“{topic}”的积极性。",
    "我希望在“{dim}”方面得到更多支持。",
    "我愿意在“{dim}”方面做出改进。",
]

REVERSE = [
    "我觉得“{topic}”对我来说没有太大意义。",
    "我很少主动了解“{topic}”方面的信息。",
    "参与“{topic}”相关活动让我感到负担。",
    "我认为“{topic}”只是形式，实际作用不大。",
]

DEMOGRAPHICS = [
    {"stem": "您的性别：", "options": ["男", "女"]},
    {"stem": "您的年级：", "options": ["大一", "大二", "大三", "大四", "研究生及以上"]},
    {"stem": "您的专业类别：", "options": ["理工类", "文史类", "经管类", "艺术体育类", "其他"]},
    {"stem": "您的生源地：", "options": ["城市", "乡镇", "农村"]},
]


def _local(topic: str, dims: list[str], n_items: int, scale: int) -> dict:
    dims = dims or DEFAULT_DIMS
    k = len(dims)
    base, rem = divmod(n_items, k)
    base = max(base, 2)
    sections = []
    used_reverse = 0
    reverse_total = 2 if n_items >= 12 else 1
    for i, dim in enumerate(dims):
        count = base + (1 if i < rem else 0)
        pool = POOLS.get(dim)
        if pool:
            items = [t.format(topic=topic) for t in pool]
        else:
            items = [t.format(topic=topic, dim=dim) for t in GENERIC]
        extra = [t.format(topic=topic, dim=dim) for t in GENERIC]
        j = 0
        while len(items) < count:
            items.append(extra[j % len(extra)])
            j += 1
        items = items[:count]
        # 反向题：放在第一个维度的最后一条，之后每隔一个维度放一条
        rev_flags = [False] * len(items)
        if used_reverse < reverse_total and i % 2 == 0 and items:
            tpl = REVERSE[used_reverse % len(REVERSE)]
            items[-1] = tpl.format(topic=topic)
            rev_flags[-1] = True
            used_reverse += 1
        sections.append({
            "dimension": dim,
            "items": [{"text": t, "reverse": f} for t, f in zip(items, rev_flags)],
        })

    intro = (
        f"您好！本问卷旨在了解“{topic}”的相关情况。问卷采用匿名方式，"
        f"所有数据仅用于学术研究，不会对外公开。题目没有对错之分，请根据实际情况作答。"
        f"预计用时约 {max(3, n_items // 4)} 分钟，感谢您的配合！"
    )
    return {
        "title": f"“{topic}”调查问卷",
        "intro": intro,
        "scale": scale,
        "demographics": DEMOGRAPHICS,
        "sections": sections,
        "scoring": (
            f"采用 {scale} 点 Likert 计分（1=非常不同意 … {scale}=非常同意）。"
            "反向题（已在题后标注“反向计分”）需先反向转换，再按维度计算均分；"
            "维度均分越高，表示对该维度的认同或投入程度越高。"
        ),
        "notes": [
            "正式发放前建议先做小样本预调查（30～50 份），检验信度（Cronbach's α≥0.7）与效度（KMO≥0.6）。",
            "样本量建议为题目数的 5～10 倍。",
            "反向题已标注，统计前记得先反向计分。",
        ],
        "total_items": sum(len(s["items"]) for s in sections),
        "source": "local",
    }


def build_survey(topic: str, dimensions: list[str] | None = None,
                 n_items: int = 20, scale: int = 5) -> dict:
    topic = (topic or "").strip()
    if not topic:
        raise ValueError("请填写研究主题")
    n_items = max(6, min(40, int(n_items or 20)))
    scale = 7 if int(scale or 5) == 7 else 5
    dims = [d.strip() for d in (dimensions or []) if d and d.strip()]

    fb = lambda: _local(topic, dims, n_items, scale)
    messages = [
        {"role": "system", "content": "你是问卷设计专家。只输出 JSON。"},
        {"role": "user", "content": f"""
请为研究主题「{topic}」设计一份问卷。
要求：
- 维度：{('、'.join(dims) if dims else '自拟 3～5 个合适维度')}
- 题目总数约 {n_items} 道（不含人口学变量）
- 采用 {scale} 点 Likert 量表
- 给出 1～4 道反向题（reverse=true）
- 人口学变量 3～5 道

严格按此 JSON 结构输出：
{{"title":"", "intro":"", "demographics":[{{"stem":"", "options":[""]}}],
  "sections":[{{"dimension":"", "items":[{{"text":"", "reverse":false}}]}}],
  "scoring":"", "notes":[""]}}
"""},
    ]
    data = llm.ask_json(messages, fb, temperature=0.6, max_tokens=3500)
    if not isinstance(data, dict) or "sections" not in data:
        return fb()

    # 兜底补齐 + 统计
    data.setdefault("title", f"“{topic}”调查问卷")
    data.setdefault("intro", "")
    data.setdefault("scale", scale)
    data.setdefault("demographics", DEMOGRAPHICS)
    data.setdefault("scoring", "")
    data.setdefault("notes", [])
    total = 0
    clean_sections = []
    for s in data.get("sections") or []:
        if not isinstance(s, dict):
            continue
        items = []
        for it in s.get("items") or []:
            if isinstance(it, str):
                items.append({"text": it, "reverse": False})
            elif isinstance(it, dict) and it.get("text"):
                items.append({"text": str(it["text"]), "reverse": bool(it.get("reverse"))})
        if items:
            clean_sections.append({"dimension": s.get("dimension", ""), "items": items})
            total += len(items)
    if not clean_sections:
        return fb()
    data["sections"] = clean_sections
    data["total_items"] = total
    data.setdefault("source", "llm")
    return data
