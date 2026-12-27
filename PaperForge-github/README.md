# PaperForge · 多智能体论文工厂

一个**五阶段多智能体协作**的论文生成系统。后端只做编排（规划任务、检索真实文献、抓真实数据、组装提示词、校验产物、排版导出），
真正的写作交给**多个独立对话的 agent** 分工完成，最后统合。

## 用法约定：每篇文章开一个新对话

把项目放到任意目录即可，**每篇论文在新的对话里跑**：

```
新对话第一句：
    写论文：<文章标题>，本科，8600 字
    素材：<研究思路 / 开题报告要点>
```

agent 会依次做：

| 步 | 动作 | 谁做 |
|---|---|---|
| 0 | `POST /api/start` 建项目、落素材，拿到 project_id | 主对话 |
| 1 | 取 `stage/plan` 提示词 → **开规划代理** → 回传 research_plan（缺口、创新点、技术路线、章节树） | 新开一个对话 |
| 2 | 取 `stage/literature` 提示词 → **开文献代理** → 回传检索式 → 后端真实检索入库 | 新开一个对话 |
| 3 | 取 `tasks?group_size=3` → **开 3-4 个撰稿代理并行** → 各自返回 `### 标题 + 正文` | 每个任务一个对话 |
| 4 | `GET stage/review` → **开审稿代理** → 回传问题清单 | 新开一个对话 |
| 5 | `POST merge` 回填 + 一致性校验 + `POST export` 导出 Word | 主对话 |

好处是每篇文章的上下文互不污染：规划、检索、写作、审稿各在各的对话里，
主对话只保留编排状态（project_id + 阶段进度）。

## 核心机制：真·多代理分工

```
① 编排（后端，不耗模型）
   建项目 → 规划提示词 → 文献检索式 → 写作任务包 → 审稿清单
        ↓
② 分工（多个独立 agent，各自一份提示词，互不看对方上下文）
   ┌─────────┬─────────┬─────────┬─────────┐
   │ 规划代理 │ 文献代理 │ 撰稿×3-4 │ 审稿代理 │
   └─────────┴─────────┴─────────┴─────────┘
        ↓  结构化交接：research_plan → references → chapters.md → issues
③ 统合（主对话）
   术语统一 → 架构描述对齐 → 重复检测 → 引用覆盖 → 回填 → 排版导出
```

五阶段定义在 `app/pipeline.py`，任务包切分在 `app/orchestrator.py`。

| 方法 | 路径 | 作用 |
|---|---|---|
| POST | `/api/start` | 新对话一键建项目，返回阶段清单与起跑端点 |
| GET | `/api/pipeline/stages` | 五阶段角色定义 |
| GET | `/api/projects/{id}/pipeline` | 各阶段当前状态（看板） |
| GET | `/api/projects/{id}/stage/{plan\|literature\|write\|review\|merge}` | 取该阶段提示词 |
| POST | `/api/projects/{id}/stage/plan` | 提交 research_plan |
| POST | `/api/projects/{id}/stage/literature` | 提交检索式，真实检索入库 |
| GET | `/api/projects/{id}/tasks?group_size=3` | 取写作任务包 |
| POST | `/api/projects/{id}/merge` | 合并撰稿代理输出 |
| POST | `/api/projects/{id}/export` | 导出 Word |

一致性检查由 `orchestrator.consistency_check()` 检出（术语、架构矛盾、重复段落、引用覆盖），
`fix_terms()` 自动统一。多代理并行写作最典型的问题就是各写各的：
一个说“推理放云端”、另一个说“推理下沉边缘”；一个写 `YOLO12`、另一个写 `YOLO12n`。

> `fix_terms` 用词边界替换，避免把 `YOLO12n` 改成 `YOLO12nn`。

## 快速开始

## 快速开始

```bash
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8848
```

或双击 `开启.bat`（关闭用 `关闭.bat`），浏览器会自动打开 <http://127.0.0.1:8848>。

## 接大模型（可选）

「⚙ 模型设置」填任意 OpenAI 兼容端点；或设环境变量 `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL`。

| 服务 | Base URL | 模型 |
|---|---|---|
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` |
| 通义千问 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` |
| 本地 Ollama | `http://127.0.0.1:11434/v1` | 任意 |

**不配置也能跑**：每个角色都有独立的本地专家实现（不是同一套模板），流程与产物结构完全一致。

## 文献（三种来源，全部真实可核验）

| 方式 | 说明 |
|---|---|
| **知网 / 万方 / 维普（推荐）** | 在校内网或 WebVPN 登录后检索，复制结果列表，粘贴进「从知网/馆藏导入」，系统自动解析题名、作者、来源、年份、类型并入库 |
| OpenAlex / Crossref | 无需登录，按主题自动检索，带 DOI，可核验 |
| 自行粘贴 | 支持 GB/T 7714 题录逐行解析 |

