"""全局配置：路径、模型提供方、学术数据源。

模型提供方支持任意 OpenAI 兼容端点（DeepSeek / 通义 / Moonshot / 本地 vLLM 皆可）。
未配置时自动降级到内置离线学术撰写引擎，功能完整可用。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
WEB_DIR = BASE_DIR / "web"
EXPORT_DIR = DATA_DIR / "exports"
CHART_DIR = DATA_DIR / "charts"
DB_PATH = DATA_DIR / "app.db"
CONFIG_PATH = DATA_DIR / "config.json"

for _d in (DATA_DIR, EXPORT_DIR, CHART_DIR):
    _d.mkdir(parents=True, exist_ok=True)

DEFAULTS = {
    # OpenAI 兼容端点，例如 https://api.deepseek.com/v1
    "llm_base_url": "",
    "llm_api_key": "",
    "llm_model": "deepseek-chat",
    "llm_timeout": 120,
    # 学术数据源
    "openalex_mailto": "",          # 填邮箱可进入 OpenAlex 快速池
    "crossref_mailto": "",
    "sources_enabled": {"openalex": True, "crossref": True, "semantic": False},
    "semantic_api_key": "",
    # 单篇参考文献默认条数
    "default_ref_count": 30,
    # 每日免费生成次数（前端展示用，服务端不强校验）
    "free_quota": 3,
}


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    if CONFIG_PATH.exists():
        try:
            cfg.update(json.loads(CONFIG_PATH.read_text("utf-8")))
        except Exception:
            pass
    # 环境变量优先级最高
    for env, key in (
        ("LLM_BASE_URL", "llm_base_url"),
        ("OPENAI_BASE_URL", "llm_base_url"),
        ("LLM_API_KEY", "llm_api_key"),
        ("OPENAI_API_KEY", "llm_api_key"),
        ("LLM_MODEL", "llm_model"),
        ("OPENALEX_MAILTO", "openalex_mailto"),
        ("CROSSREF_MAILTO", "crossref_mailto"),
    ):
        v = os.getenv(env)
        if v:
            cfg[key] = v
    return cfg


def save_config(patch: dict) -> dict:
    cfg = load_config()
    cfg.update({k: v for k, v in patch.items() if k in DEFAULTS})
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), "utf-8")
    return cfg


def llm_ready() -> bool:
    c = load_config()
    return bool(c["llm_base_url"] and c["llm_api_key"])


# 学历层次 -> 默认字数与写作深度
DEGREE_PROFILES = {
    "专科": {"words": 6000, "depth": "practical", "sections": 4},
    "本科": {"words": 10000, "depth": "standard", "sections": 5},
    "硕士": {"words": 25000, "depth": "deep", "sections": 6},
    "博士": {"words": 45000, "depth": "research", "sections": 7},
}

# 写作类型
DOC_TYPES = {
    "毕业初稿": "毕业论文",
    "开题报告": "开题报告",
    "课程文章": "课程论文",
    "文献综述": "文献综述",
    "期刊文稿": "期刊论文",
    "任务书": "任务书",
    "实践报告": "实践报告",
}
