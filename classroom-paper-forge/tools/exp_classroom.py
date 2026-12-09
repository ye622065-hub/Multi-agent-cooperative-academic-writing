# -*- coding: utf-8 -*-
"""课堂质量系统 · 论文实验脚本

复用 WorkBuddy 原型（simulator / metrics / advisor）跑三组实验：
  A. 重复性：同一配置多种子重复，看 CQI 的稳定性
  B. 影响因素：教学模式、出勤、检测退化率、情绪误判率
  C. 消融：EMA 平滑、融合权重、预警冷却

所有数字来自实际运行，不做任何假设填充。
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

APP = Path(r"C:\Users\yehan\WorkBuddy\Claw\classroom-quality-system\app")
sys.path.insert(0, str(APP))

import advisor          # noqa: E402
import metrics          # noqa: E402
from simulator import ClassroomSimulator, MODES  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "data" / "exp"
OUT.mkdir(parents=True, exist_ok=True)

STEP = 1.0          # 采样间隔（秒）
CLASS_MIN = 45


# --------------------------------------------------------------------------
# 单次运行
# --------------------------------------------------------------------------
def run_once(mode: str = "lecture", seed: int = 0, absent: int = 2,
             detect_fail: float = 0.0, emotion_noise: float = 0.0,
             ema_alpha: float = 0.25, with_alerts: bool = True) -> dict:
    """跑一堂课，返回统计量。

    detect_fail   模拟图像不清晰导致的检测漏检比例（0~1）
    emotion_noise 模拟表情误判：按该概率把情绪随机替换为其他类别
    """
    import random as _r
    rnd = _r.Random(seed * 7919 + 13)

    sim = ClassroomSimulator(rows=6, cols=7, absent=absent,
                             class_min=CLASS_MIN, seed=seed)
    sim.mode = mode

    ema = metrics.EMA(alpha=ema_alpha) if ema_alpha < 1.0 else None
    cooldown: dict = {}
    advice_acc: dict = {}
    alert_count = 0

    cqi_raw, cqi_smooth, heads, focuses, interacts = [], [], [], [], []
    jit_raw, jit_smooth = [], []
    vals = []
    steps = int(CLASS_MIN * 60 / STEP)

    for i in range(steps):
        obs = sim.step(dt=STEP)

        # --- 观测退化：检测漏检 ---
        if detect_fail > 0:
            keep = [a for a in obs.attention if rnd.random() >= detect_fail]
            if keep and len(keep) < len(obs.attention):
                scale = len(keep) / max(1, len(obs.attention))
                obs.attention = keep
                obs.present = max(1, int(round(obs.present * scale)))
                obs.head_up = int(round(obs.head_up * scale))

        # --- 观测退化：情绪误判（系统性混淆，非均匀随机）---
        # 真实表情分类器的错误集中在相邻类别：困惑<->中性、疲倦<->中性
        CONFUSE_MAP = {"confused": "neutral", "tired": "neutral",
                       "happy": "neutral", "neutral": "confused", "bored": "tired"}
        if emotion_noise > 0 and obs.emotions:
            newc = {k: 0 for k in obs.emotions}
            for k, n in obs.emotions.items():
                for _ in range(n):
                    kk = CONFUSE_MAP[k] if rnd.random() < emotion_noise else k
                    newc[kk] += 1
            obs.emotions = newc

        r = metrics.compute_cqi(obs)
        if cqi_raw:
            jit_raw.append(abs(r["cqi"] - cqi_raw[-1]))
        cqi_raw.append(r["cqi"])
        if ema is not None:
            sv = ema(r["cqi"])
            if cqi_smooth:
                jit_smooth.append(abs(sv - cqi_smooth[-1]))
            cqi_smooth.append(sv)
        heads.append(r["headUpRate"])
        focuses.append(r["focus"])
        interacts.append(r["interact"])
        vals.append(r["valence"])

        if with_alerts:
            st = dict(r); st["mode"] = mode
            alert_count += len(advisor.run_alerts(st, cooldown, sim.t))
            advice_acc = advisor.merge_advice(advice_acc, advisor.run_advice(st), dt=STEP)

    final_advice = advisor.finalize_advice(advice_acc)

    def stat(xs):
        return dict(mean=round(statistics.fmean(xs), 3),
                    std=round(statistics.pstdev(xs), 3) if len(xs) > 1 else 0.0,
                    min=round(min(xs), 3), max=round(max(xs), 3))

    return dict(
        mode=mode, seed=seed, absent=absent,
        detect_fail=detect_fail, emotion_noise=emotion_noise,
        ema_alpha=ema_alpha,
        cqi_raw=stat(cqi_raw),
        jitter_raw=round(statistics.fmean(jit_raw), 4) if jit_raw else 0.0,
        jitter_smooth=round(statistics.fmean(jit_smooth), 4) if jit_smooth else None,
        cqi_smooth=stat(cqi_smooth) if cqi_smooth else None,
        head=stat(heads), focus=stat(focuses),
        interact=stat(interacts), valence=stat(vals),
        alerts=alert_count,
        advice_n=len(final_advice),
        advice=final_advice,
        n_steps=steps,
    )


# --------------------------------------------------------------------------
# A. 重复性
# --------------------------------------------------------------------------
def exp_repeatability(n_seed: int = 10) -> list[dict]:
    rows = []
    for mode in MODES:
        for s in range(n_seed):
            rows.append(run_once(mode=mode, seed=s))
    return rows


# --------------------------------------------------------------------------
# B. 影响因素
# --------------------------------------------------------------------------
def exp_factors(n_seed: int = 5) -> list[dict]:
    rows = []
    # B1 出勤（固定同一组种子，保证跨条件可比）
    for absent in (0, 2, 6, 10):
        for s in range(n_seed):
            rows.append(run_once(mode="lecture", seed=1000 + s, absent=absent))
    # B2 检测退化（图像不清晰）
    for df in (0.0, 0.1, 0.2, 0.3, 0.4):
        for s in range(n_seed):
            rows.append(run_once(mode="lecture", seed=2000 + s, detect_fail=df))
    # B3 情绪误判
    for en in (0.0, 0.1, 0.2, 0.3):
        for s in range(n_seed):
            rows.append(run_once(mode="lecture", seed=3000 + s, emotion_noise=en))
    return rows


# --------------------------------------------------------------------------
# C. 消融
# --------------------------------------------------------------------------
def exp_ablation(n_seed: int = 5) -> list[dict]:
    rows = []
    # C1 EMA 有无
    for alpha in (1.0, 0.25, 0.10):
        for s in range(n_seed):
            rows.append(run_once(mode="lecture", seed=4000 + s, ema_alpha=alpha))
    # C2 预警开关（是否影响建议累计）
    for flag in (True, False):
        for s in range(n_seed):
            rows.append(run_once(mode="lecture", seed=5000 + s, with_alerts=flag))
    return rows


def main() -> int:
    print("A. 重复性实验（5 种模式 × 10 次）…")
    rep = exp_repeatability(10)
    (OUT / "exp_repeat.json").write_text(
        json.dumps(rep, ensure_ascii=False, indent=1), "utf-8")

    print("B. 影响因素实验…")
    fac = exp_factors(5)
    (OUT / "exp_factors.json").write_text(
        json.dumps(fac, ensure_ascii=False, indent=1), "utf-8")

    print("C. 消融实验…")
    abl = exp_ablation(5)
    (OUT / "exp_ablation.json").write_text(
        json.dumps(abl, ensure_ascii=False, indent=1), "utf-8")

    # ---- 汇总打印 ----
    print("\n=== A. 各教学模式 CQI（均值±标准差，10 次重复）===")
    for mode in MODES:
        xs = [r["cqi_raw"]["mean"] for r in rep if r["mode"] == mode]
        print(f"  {MODES[mode]['name']:6s} CQI={statistics.fmean(xs):6.2f} ± "
              f"{statistics.pstdev(xs):4.2f}   单次内波动 "
              f"{statistics.fmean([r['cqi_raw']['std'] for r in rep if r['mode']==mode]):4.2f}")

    print("\n=== B1. 缺勤人数影响 ===")
    for absent in (0, 2, 6, 10):
        xs = [r["cqi_raw"]["mean"] for r in fac
              if r["absent"] == absent and r["detect_fail"] == 0 and r["emotion_noise"] == 0]
        if xs:
            print(f"  缺勤 {absent:2d} 人 → CQI={statistics.fmean(xs):6.2f}")

    print("\n=== B2. 检测退化率影响（模拟图像不清晰）===")
    for df in (0.0, 0.1, 0.2, 0.3, 0.4):
        xs = [r["cqi_raw"]["mean"] for r in fac if r["detect_fail"] == df]
        hs = [r["head"]["mean"] for r in fac if r["detect_fail"] == df]
        if xs:
            print(f"  漏检 {df*100:4.0f}% → CQI={statistics.fmean(xs):6.2f}  "
                  f"抬头率={statistics.fmean(hs):.3f}")

    print("\n=== B3. 情绪误判率影响 ===")
    for en in (0.0, 0.1, 0.2, 0.3):
        xs = [r["cqi_raw"]["mean"] for r in fac if r["emotion_noise"] == en]
        vs = [r["valence"]["mean"] for r in fac if r["emotion_noise"] == en]
        if xs:
            print(f"  误判 {en*100:4.0f}% → CQI={statistics.fmean(xs):6.2f}  "
                  f"效价={statistics.fmean(vs):+.3f}")

    print("\n=== C1. EMA 平滑影响（逐帧抖动，即一阶差分均值）===")
    for alpha in (1.0, 0.25, 0.10):
        rs = [r for r in abl if r["ema_alpha"] == alpha]
        jr = statistics.fmean([r["jitter_raw"] for r in rs])
        js = statistics.fmean([r["jitter_smooth"] for r in rs if r.get("jitter_smooth") is not None]) if alpha < 1 else jr
        tag = "无平滑" if alpha >= 1 else f"α={alpha}"
        print(f"  {tag:8s} 抖动={jr:.3f} → {js:.3f}   降幅={(1-js/jr)*100 if jr else 0:5.1f}%")

    print("\n结果已写入 data/exp/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
