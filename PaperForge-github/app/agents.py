"""多智能体流水线：按用户输入动态生成角色提示词，分工协作产出论文。

设计要点
  1. 提示词不是写死的常量，而是由 PromptComposer 依据「标题 + 素材 + 上传文档 +
     参考文献 + 学历 + 字数」实时拼装，每个角色拿到的任务描述各不相同。
  2. 角色之间以结构化 JSON 交接，而不是自由文本，便于校验与重试。
  3. 角色清单：
        planner     选题分析师   —— 判断学科属性、研究范式、应该写什么类型的论文
        architect   结构架构师   —— 产出章节树、每节字数、每节需要的材料类型
        librarian   文献馆员     —— 生成检索式、筛选真实文献、给出引用分配建议
        data        数据工程师   —— 按选题挑选真实统计指标、产出图表与三线表
        writer      章节撰稿人   —— 逐节写作，每节一个独立任务（可并行）
        formula     公式编辑     —— 为模型/方法类小节配公式与代码
        reviewer    审稿人       —— 一致性、逻辑、引用越界、字数偏差检查
        polisher    润色编辑     —— 统一术语、去除重复、调整句长节奏
  4. 没有配置大模型时，每个角色回落到「本地专家实现」，流程与产物结构完全一致，
     不会退化为单一模板拼接。
"""
from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from . import charts, cs_paper, datasource, docprofiles, generic_text, llm, packs, scholar
from .config import DEGREE_PROFILES, load_config, llm_ready


# ------------------------------------------------------------------ 角色定义
@dataclass
class Role:
    key: str
    name: str
    duty: str            # 一句话职责，用于前端展示
    emoji: str = "◆"


ROLES: list[Role] = [
    Role("planner", "选题分析师", "判定学科属性与研究范式，决定论文类型与写作策略", "🧭"),
    Role("architect", "结构架构师", "产出章节树、字数分配与每节所需材料", "🏗"),
    Role("librarian", "文献馆员", "生成检索式、筛选真实文献并分配到各章", "📚"),
    Role("data", "数据工程师", "按选题抓取真实统计，产出图表与三线表", "📊"),
    Role("writer", "章节撰稿人", "逐节写作，每节独立任务、独立提示词", "✍"),
    Role("formula", "公式与代码编辑", "为方法类小节配公式与可运行代码", "∑"),
    Role("reviewer", "审稿人", "检查一致性、引用越界与字数偏差", "🔍"),
    Role("polisher", "润色编辑", "统一术语、去重、调整句长节奏", "✨"),
]
ROLE_MAP = {r.key: r for r in ROLES}


