# -*- coding: utf-8 -*-
"""验证两处机制解释，避免在论文里写猜测。

问题一：检测漏检时 CQI 为何下降？各子指标如何变化？
问题二：低分场景为何重复间方差更大？学生注意力是否更靠阈值？

两项都用实际运行数据回答，不靠推理。
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

APP = Path(r"C:\Users\yehan\WorkBuddy\Claw\classroom-quality-system\app")
sys.path.insert(0, str(APP))

import metrics                                   # noqa: E402
from simulator import ClassroomSimulator, MODES  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "data" / "exp"
OUT.mkdir(parents=True, exist_ok=True)


def run(mode="lecture", seed=0, detect_fail=0.0, absent=2):
    import random as _r
    rnd = _r.Random(seed * 7919 + 13)
    sim = ClassroomSimulator(rows=6, cols=7, absent=absent, class_min=45, seed=seed)
    sim.mode = mode
    rec = dict(E=[], V=[], S=[], A=[], cqi=[], focus=[], att_std=[], present=[])
    for _ in range(2700):
        obs = sim.step(dt=1.0)
        if detect_fail > 0:
            keep = [a for a in obs.attention if rnd.random() >= detect_fail]
            if keep and len(keep) < len(obs.attention):
                scale = len(keep) / max(1, len(obs.attention))
                obs.attention = keep
                obs.present = max(1, int(round(obs.present * scale)))
                obs.head_up = int(round(obs.head_up * scale))
        r = metrics.compute_cqi(obs)
        for k in ("E", "V", "S", "A"):
            rec[k].append(r["subs"][k])
        rec["cqi"].append(r["cqi"])
        rec["focus"].append(r["focus"])
        rec["present"].append(obs.present)
        # 记录实测标准差（S 的原始输入）
        rec["att_std"].append(obs.att_std)
    return {k: statistics.fmean(v) for k, v in rec.items()}


def exp_degrade_mechanism(n=5):
    """漏检率 → 四个子指标的变化，用于定位 CQI 下降的真实来源。"""
    rows = []
    for df in (0.0, 0.1, 0.2, 0.3, 0.4):
        agg = {k: [] for k in ("E", "V", "S", "A", "cqi", "focus", "att_std")}
        for s in range(n):
            r = run(seed=2000 + s, detect_fail=df)
            for k in agg:
                agg[k].append(r[k])
        row = {"detect_fail": df}
        for k, v in agg.items():
            row[k] = round(statistics.fmean(v), 4)
        rows.append(row)
    return rows


def exp_threshold_proximity(n=10):
    """各模式下学生注意力落在迟滞区（0.46~0.56）的比例。"""
    rows = []
    for mode in MODES:
        fracs, cqis = [], []
        for s in range(n):
            import random as _r
            sim = ClassroomSimulator(rows=6, cols=7, absent=2, class_min=45, seed=s)
            sim.mode = mode
            near = tot = 0
            cqi_acc = []
            for _ in range(2700):
                obs = sim.step(dt=1.0)
                for a in obs.attention:
                    tot += 1
                    if 0.46 <= a <= 0.56:
                        near += 1
                cqi_acc.append(metrics.compute_cqi(obs)["cqi"])
            fracs.append(near / max(1, tot))
            cqis.append(statistics.fmean(cqi_acc))
        rows.append({"mode": mode, "near_frac": round(statistics.fmean(fracs), 4),
                     "cqi": round(statistics.fmean(cqis), 2)})
    return rows


def main():
    print("=== 漏检对四个子指标的影响（各 5 次均值）===")
    a = exp_degrade_mechanism(5)
    print(f"{'漏检':>6} {'E':>8} {'V':>8} {'S':>8} {'A':>8} {'CQI':>8} {'专注':>8} {'注意力std':>10}")
    for r in a:
        print(f"{r['detect_fail']*100:5.0f}% {r['E']:8.4f} {r['V']:8.4f} {r['S']:8.4f} "
              f"{r['A']:8.4f} {r['cqi']:8.2f} {r['focus']:8.4f} {r['att_std']:10.4f}")

    print("\n=== 各模式下注意力落在迟滞区 [0.46,0.56] 的比例 ===")
    b = exp_threshold_proximity(10)
    for r in b:
        print(f"  {MODES[r['mode']]['name']:6s} 迟滞区占比={r['near_frac']*100:5.2f}%  CQI={r['cqi']:6.2f}")

    (OUT / "exp_mechanism.json").write_text(
        json.dumps({"degrade": a, "proximity": b}, ensure_ascii=False, indent=1), "utf-8")
    print("\n已写入 data/exp/exp_mechanism.json")


if __name__ == "__main__":
    main()
