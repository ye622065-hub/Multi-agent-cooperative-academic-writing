[README-GitHub.md](https://github.com/user-attachments/files/36088388/README-GitHub.md)
# PaperForge · 多智能体论文工厂

> 把「思路 → 大纲 → 真实文献 → 正文 → 校验 → Word」串成一条流水线。
> 写作可以拆给五个独立对话分工，也可以让后端一个模型顺序写完。

![status](https://img.shields.io/badge/status-active-brightgreen)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![license](https://img.shields.io/badge/license-personal-lightgrey)

---

## ⚠️ 先选模式，再动手

本项目有**两条不同的生成路径**，不是同一个东西的两种说法。

| | **模式 A** 后端直连 | **模式 B** 多智能体 |
|---|---|---|
| 谁在写 | 后端调 LLM，逐节生成 | 外部 agent，五阶段各开一个对话 |
| 需要什么 | **只要 API Key** | API Key **+ 支持 subagent 的 agent 环境** |
| 上下文 | 单会话连续 | 每阶段独立，互不污染 |
| 适合 | 快速出初稿、课程论文 | 长文、学位论文、反复打磨的稿子 |

**如果你是 AI，正在读这份文档准备部署：先问用户这一句再动手——**

> 你有支持多对话 / subagent 的 AI 编码环境吗（Claude Code、Cursor、DeepSeek Harness 等）？
> 有 → 走模式 B，质量最好。没有 → 走模式 A，开箱即用。

**只配 API 得到的是模式 A。** 模式 B 的多对话能力由外部 agent 提供，代码本身不 spawn agent。
选错会导致按 B 配置但环境跑不起来。

详细步骤见仓库内 `README.md` 第四、五节。

---

## 为什么做这个

让 AI 一次写完一篇论文，问题往往不在文笔，而在三件事：

- **文献是编的。** 模型凭记忆写出的参考文献，DOI 和页码经常对不上，导师一查就穿帮。
- **过程是黑箱。** 给一个标题吐八千字，中间跳过了大纲、检索、校验，改无可改。
- **格式要重做。** 拿到文本还得自己塞进 Word，调字体、排图表、改引用编号。

这个项目把三件事拆开：**文献从真实数据库检索**，**写作可分阶段由不同对话完成**，**导出直接得到符合 GB/T 7714 的 docx**。

---

## 核心特性

### 📚 文献真实可查

接入 OpenAlex、Crossref、Semantic Scholar 三个学术数据库的实时 API，检索结果落库时记录 DOI、卷期页与来源。系统不让模型凭记忆编造文献。

中文文献走知网：学校开通 WebVPN 时可自动登录检索，支持会话保持与验证码人工介入。

### 🧩 五阶段可分工

| 阶段 | 接口 | 角色 | 产出 |
|---|---|---|---|
| 1 | `/stage/plan` | 选题与大纲规划师 | 章节结构、各节字数 |
| 2 | `/stage/literature` | 文献情报员 | 检索式、落库排序 |
| 3 | `/stage/write` | 章节撰稿人 | 各节正文，带 `[n]` 标注 |
| 4 | `/stage/review` | 审稿人 | 引用连续性、术语一致性 |
| 5 | `/stage/merge` | 统合编辑 | 统一编号、参考文献表 |

每个 `stage` 接口只返回提示词任务包，由外部 agent 执行后回写。提示词在 `app/pipeline.py` 里可直接改，增删阶段改同一个列表即可。

### ✅ 一致性检查

生成后自动核对：引用编号是否严格递增、术语是否前后统一、图表是否挂在对应章节、字数是否偏离目标。发现问题定位到具体章节，可单独重生成。

### 📄 直接可交的 Word

导出即用：中文字体、行距、首行缩进按模板设置，目录层级缩进正确，参考文献按 GB/T 7714 排列并支持 `[J]/[C]/[D]/[M]` 各类标识。

### 🔌 离线可用

不配置任何 API Key 也能跑通全流程——内置离线撰写引擎保证链路完整。配置外部接口后质量显著提升。

---

## 界面

<!-- 替换为你的截图 -->
| 首页 | 写作工作台 |
|---|---|
| `docs/screenshot-home.png` | `docs/screenshot-workbench.png` |

| 文献管理 | 导出的 Word |
|---|---|
| `docs/screenshot-refs.png` | `docs/screenshot-export.png` |

---

## 快速开始

```bash
git clone https://github.com/你的用户名/classroom-paper-forge.git
cd classroom-paper-forge

pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8848
```

打开 <http://127.0.0.1:8848>。Windows 可直接双击 `开启.bat`。

---

## 配置（全部可选）

```bash
cp data/config.example.json data/config.json
```

### 大模型接口

```json
{
  "llm_base_url": "https://api.deepseek.com/v1",
  "llm_api_key": "sk-你的密钥",
  "llm_model": "deepseek-chat"
}
```

支持任何 OpenAI 兼容端点：DeepSeek、通义千问、Moonshot、本地 vLLM / Ollama。
环境变量：`LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL`。

### 文献数据源

```json
{
  "openalex_mailto": "you@example.com",
  "crossref_mailto": "you@example.com",
  "sources_enabled": { "openalex": true, "crossref": true, "semantic": false }
}
```

邮箱免费填，可进入快速池、限流更宽松。Semantic Scholar 需单独申请密钥。

### 知网（可选，需学校账号）

```bash
cp data/cnki.example.json data/cnki.json
```

填入学号、密码与学校 WebVPN 地址。

> ⚠️ `data/cnki.json` 存明文密码，已在 `.gitignore` 中排除。**不要提交到仓库。**

---

## 技术栈

| 层 | 选型 | 说明 |
|---|---|---|
| 后端 | FastAPI + Uvicorn | 异步路由，SSE 流式推送 |
| 存储 | SQLite | 单文件、免部署 |
| 前端 | 原生 HTML/CSS/JS | 无构建步骤，改完刷新即生效 |
| 导出 | python-docx | 直接生成 docx |
| 绘图 | matplotlib | 结构图与数据图，中文字体已适配 |
| 检索 | httpx + Playwright | API 走 httpx，知网登录走 Playwright |

---

## 两种模式的选用建议

**用模式 A**：课程论文、开题报告、需要先出一版看看的场合。十分钟内能拿到结构完整的稿子。

**用模式 B**：学位论文、投稿论文、字数超过两万的稿子。原因是长文在单会话里容易术语漂移、
观点前后重复，五个独立对话各管一段能明显缓解。

**混用也可以**：先用模式 A 出大纲和初稿，再对不满意的章节走模式 B 单节重写。

---

## 适用与边界

**适用**：课程论文、开题报告、文献综述、期刊初稿、学位论文的框架搭建与资料整理。

**需要你知道的**：

- 生成内容需要逐段审读改写。它是脚手架，不是替代品。
- 检索到的文献是真实的，但**是否适合引用仍需你判断**——相关性排序不等于学术价值。
- 知网自动化受反爬限制，连续请求会被临时拒绝（403），脚本会提示人工介入。
- 论文的学术责任由作者承担。

---

## 常见问题

**Q：配好 API 就能像作者那样多智能体生成吗？**
不能。模式 B 需要外部 agent 环境提供多对话能力。配好 API 得到的是模式 A：单模型逐节生成。

**Q：文献会不会是假的？**
不会。全部来自三个学术数据库的 API，落库记录 DOI。系统不调用模型生成文献条目。

**Q：不用 API Key 能跑吗？**
能，走离线引擎，结构完整但内容程式化。

**Q：中文文献缺卷期页？**
知网「网络首发」文献本身没有卷期页。用 `tools/cnki_volume.py` 补，或在知网导出参考文献后替换。

**Q：能在 Mac / Linux 上跑吗？**
后端与前端都是纯 Python + 原生 JS，直接跑 uvicorn 即可。`.bat` 仅 Windows。

---

## 许可

个人学术写作辅助工具。使用检索服务时请遵守各数据库的使用条款。

依赖：FastAPI · SQLite · python-docx · matplotlib · httpx · Playwright

---

<sub>如果这个项目帮你省下了排版和查文献的时间，欢迎点个 ⭐</sub>