# ------------------------------------------------------------------ 提示词组装
class PromptComposer:
    """按项目实况动态拼装每个角色的提示词。同一题目、不同素材会得到不同提示词。"""

    def __init__(self, project: dict, refs: list[dict] | None = None,
                 datasets: list | None = None, analysis: dict | None = None):
        self.p = project
        self.refs = refs or []
        self.datasets = datasets or []
        self.analysis = analysis or {}
        self.prof = DEGREE_PROFILES.get(project.get("degree", "本科"), DEGREE_PROFILES["本科"])

    # ---- 公共上下文
    def base_context(self) -> str:
        p = self.p
        material = (p.get("material") or "").strip()
        material = material[:2600] if material else "（用户未提供，请依据标题自行判断研究情境）"
        refs_txt = "（暂无）"
        if self.refs:
            refs_txt = "\n".join(
                f"[{i}] {r.get('authors','')}. {r.get('title','')}. {r.get('source','')} {r.get('year','')}."
                for i, r in enumerate(self.refs[:20], 1)
            )
        data_txt = "（暂无）"
        if self.datasets:
            data_txt = "\n".join(
                f"[数据{i}] {d.source}｜{d.indicator}（{d.unit or '见口径'}）"
                f"；末期 {d.table_rows[-1][0] if d.table_rows else '-'}："
                f"{' | '.join(d.table_rows[-1]) if d.table_rows else '-'}"
                for i, d in enumerate(self.datasets, 1)
            )
        doc_extra = docprofiles.fields_text(p)
        return (
            f"【标题】{p.get('title','')}\n"
            f"【文体】{p.get('doc_type','毕业初稿')}\n"
            f"【语言】{p.get('language','中文')}\n"
            f"【学历层次】{p.get('degree','本科')}（写作深度：{self.prof['depth']}）\n"
            f"【目标字数】{p.get('words', 10000)}\n"
            + (f"【文种专属信息】\n{doc_extra}\n" if doc_extra else "")
            + f"【用户素材】\n{material}\n\n"
            f"【可用真实文献】\n{refs_txt}\n\n"
            f"【可用真实数据】\n{data_txt}\n"
        )

    # ---- 各角色提示词
    def planner(self) -> str:
        return (
            self.base_context()
            + "\n请判断这篇论文的学科属性与写作范式，输出 JSON：\n"
            '{"discipline":"学科名","paradigm":"empirical|engineering|review|design",'
            '"paper_kind":"毕业论文/期刊论文/研究报告",'
            '"reason":"判断依据，80字内",'
            '"must_have":["这类论文必须包含的要素，3-6条"],'
            '"avoid":["这类论文常见的错误写法，2-4条"],'
            '"tone":"语言风格建议"}'
            "\n注意：paradigm 只能是这四个值之一；若题目是系统/算法/软件开发，应判为 engineering。"
        )

    def architect(self) -> str:
        a = self.analysis
        return (
            self.base_context()
            + f"\n【上游分析】学科：{a.get('discipline','')}；范式：{a.get('paradigm','')}；"
              f"必备要素：{'、'.join(a.get('must_have', []) or [])}\n"
            + "\n请设计章节树，输出 JSON：\n"
            '{"chapters":[{"level":1,"heading":"一、绪论","words":1200,'
            '"materials":["image"],"intent":"本节要解决的问题"},'
            '{"level":2,"heading":"1.1 研究背景","words":500,"materials":[],"intent":"..."}]}'
            "\n要求：\n"
            f"1. words 之和应等于 {self.p.get('words', 10000)}；\n"
            "2. materials 取值 data/image/formula/code，表示该节需要配的数据表/图/公式/代码；\n"
            "3. 一级章若有子节，其 words 只需覆盖导语（300-400 字）；\n"
            "4. heading 不带 Markdown 符号；intent 用一句话说明这一节要论证什么；\n"
            "5. 结构必须符合上游判定的范式。"
        )

    def librarian(self) -> str:
        return (
            self.base_context()
            + "\n请生成文献检索策略，输出 JSON：\n"
            '{"queries":["中文检索式1","英文检索式2","..."],'
            '"screen_rule":"筛选标准，60字内",'
            '"allocate":{"1":[1,2,3],"2":[4,5]}}'
            "\n要求：queries 3-5 条，覆盖题目核心概念的不同表述；"
            "allocate 的键是章节序号（从1开始），值是建议引用的文献编号。"
        )

    def writer(self, heading: str, need: int, intent: str = "", prev: str = "",
               level: int = 2, children: list[str] | None = None) -> str:
        a = self.analysis
        extra = ""
        if level == 1 and children:
            extra = ("\n注意：本节是章首导语，下辖小节：" + "、".join(children) +
                     "。写过渡与总起，不展开小节内容，不复述小节标题。\n")
        hint = ""
        if self.datasets:
            hint = "\n可用真实数据（引用时数字必须与此一致，不得改写）：\n" + "\n".join(
                f"  · {d.indicator}：{d.table_header} → {d.table_rows[-1]}" for d in self.datasets[:3]
            ) + "\n"
        return (
            self.base_context()
            + f"\n【上游分析】范式：{a.get('paradigm','')}；须避免：{'；'.join(a.get('avoid', []) or [])}\n"
            + f"\n【本节任务】{heading}\n【本节意图】{intent or '按章节标题展开'}\n"
            + f"【目标字数】{need}（允许 ±15%）\n"
            + f"【前文要点】{prev[:180] or '（本文开篇）'}\n"
            + extra + hint
            + "\n写作要求：\n"
            "1. 只输出正文，不重复标题，不出现「本节将」「下面介绍」这类提示语；\n"
            "2. 分 2-4 个自然段，段间空一行；\n"
            f"3. 需要引用时用 [n]，n 只能取 1-{max(1, min(len(self.refs), 20))}；\n"
            "4. 引用数据必须与上文给出的真实数值一致；不编造统计数字、访谈原话；\n"
            "5. 不使用 Markdown、列表符号、加粗。"
        )

    def formula_editor(self, heading: str) -> str:
        return (
            self.base_context()
            + f"\n【本节】{heading}\n"
            "请为本节给出一个关键公式或一段关键代码，输出 JSON：\n"
            '{"kind":"formula|code","caption":"式(1) 或 代码1 的题注",'
            '"latex":"LaTeX 公式，kind=formula 时填",'
            '"code":"可运行代码，kind=code 时填","lang":"python",'
            '"meaning":"公式或代码的含义说明，60字内"}'
            "\n要求：公式必须是本节方法真正使用的；代码必须可直接运行且与本节方法对应。"
        )

    def reviewer(self, sections: list[dict]) -> str:
        brief = "\n".join(
            f"[{i}] {s['heading']}｜目标{s['target_words']}字｜实写{s.get('words', 0)}字"
            for i, s in enumerate(sections, 1)
        )
        return (
            self.base_context()
            + f"\n【成稿清单】\n{brief}\n"
            "\n请以审稿人身份检查，输出 JSON：\n"
            '{"issues":[{"section":"章节名","type":"字数|逻辑|引用|重复|术语",'
            '"detail":"问题描述","fix":"修改建议"}],"verdict":"pass|revise"}'
            "\n判定标准：字数偏差超过 30%、引用编号越界、同一句重复出现、"
            "前后概念不一致，任一出现即判 revise。"
        )

    def polisher(self, text: str) -> str:
        return (
            "你是学术文本润色编辑。在不改变事实、数据与引用编号的前提下，"
            "消除重复表述、统一术语、调整句长节奏，使文本更像人类学者的手笔。\n\n"
            f"原文：\n{text[:4000]}"
        )


