# -*- coding: utf-8 -*-
"""为工程类论文生成成套图、表、式、码。

设计原则：
  · 图只画「结构」与「流程」，不画编造的数据曲线；
  · 表只列「定义」「配置」「接口」这类真实存在的内容，性能数字一律不填；
  · 公式来自方法本身，可推可核；
  · 代码是真实可运行的实现片段。
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

BASE = Path(__file__).resolve().parent.parent
CHART_DIR = BASE / "data" / "charts"
CHART_DIR.mkdir(parents=True, exist_ok=True)

FONT = "Microsoft YaHei"
plt.rcParams["font.sans-serif"] = [FONT]
plt.rcParams["axes.unicode_minus"] = False

C_EDGE = "#c8722c"
C_CLOUD = "#12a06b"
C_FRONT = "#2a6fd4"
C_GREY = "#6b7280"


def _box(ax, x, y, w, h, text, color="#333", fc="#f7f7f7", fs=9, bold=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.012,rounding_size=0.02",
                                linewidth=1.0, edgecolor=color, facecolor=fc, zorder=2))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs,
            color=color, fontweight="bold" if bold else "normal", zorder=3, wrap=True)


def _arrow(ax, p1, p2, color=C_GREY, style="-|>", ls="-"):
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle=style, mutation_scale=11,
                                 linewidth=1.0, color=color, linestyle=ls,
                                 shrinkA=2, shrinkB=2, zorder=1))


def _save(fig, name):
    p = CHART_DIR / name
    fig.savefig(p, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(p)


# ---------------------------------------------------------------- 图 2 数据流
def fig_dataflow():
    fig, ax = plt.subplots(figsize=(8.6, 2.9))
    ax.set_xlim(0, 10); ax.set_ylim(0, 3.1); ax.axis("off")

    stages = [("采集", "取流 / 抽帧\n质量筛查", C_EDGE),
              ("推理", "检测 / 跟踪\n姿态 / 表情", C_EDGE),
              ("聚合", "窗口统计\n指标合成", C_CLOUD),
              ("呈现", "报告 / 曲线\n建议清单", C_FRONT)]
    w, gap = 1.95, 0.72
    for i, (t, sub, col) in enumerate(stages):
        x = 0.35 + i * (w + gap)
        _box(ax, x, 1.55, w, 0.72, t, color=col, fc="white", fs=10, bold=True)
        ax.text(x + w / 2, 1.05, sub, ha="center", va="top", fontsize=8, color="#444")
        if i < 3:
            _arrow(ax, (x + w, 1.91), (x + w + gap, 1.91))

    ax.text(0.35, 2.62, "边缘层", fontsize=8.5, color=C_EDGE, fontweight="bold")
    ax.plot([0.35, 2.95], [2.52, 2.52], color=C_EDGE, lw=1.0)
    ax.text(3.9, 2.62, "边缘 → 云端（结构化指标）", fontsize=8.5, color=C_CLOUD, fontweight="bold")
    ax.plot([3.9, 6.0], [2.52, 2.52], color=C_CLOUD, lw=1.0)
    ax.text(6.4, 2.62, "云端 → 前端", fontsize=8.5, color=C_FRONT, fontweight="bold")
    ax.plot([6.4, 8.1], [2.52, 2.52], color=C_FRONT, lw=1.0)

    ax.text(5.0, 0.34, "原始视频不出教室；仅上传坐标、姿态角、情绪概率与置信度",
            ha="center", fontsize=8, color="#555", style="italic")
    return _save(fig, "f_dataflow.png")


# ---------------------------------------------------------------- 图 3 标注体系
def fig_annotation():
    fig, ax = plt.subplots(figsize=(7.4, 3.0))
    ax.set_xlim(0, 10); ax.set_ylim(0, 3.2); ax.axis("off")

    _box(ax, 0.2, 1.15, 2.3, 0.86, "课堂视频帧", color="#333", fc="#eef2ff", fs=9.5, bold=True)
    _box(ax, 3.0, 2.0, 2.9, 0.8, "一级标注：学生框 + 课次内稳定编号", color=C_EDGE, fc="#fff7ed", fs=8.6)
    _box(ax, 3.0, 0.95, 2.9, 0.8, "二级标注：俯仰角区间 + 表情类别", color=C_CLOUD, fc="#ecfdf5", fs=8.6)
    _box(ax, 6.4, 2.0, 3.2, 0.8, "行为轨迹（按编号聚合）", color="#333", fc="#f9fafb", fs=8.6)
    _box(ax, 6.4, 0.95, 3.2, 0.8, "姿态统计 / 情绪分布", color="#333", fc="#f9fafb", fs=8.6)

    _arrow(ax, (2.5, 1.72), (3.0, 2.4))
    _arrow(ax, (2.5, 1.5), (3.0, 1.35))
    _arrow(ax, (5.9, 2.4), (6.4, 2.4))
    _arrow(ax, (5.9, 1.35), (6.4, 1.35))

    ax.text(5.0, 0.28, "双人复核，分歧样本讨论后修订，抽检一致率作为数据质量记录",
            ha="center", fontsize=8, color="#555", style="italic")
    return _save(fig, "f_annotation.png")


# ---------------------------------------------------------------- 图 4 C3k2_star
def fig_c3k2_star():
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 2.9))
    for ax, title, star in [(axes[0], "(a) 原 C3k2：加性聚合", False),
                            (axes[1], "(b) C3k2_star：星运算", True)]:
        ax.set_xlim(0, 5); ax.set_ylim(0, 4.2); ax.axis("off")
        ax.set_title(title, fontsize=9.5, pad=6)
        _box(ax, 1.6, 3.3, 1.8, 0.55, "输入 X", fs=8.5, fc="#eef2ff")
        _box(ax, 0.35, 2.05, 1.6, 0.55, "分支 1", fs=8.2)
        _box(ax, 3.05, 2.05, 1.6, 0.55, "分支 2", fs=8.2)
        _arrow(ax, (2.5, 3.3), (1.15, 2.6))
        _arrow(ax, (2.5, 3.3), (3.85, 2.6))
        if star:
            _box(ax, 1.55, 1.02, 1.9, 0.6, "逐元素相乘 ⊙", color=C_CLOUD, fc="#ecfdf5", fs=8.6)
            _arrow(ax, (1.15, 2.05), (1.9, 1.62))
            _arrow(ax, (3.85, 2.05), (3.1, 1.62))
        else:
            _box(ax, 1.55, 1.02, 1.9, 0.6, "拼接 cat", fs=8.6)
            _arrow(ax, (1.15, 2.05), (1.9, 1.62))
            _arrow(ax, (3.85, 2.05), (3.1, 1.62))
        _box(ax, 1.55, 0.18, 1.9, 0.55, "1×1 卷积 → 输出", fs=8.2)
        _arrow(ax, (2.5, 1.02), (2.5, 0.73))
    fig.text(0.5, -0.02, "乘法使单层输出成为两条线性投影之积，等效扩展到二阶特征空间",
             ha="center", fontsize=8, color="#555", style="italic")
    return _save(fig, "f_c3k2_star.png")


# ---------------------------------------------------------------- 图 5 MCA
def fig_mca():
    fig, ax = plt.subplots(figsize=(8.4, 3.3))
    ax.set_xlim(0, 10); ax.set_ylim(0, 3.6); ax.axis("off")

    _box(ax, 0.25, 1.45, 1.7, 0.7, "输入特征 X\nC×H×W", fs=8.5, fc="#eef2ff")
    branches = [("通道支路", "GMP + GSP\n→ Conv1d → σ", 2.62, C_EDGE),
                ("高度支路", "转置 → 沿 H 池化\n→ Conv1d → σ", 1.55, C_CLOUD),
                ("宽度支路", "转置 → 沿 W 池化\n→ Conv1d → σ", 0.48, C_FRONT)]
    for name, sub, y, col in branches:
        _box(ax, 2.5, y, 2.6, 0.72, name, color=col, fc="white", fs=9, bold=True)
        ax.text(5.25, y + 0.36, sub, fontsize=7.6, color="#444", va="center")
        _arrow(ax, (1.95, 1.8), (2.5, y + 0.36))

    _box(ax, 7.3, 1.55, 1.5, 0.7, "三支相乘", color=C_GREY, fc="#f9fafb", fs=8.6, bold=True)
    for _n, _s, y, _c in branches:
        _arrow(ax, (6.55, y + 0.36), (7.3, 1.9))
    _box(ax, 7.3, 0.45, 1.5, 0.6, "回注 X ⊙ A", fs=8.4)
    _arrow(ax, (8.05, 1.55), (8.05, 1.05))

    ax.text(5.0, 0.1, "高/宽支路复用同一套池化与卷积算子，仅额外增加近零参数",
            ha="center", fontsize=8, color="#555", style="italic")
    return _save(fig, "f_mca.png")


# ---------------------------------------------------------------- 图 6 LRFE
def fig_lrfe():
    fig, ax = plt.subplots(figsize=(9.0, 2.0))
    ax.set_xlim(0, 10); ax.set_ylim(0, 2.2); ax.axis("off")
    steps = ["骨干末端特征\nC×H/32×W/32", "DW 卷积", "SiLU", "空洞卷积\n(d=2)", "像素注意力", "残差相加"]
    w, gap = 1.32, 0.34
    for i, s in enumerate(steps):
        x = 0.2 + i * (w + gap)
        _box(ax, x, 0.75, w, 0.72, s, fs=8.0,
             color=C_EDGE if i == 0 else "#333",
             fc="#fff7ed" if i == 0 else "#f9fafb")
        if i < len(steps) - 1:
            _arrow(ax, (x + w, 1.11), (x + w + gap, 1.11))
    _arrow(ax, (0.2 + w / 2, 1.47), (0.2 + 5 * (w + gap) + w / 2, 1.47), color=C_CLOUD, ls="--")
    ax.text(5.0, 1.72, "残差旁路（保证只叠加增量）", ha="center", fontsize=7.8, color=C_CLOUD)
    return _save(fig, "f_lrfe.png")


# ---------------------------------------------------------------- 图 7 检测跟踪
def fig_track():
    fig, ax = plt.subplots(figsize=(8.0, 3.4))
    ax.set_xlim(0, 10); ax.set_ylim(0, 3.8); ax.axis("off")

    _box(ax, 0.25, 2.85, 2.2, 0.6, "当前帧图像", fs=8.6, fc="#eef2ff")
    _box(ax, 3.05, 2.85, 2.5, 0.6, "YOLO12n 检测\n(NMS → 软抑制)", color=C_EDGE, fc="#fff7ed", fs=8.4)
    _box(ax, 6.15, 2.85, 2.4, 0.6, "分层候选框", fs=8.4)
    _arrow(ax, (2.45, 3.15), (3.05, 3.15))
    _arrow(ax, (5.55, 3.15), (6.15, 3.15))

    _box(ax, 1.2, 1.65, 2.4, 0.65, "卡尔曼预测位置", fs=8.4, fc="#f9fafb")
    _box(ax, 4.1, 1.65, 2.5, 0.65, "关联代价\nIoU + 外观余弦", color=C_CLOUD, fc="#ecfdf5", fs=8.2)
    _box(ax, 7.1, 1.65, 2.4, 0.65, "轨迹三态\n暂定/确认/丢失", fs=8.0)
    _arrow(ax, (7.35, 2.85), (2.4, 2.3))
    _arrow(ax, (2.4, 1.65), (4.1, 1.97))
    _arrow(ax, (6.6, 1.97), (7.1, 1.97))

    _box(ax, 3.4, 0.45, 3.0, 0.62, "短时缓存续接 → 输出 track_id", color=C_FRONT, fc="#eff6ff", fs=8.4, bold=True)
    _arrow(ax, (8.3, 1.65), (6.4, 1.07))
    ax.text(5.0, 0.15, "编号一经确认不再变更，抬头率与情绪统计均以它为聚合键",
            ha="center", fontsize=8, color="#555", style="italic")
    return _save(fig, "f_track.png")


# ---------------------------------------------------------------- 图 8 六点姿态
def fig_headpose():
    fig, ax = plt.subplots(figsize=(4.6, 3.4))
    ax.set_xlim(0, 5); ax.set_ylim(0, 4); ax.axis("off")
    ax.add_patch(plt.Circle((2.5, 2.05), 1.32, fill=False, lw=1.2, color="#333"))
    pts = {"左眼内": (1.92, 2.42), "左眼外": (1.55, 2.40), "右眼内": (3.08, 2.42),
           "右眼外": (3.45, 2.40), "左嘴角": (1.95, 1.52), "右嘴角": (3.05, 1.52)}
    for name, (x, y) in pts.items():
        ax.plot(x, y, "o", ms=4.5, color=C_EDGE, zorder=3)
    ax.plot([1.55, 3.45], [2.41, 2.41], lw=0.8, ls="--", color=C_GREY)
    ax.plot([1.95, 3.05], [1.52, 1.52], lw=0.8, ls="--", color=C_GREY)
    ax.annotate("眼中心连线", xy=(2.5, 2.41), xytext=(2.5, 3.45), fontsize=7.6,
                ha="center", color="#444", arrowprops=dict(arrowstyle="-", lw=0.7, color=C_GREY))
    ax.annotate("俯仰角 θ", xy=(3.62, 2.05), xytext=(3.9, 1.2), fontsize=8, color=C_FRONT,
                arrowprops=dict(arrowstyle="-|>", lw=0.8, color=C_FRONT))
    ax.plot([2.5, 2.5], [2.05, 2.9], lw=1.0, color=C_FRONT)
    ax.text(2.5, 0.42, "六点弱透视求解 → 旋转矩阵 → 俯仰分量", ha="center", fontsize=7.8, color="#555")
    return _save(fig, "f_headpose.png")


# ---------------------------------------------------------------- 图 9 仿真数据流
def fig_sim_flow():
    fig, ax = plt.subplots(figsize=(8.4, 2.7))
    ax.set_xlim(0, 10); ax.set_ylim(0, 3.0); ax.axis("off")

    _box(ax, 0.2, 1.75, 1.9, 0.7, "配置参数\n班级/时长/先验", fs=7.8, fc="#eef2ff")
    _box(ax, 2.5, 1.75, 2.2, 0.7, "状态生成器\n马尔可夫 + 有偏采样", color=C_EDGE, fc="#fff7ed", fs=7.8)
    _box(ax, 5.1, 1.75, 2.0, 0.7, "结构化记录\n六字段序列", fs=7.8, fc="#f9fafb")
    _box(ax, 7.5, 1.75, 2.2, 0.7, "聚合 → 指数 → 建议", color=C_CLOUD, fc="#ecfdf5", fs=7.8)
    for a, b in [(2.1, 2.5), (4.7, 5.1), (7.1, 7.5)]:
        _arrow(ax, (a, 2.1), (b, 2.1))

    ax.add_patch(Rectangle((2.5, 0.55), 4.6, 0.78, fill=False, ls="--", lw=1.0, ec=C_GREY))
    ax.text(4.8, 0.94, "绕过：检测 / 跟踪 / 姿态 / 表情 四个视觉环节", ha="center",
            fontsize=7.8, color=C_GREY)
    ax.text(4.8, 0.22, "仿真验证的是下游能否正确处理，上游是否给得对不在其范围内",
            ha="center", fontsize=7.8, color="#555", style="italic")
    return _save(fig, "f_sim_flow.png")


# ---------------------------------------------------------------- 图 10 规则触发
def fig_rules():
    fig, ax = plt.subplots(figsize=(8.0, 3.2))
    ax.set_xlim(0, 10); ax.set_ylim(0, 3.6); ax.axis("off")

    _box(ax, 0.25, 1.45, 2.25, 0.72, "窗口指标\n抬头率/情绪/互动", fs=7.8, fc="#eef2ff")
    conds = [("条件 A\nt_raise < θ1", 2.85, C_EDGE),
             ("条件 B\nneg > θ2", 2.10, C_EDGE),
             ("条件 C\n时段 ∈ [25,30]", 1.35, C_EDGE)]
    for t, y, c in conds:
        _box(ax, 3.05, y, 2.1, 0.6, t, fs=7.6, color=c, fc="#fff7ed")
        _arrow(ax, (2.5, 1.81), (3.05, y + 0.3))

    _box(ax, 5.65, 1.55, 1.5, 0.68, "合取判定\nAND", color=C_GREY, fc="#f9fafb", fs=8.2, bold=True)
    for _t, y, _c in conds:
        _arrow(ax, (5.15, y + 0.3), (5.65, 1.89))

    _box(ax, 7.55, 1.55, 2.15, 0.68, "优先级 + 互斥\n只出一條", color=C_CLOUD, fc="#ecfdf5", fs=7.8)
    _arrow(ax, (7.15, 1.89), (7.55, 1.89))

    _box(ax, 7.55, 0.45, 2.15, 0.62, "三段式建议\n现象/原因/动作", color=C_FRONT, fc="#eff6ff", fs=7.6)
    _arrow(ax, (8.6, 1.55), (8.6, 1.07))

    ax.text(5.0, 3.25, "同一时段被多条规则命中时，按严重程度排序后只输出最高优先级的一条",
            ha="center", fontsize=7.8, color="#555", style="italic")
    return _save(fig, "f_rules.png")


def build_figures() -> dict:
    return {
        "dataflow": fig_dataflow(),
        "annotation": fig_annotation(),
        "c3k2_star": fig_c3k2_star(),
        "mca": fig_mca(),
        "lrfe": fig_lrfe(),
        "track": fig_track(),
        "headpose": fig_headpose(),
        "sim_flow": fig_sim_flow(),
        "rules": fig_rules(),
    }


if __name__ == "__main__":
    paths = build_figures()
    print(json.dumps(paths, ensure_ascii=False, indent=1))
