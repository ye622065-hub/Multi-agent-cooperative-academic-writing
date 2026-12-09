# -*- coding: utf-8 -*-
"""知网 / 校内 WebVPN 会话守护。

用途
    浏览器重启或 cookie 过期后，无需手动登录：本脚本检测会话是否有效，
    失效则自动走 CAS 统一身份认证重新登录，并把登录态保存在本地浏览器配置目录，
    下次直接复用。

用法
    python tools/cnki_session.py --check     只检测，不登录
    python tools/cnki_session.py --ensure    检测失效则自动登录（推荐）
    python tools/cnki_session.py --login     强制重新登录
    python tools/cnki_session.py --search "多模态 课堂行为"   登录后检索并打印前 10 条

凭据存放
    复制 data/cnki.example.json 为 data/cnki.json，填入你自己的信息：
        {"username": "你的学号", "password": "你的密码",
         "webvpn": "https://webvpn.你的学校.edu.cn/http/webvpnXXXXXXXX/",
         "cnki_url": "同上，指向知网首页"}
    首次运行若文件不存在，会引导输入并写入（权限仅本机）。

安全提示
    该文件含明文密码，仅用于本机自动登录。data/cnki.json 已在 .gitignore 中，
    不要提交到版本库、不要外发。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
DATA.mkdir(exist_ok=True)
CRED = DATA / "cnki.json"
PROFILE = DATA / "cnki-profile"          # 持久化浏览器配置（cookie 存这里）
LOG = DATA / "cnki_session.log"

# WebVPN 前缀由 data/cnki.json 的 webvpn 字段提供；未配置时留空
DEFAULT_VPN_PREFIX = ""
# 知网检索页（WebVPN 内嵌）；登录成功时页面会出现机构名
CNKI_HOME_HINT = "中国知网"

QUIET = False


def log(msg: str) -> None:
    if QUIET:
        try:
            with LOG.open("a", encoding="utf-8") as f:
                f.write(str(msg) + "\n")
        except Exception:
            pass
        return
    line = str(msg)
    print(line, flush=True)
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load_cred() -> dict:
    if CRED.exists():
        try:
            return json.loads(CRED.read_text("utf-8"))
        except Exception:
            pass
    log("未找到凭据文件，请按提示录入（仅存本机 data/cnki.json）")
    user = input("学号/工号: ").strip()
    pwd = input("密码: ").strip()
    vpn = input(f"WebVPN 入口（回车用默认 {DEFAULT_VPN_PREFIX}...）: ").strip() or DEFAULT_VPN_PREFIX
    cfg = {"username": user, "password": pwd, "webvpn": vpn}
    CRED.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), "utf-8")
    log(f"已保存到 {CRED}")
    return cfg


def _has_cnki_access(page) -> bool:
    """判断当前页面是否已具备知网访问权（不依赖具体 DOM，只看关键文本）。"""
    try:
        txt = page.content()
    except Exception:
        return False
    if "中国知网" in txt or "cnki" in txt.lower():
        # 再排除落在登录页的情况
        if "统一身份认证" in txt or "请先登录" in txt:
            return False
        return True
    return False


def _is_captcha_page(page) -> bool:
    """知网风控页：URL 带 verify/captcha，或页面出现「安全验证」「滑动」。"""
    try:
        u = (page.url or "").lower()
        if "/verify/" in u or "captchatype" in u or "captcha" in u:
            return True
        body = page.inner_text("body")[:400]
        return ("安全验证" in body) or ("滑动完成验证" in body) or ("请完成验证" in body)
    except Exception:
        return False


def _wait_captcha(page, timeout: int = 150) -> bool:
    """停下来等用户手动完成滑块；完成后返回 True。"""
    log(f"检测到安全验证（滑块），请在浏览器窗口里向右拖动完成验证，最多等 {timeout} 秒…")
    deadline = __import__("time").time() + timeout
    tick = 0
    while __import__("time").time() < deadline:
        page.wait_for_timeout(1500)
        if not _is_captcha_page(page):
            page.wait_for_timeout(2000)      # 验证通过后等页面跳回来
            log("验证已通过，继续检索")
            return True
        tick += 1
        if tick % 10 == 0:
            left = int(deadline - __import__("time").time())
            log(f"…仍在等待验证（剩余 {left} 秒）")
    log("等待验证超时，本次检索放弃")
    return False


def open_ctx(p, headless: bool = True):
    """打开持久化上下文：cookie / localStorage 会留在 PROFILE 目录。

    优先用系统已装的 Microsoft Edge（省去下载 Chromium）；
    失败再回退到 Playwright 自带内核。
    """
    common = dict(
        user_data_dir=str(PROFILE),
        headless=headless,
        args=["--disable-blink-features=AutomationControlled"],
        viewport={"width": 1440, "height": 900},
        locale="zh-CN",
    )
    try:
        return p.chromium.launch_persistent_context(channel="msedge", **common)
    except Exception as e:
        log(f"Edge 启动失败（{type(e).__name__}），改用内置内核")
        return p.chromium.launch_persistent_context(**common)


def _find_search_box(page, timeout: int = 25):
    """定位知网检索框：等页面渲染完成，再用多重选择器兜底。

    实测知网首页搜索框 id 为 txt_SearchText，但 Vue 渲染时机不定，
    刚 load 完常常还取不到，因此这里做轮询。
    """
    sels = ('input#txt_SearchText', 'input[placeholder*="中文文献"]',
            'textarea#txt_search', 'input#txt_search', 'input[type="text"]')
    import time as _t
    deadline = _t.time() + timeout
    while _t.time() < deadline:
        # 先用 evaluate 判断是否存在，避免 locator 直接超时
        found = page.evaluate(
            """() => {
                const sels = ['#txt_SearchText','input[placeholder*="中文文献"]',
                              'textarea#txt_search','input#txt_search','input[type="text"]'];
                for (const s of sels) {
                    const e = document.querySelector(s);
                    if (e) { const r = e.getBoundingClientRect();
                             if (r.width > 0 && r.height > 0) return s; }
                }
                return null;
            }"""
        )
        if found:
            try:
                loc = page.locator(found).first
                if loc.count():
                    return loc
            except Exception:
                pass
        page.wait_for_timeout(1200)
    return None


def _is_login_page(page) -> bool:
    u = (page.url or "").lower()
    return ("cas/login" in u) or ("sign-in" in u)


def try_login(page, cfg: dict) -> bool:
    """走 CAS 登录。成功后返回 True。"""
    log(f"尝试自动登录统一身份认证（当前 {page.url[:60]}）")

    # CAS 页面里同时存在隐藏的同类型 input（用于提交），必须挑可见的那个填
    u_sel = 'input[name="username"]:visible'
    p_sel = 'input[type="password"]:visible'
    try:
        page.wait_for_selector(u_sel, timeout=15000)
        page.wait_for_selector(p_sel, timeout=8000)
    except Exception:
        log("未找到可见的用户名/密码框，页面可能已登录")
        return not _is_login_page(page)

    page.locator(u_sel).first.fill(cfg["username"])
    page.locator(p_sel).first.fill(cfg["password"])
    page.locator(p_sel).first.press("Tab")
    page.wait_for_timeout(300)

    # 勾选「记住我」，延长 cookie 有效期
    try:
        rm = page.locator('input[name="rememberMe"]')
        if rm.count() and not rm.first.is_checked():
            rm.first.check(force=True)
    except Exception:
        pass

    before = page.url
    clicked = False
    for sel in ('button:has-text("登 录"):visible', 'button:has-text("登录"):visible',
                'input[type="submit"]:visible', 'button[type="submit"]:visible'):
        try:
            loc = page.locator(sel)
            if loc.count():
                loc.first.click(timeout=5000)
                clicked = True
                break
        except Exception:
            continue
    if not clicked:
        page.locator(p_sel).first.press("Enter")
    log("已提交登录表单，等待跳转…")

    # 等待离开登录页（成功时会 302 回 webvpn）
    try:
        page.wait_for_function(
            "() => !location.href.toLowerCase().includes('cas/login')",
            timeout=30000,
        )
    except Exception:
        log(f"仍在登录页：{page.url[:80]}")
        # 检查是否有错误提示
        try:
            err = page.inner_text("body")[:300]
            if "密码" in err or "错误" in err or "验证" in err:
                log(f"页面提示：{err[:160]}")
        except Exception:
            pass
        return False

    page.wait_for_timeout(1500)
    log(f"跳转后 URL：{page.url[:80]}")
    return not _is_login_page(page)


def ensure_session(headless: bool = True, force: bool = False) -> bool:
    from playwright.sync_api import sync_playwright

    cfg = load_cred()
    url = cfg.get("webvpn") or DEFAULT_VPN_PREFIX
    with sync_playwright() as p:
        ctx = open_ctx(p, headless=headless)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        if force:
            try:
                ctx.clear_cookies()
            except Exception:
                pass
        log(f"打开 {url}")
        try:
            page.goto(url, timeout=45000, wait_until="domcontentloaded")
            page.wait_for_timeout(2500)
        except Exception as e:
            log(f"打开入口失败：{e}")

        if not _is_login_page(page) and _has_cnki_access(page):
            log("会话有效，无需重新登录")
            ctx.close()
            return True

        ok = try_login(page, cfg)
        if ok:
            # 登录后再回一次目标页，确认权限生效
            try:
                page.goto(url, timeout=45000, wait_until="domcontentloaded")
                page.wait_for_timeout(2500)
                ok = _has_cnki_access(page)
            except Exception:
                pass
        log("登录并确认成功" if ok else "自动登录未成功，请用 --login --visible 手动确认一次")
        ctx.close()
        return ok


def search_after_login(keyword: str, headless: bool = False, limit: int = 10,
                       captcha_wait: int = 150) -> list[dict]:
    """登录后检索知网，返回题录。

    半自动化：遇到滑块验证不退出，而是停在可见窗口等你手动滑完，
    通过后自动继续抓取。headless=False 是默认，因为无头必被风控拦。
    """
    from playwright.sync_api import sync_playwright

    cfg = load_cred()
    target = cfg.get("cnki_url") or cfg.get("webvpn") or DEFAULT_VPN_PREFIX
    out: list[dict] = []

    with sync_playwright() as p:
        ctx = open_ctx(p, headless=headless)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(target, timeout=60000, wait_until="domcontentloaded")
        for _ in range(4):
            page.wait_for_timeout(1000)

        # 登录态失效则先登录
        if _is_login_page(page):
            if not try_login(page, cfg):
                ctx.close()
                return out
            page.goto(target, timeout=60000, wait_until="domcontentloaded")
            page.wait_for_timeout(3000)

        # 首页也可能先弹验证
        if _is_captcha_page(page):
            if not _wait_captcha(page, captcha_wait):
                ctx.close()
                return out
            page.goto(target, timeout=60000, wait_until="domcontentloaded")
            page.wait_for_timeout(3000)

        # 定位检索框（轮询 + 多重兜底，Vue 渲染时机不定）
        box = _find_search_box(page, timeout=25)
        if box is None:
            log("未找到检索框，页面结构可能变化")
            ctx.close()
            return out

        box.fill(keyword)
        page.keyboard.press("Enter")
        page.wait_for_timeout(2500)

        # 检索后最常见的位置：被拦到滑块页
        if _is_captcha_page(page):
            if not _wait_captcha(page, captcha_wait):
                ctx.close()
                return out
            page.wait_for_timeout(1500)

        try:
            page.wait_for_load_state("networkidle", timeout=20000)
        except Exception:
            pass
        page.wait_for_timeout(2000)
        log(f"检索页 URL：{page.url[:90]}")

        # 抓结果表
        rows = page.locator("table tbody tr")
        if rows.count() == 0:
            rows = page.locator("table tr")
        n = rows.count()
        for i in range(n):
            if len(out) >= limit:
                break
            try:
                txt = rows.nth(i).inner_text().strip()
            except Exception:
                continue
            if len(txt) < 10:
                continue
            cells = [c.strip() for c in re.split(r"\t+|\n+", txt) if c.strip()]
            if cells and "题名" in "".join(cells[:3]):
                continue

            # 去掉行号与序号列
            cells = [c for c in cells if c and not re.fullmatch(r"\d{1,3}", c)]
            if not cells:
                continue

            # 题名：第一个足够长、不是纯时间/数字的字段
            title = ""
            ti = 0
            for idx, c in enumerate(cells[:5]):
                if len(c) > 8 and not re.fullmatch(r"[\d\-\.\s:]+", c) and "下载" not in c:
                    title, ti = c, idx
                    break
            if not title:
                continue
            # 清掉知网加的杂后缀
            title = re.sub(r"(网络首发|免费|OA|HTML阅读|CNKI AI阅读)+\s*$", "", title).strip()
            title = title.strip(" -\t")

            # 作者：题名之后第一个含分号或且全是人名的字段
            authors = ""
            ai = -1
            for idx in range(ti + 1, min(len(cells), ti + 4)):
                c = cells[idx]
                if ";" in c and len(c) < 80:
                    authors, ai = c, idx
                    break

            # 来源：作者之后的第一个长度合适的字段（跳过时间、类型词）
            source = ""
            start = (ai + 1) if ai > 0 else (ti + 1)
            for idx in range(start, min(len(cells), start + 4)):
                c = cells[idx]
                if len(c) < 2 or c in ("期刊", "硕士", "博士", "会议", "报纸", "特色期刊", "学术期刊"):
                    continue
                if re.match(r"^(19|20)\d{2}", c) or "下载" in c or "阅读" in c:
                    continue
                source = c
                break

            year = next((re.match(r"(19|20)\d{2}", c).group(0)
                         for c in cells if re.match(r"(19|20)\d{2}", c)), "")
            kind = "学位论文" if any(k in " ".join(cells) for k in ("硕士", "博士")) else "学术期刊"

            out.append({
                "raw": txt[:220],
                "title": title[:150],
                "authors": authors[:100],
                "source": source[:60],
                "year": year,
                "kind": kind,
            })
        log(f"检索「{keyword}」得到 {len(out)} 条")

        # 有头模式留几秒让用户看清，再关闭
        if not headless:
            page.wait_for_timeout(2500)
        ctx.close()
    return out


def import_to_project(project_id: str, items: list[dict]) -> dict:
    """把检索结果写入指定项目的文献库（默认标记为未选中，由用户决定启用）。"""
    import sys as _sys
    _sys.path.insert(0, str(BASE))
    from app import db as appdb

    if not appdb.get_project(project_id):
        return {"ok": False, "error": f"项目不存在：{project_id}"}
    added = 0
    for it in items:
        if not it.get("title"):
            continue
        rec = appdb.add_reference(project_id, {
            "title": it["title"],
            "authors": it.get("authors", ""),
            "source": it.get("source", ""),
            "year": it.get("year", ""),
            "kind": it.get("kind", "学术期刊"),
            "lang": "zh",
            "origin": "cnki",
        })
        appdb.set_reference_selected(rec["id"], False)
        added += 1
    return {"ok": True, "added": added,
            "note": "已入库但未选中，请在文献清单里勾选后才会参与引用"}


def main() -> int:
    global QUIET
    ap = argparse.ArgumentParser(description="知网/WebVPN 会话守护")
    ap.add_argument("--check", action="store_true", help="只检测会话是否有效")
    ap.add_argument("--ensure", action="store_true", help="失效则自动登录（默认行为）")
    ap.add_argument("--login", action="store_true", help="强制重新登录")
    ap.add_argument("--search", default="", help="登录后检索关键词（半自动，遇滑块会等你滑）")
    ap.add_argument("--headless", action="store_true",
                    help="强制无头（不推荐检索时使用：无头必被风控拦成滑块）")
    ap.add_argument("--visible", action="store_true", help="强制显示浏览器窗口")
    ap.add_argument("--captcha-wait", type=int, default=150,
                    help="检测到滑块后等待手动完成的最长秒数，默认 150")
    ap.add_argument("--quiet", action="store_true", help="只写日志，不打印（供 bat 调用）")
    ap.add_argument("--import-to", default="",
                    help="检索结果直接导入指定项目 ID（默认未选中）")
    ap.add_argument("--limit", type=int, default=10)
    a = ap.parse_args()
    QUIET = bool(a.quiet)

    # 默认：检索时有头（半自动要能滑滑块），其余场景无头（安静）
    if a.visible:
        headless = False
    elif a.headless:
        headless = True
    else:
        headless = not bool(a.search)

    if a.search:
        items = search_after_login(a.search, headless=headless, limit=a.limit,
                                   captcha_wait=a.captcha_wait)
        print(json.dumps(items, ensure_ascii=False, indent=2))
        if a.import_to and items:
            res = import_to_project(a.import_to, items)
            log(f"导入结果：{res}")
            print(json.dumps({"import": res}, ensure_ascii=False))
        return 0 if items else 1

    if a.check:
        # 只检测：不登录
        from playwright.sync_api import sync_playwright
        cfg = load_cred()
        with sync_playwright() as p:
            ctx = open_ctx(p, headless)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            try:
                page.goto(cfg.get("webvpn") or DEFAULT_VPN_PREFIX, timeout=45000,
                          wait_until="domcontentloaded")
                page.wait_for_timeout(1500)
            except Exception as e:
                log(f"检测失败：{e}")
                ctx.close()
                return 2
            ok = _has_cnki_access(page)
            ctx.close()
        log("会话有效" if ok else "会话已失效，需要 --ensure 重新登录")
        return 0 if ok else 1

    ok = ensure_session(headless=headless, force=a.login)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
