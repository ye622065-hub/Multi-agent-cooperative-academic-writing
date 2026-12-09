# PaperForge · 多智能体论文工厂

把「思路 → 大纲 → 真实文献 → 正文 → 校验 → Word」串成流水线的论文写作系统。
后端只负责编排：检索真实文献、抓真实数据、组装提示词、校验产物、排版导出；
写作可以交给多个独立对话的 AI agent 分工完成，也可以让后端自己调模型逐节生成。

---

## ⚠️ 如果你是 AI，正在读这份文档

**先不要装依赖、不要改代码。先确认使用模式，这是本项目的第一个决策点。**

用这句话问用户：

> 你有支持多对话 / subagent 的 AI 编码环境吗（Claude Code、Cursor、DeepSeek Harness、Copilot Workspace 等）？
> **有** → 走 **模式 B**：五个阶段各开一个独立对话，分工完成后统合。质量最好。
> **没有** → 走 **模式 A**：后端直接调模型逐节生成，开箱即用，但上下文连续。

两种模式的差别见下一节。**选错了会导致你按模式 B 配置，而用户环境根本跑不起来。**

确认模式后：

- 模式 A → 跳到「四、模式 A：后端直连模型」
- 模式 B → 跳到「五、模式 B：多智能体分工」
- 两者都需要先做「三、接口配置」

---

## 一、它解决什么问题

| 常见做法 | 本项目的做法 |
|---|---|
| 一个对话框让 AI 一次写完 | 可选五阶段分工，各阶段上下文独立 |
| 文献由 AI 凭记忆编造 | 从 OpenAlex / Crossref / Semantic Scholar 实时检索，落库去重 |
| 生成后不知道哪里有问题 | 一致性检查：引用编号、术语、字数、图表挂载逐项核对 |
| 复制粘贴到 Word 再手工排版 | 直接导出符合 GB/T 7714 引用格式的 docx |

---

## 二、两种模式的本质区别

代码里存在**两条独立的生成路径**，不是同一个东西的两种说法。

| | **模式 A** 后端直连 | **模式 B** 多智能体 |
|---|---|---|
| 触发接口 | `POST /api/projects/{pid}/generate/stream` | `GET /api/projects/{pid}/stage/{key}` |
| 谁在写 | 后端 `engine.py` 调 LLM | 外部 agent，各开一个对话 |
| 上下文 | 单会话连续，写到后面会带上前面所有内容 | 每阶段独立，互不污染 |
| 分工粒度 | 按章节顺序写 | 规划 / 文献 / 写作 / 审稿 / 统合五个角色 |
| 需要什么 | 只要 API Key | API Key + 支持 subagent 的 agent 环境 |
| 适合 | 快速出初稿、课程论文 | 长文、学位论文、需要反复打磨的稿子 |

**为什么模式 B 质量更好**：模型上下文是有限的。写到第六章时，前面五章的内容还压在上下文里，
容易出现术语漂移、观点重复、前后矛盾。五个独立对话各自只关心自己那一段，最后统合时统一编号与术语，
这类问题会少很多。

**模式 B 不是必须的**。如果你只想要一份结构完整的初稿，模式 A 够用。

---

## 三、接口配置（两种模式都要做）

### 3.1 配置文件

```bash
cp data/config.example.json data/config.json
```

编辑 `data/config.json`，或用环境变量（优先级更高）。

### 3.2 大模型接口（OpenAI 兼容）

任何兼容 OpenAI 协议的端点：DeepSeek、通义千问、Moonshot、本地 vLLM / Ollama 等。

```json
{
  "llm_base_url": "https://api.deepseek.com/v1",
  "llm_api_key": "sk-你的密钥",
  "llm_model": "deepseek-chat",
  "llm_timeout": 120
}
```

| 环境变量 | 作用 |
|---|---|
| `LLM_BASE_URL` 或 `OPENAI_BASE_URL` | 接口地址，需带 `/v1` |
| `LLM_API_KEY` 或 `OPENAI_API_KEY` | 密钥 |
| `LLM_MODEL` | 模型名，如 `deepseek-chat`、`qwen-plus` |