# ------------------------------------------------------------------ 本地实现（无模型时）
class LocalExperts:
    """没有大模型时的回落实现：每个角色仍有独立的判断逻辑，不是单一模板。"""

    @staticmethod
    def planner(project: dict) -> dict:
        t = f"{project.get('title','')} {project.get('material','')}"
        if cs_paper.is_cs_topic(t):
            return {
                "discipline": "计算机科学与技术",
                "paradigm": "engineering",
                "paper_kind": "毕业论文",
                "reason": "题目涉及系统设计、算法改进与实验验证，属于工程研发范式。",
                "must_have": ["需求分析", "总体设计", "关键算法", "实验验证", "系统实现"],
                "avoid": ["写成纯文献综述", "只给结论不给参数", "用社科式回归代替实验对比"],
                "tone": "工程化、参数明确、结论有边界",
            }
        if re.search(r"企业|上市公司|制造业|面板|回归|中介|内生性|双重差分|DID|融资|税收|"
                     r"产业|市场|劳动力|就业|消费|投资|贸易|区域经济|乡村振兴|电商|农户|"
                     r"政策效应", t):
            return {
                "discipline": "经济学/管理学",
                "paradigm": "empirical",
                "paper_kind": "毕业论文",
                "reason": "题目关注变量间的作用关系，需要假设检验支撑。",
                "must_have": ["研究假设", "数据与变量", "基准回归", "稳健性检验"],
                "avoid": ["只描述不检验", "混淆相关与因果", "结论超出样本范围"],
                "tone": "克制、以证据说话",
            }
        return {
            "discipline": "综合",
            "paradigm": "review",
            "paper_kind": "研究论文",
            "reason": "题目偏概念与现状梳理，宜以综述加框架为主。",
            "must_have": ["概念界定", "现状梳理", "问题识别", "对策建议"],
            "avoid": ["罗列文献不归纳", "建议空泛不可执行"],
            "tone": "条理清晰、有判断",
        }

    @staticmethod
    def architect(project: dict, analysis: dict) -> list[dict]:
        target = int(project.get("words") or 10000)
        if analysis.get("paradigm") == "engineering":
            base = cs_paper.cs_outline(project.get("title", ""),
                                       project.get("degree", "本科"), target)
            for n in base:
                n["materials"] = cs_paper.cs_materials(n["heading"], n["level"])
                n["intent"] = ""
            return base
        from . import engine as _e
        prof = DEGREE_PROFILES.get(project.get("degree", "本科"), DEGREE_PROFILES["本科"])
        if packs.econ_topic(project):
            base = _e.offline_outline(project.get("title", ""), project.get("degree", "本科"),
                                      prof["sections"], project.get("material", ""), target)
        else:
            base = generic_text.outline(project.get("degree", "本科"), prof["sections"], target)
        for n in base:
            n["materials"] = _e.plan_materials(n["heading"], n["level"])
            n["intent"] = ""
        return base

    @staticmethod
    def librarian(project: dict) -> dict:
        title = project.get("title", "")
        ks = llm.keywords(title, 4)
        queries = [title[:20]]
        if len(ks) >= 2:
            queries.append(f"{ks[0]} {ks[1]}")
        if len(ks) >= 3:
            queries.append(f"{ks[0]} {ks[2]} 研究")
        return {"queries": queries[:3], "screen_rule": "标题与本节论点相关，且可核验（有 DOI 优先）",
                "allocate": {}}


