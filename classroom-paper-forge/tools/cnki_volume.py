# -*- coding: utf-8 -*-
"""从知网逐篇检索，抓取期刊论文的卷、期、页码。

知网列表页只显示"发表时间"，卷期页需进入详情页或以「引用」功能获取。
本脚本走检索 → 点开详情 → 抓"期刊"栏。
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent.parent
CFG = json.loads((BASE / "data" / "cnki.json").read_text("utf-8"))

TARGETS = [
    ("基于改进YOLOv8的学生学习行为识别与课堂参与度研究", "智能计算机与应用"),
    ("基于知识蒸馏的课堂行为识别模型优化方法研究", "现代信息科技"),
    ("基于多模态大模型的学生课堂行为画像构建", "中国高校科技"),
    ("课堂行为分析智能体的关键片段循证机制研究与实践", "中小学信息技术教育"),
    ("基于多模态的学生课堂行为理解与交互式学情分析", "计算机科学"),
]

OUT = BASE / "data" / "cnki_vol.json"


def is_captcha(page) -> bool:
    try:
        u = (page.url or "").lower()
        if "/verify/" in u or "captcha" in u:
            return True
        b = page.inner_text("body")[:300]
        return "安全验证" in b or "滑动" in b
    except Exception:
        return False


def wait_captcha(page, timeout=180):
    print("  [检测到验证] 请在浏览器里拖动滑块…", flush=True)
    end = time.time() + timeout
    while time.time() < end:
        page.wait_for_timeout(1500)
        if not is_captcha(page):
            page.wait_for_timeout(2000)
            print("  验证通过", flush=True)
            return True
    return False


def search_one(page, title: str) -> dict:
    """检索单篇，返回 {vol, issue, pages, src, raw}"""
    res = {"title": title, "vol": "", "issue": "", "pages": "", "raw": ""}
    page.goto(CFG["cnki_url"], timeout=60000, wait_until="domcontentloaded")
    page.wait_for_timeout(2500)

    box = None
    for _ in range(10):
        for sel in ('#txt_SearchText', 'input[placeholder*="中文文献"]'):
            try:
                loc = page.locator(sel)
                if loc.count() and loc.first.is_visible():
                    box = loc.first
                    break
            except Exception:
                continue
        if box is not None:
            break
        page.wait_for_timeout(1200)
    if box is None:
        res["error"] = "未找到检索框"
        return res

    box.fill(title)
    page.keyboard.press("Enter")
    page.wait_for_timeout(3000)
    if is_captcha(page) and not wait_captcha(page):
        res["error"] = "验证超时"
        return res
    page.wait_for_timeout(1500)

    # 找到题名链接并点开
    try:
        link = page.locator(f'a:has-text("{title[:16]}")').first
        if not link.count():
            res["error"] = "未检索到"
            return res
        link.click()
        page.wait_for_timeout(3500)
    except Exception as e:
        res["error"] = f"点开失败 {type(e).__name__}"
        return res

    # 详情页：抓"期刊"信息
    try:
        b = page.inner_text("body")
        res["raw"] = b[:1500]
        # 常见形式：计算机科学, 2025, 52(11): 123-130
        m = re.search(r"(\d{4})\s*[,，]\s*(\d+)\s*[\(（]\s*(\d+)\s*[\)）]\s*[:：]\s*([\d\-]+)", b)
        if m:
            res.update(year=m.group(1), vol=m.group(2),
                       issue=m.group(3), pages=m.group(4))
    except Exception:
        pass
    return res


def log(*a):
    line = " ".join(str(x) for x in a)
    print(line, flush=True)
    with (BASE / "data" / "cnki_vol.log").open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def main():
    out = []
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(BASE / "data" / "cnki-profile"),
            channel="msedge", headless=False,
            viewport={"width": 1500, "height": 950}, locale="zh-CN",
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        for title, src in TARGETS:
            log(f"== {title[:24]} ==")
            r = search_one(page, title)
            r["source"] = src
            log("  vol:", r.get("vol"), "issue:", r.get("issue"),
                "pages:", r.get("pages"), r.get("error", ""))
            out.append(r)
        ctx.close()
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf-8")
    print(f"\n结果写入 {OUT}")


if __name__ == "__main__":
    main()
