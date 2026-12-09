# -*- coding: utf-8 -*-
"""投稿论文图表生成：全部基于 exp/ 下的真实实验结果，不画示意曲线。"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

BASE = Path(__file__).resolve().parent.parent
EXP = BASE / "data" / "exp"
OUT = BASE / "data" / "charts"
OUT.mkdir(parents=True, exist_ok=True)

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["axes.linewidth"] = 0.9
plt.rcParams["font.size"] = 9

C1, C2, C3, C4 = "#2a6fd4", "#12a06b", "#c8722c", "#8b5cf6"


def _box(ax, x, y, w, h, text, color="#333", fc="#f8f9fb", fs=8.6, bold=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h,
                                boxstyle="round,pad=0.012,rounding_size=0.02",
                                lw=1.0, ec=color, fc=fc, zorder=2))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center",
            fontsize=fs, color=color, zorder=3,
            fontweight="bold" if bold else "normal")


def _arrow(ax, p1, p2, color="#6b7280", ls="-"):
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle="-|>", mutation_scale=10,
                                 lw=0.9, color=color, linestyle=ls,
                                 shrinkA=3, shrinkB=3, zorder=1))


# ============================================================ 图 1 四层架构
def fig_arch():
    fig, ax = plt.subplots(figsize=(8.4, 6.0))
    ax.set_xlim(0, 11.2); ax.set_ylim(0, 13.2); ax.axis("off")

    LX, CX = 0.15, 1.75          # 层标签栏 / 内容区左边界
    RW = 10.9 - CX               # 内容区可用宽度
    n3 = 3
    w3 = (RW - 2 * 0.28) / n3
    n4 = 4
    w4 = (RW - 3 * 0.18) / n4

    def layer_label(y, num, name, color):
        ax.text(LX, y, num, fontsize=12, fontweight="bold", color=color, va="center")
        ax.text(LX + 0.38, y, name, fontsize=9.0, fontweight="bold", color=color, va="center")

    # ---------- ① 感知层 ----------
    layer_label(12.05, "①", "感\n知\n层", C1)
    for i, (t, sub) in enumerate([("学生检测与跟踪", "YOLO + ByteTrack"),
                                  ("头部姿态估计", "6 点 PnP + Rodrigues"),
                                  ("表情识别", "改进 YOLO12n + ATFL")]):
        x = CX + i * (w3 + 0.28)
        _box(ax, x, 11.25, w3, 1.15, "", color=C1, fc="#eef4ff")
        ax.text(x + w3 / 2, 12.06, t, ha="center", va="center",
                fontsize=8.4, color=C1, fontweight="bold")
        ax.text(x + w3 / 2, 11.74, sub, ha="center", va="top",
                fontsize=7.1, color="#465")

    _arrow(ax, ((CX + RW / 2), 11.25), ((CX + RW / 2), 10.35))

    # ---------- ② 指标层 ----------
    layer_label(9.75, "②", "指\n标\n层", C2)
    ax.text(CX + 0.1, 10.05, "四个子指标，各自归一化到 [0,1]", fontsize=7.6, color=C2)
    for i, (t, sub) in enumerate([("E 参与度", "0.5 抬头 + 0.3 专注\n+ 0.2 互动"),
                                  ("V 情绪效价", "Σ p·valence\n再映射 (V+1)/2"),
                                  ("S 注意力稳定", "1 − 3.2 · std\n（越小越集中）"),
                                  ("A 出勤水平", "在座人数\n÷ 应到人数")]):
        x = CX + i * (w4 + 0.18)
        _box(ax, x, 8.45, w4, 1.32, "", color=C2, fc="#ecfdf5")
        ax.text(x + w4 / 2, 9.46, t, ha="center", va="center",
                fontsize=8.2, color=C2, fontweight="bold")
        ax.text(x + w4 / 2, 9.16, sub, ha="center", va="top",
                fontsize=6.8, color="#465", linespacing=1.4)

    _arrow(ax, ((CX + RW / 2), 8.45), ((CX + RW / 2), 7.55))

    # ---------- ③ 融合层 ----------
    layer_label(6.95, "③", "融\n合\n层", C3)
    _box(ax, CX, 5.55, RW, 1.25, "", color=C3, fc="#fff8f0")
    ax.text(CX + RW / 2, 6.38, "CQI = 100 × (0.40E + 0.25V + 0.20S + 0.15A)",
            ha="center", fontsize=9.4, color=C3, fontweight="bold")
    ax.text(CX + RW / 2, 5.80, "分级 ≥85/75/60 ｜ 时序平滑 EMA，α = 0.25",
            ha="center", va="center", fontsize=7.3, color="#465")

    _arrow(ax, ((CX + RW / 2), 5.55), ((CX + RW / 2), 4.55))

    # ---------- ④ 决策层 ----------
    layer_label(3.95, "④", "决\n策\n层", C4)
    for i, (t, sub) in enumerate([("阈值规则引擎", "7 条硬阈值\n同类预警冷却 45 s"),
                                  ("优先级建议", "P1 立即干预\nP2 建议调整 / P3 保持"),
                                  ("课后分析报告", "按状态累计时长\n排序输出")]):
        x = CX + i * (w3 + 0.28)
        _box(ax, x, 2.85, w3, 1.15, "", color=C4, fc="#f5f0ff")
        ax.text(x + w3 / 2, 3.68, t, ha="center", va="center",
                fontsize=8.2, color=C4, fontweight="bold")
        ax.text(x + w3 / 2, 3.42, sub, ha="center", va="top",
                fontsize=6.6, color="#465", linespacing=1.2)

    # ---------- 数据源 / 输出 ----------
    _box(ax, CX, 1.25, 3.4, 0.9, "数据源\n摄像头视频流 或 仿真观测流",
         color="#666", fc="#f3f4f6", fs=7.2)
    _box(ax, CX + RW - 3.4, 1.25, 3.4, 0.9, "输出\n实时看板 ｜ 课后 Markdown 报告",
         color="#666", fc="#f3f4f6", fs=7.2)
    _arrow(ax, (CX + 1.7, 2.15), (CX + 1.7, 11.25), color="#9aa3af", ls="--")
    _arrow(ax, (CX + RW - 1.7, 2.85), (CX + RW - 1.7, 2.15), color="#9aa3af", ls="--")

    ax.text(5.6, 0.62, "两条输入路径产出同构的 Observation，下游四层无需改动",
            ha="center", fontsize=7.4, color="#666", style="italic")
    ax.text(5.6, 0.22, "隐私：座位号加盐哈希为匿名 ID，不存储人脸图像，仅输出聚合统计",
            ha="center", fontsize=7.4, color="#666", style="italic")

    p = OUT / "p_arch.png"
    fig.savefig(p, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(p)


# ============================================================ 图 2 感知层管线
def fig_pipeline():
    fig, ax = plt.subplots(figsize=(7.6, 2.6))
    ax.set_xlim(0, 10); ax.set_ylim(0, 3.0); ax.axis("off")
    steps = [("帧输入", "25 fps"), ("检测+跟踪", "YOLO/ByteTrack"),
             ("姿态解算", "solvePnP"), ("表情分类", "ONNX/ATFL"),
             ("聚合", "Observation")]
    w, gap = 1.5, 0.42
    for i, (t, sub) in enumerate(steps):
        x = 0.25 + i * (w + gap)
        col = C1 if i < 4 else C2
        _box(ax, x, 1.35, w, 0.85, "", color=col, fc="#eef4ff" if i < 4 else "#ecfdf5")
        ax.text(x + w / 2, 1.92, t, ha="center", fontsize=8.2, color=col, fontweight="bold")
        ax.text(x + w / 2, 1.56, sub, ha="center", fontsize=7.0, color="#465")
        if i < 4:
            _arrow(ax, (x + w, 1.78), (x + w + gap, 1.78))

    # 降级链
    ax.add_patch(FancyBboxPatch((0.25, 0.32), 9.3, 0.72,
                                boxstyle="round,pad=0.01,rounding_size=0.02",
                                lw=1.0, ec="#c0392b", fc="#fdecec", ls="--"))
    ax.text(0.45, 0.86, "降级链（任一环节失败不中断）", fontsize=7.4,
            color="#c0392b", fontweight="bold")
    ax.text(5.0, 0.52, "关键点缺失 → 面部框宽高比 > 0.8 近似抬头 ｜ "
                       "表情模型缺失 → 抬头记中性、低头记疲倦 ｜ "
                       "检测缺失 → 沿用上一帧按座位网格补齐",
            ha="center", fontsize=7.0, color="#7a2a20")

    p = OUT / "p_pipeline.png"
    fig.savefig(p, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(p)


# ============================================================ 图 3 五模式 CQI
def fig_modes():
    rep = json.loads((EXP / "exp_repeat.json").read_text("utf-8"))
    MODE_CN = {"lecture": "课堂讲解", "question": "提问互动", "discuss": "小组讨论",
               "media": "播放素材", "exercise": "随堂练习"}
    order = ["lecture", "media", "exercise", "question", "discuss"]

    data, labels = [], []
    for m in order:
        xs = [r["cqi_raw"]["mean"] for r in rep if r["mode"] == m]
        data.append(xs); labels.append(MODE_CN[m])

    fig, ax = plt.subplots(figsize=(6.4, 3.3))
    bp = ax.boxplot(data, tick_labels=labels, patch_artist=True, widths=0.55,
                    medianprops=dict(color="#333", lw=1.4))
    for i, patch in enumerate(bp["boxes"]):
        patch.set_facecolor([C1, C3, C3, C2, C2][i])
        patch.set_alpha(0.55)
    ax.set_ylabel("课堂质量指数 CQI")
    ax.set_ylim(50, 90)
    ax.grid(axis="y", ls=":", lw=0.6, alpha=0.6)
    ax.set_title("五种教学模式下的 CQI 分布（各重复 10 次）", fontsize=9.6, pad=8)
    for i, xs in enumerate(data, 1):
        ax.text(i, max(xs) + 1.2, f"{statistics.fmean(xs):.1f}",
                ha="center", fontsize=8, color="#333", fontweight="bold")
    p = OUT / "p_modes.png"
    fig.savefig(p, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(p)


# ============================================================ 图 4 检测退化
def fig_degrade():
    fac = json.loads((EXP / "exp_factors.json").read_text("utf-8"))
    xs = [0, 0.1, 0.2, 0.3, 0.4]
    cqi = [statistics.fmean([r["cqi_raw"]["mean"] for r in fac if r["detect_fail"] == d])
           for d in xs]
    head = [statistics.fmean([r["head"]["mean"] for r in fac if r["detect_fail"] == d])
            for d in xs]

    fig, ax1 = plt.subplots(figsize=(6.2, 3.2))
    ax1.plot([x * 100 for x in xs], cqi, "o-", color=C1, lw=1.6, ms=5, label="CQI")
    ax1.set_xlabel("检测漏检率（模拟图像不清晰） / %")
    ax1.set_ylabel("CQI", color=C1)
    ax1.tick_params(axis="y", labelcolor=C1)
    ax1.grid(ls=":", lw=0.6, alpha=0.6)

    ax2 = ax1.twinx()
    ax2.plot([x * 100 for x in xs], head, "s--", color=C3, lw=1.4, ms=4.5, label="抬头率")
    ax2.set_ylabel("抬头率", color=C3)
    ax2.tick_params(axis="y", labelcolor=C3)
    ax2.set_ylim(0.4, 0.8)

    for x, y in zip(xs, cqi):
        ax1.annotate(f"{y:.1f}", (x * 100, y), textcoords="offset points",
                     xytext=(0, 8), ha="center", fontsize=7.6, color=C1)
    ax1.set_title("检测退化对 CQI 与抬头率的影响", fontsize=9.6, pad=8)
    p = OUT / "p_degrade.png"
    fig.savefig(p, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(p)


# ============================================================ 图 5 EMA 平滑
def fig_ema():
    """用实际一次的 CQI 序列展示平滑效果。"""
    sys.path.insert(0, str(Path(r"C:\Users\yehan\WorkBuddy\Claw\classroom-quality-system\app")))
    from simulator import ClassroomSimulator
    import metrics

    sim = ClassroomSimulator(rows=6, cols=7, absent=2, class_min=45, seed=7)
    sim.mode = "lecture"
    e1, e2 = metrics.EMA(0.25), metrics.EMA(0.10)
    raw, s25, s10, ts = [], [], [], []
    for i in range(600):
        obs = sim.step(dt=1.0)
        r = metrics.compute_cqi(obs)["cqi"]
        ts.append(i); raw.append(r); s25.append(e1(r)); s10.append(e2(r))

    fig, ax = plt.subplots(figsize=(7.0, 3.0))
    ax.plot(ts, raw, lw=0.7, color="#b0b7c3", label="原始 CQI", alpha=0.9)
    ax.plot(ts, s25, lw=1.5, color=C1, label="EMA α=0.25")
    ax.plot(ts, s10, lw=1.5, color=C3, label="EMA α=0.10")
    ax.set_xlabel("采样时刻 / s"); ax.set_ylabel("CQI")
    ax.legend(fontsize=7.8, frameon=False, ncol=3, loc="lower right")
    ax.grid(ls=":", lw=0.6, alpha=0.6)
    ax.set_title("指数移动平均对逐帧抖动的抑制（前 600 s）", fontsize=9.6, pad=8)
    p = OUT / "p_ema.png"
    fig.savefig(p, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(p)


# ============================================================ 图 6 情绪误判
def fig_emotion():
    fac = json.loads((EXP / "exp_factors.json").read_text("utf-8"))
    xs = [0, 0.1, 0.2, 0.3]
    cqi = [statistics.fmean([r["cqi_raw"]["mean"] for r in fac if r["emotion_noise"] == e])
           for e in xs]
    val = [statistics.fmean([r["valence"]["mean"] for r in fac if r["emotion_noise"] == e])
           for e in xs]

    fig, ax1 = plt.subplots(figsize=(6.2, 3.2))
    ax1.plot([x * 100 for x in xs], cqi, "o-", color=C2, lw=1.6, ms=5)
    ax1.set_xlabel("情绪误判率（系统性混淆） / %")
    ax1.set_ylabel("CQI", color=C2)
    ax1.tick_params(axis="y", labelcolor=C2)
    ax1.set_ylim(54, 61)
    ax1.grid(ls=":", lw=0.6, alpha=0.6)

    ax2 = ax1.twinx()
    ax2.plot([x * 100 for x in xs], val, "d--", color=C4, lw=1.4, ms=5)
    ax2.set_ylabel("情绪效价", color=C4)
    ax2.tick_params(axis="y", labelcolor=C4)

    for x, y in zip(xs, val):
        ax2.annotate(f"{y:+.3f}", (x * 100, y), textcoords="offset points",
                     xytext=(0, 9), ha="center", fontsize=7.6, color=C4)
    ax1.set_title("情绪误判率对 CQI 与效价的影响", fontsize=9.6, pad=8)
    p = OUT / "p_emotion.png"
    fig.savefig(p, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(p)


# ============================================================ 图 7 缺勤
def fig_absent():
    fac = json.loads((EXP / "exp_factors.json").read_text("utf-8"))
    xs = [0, 2, 6, 10]
    cqi = [statistics.fmean([r["cqi_raw"]["mean"] for r in fac if r["absent"] == a])
           for a in xs]
    fig, ax = plt.subplots(figsize=(5.4, 3.0))
    bars = ax.bar([str(x) for x in xs], cqi, width=0.55,
                  color=[C1, C1, C3, C3], alpha=0.8)
    for b, v in zip(bars, cqi):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.4, f"{v:.1f}",
                ha="center", fontsize=8.2, fontweight="bold")
    ax.set_xlabel("缺勤人数"); ax.set_ylabel("CQI")
    ax.set_ylim(50, 65); ax.grid(axis="y", ls=":", lw=0.6, alpha=0.6)
    ax.set_title("出勤水平对 CQI 的影响", fontsize=9.6, pad=8)
    p = OUT / "p_absent.png"
    fig.savefig(p, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(p)


def main():
    files = {}
    for name, fn in [("arch", fig_arch), ("pipeline", fig_pipeline),
                     ("modes", fig_modes), ("degrade", fig_degrade),
                     ("ema", fig_ema), ("emotion", fig_emotion),
                     ("absent", fig_absent)]:
        try:
            files[name] = fn()
            print(f"  {name}: OK")
        except Exception as e:
            print(f"  {name}: FAIL {type(e).__name__} {e}")
    (EXP / "chart_files.json").write_text(
        json.dumps(files, ensure_ascii=False, indent=1), "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
