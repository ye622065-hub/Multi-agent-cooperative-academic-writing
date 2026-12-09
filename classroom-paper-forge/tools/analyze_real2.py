# -*- coding: utf-8 -*-
"""真实图片分析 v2：修正班额口径，区分师生，如实标注失效点。

v1 暴露的问题（本版处理方式）：
  1. 把教师计入学生统计        -> 增加位置启发式排除最上方独立框，并单独标注
  2. 应到人数硬套 42           -> 改用「画面内检测数」与「基准班额」两种口径并报
  3. 宽高比判据与抬头无关      -> 保留（这是 vision.py 的真实降级逻辑），
                                  但在图上明确标注其为降级近似，并统计其判定分布
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

APP = Path(r"C:\Users\yehan\WorkBuddy\Claw\classroom-quality-system\app")
sys.path.insert(0, str(APP))
import metrics  # noqa: E402

BASE = Path(__file__).resolve().parent.parent
REAL = BASE / "data" / "real"
OUT = BASE / "data" / "real_out"
OUT.mkdir(parents=True, exist_ok=True)

BENCH_TOTAL = 42      # 仿真基准班额，仅用于对比


def load_model():
    from ultralytics import YOLO
    return YOLO("yolov8n.pt")


def detect_persons(model, img):
    res = model(img, verbose=False, conf=0.25, classes=[0])[0]
    out = []
    if res.boxes is None:
        return out
    for b in res.boxes:
        x1, y1, x2, y2 = [float(v) for v in b.xyxy[0].tolist()]
        out.append(dict(box=[x1, y1, x2, y2], conf=float(b.conf[0])))
    return out


def split_teacher(dets, H):
    """启发式识别教师：位置最靠上 + 纵长比明显大于就座学生（站立者更细长）。

    只作候选标记，不硬性排除——自动判师不可靠，报告中标注需人工复核。
    """
    if len(dets) < 3:
        return dets, []
    cand = []
    for d in dets:
        x1, y1, x2, y2 = d['box']
        w, h = max(1.0, x2 - x1), max(1.0, y2 - y1)
        cy = (y1 + y2) / 2 / H
        elong = h / w
        if cy < 0.38 and elong > 1.4:
            cand.append((cy, d))
    if not cand:
        return dets, []
    cand.sort(key=lambda x: x[0])
    teacher = cand[0][1]
    persons = [d for d in dets if d is not teacher]
    return persons, [teacher]


def analyze(img_path: Path, model) -> dict:
    img = cv2.imread(str(img_path))
    H, W = img.shape[:2]
    raw = detect_persons(model, img)
    persons, teachers = split_teacher(raw, H)

    def person_attr(d, i):
        x1, y1, x2, y2 = d['box']
        w, h = x2 - x1, y2 - y1
        # vision.py 的降级判据：面部区域(上半 30%) 的宽高比 > 0.8 视为抬头
        fh, fw = h * 0.30, w * 0.55
        ratio = fw / max(1.0, fh)
        up = ratio > 0.80
        return dict(idx=i, box=d['box'], conf=d['conf'], ratio=round(ratio, 3),
                    head_up=up, att=0.75 if up else 0.35,
                    emotion=("neutral" if up else "tired"),
                    cy=(y1 + y2) / 2 / H,
                    area_frac=round((w * h) / (W * H), 4))

    people = [person_attr(d, i + 1) for i, d in enumerate(persons)]
    for p in people:
        p["zone"] = "后排" if p["cy"] < 0.40 else ("中排" if p["cy"] < 0.62 else "前排")

    n = len(people)
    up_n = sum(1 for p in people if p['head_up'])
    att = [p['att'] for p in people] or [0.5]
    counts = {k: 0 for k in metrics.EMOTION_KEYS}
    for p in people:
        counts[p['emotion']] += 1

    def cqi_for(total):
        obs = metrics.Observation(present=max(1, n), total=total, head_up=up_n,
                                  attention=att, emotions=dict(counts),
                                  interact=0.20, progress=0.5)
        r = metrics.compute_cqi(obs)
        return dict(cqi=r['cqi'], grade=r['grade'], subs=r['subs'])

    # 两种班额口径
    by_scene = cqi_for(max(1, n))        # 以画面内人数为应到
    by_bench = cqi_for(BENCH_TOTAL)      # 以基准班额 42 为应到

    return dict(
        image=img_path.name, size=[W, H],
        detected_raw=len(raw), teacher_n=len(teachers), student_n=n,
        teachers=[dict(box=t['box'], conf=t['conf']) for t in teachers],
        people=people,
        head_up_rate=round(up_n / max(1, n), 3),
        cqi_scene=by_scene, cqi_bench=by_bench,
        zones=_zone(people),
        ratio_dist=dict(min=min([p['ratio'] for p in people], default=0),
                        max=max([p['ratio'] for p in people], default=0),
                        up_n=up_n, down_n=n - up_n),
    )


def _zone(people):
    out = {}
    for z in ("后排", "中排", "前排"):
        ps = [p for p in people if p['zone'] == z]
        if ps:
            out[z] = dict(n=len(ps),
                          head_up=round(sum(1 for p in ps if p['head_up']) / len(ps), 2),
                          conf=round(float(np.mean([p['conf'] for p in ps])), 2))
    return out


def annotate(img_path: Path, r: dict, out_path: Path):
    img = cv2.imread(str(img_path))
    H, W = img.shape[:2]
    for y in (int(.40 * H), int(.62 * H)):
        cv2.line(img, (0, y), (W, y), (220, 220, 220), 1, cv2.LINE_AA)

    C_UP, C_DOWN, C_T = (60, 165, 60), (40, 40, 205), (200, 140, 20)

    # 教师
    for t in r["teachers"]:
        x1, y1, x2, y2 = [int(v) for v in t["box"]]
        cv2.rectangle(img, (x1, y1), (x2, y2), C_T, 2, cv2.LINE_AA)
        cv2.putText(img, "TEACHER (excluded)", (x1, max(14, y1 - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, C_T, 1, cv2.LINE_AA)

    for p in r["people"]:
        x1, y1, x2, y2 = [int(v) for v in p["box"]]
        col = C_UP if p["head_up"] else C_DOWN
        cv2.rectangle(img, (x1, y1), (x2, y2), col, 2, cv2.LINE_AA)
        tag = f"#{p['idx']} {'UP' if p['head_up'] else 'DOWN'} r={p['ratio']:.2f}"
        (tw, th), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, 0.42, 1)
        cv2.rectangle(img, (x1, max(0, y1 - th - 6)), (x1 + tw + 6, y1), col, -1)
        cv2.putText(img, tag, (x1 + 3, max(12, y1 - 5)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 255, 255), 1, cv2.LINE_AA)

    sc, bn = r["cqi_scene"], r["cqi_bench"]
    lines = [
        f"detected {r['detected_raw']} persons = {r['teacher_n']} teacher + {r['student_n']} students",
        f"head-up rate {r['head_up_rate']:.2f}   ratio range "
        f"[{r['ratio_dist']['min']:.2f}, {r['ratio_dist']['max']:.2f}]",
        f"CQI(scene total={r['student_n']})   = {sc['cqi']:.1f}  {sc['grade']}",
        f"CQI(bench total={BENCH_TOTAL}) = {bn['cqi']:.1f}  {bn['grade']}   "
        f"A={bn['subs']['A']:.3f} <-- inflated penalty",
        "DEGRADED MODE: no landmarks, no emotion model;",
        "head pose approximated by bbox aspect ratio (not a real pose estimate)",
    ]
    pad, lh = 10, 21
    bw = max(cv2.getTextSize(t, cv2.FONT_HERSHEY_SIMPLEX, 0.47, 1)[0][0] for t in lines) + pad * 2
    bh = lh * len(lines) + pad
    ov = img.copy()
    cv2.rectangle(ov, (10, 10), (10 + bw, 10 + bh), (25, 25, 25), -1)
    cv2.addWeighted(ov, 0.75, img, 0.25, 0, img)
    for i, t in enumerate(lines):
        col = (120, 220, 120) if i < 4 else (170, 200, 255)
        cv2.putText(img, t, (10 + pad, 10 + pad + lh * (i + 1) - 5),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.47, col, 1, cv2.LINE_AA)

    cv2.imwrite(str(out_path), img)
    return str(out_path)


def main():
    model = load_model()
    results = []
    for p in sorted(REAL.glob("*")):
        if p.suffix.lower() not in (".jpg", ".jpeg", ".png"):
            continue
        try:
            r = analyze(p, model)
        except Exception as e:
            print(f"  失败 {p.name}: {type(e).__name__} {e}")
            continue
        out = OUT / f"{p.stem}_annotated.jpg"
        annotate(p, r, out)
        results.append(r)
        print(f"\n=== {p.name} ===")
        print(f"  原始检测 {r['detected_raw']} = 教师 {r['teacher_n']} + 学生 {r['student_n']}")
        print(f"  抬头率 {r['head_up_rate']:.2f}  宽高比范围 "
              f"[{r['ratio_dist']['min']:.2f}, {r['ratio_dist']['max']:.2f}]  "
              f"(UP {r['ratio_dist']['up_n']} / DOWN {r['ratio_dist']['down_n']})")
        print(f"  CQI(按画面人数 {r['student_n']}) = {r['cqi_scene']['cqi']} {r['cqi_scene']['grade']}")
        print(f"  CQI(按基准班额 {BENCH_TOTAL}) = {r['cqi_bench']['cqi']} {r['cqi_bench']['grade']}  "
              f"A={r['cqi_bench']['subs']['A']:.3f}")
        print(f"  分区: {r['zones']}")

    (OUT / "analysis.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), "utf-8")
    print(f"\n写出 {OUT/'analysis.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
