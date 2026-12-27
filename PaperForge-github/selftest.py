"""端到端自检：真实文献 + 真实数据 → 正文 → 图/表/公式/代码 → Word。"""
import json
import os
import re
import sys
import time

import httpx

BASE = "http://127.0.0.1:8848"
c = httpx.Client(base_url=BASE, timeout=900)


def log(*a):
    print(*a, flush=True)


title = sys.argv[1] if len(sys.argv) > 1 else "数字化转型对制造业企业绿色创新绩效的影响研究"

r = c.post("/api/projects", json={
    "title": title,
    "material": "关注人工智能与数字化技术如何通过组织能力影响企业创新效率，样本为制造业上市公司面板数据。",
    "language": "中文", "degree": "本科", "words": 8000, "want_chart": True,
}).json()
pid = r["data"]["id"]
log("project:", pid)

items = c.post("/api/search", json={"query": title[:18], "limit": 12, "lang": "both"}).json()["data"]["items"]
log("refs found:", len(items))
for it in items[:3]:
    log("  -", it["year"], it["title"][:44], "|", it["origin"])
c.post(f"/api/projects/{pid}/references", json={"items": items})

secs = c.post(f"/api/projects/{pid}/outline", json={}).json()["data"]
log("outline:", len(secs), "sections")

t0 = time.time()
mats = {"image": 0, "data": 0, "formula": 0, "code": 0}
with c.stream("GET", f"/api/projects/{pid}/generate/stream") as resp:
    for line in resp.iter_lines():
        if line.startswith("event:"):
            ev = line[6:].strip()
        elif line.startswith("data:"):
            d = json.loads(line[5:])
            if ev == "stage":
                log("  stage:", d["msg"][:110])
            elif ev == "section_done":
                ms = d.get("materials") or []
                for m in ms:
                    mats[m["kind"]] = mats.get(m["kind"], 0) + 1
                kinds = "".join({"image": "图", "data": "表", "formula": "式", "code": "码"}[m["kind"]] for m in ms)
                log(f"  ✓ {d['heading'][:22]:24s} {d['words']:5d}字 {kinds}")
            elif ev == "done":
                log("  DONE")
log("time: %.1fs" % (time.time() - t0), "materials:", mats)

rep = c.get(f"/api/projects/{pid}/report").json()["data"]
log("report:", rep["total_words"], "字", f"{rep['completion']}%",
    "aigc", rep["aigc"]["score"], rep["aigc"]["level"],
    "cited", f"{rep['cited_count']}/{rep['reference_count']}", "bad", rep["bad_citations"])

d = c.get(f"/api/projects/{pid}").json()["data"]
body = "".join(s["content"] for s in d["sections"])
sents = [x for x in re.split(r"(?<=[。！？])", body) if len(x.strip()) > 8]
from collections import Counter
dup = len([k for k, v in Counter(sents).items() if v > 1])
log("dup sentences:", dup)
# 检查正文是否真的引用了真实数字
nums = re.findall(r"\d+\.\d{2}", body)
log("real-number mentions:", len(nums), nums[:8])
ds = (d["project"]["meta"] or {}).get("datasets") or []
log("datasets:", [(x["source"], x["indicator"][:22]) for x in ds])

ex = c.post(f"/api/projects/{pid}/export", json={"school_template": "通用"}).json()["data"]
log("export:", {k: ex[k] for k in ("words", "refs", "figures", "tables", "formulas", "codes", "size")})
open(os.path.join("data", "test_out.docx"), "wb").write(
    c.get(f"/api/export/download/{pid}").content)
log("PID=", pid)
