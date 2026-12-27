"""PaperForge 后端 API。

端点分组：
  /api/config            模型与数据源配置
  /api/projects          项目 CRUD
  /api/search            真实文献检索（OpenAlex/Crossref）
  /api/generate/*        大纲 / 正文 / 摘要（SSE 流式）
  /api/tools/*           降重 / AIGC 检测 / 结构体检
  /api/export/*          Word 导出与下载
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import threading
from pathlib import Path

from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import agents, charts, datasource, db, docprofiles, engine, exporter, llm, orchestrator, pipeline, scholar, survey, templates, toolbox
from .config import CHART_DIR, DATA_DIR
from .config import DEGREE_PROFILES, DOC_TYPES, EXPORT_DIR, WEB_DIR, load_config, llm_ready, save_config
from .docs_io import read_any, summarize_for_prompt

app = FastAPI(title="PaperForge", version="1.0")
db.init_db()


@app.middleware("http")
async def _no_cache_static(request, call_next):
    """开发期防缓存：页面与前端脚本每次都取最新（避免改了前端还看到旧占位页）。"""
    resp = await call_next(request)
    p = request.url.path
    if p == "/" or p.endswith((".html", ".js", ".css")):
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.exception_handler(Exception)
async def _unhandled_exception(request: Request, exc: Exception):
    """未捕获异常也以 JSON 返回，前端能看到具体原因（同时打印堆栈到日志）。"""
    import traceback
    traceback.print_exc()
    return JSONResponse(status_code=500,
                        content={"detail": f"内部错误：{type(exc).__name__}: {exc}"})
UPLOAD_DIR = DATA_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)


def ok(data=None, **kw):
    return {"ok": True, "data": data, **kw}


def err(msg: str, code: int = 400):
    raise HTTPException(status_code=code, detail=msg)


# ---------------------------------------------------------------- 配置
@app.get("/api/config")
def get_config():
    cfg = load_config()
    safe = {k: v for k, v in cfg.items() if "key" not in k}
    safe["llm_ready"] = llm_ready()
    safe["llm_model"] = cfg["llm_model"]
    safe["has_key"] = bool(cfg["llm_api_key"])
    safe["degreeprofiles"] = DEGREE_PROFILES
    safe["doctypes"] = DOC_TYPES
    return ok(safe)


@app.post("/api/config")
def post_config(patch: dict = Body(...)):
    cfg = save_config(patch)
    safe = {k: v for k, v in cfg.items() if "key" not in k}
    safe["llm_ready"] = llm_ready()
    safe["has_key"] = bool(cfg.get("llm_api_key"))
    return ok(safe)


@app.get("/api/health")
def health():
    missing = []
    for mod in ("pandas", "pptx", "docx", "matplotlib"):
        try:
            __import__(mod)
        except Exception:
            missing.append(mod)
    return ok({
        "llm": llm_ready(),
        "db": db.DB_PATH.exists(),
        "fonts": bool(charts._CJK),
        "cjk_font": charts._CJK,
        "missing_deps": missing,
    })


# ---------------------------------------------------------------- 排版模板
@app.get("/api/templates")
def api_templates():
    """内置模板 + data/templates/*.json 里的用户模板。"""
    return ok(templates.list_templates())


@app.post("/api/templates")
def api_save_template(payload: dict = Body(...)):
    """保存用户模板（写 data/templates/<name>.json），不改代码即可增添格式。"""
    try:
        return ok(templates.save_template(payload))
    except ValueError as e:
        err(str(e))


@app.delete("/api/templates/{name}")
def api_delete_template(name: str):
    try:
        return ok({"deleted": templates.delete_template(name)})
    except ValueError as e:
        err(str(e))


@app.get("/api/docprofiles")
def api_docprofiles():
    """文种档案：每个文体（毕业初稿/开题报告/课程文章/……）自己的输入字段。"""
    return ok({k: {"desc": v.get("desc", ""), "fields": v.get("fields", [])}
               for k, v in docprofiles.PROFILES.items()})


# ---------------------------------------------------------------- 项目
@app.get("/api/projects/{pid}/activity")
def api_activity(pid: str, limit: int = 200):
    """代理工作流：谁在哪个阶段做了什么。前端轮询这条流即可看到进度。"""
    if not db.get_project(pid):
        err("项目不存在", 404)
    acts = db.list_activities(pid, limit)
    return ok({"count": len(acts), "items": acts,
               "hint": "agent 每完成一步都会写一条；若长时间无新增，说明该阶段没有在跑"})


@app.post("/api/projects/{pid}/activity")
def api_log_activity(pid: str, payload: dict = Body(...)):
    """供 agent 上报自己的动作，使前端可见。"""
    if not db.get_project(pid):
        err("项目不存在", 404)
    return ok(db.log_activity(
        pid,
        payload.get("stage", ""),
        payload.get("actor", ""),
        payload.get("action", ""),
        payload.get("detail", ""),
        payload.get("payload") or {},
    ))


@app.post("/api/start")
def api_start(payload: dict = Body(...)):
    """新对话一键开工：给标题（可带素材/上传文本），返回项目 ID 与五阶段起跑信息。

    典型用法（新对话第一句）：
        写论文：<标题>，本科，8000 字，素材如下：...
    本接口负责建项目、落素材、返回阶段清单与第一阶段提示词，
    后续由 agent 按 plan → literature → write → review → merge 推进。
    """
    title = (payload.get("title") or "").strip()
    if len(title) < 2:
        err("请提供论文标题")
    material = payload.get("material") or ""
    if payload.get("upload_text"):
        material = (material + "\n\n【上传文档摘录】\n" + str(payload["upload_text"])[:4000]).strip()

    p = db.create_project({
        "title": title,
        "material": material,
        "language": payload.get("language", "中文"),
        "degree": payload.get("degree", "本科"),
        "words": int(payload.get("words") or 10000),
        "want_chart": bool(payload.get("want_chart", True)),
        "doc_type": payload.get("doc_type", "毕业初稿"),
        "school_template": payload.get("school_template", "通用"),
    })
    return ok({
        "project_id": p["id"],
        "title": p["title"],
        "degree": p["degree"],
        "words": p["words"],
        "stages": pipeline.stage_list(),
        "first_step": {
            "stage": "plan",
            "hint": "把 /api/projects/{id}/stage/plan 返回的 prompt 交给规划代理，"
                    "再把它的 research_plan 提交到 /api/projects/{id}/stage/plan",
            "endpoint": f"/api/projects/{p['id']}/stage/plan",
        },
        "next": [
            f"GET  /api/projects/{p['id']}/stage/plan       取规划提示词",
            f"POST /api/projects/{p['id']}/stage/plan       提交 research_plan（生成大纲）",
            f"GET  /api/projects/{p['id']}/stage/literature 取文献检索提示词",
            f"POST /api/projects/{p['id']}/stage/literature 提交检索式（真实检索入库）",
            f"GET  /api/projects/{p['id']}/tasks?group_size=3 取写作任务包",
            f"POST /api/projects/{p['id']}/merge            合并各撰稿代理的输出",
            f"GET  /api/projects/{p['id']}/stage/review      取审稿提示词",
            f"POST /api/projects/{p['id']}/export            导出 Word",
        ],
    })


@app.get("/api/projects")
def api_projects():
    return ok(db.list_projects())


@app.post("/api/projects")
def api_create_project(payload: dict = Body(...)):
    title = (payload.get("title") or "").strip()
    if not title:
        err("文章标题不能为空")
    if len(title) < 2:
        err("标题至少 2 个字")
    p = db.create_project(payload)
    return ok(p)


@app.get("/api/projects/{pid}")
def api_project(pid: str):
    p = db.get_project(pid)
    if not p:
        err("项目不存在", 404)
    return ok({
        "project": p,
        "sections": db.list_sections(pid),
        "references": db.list_references(pid),
        "uploads": db.list_uploads(pid),
    })


@app.patch("/api/projects/{pid}")
def api_update_project(pid: str, patch: dict = Body(...)):
    if not db.get_project(pid):
        err("项目不存在", 404)
    allowed = {"title", "material", "language", "degree", "words", "want_chart",
               "school_template", "status", "outline", "meta", "doc_type"}
    p = db.update_project(pid, {k: v for k, v in patch.items() if k in allowed})
    return ok(p)


@app.delete("/api/projects/{pid}")
def api_delete_project(pid: str):
    db.delete_project(pid)
    return ok()


# ---------------------------------------------------------------- 上传
@app.post("/api/projects/{pid}/upload")
async def api_upload(pid: str, file: UploadFile = File(...)):
    if not db.get_project(pid):
        err("项目不存在", 404)
    name = file.filename or "upload.docx"
    if not re.search(r"\.(docx?|txt|md|pdf)$", name, re.I):
        err("仅支持 doc / docx / txt / md / pdf")
    safe_name = re.sub(r"[^\w.\u4e00-\u9fa5-]", "_", name)
    stored = f"{db.uid()}_{safe_name}"
    path = UPLOAD_DIR / stored
    path.write_bytes(await file.read())
    text = read_any(path)
    rec = db.add_upload(pid, name, stored, path.stat().st_size)
    rec["chars"] = len(text)
    rec["keypoints"] = engine.llm.keywords(text, 8)
    rec["excerpt"] = text[:400]
    # 自动并入素材
    proj = db.get_project(pid)
    merged = (proj.get("material") or "").strip()
    block = summarize_for_prompt(text, 2200)
    if block:
        merged = (merged + "\n\n" + f"【来自上传文件：{name}】\n" + block).strip()
        db.update_project(pid, {"material": merged[:12000]})
    return ok(rec)


@app.get("/api/uploads/{stored}")
def api_upload_get(stored: str):
    p = UPLOAD_DIR / stored
    if not p.exists():
        err("文件不存在", 404)
    return FileResponse(p, filename=stored)


# ---------------------------------------------------------------- 文献检索
@app.post("/api/search")
def api_search(payload: dict = Body(...)):
    q = (payload.get("query") or "").strip()
    if not q:
        err("请输入检索词")
    limit = int(payload.get("limit") or 20)
    lang = payload.get("lang") or None
    if lang == "both":
        lang = None
    items = scholar.search_all(q, limit=limit, lang=lang)
    return ok({"query": q, "count": len(items), "items": items,
               "sources": ["OpenAlex", "Crossref"]})


@app.post("/api/projects/{pid}/references")
def api_add_refs(pid: str, payload: dict = Body(...)):
    if not db.get_project(pid):
        err("项目不存在", 404)
    items = payload.get("items") or []
    added = []
    for it in items:
        added.append(db.add_reference(pid, {**it, "origin": it.get("origin", "search")}))
    return ok(added)


@app.post("/api/projects/{pid}/references/custom")
def api_add_custom_ref(pid: str, payload: dict = Body(...)):
    if not db.get_project(pid):
        err("项目不存在", 404)
    title = (payload.get("title") or "").strip()
    if not title:
        err("文献标题不能为空")
    ref = db.add_reference(pid, {
        "title": title,
        "authors": payload.get("authors", ""),
        "source": payload.get("source", ""),
        "year": payload.get("year", ""),
        "doi": payload.get("doi", ""),
        "url": payload.get("url", ""),
        "kind": payload.get("kind", "学术期刊"),
        "lang": payload.get("lang", "zh"),
        "origin": "custom",
    })
    return ok(ref)


@app.post("/api/projects/{pid}/references/paste")
def api_paste_refs(pid: str, payload: dict = Body(...)):
    """粘贴一整段参考文献，按行解析为条目。"""
    if not db.get_project(pid):
        err("项目不存在", 404)
    text = payload.get("text") or ""
    added = []
    for line in [l.strip() for l in text.split("\n") if l.strip()]:
        line = re.sub(r"^\[\d+\]\s*|^\d+[\.、]\s*", "", line)
        if len(line) < 8:
            continue
        year = ""
        m = re.search(r"(19|20)\d{2}", line)
        if m:
            year = m.group(0)
        kind = "学术期刊"
        if "[D]" in line:
            kind = "学位论文"
        elif "[M]" in line:
            kind = "专著"
        elif "[C]" in line:
            kind = "会议论文"
        added.append(db.add_reference(pid, {
            "title": line[:300], "authors": "", "source": "", "year": year,
            "kind": kind, "lang": "zh", "origin": "paste",
        }))
    return ok(added)


@app.post("/api/projects/{pid}/references/cnki")
def api_import_cnki(pid: str, payload: dict = Body(...)):
    """导入知网/万方/维普等检索结果页的复制文本。

    支持三种常见粘贴形态：
      1) 表格行：题名  作者  来源  时间  类型
      2) 导出题录：GB/T 7714 风格整行
      3) 逐行题名（只有题名也能入库）
    """
    if not db.get_project(pid):
        err("项目不存在", 404)
    text = (payload.get("text") or "").strip()
    if not text:
        err("请粘贴检索结果")

    def year_of(s: str) -> str:
        m = re.search(r"(19|20)\d{2}", s)
        return m.group(0) if m else ""

    def kind_of(rest: str) -> str:
        if re.search(r"硕士|博士|学位论文|\[D\]", rest):
            return "学位论文"
        if re.search(r"会议|\[C\]", rest):
            return "会议论文"
        if re.search(r"专著|图书|\[M\]", rest):
            return "专著"
        return "学术期刊"

    added = []
    for raw in [l.strip() for l in text.split("\n") if l.strip()]:
        line = raw
        # 去掉行首序号（"1\t" / "1. " / "[1] " / "1、" 等）
        stripped = re.sub(r"^\s*\[?\d{1,3}\]?\s*[\.、\)\|]?\s*", "", line, count=1)
        if len(stripped) >= 6:
            line = stripped
        line = line.strip()
        if len(line) < 6:
            continue

        title, authors, source, year, kind = "", "", "", "", "学术期刊"

        # 形态 2：GB/T 7714 题录
        m = re.match(r"^(.{6,120}?)[\.．]\s*(.{0,80}?)[\[［]([JDMCN])\]",
                     line.replace(" ", " "))
        if m and re.search(r"[\[［][JDMCN][\]］]", line):
            title = re.sub(r"^[A-Z\u4e00-\u9fa5]{2,4}\s*[,，]\s*", "", m.group(1)).strip()
            year = year_of(line)
            rest = line[m.end():]
            sm = re.match(r"^[\.．]?\s*([^,，\.。]{2,40})", rest)
            source = sm.group(1).strip() if sm else ""
            kind = {"D": "学位论文", "M": "专著", "C": "会议论文"}.get(m.group(3), "学术期刊")
        else:
            # 形态 1：制表符 / 多空格分隔
            parts = [p.strip() for p in re.split(r"\t+|\s{2,}|\s*\|\s*", line) if p.strip()]
            if len(parts) >= 3:
                title = parts[0]
                # 判断哪一段是年份
                yidx = next((i for i, p in enumerate(parts) if re.fullmatch(r"(19|20)\d{2}(-\d{2})?(-\d{2})?", p)), -1)
                if yidx > 0:
                    year = parts[yidx][:4]
                    authors = parts[1] if yidx > 1 else ""
                    source = parts[yidx - 1] if yidx - 1 > 1 else (parts[2] if len(parts) > 2 else "")
                    kind = kind_of(" ".join(parts[yidx + 1:]))
                else:
                    authors = parts[1]
                    source = parts[2] if len(parts) > 2 else ""
                    year = year_of(" ".join(parts))
            else:
                title = line

        title = re.sub(r"\s*(网络首发|在线优先|免费|OA)\s*$", "", title).strip(" .。")
        if len(title) < 6:
            continue
        if not year:
            year = year_of(line)

        added.append(db.add_reference(pid, {
            "title": title[:200],
            "authors": authors.replace(";", ", ")[:120],
            "source": source[:80],
            "year": year,
            "kind": kind,
            "lang": "zh",
            "origin": "cnki",
        }))

    if not added:
        err("未能解析出条目，请确认粘贴的是检索结果列表")
    return ok({"added": len(added), "items": added,
               "hint": "已入库并会在正文中作为引用角标使用"})


@app.patch("/api/references/{rid}")
def api_patch_ref(rid: str, patch: dict = Body(...)):
    ref = db.get_reference(rid)
    if not ref:
        err("文献不存在", 404)
    if "selected" in patch:
        db.set_reference_selected(rid, bool(patch["selected"]))
    return ok(db.get_reference(rid))


@app.delete("/api/references/{rid}")
def api_del_ref(rid: str):
    db.delete_reference(rid)
    return ok()


# ---------------------------------------------------------------- 大纲
@app.post("/api/projects/{pid}/outline")
def api_gen_outline(pid: str, payload: dict = Body(default={})):
    proj = db.get_project(pid)
    if not proj:
        err("项目不存在", 404)
    refs = db.list_references(pid, selected_only=True)
    outline = engine.gen_outline(proj, refs)
    secs = db.replace_sections(pid, outline)
    db.update_project(pid, {"outline": outline, "status": "outline"})
    return ok(secs)


@app.put("/api/projects/{pid}/outline")
def api_save_outline(pid: str, payload: dict = Body(...)):
    proj = db.get_project(pid)
    if not proj:
        err("项目不存在", 404)
    nodes = payload.get("outline") or []
    if not isinstance(nodes, list) or not nodes:
        err("大纲不能为空")
    old = {s["heading"]: s for s in db.list_sections(pid)}
    for n in nodes:
        prev = old.get(n.get("heading", ""))
        if prev:
            n["content"] = prev.get("content", "")
            n["status"] = prev.get("status", "pending")
    secs = db.replace_sections(pid, nodes)
    db.update_project(pid, {"outline": nodes})
    return ok(secs)


@app.post("/api/projects/{pid}/outline/ai")
def api_ai_outline_from_own(pid: str, payload: dict = Body(...)):
    """自定义大纲：粘贴提纲 → 模型梳理成层级结构。"""
    proj = db.get_project(pid)
    if not proj:
        err("项目不存在", 404)
    raw = (payload.get("text") or "").strip()
    if not raw:
        err("请粘贴你的提纲")
    lines = [l.strip() for l in raw.split("\n") if l.strip()]
    nodes = []
    total = int(proj.get("words") or 10000)
    l1 = [l for l in lines if not re.match(r"^[（(]?[0-9一二三四五六七八九十]", l)]
    n1 = max(1, len(l1))
    for l in lines:
        lv = 1
        if re.match(r"^[（(][一二三四五六七八九十0-9]+[)）]", l) or re.match(r"^\d+\.\d+", l):
            lv = 2
        nodes.append({"level": lv, "heading": re.sub(r"^#+\s*", "", l)[:100],
                      "words": max(200, total // max(n1, 4) // (2 if lv == 2 else 1))})
    if not nodes:
        err("未能解析出章节")
    secs = db.replace_sections(pid, nodes)
    db.update_project(pid, {"outline": nodes})
    return ok(secs)


# ---------------------------------------------------------------- 正文生成（SSE）
def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.get("/api/projects/{pid}/generate/stream")
async def api_generate_stream(pid: str, only: str = "", rewrite: int = 0):
    """逐节生成正文，SSE 推送进度。每节按语义挂载真实数据图 / 表 / 公式 / 代码。"""
    proj = db.get_project(pid)
    if not proj:
        err("项目不存在", 404)
    refs = db.list_references(pid, selected_only=True)
    secs = db.list_sections(pid)
    if not secs:
        err("请先生成大纲")

    targets = [s for s in secs if not only or s["id"] == only]
    if only and not targets:
        err("章节不存在", 404)

    want = bool(proj.get("want_chart", 1))
    is_cs = engine.cs_paper.is_cs_topic(proj.get("title", ""), proj.get("material", ""))

    async def gen():
        yield _sse("start", {"total": len(targets), "llm": llm_ready()})

        # ---- 生成前抓真实数据（联网，失败不阻塞正文）
        datasets = []
        if want:
            yield _sse("stage", {"msg": "正在抓取真实统计数据…"})
            try:
                datasets = await asyncio.to_thread(
                    datasource.fetch_all, proj.get("title", ""), proj.get("material", ""), 4
                )
            except Exception:
                datasets = []
            yield _sse("stage", {"msg": f"已获取 {len(datasets)} 组真实数据：" +
                                          "、".join(d.source for d in datasets)})

        prev_summary = (proj.get("meta") or {}).get("summary", "")
        all_secs = secs
        used_sent: set[str] = set()
        if only:
            for s in all_secs:
                if s.get("content"):
                    for sent in re.split(r"(?<=[。！？])\s*", s["content"]):
                        if sent.strip():
                            used_sent.add(sent.strip())

        # 材料编号：全文连续；全文重生成时清空
        meta0 = db.get_project(pid).get("meta") or {}
        if not only:
            meta0["charts"] = {}
            meta0["tables"] = {}
            meta0["formulas"] = {}
            meta0["codes"] = {}
            meta0["datasets"] = [d.to_dict() for d in datasets]
            db.update_project(pid, {"meta": meta0})
        fig_no = max([int(v.get("no", 0)) for v in (meta0.get("charts") or {}).values()] + [0])
        tbl_no = max([int(v.get("no", 0)) for v in (meta0.get("tables") or {}).values()] + [0])
        eq_no = max([int(v.get("no", 0)) for v in (meta0.get("formulas") or {}).values()] + [0])
        code_no = max([int(v.get("no", 0)) for v in (meta0.get("codes") or {}).values()] + [0])
        fig_budget, tbl_budget = 5, 4
        eq_budget = 4 if is_cs else 4
        code_budget = 3
        eq_keys: set[str] = set()      # 同一公式不重复插入
        code_keys: set[str] = set()    # 同一段代码不重复插入

        for i, s in enumerate(targets):
            children = []
            if s["level"] == 1:
                try:
                    j = all_secs.index(s) + 1
                except ValueError:
                    j = 0
                while j < len(all_secs) and all_secs[j]["level"] == 2:
                    children.append(all_secs[j]["heading"])
                    j += 1

            yield _sse("section_start", {"id": s["id"], "heading": s["heading"], "idx": i})
            text = await asyncio.to_thread(
                engine.gen_section, proj, refs, s["heading"], s["target_words"],
                prev_summary, s["level"], children or None, used_sent, datasets,
            )
            if rewrite:
                text = await asyncio.to_thread(engine.rewrite_text, text, 0.7, "降重")
            db.update_section(s["id"], {"content": text, "status": "done"})

            # ---- 材料挂载
            mats = []
            if want and datasets:
                want_types = s.get("materials") or engine.plan_materials(s["heading"], s["level"])

                # 图：CS 类优先专用示意图，其余按数据语义匹配
                if ("image" in want_types or not want_types) and fig_budget > 0:
                    cand_meta = None
                    if is_cs:
                        h = s["heading"]
                        if re.search(r"总体设计|架构|系统设计|模块划分", h):
                            cand_meta = charts.arch_diagram(pid, fig_no + 1)
                        elif re.search(r"实验|测试|鲁棒|退化", h):
                            cand_meta = charts.degradation_diagram(pid, fig_no + 1)
                    if not cand_meta and datasets:
                        cand = _match_dataset(datasets, s["heading"]) or datasets[fig_no % len(datasets)]
                        cand_meta = charts.render(cand, pid, fig_no + 1)
                    if cand_meta:
                        fig_no += 1
                        fig_budget -= 1
                        mats.append({"kind": "image", **cand_meta})

                # 表：CS 类实验章给性能对比表骨架；其余用真实统计数据
                if ("data" in want_types or not want_types) and tbl_budget > 0:
                    tmeta = None
                    if is_cs and re.search(r"实验|对比|消融|性能|测试", s["heading"]):
                        tmeta = charts.perf_table_skeleton(tbl_no + 1)
                    elif datasets:
                        cand = datasets[tbl_no % len(datasets)]
                        tmeta = charts.table_from(cand, tbl_no + 1)
                    if tmeta:
                        tbl_no += 1
                        tbl_budget -= 1
                        mats.append({"kind": "data", **tmeta})

                # 公式：同一公式只出现一次，全文不超过 4 个
                if "formula" in want_types and eq_budget > 0:
                    key = _formula_key(s["heading"])
                    if key not in eq_keys:
                        f = charts.pick_formula([key])
                        if f:
                            eq_keys.add(key)
                            eq_no += 1
                            eq_budget -= 1
                            png = charts.latex_png(f["latex"], f"{pid}_eq{eq_no}")
                            mats.append({"kind": "formula", "no": eq_no,
                                         "caption": f"式（{eq_no}）{f['caption']}",
                                         "latex": f["latex"], "meaning": f["meaning"],
                                         "path": png})

                # 代码：同一段代码只出现一次，全文不超过 3 段
                if "code" in want_types and code_budget > 0:
                    key = _code_key(s["heading"])
                    if key in code_keys:
                        # 已用过则找一段尚未使用的
                        key = next((k for k in ("pipeline", "mca_impl", "atfl_impl",
                                                "headpose_impl", "describe", "fe")
                                    if k not in code_keys), "")
                    if key and key not in code_keys:
                        c = charts.pick_code([key])
                        if c:
                            code_keys.add(key)
                            code_no += 1
                            code_budget -= 1
                            mats.append({"kind": "code", "no": code_no,
                                         "caption": f"代码 {code_no} {c['caption']}",
                                         "lang": c["lang"], "code": c["code"]})

            meta = db.get_project(pid).get("meta") or {}
            for m in mats:
                bucket = {"image": "charts", "data": "tables",
                          "formula": "formulas", "code": "codes"}[m["kind"]]
                meta.setdefault(bucket, {})[f"{i}_{m.get('no', 0)}"] = m
            if mats:
                db.update_project(pid, {"meta": meta})

            prev_summary = text[:200]
            yield _sse("section_done", {
                "id": s["id"], "heading": s["heading"],
                "words": llm.cn_len(text), "content": text,
                "materials": mats,
                "chart": next((m for m in mats if m["kind"] == "image"), None),
                "table": next((m for m in mats if m["kind"] == "data"), None),
                "progress": round((i + 1) / len(targets) * 100),
            })
            await asyncio.sleep(0)

        # 摘要
        body = "\n".join(x.get("content", "") for x in db.list_sections(pid))
        abstract = await asyncio.to_thread(engine.gen_abstract, proj, refs, body, datasets)
        meta = db.get_project(pid).get("meta") or {}
        meta["abstract"] = abstract
        db.update_project(pid, {"meta": meta, "status": "written", "outline": db.list_sections(pid)})
        yield _sse("abstract", abstract)
        yield _sse("done", {"ok": True, "datasets": [d.to_dict() for d in datasets]})

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---- 材料与语义匹配
_MATCH = {
    "研发|技术|创新|数字|智能": ["研发", "高技术", "GDP"],
    "就业|劳动|人力|失业": ["失业", "教育", "高等"],
    "区域|省|地区|城市|乡村": ["省份", "地区生产", "城镇"],
    "金融|资本|市场|投资": ["指数", "创业板", "通胀", "债务"],
    "绿色|环境|生态|碳": ["制造", "互联网", "资本形成"],
}


def _match_dataset(datasets, heading: str):
    for pat, keys in _MATCH.items():
        if re.search(pat, heading):
            for d in datasets:
                if any(k in d.indicator for k in keys):
                    return d
    return None


def _formula_key(heading: str) -> str:
    if re.search(r"姿态|抬头", heading):
        return "headpose"
    if re.search(r"表情|损失|识别模型|训练", heading):
        return "atfl"
    if re.search(r"注意力|MCA|A2C2f|增强", heading, re.I):
        return "mca"
    if re.search(r"跟踪|关联|ID", heading):
        return "iou"
    if re.search(r"问卷|量表|信度|Cronbach", heading, re.I):
        return "cronbach"
    if re.search(r"诊断|灵敏度|特异度|检出|患病", heading):
        return "sens_spec"
    if re.search(r"比值比|风险比|logit|odds", heading, re.I):
        return "odds_ratio"
    if re.search(r"种群|生态|增长模型|细菌|细胞|病毒", heading):
        return "logistic_growth"
    if re.search(r"生产函数|柯布", heading):
        return "cobb_douglas"
    if re.search(r"稀释|溶液|浓度|摩尔", heading):
        return "dilution"
    if re.search(r"牛顿|力学|加速度|受力", heading):
        return "newton_second"
    if re.search(r"均值|标准差|描述统计|离散|分布", heading):
        return "mean_std"
    if re.search(r"相关", heading):
        return "corr"
    if re.search(r"回归|效应|实证", heading):
        return "baseline"
    if re.search(r"中介|机制", heading):
        return "mediation"
    if re.search(r"双重差分|政策|did", heading, re.I):
        return "did"
    if re.search(r"评估|融合|指标|权重|质量", heading):
        return "quality"
    if re.search(r"指数|测度", heading):
        return "index"
    return "mean_std"


def _code_key(heading: str) -> str:
    if re.search(r"姿态|抬头", heading):
        return "headpose_impl"
    if re.search(r"表情|识别模型|训练", heading):
        return "atfl_impl"
    if re.search(r"注意力|MCA|增强", heading, re.I):
        return "mca_impl"
    if re.search(r"采集|预处理|数据|系统|实现|部署", heading):
        return "pipeline"
    if re.search(r"列联|卡方|交叉表", heading):
        return "chi2"
    if re.search(r"检验|显著|差异", heading):
        return "ttest"
    if re.search(r"描述|统计|样本|均值|相关", heading):
        return "describe"
    if re.search(r"中介|机制", heading):
        return "mediate"
    if re.search(r"稳健", heading):
        return "robust"
    if re.search(r"回归", heading):
        return "fe"
    return "describe"


@app.post("/api/sections/{sid}/regenerate")
def api_regen_section(sid: str, payload: dict = Body(default={})):
    secs = [s for s in db.list_sections(payload.get("project_id", ""))] if payload.get("project_id") else []
    pid = payload.get("project_id")
    if not pid:
        # 反查
        with db.db() as c:
            row = c.execute("SELECT project_id FROM sections WHERE id=?", (sid,)).fetchone()
        if not row:
            err("章节不存在", 404)
        pid = row[0]
    proj = db.get_project(pid)
    refs = db.list_references(pid, selected_only=True)
    with db.db() as c:
        row = c.execute("SELECT * FROM sections WHERE id=?", (sid,)).fetchone()
    if not row:
        err("章节不存在", 404)
    s = dict(row)
    text = engine.gen_section(proj, refs, s["heading"], s["target_words"],
                              payload.get("prev_summary", ""), s["level"])
    if payload.get("rewrite"):
        text = engine.rewrite_text(text, 0.65, "降重")
    db.update_section(sid, {"content": text, "status": "done"})
    return ok({"id": sid, "content": text, "words": llm.cn_len(text)})


@app.patch("/api/sections/{sid}")
def api_patch_section(sid: str, patch: dict = Body(...)):
    allowed = {"content", "heading", "target_words", "status", "level"}
    db.update_section(sid, {k: v for k, v in patch.items() if k in allowed})
    with db.db() as c:
        row = c.execute("SELECT * FROM sections WHERE id=?", (sid,)).fetchone()
    return ok(dict(row) if row else None)


# ---------------------------------------------------------------- 工具：降重/AIGC/体检
@app.post("/api/tools/rewrite")
def api_rewrite(payload: dict = Body(...)):
    text = payload.get("text") or ""
    if len(text.strip()) < 20:
        err("文本太短")
    strength = float(payload.get("strength") or 0.6)
    mode = payload.get("mode") or "降重"
    out = engine.rewrite_text(text, strength, mode)
    return ok({"text": out, "before": llm.cn_len(text), "after": llm.cn_len(out),
               "similarity": _similarity(text, out)})


def _similarity(a: str, b: str) -> float:
    """粗估重合度：以 6 字滑窗比较。"""
    def grams(s):
        s = re.sub(r"\s+", "", s)
        return {s[i:i + 6] for i in range(0, max(0, len(s) - 5))}
    ga, gb = grams(a), grams(b)
    if not ga:
        return 0.0
    return round(len(ga & gb) / len(ga) * 100, 1)


@app.post("/api/tools/aigc")
def api_aigc(payload: dict = Body(...)):
    text = payload.get("text") or ""
    if len(text.strip()) < 40:
        err("检测文本至少 40 字")
    return ok(engine.aigc_score(text))


@app.post("/api/tools/survey")
def api_survey(payload: dict = Body(...)):
    """问卷设计：按主题生成问卷初稿（维度、Likert 题目、人口学变量、计分说明）。"""
    topic = (payload.get("topic") or "").strip()
    if not topic:
        err("请填写研究主题")
    dims = payload.get("dimensions") or []
    if isinstance(dims, str):
        dims = [x.strip() for x in re.split(r"[,，、;；\n]", dims) if x.strip()]
    try:
        out = survey.build_survey(topic, dims, payload.get("items") or 20,
                                  payload.get("scale") or 5)
    except ValueError as e:
        err(str(e))
    return ok(out)


@app.post("/api/tools/format")
def api_tool_format(payload: dict = Body(...)):
    """格式排版：标题/作者/摘要/正文 → 按模板排成 Word。"""
    title = (payload.get("title") or "").strip() or "未命名文档"
    body = payload.get("body") or ""
    abstract = payload.get("abstract") or ""
    if not (body.strip() or abstract.strip()):
        err("请填写正文或摘要")
    try:
        res = toolbox.format_docx(
            title, body, payload.get("template") or "通用",
            payload.get("authors") or "", payload.get("affiliation") or "",
            abstract, payload.get("keywords") or "")
    except Exception as e:
        err(f"排版失败：{e}")
    return ok(res)


@app.post("/api/tools/data")
def api_tool_data(payload: dict = Body(...)):
    """数据分析：CSV → 描述统计 + 缺失值 + 相关矩阵 + 预览。"""
    try:
        res = toolbox.analyze_csv(payload.get("csv") or "")
    except Exception as e:
        err(f"解析失败：{e}")
    return ok(res)


@app.post("/api/tools/plot")
def api_tool_plot(payload: dict = Body(...)):
    """科研绘图：CSV → 折线/柱状/散点 300 dpi。"""
    try:
        res = toolbox.plot_csv(
            payload.get("csv") or "", payload.get("x") or "",
            payload.get("ys") or payload.get("y") or [],
            payload.get("kind") or "line", payload.get("title") or "",
            payload.get("xlabel") or "", payload.get("ylabel") or "")
    except Exception as e:
        err(f"绘图失败：{e}")
    return ok(res)


@app.post("/api/tools/ppt")
def api_tool_ppt(payload: dict = Body(...)):
    """AI PPT：标题 + 每页要点 → pptx。"""
    title = (payload.get("title") or "").strip()
    if not title:
        err("请填写标题")
    try:
        res = toolbox.make_pptx(title, payload.get("slides") or "",
                                payload.get("subtitle") or "")
    except Exception as e:
        err(f"生成失败：{e}")
    return ok(res)


@app.get("/api/tools/file/{name}")
def api_tool_file(name: str):
    base = (DATA_DIR / "tool_out").resolve()
    p = (base / name).resolve()
    if base not in p.parents or not p.exists():
        err("文件不存在", 404)
    return FileResponse(str(p), filename=name)


@app.get("/api/projects/{pid}/report")
def api_report(pid: str):
    proj = db.get_project(pid)
    if not proj:
        err("项目不存在", 404)
    secs = db.list_sections(pid)
    refs = db.list_references(pid, selected_only=True)
    rep = engine.structure_report(proj, secs, refs)
    body = "\n".join(s.get("content", "") for s in secs)
    rep["similarity_risk"] = "低" if rep["aigc"]["score"] < 40 else ("中" if rep["aigc"]["score"] < 65 else "高")
    rep["diversity"] = round(len(set(body)) / max(1, len(body)) * 100, 1) if body else 0
    return ok(rep)


@app.post("/api/projects/{pid}/rewrite-all")
def api_rewrite_all(pid: str, payload: dict = Body(default={})):
    proj = db.get_project(pid)
    if not proj:
        err("项目不存在", 404)
    strength = float(payload.get("strength") or 0.6)
    done = 0
    for s in db.list_sections(pid):
        if not s.get("content"):
            continue
        new = engine.rewrite_text(s["content"], strength, "降重")
        db.update_section(s["id"], {"content": new})
        done += 1
    return ok({"sections": done})


# ---------------------------------------------------------------- 导出
@app.post("/api/projects/{pid}/export")
def api_export(pid: str, payload: dict = Body(default={})):
    proj = db.get_project(pid)
    if not proj:
        err("项目不存在", 404)
    secs = db.list_sections(pid)
    if not any(s.get("content") for s in secs):
        err("正文尚未生成")
    refs = db.list_references(pid, selected_only=True)
    meta = proj.get("meta") or {}
    abstract = meta.get("abstract") or llm.offline_abstract(proj.get("title", ""),
                                                            "".join(s.get("content", "") for s in secs))
    charts_map = meta.get("charts") or {}
    tables_map = meta.get("tables") or {}
    if payload.get("school_template"):
        db.update_project(pid, {"school_template": payload["school_template"]})
        proj = db.get_project(pid)
    path = exporter.build_docx(
        proj, secs, refs, abstract,
        charts_map, tables_map,
        formulas=meta.get("formulas") or {},
        codes=meta.get("codes") or {},
        datasets=meta.get("datasets") or [],
    )
    size = Path(path).stat().st_size
    n_fig = len(meta.get("charts") or {})
    n_tbl = len(meta.get("tables") or {})
    n_eq = len(meta.get("formulas") or {})
    n_code = len(meta.get("codes") or {})
    return ok({"path": path, "filename": f"{proj.get('title','论文')}.docx",
               "download": f"/api/export/download/{pid}", "size": size,
               "words": sum(llm.cn_len(s.get('content','')) for s in secs),
               "refs": len(refs), "figures": n_fig, "tables": n_tbl,
               "formulas": n_eq, "codes": n_code})


@app.get("/api/export/download/{pid}")
def api_download(pid: str):
    proj = db.get_project(pid)
    if not proj:
        err("项目不存在", 404)
    p = EXPORT_DIR / f"{pid}.docx"
    if not p.exists():
        err("请先导出", 404)
    fn = re.sub(r'[\\/:*?"<>|]', "_", proj.get("title", "论文"))[:60] + ".docx"
    return FileResponse(str(p), filename=fn,
                        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@app.get("/api/charts/{name}")
def api_chart(name: str):
    p = CHART_DIR / name
    if not p.exists():
        err("图表不存在", 404)
    return FileResponse(str(p))


@app.get("/api/projects/{pid}/tasks")
def api_tasks(pid: str, group_size: int = 3):
    """导出子代理任务包：每个包可交给一个独立 agent 并行写作。"""
    if not db.get_project(pid):
        err("项目不存在", 404)
    try:
        tasks = orchestrator.build_tasks(pid, max(1, min(group_size, 6)))
    except ValueError as e:
        err(str(e))
    return ok({"count": len(tasks), "tasks": tasks,
               "usage": "把每个 task.prompt 交给一个独立 agent 并行写作，"
                        "再把这些 agent 的输出提交到 /merge"})


@app.post("/api/projects/{pid}/merge")
def api_merge(pid: str, payload: dict = Body(...)):
    """合并各子代理返回的 markdown（或纯文本），按 ### 标题回填章节。"""
    if not db.get_project(pid):
        err("项目不存在", 404)
    results = payload.get("results")
    if isinstance(results, str):
        results = [results]
    if not isinstance(results, list) or not results:
        err("请提供 results（代理输出的 markdown 列表）")
    report = orchestrator.merge_results(pid, [str(r) for r in results])
    return ok(report)


# ---------------------------------------------------------------- 五阶段流水线
@app.get("/api/pipeline/stages")
def api_stages():
    """流水线阶段定义：规划 → 文献 → 写作 → 审稿 → 统合。"""
    return ok(pipeline.stage_list())


@app.get("/api/projects/{pid}/pipeline")
def api_pipeline_manifest(pid: str):
    """各阶段当前状态，供前端看板渲染。"""
    if not db.get_project(pid):
        err("项目不存在", 404)
    return ok(pipeline.pipeline_manifest(pid))


@app.get("/api/projects/{pid}/stage/{key}")
def api_stage_prompt(pid: str, key: str):
    """取某阶段的提示词与任务包，交给一个独立 agent 执行。"""
    if not db.get_project(pid):
        err("项目不存在", 404)
    try:
        if key == "plan":
            return ok(pipeline.build_plan_prompt(pid))
        if key == "literature":
            return ok(pipeline.build_literature_prompt(pid))
        if key == "write":
            return ok(pipeline.build_write_prompt(pid))
        if key == "review":
            return ok(pipeline.build_review_prompt(pid))
        if key == "merge":
            return ok(pipeline.build_merge_prompt(pid))
    except ValueError as e:
        err(str(e))
    err("未知阶段", 404)


@app.post("/api/projects/{pid}/stage/plan")
def api_apply_plan(pid: str, payload: dict = Body(...)):
    """接收规划代理的 research_plan，写入大纲。"""
    if not db.get_project(pid):
        err("项目不存在", 404)
    try:
        return ok(pipeline.apply_plan(pid, payload))
    except ValueError as e:
        err(str(e))


@app.post("/api/projects/{pid}/stage/literature")
def api_apply_literature(pid: str, payload: dict = Body(...)):
    """接收文献代理的检索式，真实检索并入库。"""
    if not db.get_project(pid):
        err("项目不存在", 404)
    queries = payload.get("queries") or []
    if not isinstance(queries, list) or not queries:
        err("请提供 queries 数组")
    res = pipeline.run_literature_search(pid, queries, int(payload.get("limit") or 30))
    return ok(res)


# ---------------------------------------------------------------- 多智能体流水线
@app.get("/api/agents")
def api_agents():
    """返回角色清单，前端据此渲染分工看板。"""
    return ok([{"key": r.key, "name": r.name, "duty": r.duty, "emoji": r.emoji}
               for r in agents.ROLES])


@app.get("/api/projects/{pid}/prompts")
def api_prompts(pid: str):
    """预览各角色的提示词：证明提示词是按项目输入动态生成的。"""
    proj = db.get_project(pid)
    if not proj:
        err("项目不存在", 404)
    refs = db.list_references(pid, selected_only=True)
    comp = agents.PromptComposer(proj, refs)
    sample = db.list_sections(pid)
    heading = sample[1]["heading"] if len(sample) > 1 else (sample[0]["heading"] if sample else "一、绪论")
    m = (proj.get("meta") or {})
    datasets = []
    for d in (m.get("datasets") or []):
        try:
            datasets.append(datasource.DataSet(
                ok=True, source=d["source"], indicator=d["indicator"], unit=d.get("unit", ""),
                x=d.get("x", []), table_header=d.get("table_header", []),
                table_rows=d.get("table_rows", []), note=d.get("note", "")))
        except Exception:
            continue
    comp2 = agents.PromptComposer(proj, refs, datasets, m.get("analysis") or {})
    return ok({
        "planner": comp.planner(),
        "architect": comp2.architect(),
        "librarian": comp.librarian(),
        "writer_example": comp2.writer(heading, 500, "示例意图", ""),
        "formula_example": comp2.formula_editor(heading),
        "note": "以上提示词均由当前项目的标题、素材、学历、字数与文献实时拼装，改输入即变。",
    })


@app.get("/api/projects/{pid}/pipeline/stream")
async def api_pipeline(pid: str, only: str = ""):
    """多智能体流水线：选题分析 → 文献 → 数据 → 大纲 → 逐节写作 → 材料 → 审稿 → 润色。"""
    proj = db.get_project(pid)
    if not proj:
        err("项目不存在", 404)
    refs = db.list_references(pid, selected_only=True)

    async def gen():
        queue: asyncio.Queue = asyncio.Queue()

        def emit(ev: agents.StageEvent):
            queue.put_nowait(ev)

        def run():
            pipe = agents.Pipeline(proj, refs, emit)
            try:
                res = pipe.run_all(pid)
                # 文献馆员新检索到的条目落库，保证与参考文献表一致
                existing = {re.sub(r"\W", "", r.get("title", ""))[:60]
                            for r in db.list_references(pid)}
                for it in res["references"]:
                    k = re.sub(r"\W", "", it.get("title", ""))[:60]
                    if k and k not in existing:
                        existing.add(k)
                        db.add_reference(pid, {**it, "origin": it.get("origin", "agent")})
                # 写库
                db.replace_sections(pid, [
                    {"level": s["level"], "heading": s["heading"],
                     "words": s["words"], "materials": s.get("materials") or [],
                     "content": s["content"], "status": "done"}
                    for s in res["sections"]])
                # 重新对齐材料到落库后的节序号
                meta = db.get_project(pid).get("meta") or {}
                charts_map, tables_map = {}, {}
                for idx_s, mats in res["materials"].items():
                    for m in mats:
                        if m["kind"] == "image":
                            charts_map[f"{idx_s}_{m.get('no',0)}"] = m
                        elif m["kind"] == "data":
                            tables_map[f"{idx_s}_{m.get('no',0)}"] = m
                meta["charts"] = charts_map
                meta["tables"] = tables_map
                meta["formulas"] = {f"{i}_{m.get('no',0)}": m
                                    for i, ms in res["materials"].items()
                                    for m in ms if m["kind"] == "formula"}
                meta["codes"] = {f"{i}_{m.get('no',0)}": m
                                 for i, ms in res["materials"].items()
                                 for m in ms if m["kind"] == "code"}
                meta["datasets"] = res["datasets"]
                meta["analysis"] = res["analysis"]
                meta["review"] = res["review"]
                meta["prompts"] = res["prompts"]
                # 摘要
                body = "\n".join(s["content"] for s in res["sections"])
                ds_objs = []
                for d in res["datasets"]:
                    try:
                        ds_objs.append(datasource.DataSet(ok=True, **{
                            k: d.get(k, "" if k != "x" else []) for k in
                            ("source", "indicator", "unit", "x", "table_header",
                             "table_rows", "note")}))
                    except Exception:
                        continue
                abstract = engine.gen_abstract(proj, pipe.refs, body, ds_objs)
                meta["abstract"] = abstract
                db.update_project(pid, {"meta": meta, "status": "written"})
                queue.put_nowait(("__done__", {
                    "words": sum(agents._count(s["content"]) for s in res["sections"]),
                    "refs": len(pipe.refs),
                    "figures": len(charts_map), "tables": len(tables_map),
                    "formulas": len(meta["formulas"]), "codes": len(meta["codes"]),
                    "abstract": abstract,
                }))
            except Exception as e:
                queue.put_nowait(("__error__", {"message": str(e)}))

        task = asyncio.get_event_loop().run_in_executor(None, run)
        yield _sse("start", {"llm": llm_ready(),
                             "roles": [r.key for r in agents.ROLES]})
        while True:
            item = await queue.get()
            if isinstance(item, tuple):
                kind, payload = item
                if kind == "__done__":
                    yield _sse("pipeline_done", payload)
                    break
                if kind == "__error__":
                    yield _sse("pipeline_error", payload)
                    break
            else:
                yield _sse("stage", {
                    "role": item.role, "status": item.status,
                    "message": item.message, "payload": item.payload,
                    "prompt": item.prompt[:1500],
                })
        await task

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------------------------------------------------------------- 静态前端
if WEB_DIR.exists():
    app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