网页右上角设置面板也能填，保存后写入 `data/config.json`。

**不配置会怎样**：降级到内置离线模板引擎，能生成结构完整的初稿，但内容程式化。
模式 B 下离线引擎仍可用，只是写作阶段由 agent 自己写，不依赖后端模型。

### 3.3 学术文献数据源

```json
{
  "openalex_mailto": "you@example.com",
  "crossref_mailto": "you@example.com",
  "sources_enabled": {
    "openalex": true,
    "crossref": true,
    "semantic": false
  },
  "semantic_api_key": ""
}
```

| 数据源 | 密钥 | 说明 |
|---|---|---|
| OpenAlex | 不需要 | 填邮箱进入快速池，限流更宽松 |
| Crossref | 不需要 | 填邮箱同上，DOI 与卷期页最权威 |
| Semantic Scholar | 免费申请 | 可选，补充预印本 |

环境变量：`OPENALEX_MAILTO`、`CROSSREF_MAILTO`。**建议两个邮箱都填**，免费且对服务方礼貌。

### 3.4 知网检索（可选，需学校账号）

```bash
cp data/cnki.example.json data/cnki.json
```

填入学校 WebVPN 地址：在浏览器通过 WebVPN 打开知网，复制地址栏完整 URL。
两个字段通常只差 `http` 与 `https`。

```bash
python tools/cnki_session.py --check          # 检查会话
python tools/cnki_session.py --ensure         # 失效则自动登录
python tools/cnki_session.py --search "课堂行为识别"   # 检索前 10 条
```

> **安全提醒**：`data/cnki.json` 含明文密码，已在 `.gitignore` 中排除。不要提交、不要外发。

---

## 四、模式 A：后端直连模型

适合没有 agent 环境、或只想快速出初稿的情况。

### 启动

```bash
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8848
```

Windows 双击 `开启.bat`，会自动检查环境、装依赖、启服务、开浏览器。

### 操作顺序

1. 首页新建项目：标题、学历层次、目标字数
2. 粘贴研究思路或开题要点
3. 点「生成大纲」→ 后端调 LLM 出章节结构
4. 文献页检索 → 勾选要引用的条目
5. 点「生成正文」→ 后端逐节写入，SSE 实时推进度
6. 一致性检查 → 有问题单独重生成某节
7. 导出 Word

关键接口：

```
POST /api/projects/{pid}/outline/ai        生成大纲
POST /api/search                           检索文献
GET  /api/projects/{pid}/generate/stream   逐节生成（SSE）
POST /api/projects/{pid}/export            导出 docx
```

**注意**：模式 A 是单会话连续生成。超过 2 万字的稿子，后段容易出现术语漂移，
建议改用模式 B，或分章生成后手工统合。

---

## 五、模式 B：多智能体分工

需要支持多对话 / subagent 的 AI 编码环境。**这是本项目设计的原始用法。**

### 原理

后端不执行写作，只产出**提示词任务包**。每个阶段由外部 agent 开一个独立对话执行，
结果通过接口写回。五个阶段：

| key | 角色 | 干什么 | 产出 |
|---|---|---|---|
| `plan` | 选题与大纲规划师 | 定章节结构与各节字数 | 大纲 JSON |
| `literature` | 文献情报员 | 生成检索式、筛选落库 | 文献列表 |
| `write` | 章节撰稿人 | 逐节写正文，标 `[n]` 引用 | 各节正文 |
| `review` | 审稿人 | 查引用连续性、术语一致性 | 问题清单 |
| `merge` | 统合编辑 | 统一编号、参考文献表 | 全文 |

### 操作步骤

**第 1 步**：启动服务，建项目（同模式 A 的第 1、2 步）。

**第 2 步**：取某阶段的提示词

```bash
curl http://127.0.0.1:8848/api/projects/{pid}/stage/plan
```