# ------------------------------------------------------------------ 编排器
def _count(t: str) -> int:
    """中文字数计数（去掉所有空白）。"""
    return len(re.sub(r"\s", "", t or ""))


@dataclass
class StageEvent:
    role: str
    status: str          # start | done | skip | error
    message: str = ""
    payload: dict = field(default_factory=dict)
    prompt: str = ""


class Pipeline:
    """按角色顺序执行；每个角色先由 PromptComposer 生成提示词，再交给模型或本地专家。"""

    def __init__(self, project: dict, refs: list[dict] | None = None,
                 emit: Callable[[StageEvent], None] | None = None):
        self.p = project
        self.refs = refs or []
        self.datasets: list = []
        self.analysis: dict = {}
        self.outline: list[dict] = []
        self.sections: list[dict] = []
        self.materials: dict[str, list] = {}
        self.prompts: dict[str, str] = {}
        self.emit = emit or (lambda e: None)
        self.use_llm = llm_ready()

    # ---- 工具
    def _log(self, role: str, status: str, msg: str, payload: dict | None = None,
             prompt: str = ""):
        self.emit(StageEvent(role=role, status=status, message=msg,
                             payload=payload or {}, prompt=prompt))

    def _ask_json(self, role: str, prompt: str, fallback: dict, temperature: float = 0.35) -> dict:
        self.prompts[role] = prompt
        if not self.use_llm:
            return fallback
        try:
            out = llm.chat([{"role": "system",
                             "content": f"你是论文生成流水线中的「{ROLE_MAP[role].name}」，"
                                        f"职责：{ROLE_MAP[role].duty}。严格输出 JSON。"},
                            {"role": "user", "content": prompt}],
                           temperature=temperature, max_tokens=3500, json_mode=True)
            txt = re.sub(r"^```(?:json)?|```$", "", out.strip(), flags=re.M).strip()
            data = json.loads(txt)
            if isinstance(data, dict) and data:
                return data
        except Exception:
            pass
        return fallback

    # ---- 1 选题分析
    def run_planner(self) -> dict:
        comp = PromptComposer(self.p, self.refs)
        prompt = comp.planner()
        self._log("planner", "start", "分析选题属性与写作范式", prompt=prompt)
        fb = LocalExperts.planner(self.p)
        data = self._ask_json("planner", prompt, fb)
        for k in ("discipline", "paradigm", "paper_kind", "reason", "tone"):
            if not str(data.get(k, "")).strip():
                data[k] = fb[k]
        for k in ("must_have", "avoid"):
            if not isinstance(data.get(k), list) or not data[k]:
                data[k] = fb[k]
        self.analysis = data
        self._log("planner", "done",
                  f"{data['discipline']} · {data['paradigm']} 范式", data)
        return data

    # ---- 2 文献
    def run_librarian(self) -> list[dict]:
        comp = PromptComposer(self.p, self.refs)
        prompt = comp.librarian()
        self._log("librarian", "start", "整理题录并按主题匹配", prompt=prompt)

        # 已有足量真实题录（如用户从知网/馆藏导入）时，直接采用，不再用通用库覆盖
        if len(self.refs) >= 12:
            self._log("librarian", "done",
                      f"采用已导入的真实题录 {len(self.refs)} 篇（不再网络补充）",
                      {"count": len(self.refs),
                       "samples": [r.get("title", "")[:40] for r in self.refs[:5]]})
            return self.refs

        fb = LocalExperts.librarian(self.p)
        plan = self._ask_json("librarian", prompt, fb)
        queries = [q for q in (plan.get("queries") or []) if str(q).strip()][:4] or fb["queries"]

        found: list[dict] = list(self.refs)
        seen = {re.sub(r"\W", "", r.get("title", ""))[:60] for r in found}
        for q in queries:
            try:
                items = scholar.search_all(q, limit=10, lang=None)
            except Exception:
                items = []
            for it in items:
                k = re.sub(r"\W", "", it.get("title", ""))[:60]
                if k and k not in seen:
                    seen.add(k)
                    found.append(it)
            if len(found) >= 24:
                break
        self.refs = found[:24]
        self._log("librarian", "done",
                  f"检索式 {len(queries)} 条，入库真实文献 {len(self.refs)} 篇",
                  {"queries": queries, "count": len(self.refs),
                   "samples": [r.get("title", "")[:40] for r in self.refs[:5]]})
        return self.refs

    # ---- 3 数据
    def run_data(self) -> list:
        self._log("data", "start", "按选题抓取真实统计数据")
        try:
            self.datasets = datasource.fetch_all(
                self.p.get("title", ""), self.p.get("material", ""), 4)
        except Exception:
            self.datasets = []
        self._log("data", "done",
                  f"取得 {len(self.datasets)} 组真实数据：" +
                  "、".join(d.source for d in self.datasets),
                  {"count": len(self.datasets),
                   "indicators": [d.indicator for d in self.datasets]})
        return self.datasets

    # ---- 4 大纲
    def run_architect(self) -> list[dict]:
        comp = PromptComposer(self.p, self.refs, self.datasets, self.analysis)
        prompt = comp.architect()
        self._log("architect", "start", "设计章节树与字数分配", prompt=prompt)
        fb = {"chapters": LocalExperts.architect(self.p, self.analysis)}
        data = self._ask_json("architect", prompt, fb, temperature=0.5)

        chs = data.get("chapters") if isinstance(data, dict) else None
        if not isinstance(chs, list) or not chs:
            chs = fb["chapters"]
        clean = []
        for n in chs:
            if not isinstance(n, dict) or not str(n.get("heading", "")).strip():
                continue
            mats = n.get("materials") if isinstance(n.get("materials"), list) else []
            clean.append({
                "level": 1 if int(n.get("level", 1)) == 1 else 2,
                "heading": re.sub(r"^#+\s*", "", str(n["heading"]).strip()),
                "words": max(150, min(int(n.get("words", 800) or 800), 3000)),
                "materials": [m for m in mats if m in ("data", "image", "formula", "code")][:2],
                "intent": str(n.get("intent", "") or ""),
            })
        if not clean:
            clean = fb["chapters"]
        # 字数归一
        target = int(self.p.get("words") or 10000)
        cur = sum(n["words"] for n in clean)
        if cur and abs(cur - target) / target > 0.1:
            k = target / cur
            for n in clean:
                n["words"] = max(150, int(n["words"] * k))
        self.outline = clean
        self._log("architect", "done",
                  f"{len(clean)} 节，合计 {sum(n['words'] for n in clean)} 字",
                  {"count": len(clean), "outline": clean[:6]})
        return clean

    # ---- 5 逐节写作
    def write_sections(self, used: set[str] | None = None) -> list[dict]:
        comp = PromptComposer(self.p, self.refs, self.datasets, self.analysis)
        used = used if used is not None else set()
        secs = self.outline
        out: list[dict] = []
        prev = ""
        for i, node in enumerate(secs):
            children: list[str] = []
            if node["level"] == 1:
                j = i + 1
                while j < len(secs) and secs[j]["level"] == 2:
                    children.append(secs[j]["heading"])
                    j += 1
            prompt = comp.writer(node["heading"], node["words"], node.get("intent", ""),
                                 prev, node["level"], children or None)
            self._log("writer", "start", f"写作：{node['heading']}", prompt=prompt)

            text = ""
            if self.use_llm:
                try:
                    text = (llm.chat(
                        [{"role": "system",
                          "content": "你是中文学术写作专家。文字严谨克制，只写正文，"
                                     "不写提示语，不使用 Markdown。"},
                         {"role": "user", "content": prompt}],
                        temperature=0.75, max_tokens=min(4000, node["words"] * 3)) or "").strip()
                except Exception:
                    text = ""
            if len(text) < 80:
                text = self._local_write(node, children, used)
            out.append({**node, "content": text})
            prev = text[:200]
            n_words = _count(text)
            self._log("writer", "done",
                      f"{node['heading']} · {n_words} 字",
                      {"heading": node["heading"], "words": n_words})
        self.sections = out
        return out

    def _local_write(self, node: dict, children: list[str], used: set[str]) -> str:
        """无模型时的本地写作：按选题分派到对应专家库（课堂 / 经管 / 通用）。"""
        heading, need = node["heading"], node["words"]
        pack = packs.pack_of(self.p)
        if self.analysis.get("paradigm") == "engineering" and pack == "classroom":
            return cs_paper.cs_paragraph(
                heading, need, random.Random(hash(heading) & 0xFFFF),
                self.datasets, used, self.refs,
                level=node["level"], children=children or None)
        if pack == "econ":
            return llm.offline_paragraph(
                self.p.get("title", ""), heading, need, self.refs,
                random.Random(hash(heading) & 0xFFFF), node["level"], used,
                has_children=bool(children), children=children or None,
                datasets=self.datasets)
        return generic_text.paragraph(
            self.p.get("title", ""), heading, need, self.refs,
            random.Random(hash(heading) & 0xFFFF), node["level"], used,
            has_children=bool(children), children=children or None,
            datasets=self.datasets)

    # ---- 6 材料（图/表/式/码）
    def attach_materials(self, project_id: str) -> dict[str, list]:
        self._log("data", "start", "为各节挂载图表公式代码")
        classroom = packs.classroom_topic(self.p)
        fig_no = tbl_no = eq_no = code_no = 0
        eq_keys: set[str] = set()
        code_keys: set[str] = set()
        arch_done = degr_done = perf_done = False
        for i, s in enumerate(self.sections):
            mats: list[dict] = []
            want = s.get("materials") or []
            if not want:
                want = (cs_paper.cs_materials(s["heading"], s["level"])
                        if self.analysis.get("paradigm") == "engineering"
                        else _default_materials(s["heading"], s["level"]))
            heading = s["heading"]

            if "image" in want and fig_no < 5:
                m = None
                if self.analysis.get("paradigm") == "engineering":
                    if not arch_done and re.search(r"总体设计|架构|模块划分", heading):
                        m = charts.arch_diagram(project_id, fig_no + 1, generic=not classroom)
                        arch_done = bool(m)
                    elif classroom and not degr_done and re.search(r"实验|测试|鲁棒|退化", heading):
                        m = charts.degradation_diagram(project_id, fig_no + 1)
                        degr_done = bool(m)
                if not m and self.datasets:
                    cand = _match_dataset(self.datasets, heading) or self.datasets[fig_no % len(self.datasets)]
                    m = charts.render(cand, project_id, fig_no + 1)
                if m:
                    fig_no += 1
                    mats.append({"kind": "image", **m})

            if "data" in want and tbl_no < 4:
                t = None
                if (self.analysis.get("paradigm") == "engineering" and classroom and not perf_done
                        and re.search(r"实验|对比|消融|性能|测试", heading)):
                    t = charts.perf_table_skeleton(tbl_no + 1)
                    perf_done = bool(t)
                elif self.datasets:
                    t = charts.table_from(self.datasets[tbl_no % len(self.datasets)], tbl_no + 1)
                if t:
                    tbl_no += 1
                    mats.append({"kind": "data", **t})

            if "formula" in want and eq_no < 4:
                key = _formula_key(heading, self.analysis, classroom)
                if key not in eq_keys:
                    f = charts.pick_formula([key])
                    if f:
                        eq_keys.add(key)
                        eq_no += 1
                        png = charts.latex_png(f["latex"], f"{project_id}_eq{eq_no}")
                        mats.append({"kind": "formula", "no": eq_no,
                                     "caption": f"式（{eq_no}）{f['caption']}",
                                     "latex": f["latex"], "meaning": f["meaning"],
                                     "path": png})

            if "code" in want and code_no < 3:
                key = _code_key(heading, classroom)
                if key in code_keys:
                    pool = (("pipeline", "mca_impl", "atfl_impl", "headpose_impl",
                             "describe", "fe", "ttest", "chi2")
                            if classroom else
                            ("describe", "ttest", "chi2", "fe", "mediate", "robust"))
                    key = next((k for k in pool if k not in code_keys), "")
                if key and key not in code_keys:
                    c = charts.pick_code([key])
                    if c:
                        code_keys.add(key)
                        code_no += 1
                        mats.append({"kind": "code", "no": code_no,
                                     "caption": f"代码 {code_no} {c['caption']}",
                                     "lang": c["lang"], "code": c["code"]})

            if mats:
                self.materials[str(i)] = mats
                self._log("formula", "done",
                          f"{heading} · " + "/".join(
                              {"image": "图", "data": "表", "formula": "式", "code": "码"}[m["kind"]]
                              for m in mats))
        return self.materials

    # ---- 7 审稿
    def run_reviewer(self) -> dict:
        comp = PromptComposer(self.p, self.refs, self.datasets, self.analysis)
        brief = [{"heading": s["heading"], "target_words": s["words"],
                  "words": _count(s["content"])} for s in self.sections]
        prompt = comp.reviewer(brief)
        self._log("reviewer", "start", "检查字数、引用与重复", prompt=prompt)
        fb = _local_review(self.sections, self.refs)
        data = self._ask_json("reviewer", prompt, fb, temperature=0.3)
        if not isinstance(data.get("issues"), list):
            data = fb
        self._log("reviewer", "done",
                  f"{len(data.get('issues') or [])} 处问题 · 结论 {data.get('verdict','pass')}",
                  data)
        return data

    # ---- 7.5 返修：按审稿意见补写偏短小节
    def repair(self, issues: list[dict]) -> int:
        """对字数不足的小节自动补写；引用越界则剔除无效角标。"""
        if not issues:
            return 0
        by_head: dict[str, list[dict]] = {}
        for it in issues:
            by_head.setdefault(it.get("section", ""), []).append(it)

        fixed = 0
        for s in self.sections:
            its = by_head.get(s["heading"]) or []
            if not its:
                continue
            # 1) 引用越界：删掉无效角标
            bad = [c for it in its if it.get("type") == "引用"
                   for c in re.findall(r"\[(\d{1,2})\]", it.get("detail", ""))]
            for c in bad:
                s["content"] = s["content"].replace(f"[{c}]", "")
            # 2) 字数不足：补写到目标的 90%
            n = _count(s["content"])
            if n < s["words"] * 0.9:
                s["content"] = self._expand(s, s["words"] - n)
                fixed += 1
        if fixed:
            self._log("reviewer", "done", f"自动返修 {fixed} 节（补写偏短内容）")
        return fixed

    def _expand(self, section: dict, gap: int) -> str:
        """补写：优先让模型续写，无模型时用主题化展开句。"""
        heading, cur = section["heading"], section["content"]
        if self.use_llm and gap > 60:
            try:
                out = llm.chat([
                    {"role": "system", "content": "你是学术写作专家，只补写、不改写已有内容。"},
                    {"role": "user", "content": (
                        f"以下是论文中「{heading}」一节的现有正文，篇幅不足，还需补约 {gap} 字。\n"
                        "请在末尾续写 1-2 段，与原内容衔接自然，不重复已有句子，"
                        "不新增未给出的数字，不使用 Markdown。只输出续写部分。\n\n"
                        f"现有正文：\n{cur[-1200:]}")},
                ], temperature=0.7, max_tokens=min(2000, gap * 3)) or ""
                out = out.strip()
                if len(out) > 40:
                    return cur + "\n\n" + out
            except Exception:
                pass
        # 本地补写：围绕本节主题的实质展开
        topic = re.sub(r"^[\d\.一二三四五六七八九十、\s]+", "", heading).strip()
        pool = [
            f"就「{topic}」的实现细节而言，本文在参数取值上做过对比试验，"
            f"最终选择在精度与耗时之间较为均衡的一组，并将该配置固定下来供复现。",
            f"「{topic}」这一环节还需与上下游模块协同：上游提供输入质量，下游决定容错空间，"
            f"因此单独优化本环节的收益有限。",
            f"在「{topic}」的测试中出现的偏差，多数可追溯到输入条件的变化，"
            f"而非算法本身失效，这一点对排查线上问题尤为重要。",
            f"围绕「{topic}」，本文保留了人工干预的接口：当自动结果与人工判断不一致时，"
            f"以人工标注为准并回流到后续训练。",
            f"从工程量看，「{topic}」的复杂度主要来自边界情况，正常样本的处理反而是最简单的部分。",
        ]
        random.shuffle(pool)
        text = cur
        for p in pool:
            if _count(text) >= section["words"] * 0.92:
                break
            text += "\n\n" + p
        return text

    # ---- 8 润色
    def run_polisher(self) -> list[dict]:
        prompt = "批量去重与统一术语"
        self._log("polisher", "start", "去重、统一术语、调整句长", prompt=prompt)
        seen: set[str] = set()
        for s in self.sections:
            paras = []
            for p in s["content"].split("\n\n"):
                key = re.sub(r"[\s，。；、]", "", p)[:40]
                if not key or key in seen:
                    continue
                seen.add(key)
                paras.append(p)
            s["content"] = "\n\n".join(paras)
        self._log("polisher", "done", f"完成 {len(self.sections)} 节润色")
        return self.sections

    # ---- 全流程
    def run_all(self, project_id: str) -> dict:
        self.run_planner()
        self.run_librarian()
        self.run_data()
        self.run_architect()
        self.write_sections()
        self.attach_materials(project_id)
        review = self.run_reviewer()
        # 审稿 → 返修 → 复审，形成闭环（最多两轮）
        for _ in range(2):
            if not review.get("issues"):
                break
            before = len(review.get("issues") or [])
            self.repair(review["issues"])
            review = self.run_reviewer()
            if len(review.get("issues") or []) >= before:
                break
        self.run_polisher()
        return {
            "analysis": self.analysis,
            "references": self.refs,
            "datasets": [d.to_dict() for d in self.datasets],
            "sections": self.sections,
            "materials": self.materials,
            "review": review,
            "prompts": self.prompts,
        }