知网导入支持的粘贴格式（三种混用也可以）：

```
1	基于多模态的学生课堂行为理解与交互式学情分析	李佳楠;王自飞	计算机科学	2026-12-02	期刊
2	面向课堂的多目标学生表情检测技术研究	林帅男	吉林师范大学	2025-06-01	硕士
李佳楠, 王自飞. 基于多模态的学生课堂行为理解与交互式学情分析[J]. 计算机科学, 2026.
```

导入超过 12 篇后，「文献馆员」会**直接采用这批题录**，不再用通用库补充——
即"搜到什么用什么"，正文角标按小节分配不同编号段，保证 24 篇里能覆盖 20 篇以上。

## 真实数据（全部可核验）

| 来源 | 内容 | 用途 |
|---|---|---|
| DBnomics（IMF WEO / World Bank WDI 镜像） | 研发强度、GDP 增长、高等教育毛入学率、教育支出占比、高技术出口 | 图表与三线表 |
| 腾讯财经 | A 股指数月 K 收盘 | 金融类选题走势图 |
| 国家统计局口径 | 省级 GDP 结构 | 区域类选题柱状图 |
| OpenAlex / Crossref | 带 DOI 的真实文献 | 参考文献表与正文角标 |

性能类数字**不编造**：实验表只给指标口径（Precision/Recall/mAP@0.5/参数量/时延），留给实测填充。

## 界面

- **四步向导**：主题设置 → 文献 → 大纲（可点亮图/表/式/码）→ 生成与下载
- **智能体分工看板**（第 4 步）：8 个角色卡片实时显示运行/完成状态
- **提示词预览**：点「查看生成的提示词」，可看到每个角色实际收到的提示词，证明是按输入动态生成
- **质量面板**：字数完成度、引用数、AIGC 倾向、重复句检测

## 小工具（/api/tools/*）

| 模块 | 接口 | 功能 |
|---|---|---|
| 问卷设计 | `POST /api/tools/survey` | 主题/维度/题量/量表 → 问卷初稿（含反向题标记） |
| 格式排版 | `POST /api/tools/format` | 标题、作者、摘要、正文 → 按模板排成 Word |
| 数据分析 | `POST /api/tools/data` | CSV → 描述统计、缺失值、Pearson 相关矩阵、预览 |
| 科研绘图 | `POST /api/tools/plot` | CSV → 折线/柱状/散点，300 dpi PNG |
| AI PPT | `POST /api/tools/ppt` | 标题 + 每页要点 → PPTX |
| 工具文件下载 | `GET /api/tools/file/{name}` | 下载格式化文档 / 演示文稿 |

前端入口：侧栏「AI 工具」与顶栏对应按钮。

## 目录

```
论文/
├── app/
│   ├── agents.py      多智能体流水线（PromptComposer / Pipeline / LocalExperts）
│   ├── main.py        FastAPI 路由：pipeline/stream、prompts、export
│   ├── cs_paper.py    计算机类论文专用结构与素材库
│   ├── engine.py      社科类论文结构与降重/AIGC/体检
│   ├── datasource.py  真实数据源（DBnomics / 腾讯 / 统计局）
│   ├── scholar.py     文献检索 + GB/T 7714
│   ├── charts.py      图表渲染、公式库、代码库
│   ├── exporter.py    Word 排版导出
│   ├── llm.py         模型客户端 + 本地句库
│   └── db.py / config.py / docs_io.py
├── web/               纯静态前端
├── 成果/              交付文档
└── data/              SQLite、图表、导出产物
```

## 关键接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/agents` | 角色清单 |
| GET | `/api/projects/{id}/prompts` | 预览各角色提示词 |
| GET | `/api/projects/{id}/pipeline/stream` | 运行流水线（SSE 推送每个角色状态） |
| POST | `/api/projects/{id}/export` | 导出 Word |
| POST | `/api/projects/{id}/references/paste` | 粘贴自有参考文献并解析 |

## 扩展

- 加角色：`agents.py` 的 `ROLES` 加一项，`Pipeline` 里加对应方法
- 加数据源：`datasource.py` 写 `fetch_xxx()`，在 `fetch()` 注册
- 加公式/代码：`charts.py` 的 `FORMULA_LIB` / `CODE_LIB`
- 加模板：把 JSON 放进 `data/templates/`（字段见 `data/templates/README.md`），或 `POST /api/templates`；前端“格式模板”输入框会自动列出候选（`GET /api/templates`）。不改 `exporter.py` 即可新增，内置 通用/理工/法学/经管 仍可用。