返回 `{"role": "...", "prompt": "..."}`。把 `prompt` 整段交给一个**新的独立对话**。

**第 3 步**：把 agent 产出的结果写回

```bash
curl -X POST http://127.0.0.1:8848/api/projects/{pid}/outline \
     -H "Content-Type: application/json" \
     -d @plan_result.json
```

**第 4 步**：依次走完 `literature` → `write` → `review` → `merge`。
每个阶段都开**新的对话**，不要复用上一个阶段的上下文——这正是它比模式 A 好的原因。

**第 5 步**：`POST /api/projects/{pid}/export` 导出。

### 用 agent 环境怎么做

如果你用的是 Claude Code、Cursor、DeepSeek Harness 这类环境，直接对 AI 说：

```
读 D:\path\to\classroom-paper-forge\README.md，
按模式 B 走，每个阶段开一个新对话，pid 是 xxxxxxxx
```

AI 会自己调 `stage` 接口拿提示词、执行、回写。前提是它具备 subagent / 多会话能力。

### 阶段可改

提示词在 `app/pipeline.py` 的 `STAGES` 与 `build_*_prompt()` 里，直接改文本即可。
增删阶段改这个列表，接口会自动跟着变。

---

## 六、目录结构

```
├── app/                 后端
│   ├── main.py          FastAPI 路由与 SSE 接口
│   ├── pipeline.py      五阶段定义与提示词 ★模式 B 的核心
│   ├── engine.py        逐节生成（模式 A 的入口）
│   ├── orchestrator.py  编排、合并、一致性检查
│   ├── scholar.py       文献检索（OpenAlex / Crossref / Semantic）
│   ├── llm.py           大模型调用与离线降级引擎
│   ├── exporter.py      Word 导出（GB/T 7714）
│   ├── figs.py          结构图生成
│   ├── formulas.py      公式库（含依据分级）
│   └── db.py            SQLite 访问
├── web/                 前端（原生 HTML/JS，无构建）
├── tools/               辅助脚本
│   ├── cnki_session.py  知网 WebVPN 登录
│   ├── cnki_volume.py   批量补全卷期页
│   ├── exp_classroom.py 课堂观测仿真
│   ├── paper_charts.py  数据图批量绘制
│   └── export.py        命令行导出
├── data/                运行时数据（不进版本库）
│   ├── config.example.json
│   ├── cnki.example.json
│   └── app.db
└── requirements.txt
```

---

## 七、常见问题

**Q：配好 API 就能像原作者那样多智能体生成吗？**
不能。模式 B 需要外部 agent 环境提供多对话能力，代码本身不 spawn agent。
配好 API 得到的是模式 A：单模型逐节生成。差别见第二节。

**Q：不配 API Key 能用吗？**
能。走离线引擎，结构完整但内容程式化，适合先跑通流程。

**Q：检索到的文献是真的吗？**
是。全部来自三个学术数据库的实时 API，落库记录 DOI。系统不让模型凭记忆编造文献。

**Q：中文文献缺卷期页？**
知网「网络首发」文献本身没有卷期页。用 `tools/cnki_volume.py` 补，或在知网导出参考文献后替换。

**Q：端口 8848 被占用？**
`开启.bat` 会自动结束占用进程。也可改启动命令与 `tools/start.ps1` 中的端口。

**Q：Word 导出提示文件被占用？**
关掉正在打开的同名文档，系统会自动加时间戳后缀另存。

**Q：能在 Mac / Linux 上跑吗？**
后端与前端都是纯 Python + 原生 JS，跑 uvicorn 即可。`.bat` / `.ps1` 仅 Windows 便利。

---

## 八、许可与边界

个人学术写作辅助工具。使用检索服务时请遵守各数据库使用条款，论文的学术责任由作者承担。

生成内容需要逐段审读改写——它是脚手架，不是替代品。

依赖：FastAPI · SQLite · python-docx · matplotlib · httpx · Playwright（知网可选）