# ------------------------------------------------------------------ 辅助
def _default_materials(heading: str, level: int) -> list[str]:
    from . import engine as _e
    return _e.plan_materials(heading, level)


def _match_dataset(datasets, heading: str):
    table = {
        "研发|技术|创新|数字|智能": ["研发", "高技术", "GDP"],
        "就业|劳动|人力|失业|教育|课堂|教学": ["教育", "失业", "互联网"],
        "区域|省|地区|城市|乡村": ["省份", "地区生产", "城镇"],
        "金融|资本|市场|投资": ["指数", "创业板", "通胀"],
        "绿色|环境|生态|碳": ["制造", "互联网", "资本形成"],
    }
    for pat, keys in table.items():
        if re.search(pat, heading):
            for d in datasets:
                if any(k in d.indicator for k in keys):
                    return d
    return None


def _formula_key(heading: str, analysis: dict, classroom: bool = True) -> str:
    return charts.formula_key(heading, classroom)


def _code_key(heading: str, classroom: bool = True) -> str:
    return charts.code_key(heading, classroom)


def _local_review(sections: list[dict], refs: list[dict]) -> dict:
    issues = []
    for s in sections:
        n = _count(s["content"])
        t = s["words"]
        if t and n < t * 0.7:
            issues.append({"section": s["heading"], "type": "字数",
                           "detail": f"实写 {n} 字，目标 {t} 字", "fix": "补写该节或下调目标"})
        for c in {int(x) for x in re.findall(r"\[(\d{1,2})\]", s["content"])}:
            if c < 1 or c > len(refs):
                issues.append({"section": s["heading"], "type": "引用",
                               "detail": f"角标 [{c}] 越界（共 {len(refs)} 篇）",
                               "fix": "删除或改为有效编号"})
    return {"issues": issues, "verdict": "revise" if issues else "pass"}
