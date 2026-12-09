# -*- coding: utf-8 -*-
"""绘制「研究总体流程」一图流（图 1）。

设计要点：
  · 形状承载语义，不再全用圆角方块：
        椭圆 = 数据来源      平行四边形 = 输入数据
        六边形 = 处理模块    圆形 = 指标
        菱形 = 判断/分支     粗边框圆角矩形 = 输出
  · 左列方法链路，右列验证方案，底部汇到输出
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import (Circle, Ellipse, FancyArrowPatch, FancyBboxPatch,
                                Polygon, RegularPolygon)

BASE = Path(__file__).resolve().parent.parent
OUT = BASE / "data" / "charts"
OUT.mkdir(parents=True, exist_ok=True)

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei"]
plt.rcParams["axes.unicode_minus"] = False

C_IN = "#5b6b8c"      # 输入
C_S1 = "#2a6fd4"      # 感知
C_S2 = "#12a06b"      # 指标
C_S3 = "#c8722c"      # 融合
C_S4 = "#8b5cf6"      # 决策
C_VAL = "#c0392b"     # 验证
C_OUT = "#1f2937"     # 输出


def hexbox(ax, x, y, w, h, text, color, fs=8.2, lw=1.1):
    """六边形（处理模块）"""
    ax.add_patch(RegularPolygon((x, y), 6, radius=h * 0.62,
                                orientation=0, lw=lw, ec=color,
                                fc="white", zorder=3))
    ax.text(x, y, text, ha="center", va="center", fontsize=fs,
            color=color, zorder=4, linespacing=1.25)


def diamond(ax, x, y, w, h, text, color, fs=8.0):
    """菱形（判断 / 关键节点）"""
    pts = [(x, y + h / 2), (x + w / 2, y), (x, y - h / 2), (x - w / 2, y)]
    ax.add_patch(Polygon(pts, closed=True, lw=1.2, ec=color, fc="white", zorder=3))
    ax.text(x, y, text, ha="center", va="center", fontsize=fs, color=color,
            zorder=4, linespacing=1.2)


def circ(ax, x, y, r, text, color, fs=8.6):
    """圆形（指标）"""
    ax.add_patch(Circle((x, y), r, lw=1.2, ec=color, fc="white", zorder=3))
    ax.text(x, y, text, ha="center", va="center", fontsize=fs,
            color=color, fontweight="bold", zorder=4, linespacing=1.15)


def para(ax, x, y, w, h, text, color, fs=8.0):
    """平行四边形（输入数据）"""
    sk = w * 0.12
    pts = [(x - w / 2 + sk, y + h / 2), (x + w / 2, y + h / 2),
           (x + w / 2 - sk, y - h / 2), (x - w / 2, y - h / 2)]
    ax.add_patch(Polygon(pts, closed=True, lw=1.1, ec=color, fc="#f6f8fb", zorder=3))
    ax.text(x, y, text, ha="center", va="center", fontsize=fs, color=color,
            zorder=4, linespacing=1.2)


def rrect(ax, x, y, w, h, text, color, fs=8.2, fc="white", lw=1.6, bold=False):
    """圆角矩形（输出 / 容器）"""
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h,
                                boxstyle="round,pad=0.012,rounding_size=0.06",
                                lw=lw, ec=color, fc=fc, zorder=3))
    ax.text(x, y, text, ha="center", va="center", fontsize=fs, color=color,
            zorder=4, fontweight="bold" if bold else "normal", linespacing=1.25)


def arrow(ax, p1, p2, color="#8a94a6", ls="-", lw=1.0, label=None, lx=0, ly=0,
          fs=7.0):
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle="-|>", mutation_scale=11,
                                 lw=lw, color=color, linestyle=ls,
                                 shrinkA=2, shrinkB=2, zorder=2))
    if label:
        mx, my = (p1[0] + p2[0]) / 2 + lx, (p1[1] + p2[1]) / 2 + ly
        ax.text(mx, my, label, fontsize=fs, color=color, ha="center",
                va="center", zorder=5,
                bbox=dict(fc="white", ec="none", pad=1.0))


def build():
    fig, ax = plt.subplots(figsize=(9.6, 9.0))
    ax.set_xlim(0, 10.4); ax.set_ylim(0, 12.6); ax.axis("off")

    LX = 3.15        # 左列主轴
    RX = 7.85        # 右列验证轴

    # ---------- 顶部：研究问题 ----------
    diamond(ax, 5.2, 11.75, 4.4, 1.0, "课堂质量评价滞后、难量化", C_OUT, fs=8.6)

    # ---------- 数据源（两个平行四边形分开）----------
    para(ax, 1.55, 10.55, 2.1, 0.58, "课堂视频流", C_IN)
    para(ax, 3.95, 10.55, 2.1, 0.58, "仿真观测流", C_IN)
    ax.text(2.75, 9.92, "两条路径输出同构的 Observation", fontsize=7.0,
            color="#6b7280", ha="center", style="italic")
    arrow(ax, (5.2, 11.25), (5.2, 10.86))

    # ---------- ① 感知层 ----------
    ax.text(0.25, 9.32, "① 感知层", fontsize=8.4, color=C_S1, fontweight="bold")
    for i, t in enumerate(["检测\n跟踪", "头部\n姿态", "表情\n识别"]):
        hexbox(ax, LX + (i - 1) * 1.62, 8.55, 1.3, 0.95, t, C_S1)
    arrow(ax, (1.55, 10.26), (LX - 1.62, 9.06), color=C_S1, lw=0.9)
    arrow(ax, (3.95, 10.26), (LX + 1.62, 9.06), color=C_S1, lw=0.9)

    # 降级支路
    rrect(ax, LX, 7.52, 4.7, 0.5,
          "降级链：关键点缺失→宽高比近似 ｜ 表情缺失→姿态先验",
          C_VAL, fs=7.0, fc="#fdf2f2", lw=0.9)
    arrow(ax, (LX, 8.08), (LX, 7.78), color=C_VAL, ls="--", lw=0.9)

    # ---------- ② 指标层 ----------
    ax.text(0.25, 6.78, "② 指标层", fontsize=8.4, color=C_S2, fontweight="bold")
    for i, t in enumerate(["E\n参与度", "V\n效价", "S\n稳定", "A\n出勤"]):
        circ(ax, LX - 1.62 + i * 1.08, 6.15, 0.42, t, C_S2, fs=7.2)
    arrow(ax, (LX, 7.27), (LX, 6.62), color=C_S2, lw=0.9)

    # ---------- ③ 融合层 ----------
    ax.text(0.25, 5.32, "③ 融合层", fontsize=8.4, color=C_S3, fontweight="bold")
    hexbox(ax, LX, 4.72, 2.0, 1.1, "CQI 加权合成\n+ EMA 平滑", C_S3, fs=7.9)
    arrow(ax, (LX, 5.73), (LX, 5.28), color=C_S3, lw=0.9)

    # ---------- ④ 决策层 ----------
    ax.text(0.25, 3.78, "④ 决策层", fontsize=8.4, color=C_S4, fontweight="bold")
    hexbox(ax, LX, 3.25, 1.8, 1.0, "阈值规则\n优先级排序", C_S4, fs=7.9)
    arrow(ax, (LX, 4.17), (LX, 3.76), color=C_S4, lw=0.9)

    # ---------- 输出 ----------
    rrect(ax, 1.55, 2.05, 2.25, 0.62, "实时看板", C_OUT, fs=8.0, lw=1.8, bold=True)
    rrect(ax, 4.55, 2.05, 2.25, 0.62, "课后报告", C_OUT, fs=8.0, lw=1.8, bold=True)
    arrow(ax, (LX - 0.8, 2.75), (1.55, 2.37))
    arrow(ax, (LX + 0.8, 2.75), (4.55, 2.37))

    # ---------- 右侧：验证方案 ----------
    ax.text(6.55, 9.32, "验证方案", fontsize=8.4, color=C_VAL, fontweight="bold")
    diamond(ax, RX, 8.55, 2.3, 0.95, "链路是否跑通", C_VAL, fs=7.6)
    arrow(ax, (LX + 2.35, 8.55), (RX - 1.15, 8.55), color=C_VAL, ls="--", lw=0.9)

    for t, y in [("仿真×N\n重复性", 7.35), ("退化注入\n漏检/混淆", 6.15),
                 ("真实图片\n单帧检验", 4.95)]:
        rrect(ax, RX, y, 2.6, 0.68, t, C_VAL, fs=7.6, fc="#fdf6f6", lw=1.0)
    for y0, y1 in [(8.08, 7.69), (7.01, 6.49), (5.81, 5.29)]:
        arrow(ax, (RX, y0), (RX, y1), color=C_VAL, lw=0.9)

    arrow(ax, (RX - 1.3, 4.72), (5.7, 2.37), color=C_VAL, ls="--", lw=0.9)

    # ---------- 底部说明 ----------
    ax.plot([0.25, 10.1], [1.42, 1.42], color="#d5d9e0", lw=0.9)
    rrect(ax, 5.15, 0.92, 9.2, 0.6,
          "方法层（左）：四层结构可分离，视觉模型换代不影响指标定义    "
          "验证层（右）：先确认链路，再测稳定性与退化",
          "#4b5563", fs=7.3, fc="#f8fafc", lw=0.9)
    ax.text(5.15, 0.34, "输出均回溯到原始观测：每个指标可查证据，每条建议可查触发条件",
            ha="center", fontsize=7.1, color="#6b7280", style="italic")

    p = OUT / "p_overview.png"
    fig.savefig(p, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(p)


if __name__ == "__main__":
    print(build())
