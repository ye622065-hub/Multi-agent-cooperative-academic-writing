"""学科模板包识别。

- classroom  : 计算机 + 课堂/教学/学生等词 → 用 cs_paper 的课堂行为句库
- econ       : 经管实证相关词（且不属于计算机）→ 用 llm 的经管句库
- generic    : 其余一切 → generic_text 通用学术句库（不偏任何学科）
"""
from __future__ import annotations

import re

from . import cs_paper

CLASSROOM = re.compile(
    r"课堂|教学|学生|教师|课程|抬头|表情|参与度|学习行为|课堂行为|学情|教学质量|授课")
ECON = re.compile(
    r"企业|上市公司|制造业|面板|回归|中介|内生性|双重差分|DID|融资|税收|产业|市场|"
    r"劳动力|就业|消费|投资|贸易|区域经济|乡村振兴|电商|农户|政策效应|计量")


def _text(project: dict) -> str:
    return f"{project.get('title', '')} {project.get('material', '')}"


def classroom_topic(project: dict) -> bool:
    return bool(cs_paper.is_cs_topic(project.get("title", ""), project.get("material", ""))
                and CLASSROOM.search(_text(project)))


def econ_topic(project: dict) -> bool:
    return bool(ECON.search(_text(project))
                and not cs_paper.is_cs_topic(project.get("title", ""), project.get("material", "")))


def pack_of(project: dict) -> str:
    if cs_paper.is_cs_topic(project.get("title", ""), project.get("material", "")):
        return "classroom" if classroom_topic(project) else "generic"
    return "econ" if econ_topic(project) else "generic"
