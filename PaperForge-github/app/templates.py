"""可插拔排版模板。

- 内置 4 个“学校/学科”默认模板（通用/理工/法学/经管）
- 用户模板：放到 data/templates/*.json，按文件名或 JSON 里的 name 注册
- 不改代码即可新增模板；exporter 通过 get_template() 取模板

模板 JSON 目前识别 exporter 用到的字段：
    name, description, title_font, body_font, size, line, indent
其余字段（如期刊投稿相关的阈值、是否三线表、图 DPI 等）会原样保留，
供后续投稿自检/导出模块按字段读取。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .config import DATA_DIR

TEMPLATE_DIR = DATA_DIR / "templates"

BUILTIN_TEMPLATES: dict[str, dict] = {
    "通用": {"name": "通用", "title_font": "黑体", "body_font": "宋体",
             "size": 12, "line": 1.5, "indent": 2, "builtin": True,
             "description": "学位论文通用格式"},
    "法学": {"name": "法学", "title_font": "黑体", "body_font": "仿宋",
             "size": 12, "line": 1.5, "indent": 2, "builtin": True,
             "description": "法学类学位论文"},
    "理工": {"name": "理工", "title_font": "黑体", "body_font": "宋体",
             "size": 12, "line": 1.5, "indent": 2, "builtin": True,
             "description": "理工类学位论文"},
    "经管": {"name": "经管", "title_font": "黑体", "body_font": "宋体",
             "size": 12, "line": 1.5, "indent": 2, "builtin": True,
             "description": "经管类学位论文"},
}

_SAFE_NAME = re.compile(r"^[\w\u4e00-\u9fff()（）\- ]{1,40}$")


def _user_files():
    if not TEMPLATE_DIR.exists():
        return []
    return sorted(TEMPLATE_DIR.glob("*.json"))


def _read(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text("utf-8"))
        if not isinstance(data, dict):
            return None
        data.setdefault("name", path.stem)
        data["builtin"] = False
        data.setdefault("description", "")
        return data
    except Exception:
        return None


def load_templates() -> dict:
    """内置 + data/templates/*.json，同名时用户模板覆盖内置。"""
    out = {k: dict(v) for k, v in BUILTIN_TEMPLATES.items()}
    for p in _user_files():
        t = _read(p)
        if t:
            out[t["name"]] = t
    return out


def get_template(name: str | None) -> dict:
    name = (name or "通用").strip()
    tpls = load_templates()
    if name in tpls:
        return tpls[name]
    # 兼容“模糊输入”：按包含匹配
    for k, v in tpls.items():
        if name and (name in k or k in name):
            return v
    return tpls["通用"]


def list_templates() -> list[dict]:
    tpls = load_templates()
    return [
        {"name": k, "description": v.get("description", ""),
         "builtin": bool(v.get("builtin"))}
        for k, v in tpls.items()
    ]


def save_template(payload: dict) -> dict:
    """保存用户模板到 data/templates/<name>.json。"""
    name = str(payload.get("name") or "").strip()
    if not _SAFE_NAME.match(name):
        raise ValueError("模板名不合法（1~40字，仅字母数字汉字括号空格连字符）")
    if name in BUILTIN_TEMPLATES:
        raise ValueError("不能覆盖内置模板，请换一个名字")
    TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
    data = dict(payload)
    data["name"] = name
    data.pop("builtin", None)
    (TEMPLATE_DIR / f"{name}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    return data


def delete_template(name: str) -> bool:
    if name in BUILTIN_TEMPLATES:
        raise ValueError("内置模板不能删除")
    p = TEMPLATE_DIR / f"{name}.json"
    if p.exists():
        p.unlink()
        return True
    return False
