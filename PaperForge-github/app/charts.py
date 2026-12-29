"""图表渲染：把 datasource 取到的真实数据画成学术规范的图。

图型按数据形状自动判定：多序列时间 -> 折线；单序列分类 -> 柱状；单值 -> 表格。
不使用任何随机数，坐标轴、图例、题注都来自真实序列。
"""
from __future__ import annotations

import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.ticker import MaxNLocator

from .config import CHART_DIR
from .datasource import DataSet

_CJK = None
for cand in ("Microsoft YaHei", "SimHei", "SimSun", "Noto Sans CJK SC", "Source Han Sans SC"):
    try:
        font_manager.findfont(cand, fallback_to_default=False)
        _CJK = cand
        break
    except Exception:
        continue
if _CJK:
    plt.rcParams["font.sans-serif"] = [_CJK, "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["font.size"] = 10

PALETTE = ["#1d4ed8", "#0891b2", "#059669", "#d97706", "#dc2626", "#7c3aed", "#64748b"]


def _clean_series(ds: DataSet):
    """去掉全空的序列，并返回 (labels, [(name, values)])。"""
    labels = ds.x
    out = []
    for s in ds.series:
        vals = [v if isinstance(v, (int, float)) else None for v in s.values]
        # 只保留至少两个有效点的序列
        if sum(v is not None for v in vals) >= 2:
            out.append((s.name, vals))
    return labels, out


def _save(fig, name: str) -> str:
    path = CHART_DIR / f"{name}.png"
    fig.tight_layout()
    fig.savefig(path, dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(path)


def render(ds: DataSet, project_id: str, fig_no: int) -> dict | None:
    """按 DataSet 出图，返回图元数据（path / caption / note / no）。"""
    if not ds.ok:
        return None
    labels, series = _clean_series(ds)

    # 分类数据（省份等）→ 柱状
    if ds.chart_type == "bar" or (series and not _looks_like_time(labels)):
        if not series:
            return None
        name = f"{project_id}_f{fig_no}"
        vals = series[0][1]
        keep = [(l, v) for l, v in zip(labels, vals) if v is not None]
        if not keep:
            return None
        labs = [k[0] for k in keep]
        vs = [k[1] for k in keep]
        fig, ax = plt.subplots(figsize=(7.6, 4.0))
        bars = ax.bar(labs, vs, color=PALETTE[: len(labs)], width=0.62)
        ax.set_ylabel(ds.unit or "数值")
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", alpha=0.25, linestyle="--")
        for b, v in zip(bars, vs):
            ax.text(b.get_x() + b.get_width() / 2, v, f"{v:.2f}",
                    ha="center", va="bottom", fontsize=8.5)
        plt.xticks(rotation=30, ha="right")
        p = _save(fig, name)
        return {"no": fig_no, "path": p, "type": "bar",
                "caption": f"图 {fig_no} {ds.indicator}",
                "note": ds.note, "source": ds.source, "url": ds.url}

    # 时间序列 → 折线
    if not series:
        return None
    name = f"{project_id}_f{fig_no}"
    fig, ax = plt.subplots(figsize=(7.8, 4.0))
    for i, (nm, vals) in enumerate(series[:5]):
        xs = [l for l, v in zip(labels, vals) if v is not None]
        ys = [v for v in vals if v is not None]
        ax.plot(xs, ys, marker="o", markersize=3.6, linewidth=1.7,
                label=nm, color=PALETTE[i % len(PALETTE)])
    # 单一序列且量级差异大时不必双轴；两条序列（收盘/定基）用双轴更清晰
    if len(series) == 2 and _scale_ratio(series) > 8:
        ax2 = ax.twinx()
        nm, vals = series[1]
        xs = [l for l, v in zip(labels, vals) if v is not None]
        ys = [v for v in vals if v is not None]
        ax2.plot(xs, ys, marker="s", markersize=3.2, linewidth=1.4,
                 linestyle="--", color=PALETTE[3], label=nm)
        ax2.set_ylabel(nm)
        h1, l1 = ax.get_legend_handles_labels()
        h2, l2 = ax2.get_legend_handles_labels()
        ax.legend(h1 + h2, l1 + l2, frameon=False, fontsize=8.5, loc="best")

    ax.set_title(f"图 {fig_no} {ds.indicator}", fontsize=11.5, pad=10)
    ax.set_ylabel(ds.unit or "数值")
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(alpha=0.25, linestyle="--")
    if not (len(series) == 2 and _scale_ratio(series) > 8):
        ax.legend(frameon=False, fontsize=8.5, loc="best")
    # 横轴标签过多时隔几个显示
    n = len(labels)
    step = max(1, n // 9)
    ax.set_xticks(range(0, n, step))
    ax.set_xticklabels([str(labels[i]) for i in range(0, n, step)],
                       rotation=0 if n <= 10 else 40, ha="center" if n <= 10 else "right")
    ax.yaxis.set_major_locator(MaxNLocator(nbins=7))
    p = _save(fig, name)
    return {"no": fig_no, "path": p, "type": "line",
            "caption": f"图 {fig_no} {ds.indicator}",
            "note": ds.note, "source": ds.source, "url": ds.url}


def _looks_like_time(labels: list[str]) -> bool:
    if not labels:
        return False
    ok = sum(1 for l in labels if re.fullmatch(r"\d{4}(-\d{2})?(-\d{2})?", str(l)))
    return ok >= max(2, len(labels) * 0.6)


def _scale_ratio(series) -> float:
    a = [v for v in series[0][1] if v is not None]
    b = [v for v in series[1][1] if v is not None]
    if not a or not b:
        return 1.0
    ma, mb = max(map(abs, a)) or 1, max(map(abs, b)) or 1
    return max(ma, mb) / min(ma, mb)


def table_from(ds: DataSet, tbl_no: int) -> dict | None:
    """把 DataSet 转成三线表。取最近 8 期，避免过长。"""
    if not ds.ok or not ds.table_header or not ds.table_rows:
        return None
    rows = ds.table_rows[-8:] if len(ds.table_rows) > 8 else ds.table_rows
    return {
        "no": tbl_no,
        "caption": f"表 {tbl_no} {ds.indicator}",
        "header": ds.table_header,
        "rows": [[str(c) for c in r] for r in rows],
        "note": ds.note,
        "source": ds.source,
    }


# ------------------------------------------------------------------ 计算机类专用图表
def arch_diagram(project_id: str, fig_no: int, generic: bool = False) -> dict | None:
    """系统三层架构图。generic=True 时用学科中立的 展示 / 业务 / 数据 分层。"""
    try:
        fig, ax = plt.subplots(figsize=(8.6, 4.4))
        ax.axis("off")
        if generic:
            layers = [
                ("展示层", ["用户界面", "结果展示", "报告导出"], "#eff6ff", "#1d4ed8"),
                ("业务层", ["任务调度", "数据处理", "模型计算", "结果评估"], "#ecfdf5", "#059669"),
                ("数据层", ["数据接入", "数据预处理", "数据存储"], "#fff7ed", "#d97706"),
            ]
        else:
            layers = [
                ("前端呈现层", ["教师端报告", "指标看板", "建议清单"], "#eff6ff", "#1d4ed8"),
                ("云端分析层", ["模型更新", "历史聚合", "质量评估", "建议引擎"], "#ecfdf5", "#059669"),
                ("边缘采集层", ["视频取流", "目标检测", "跟踪关联", "姿态/表情"], "#fff7ed", "#d97706"),
            ]
        ys = [3.05, 1.75, 0.45]
        for (name, items, bg, edge), y in zip(layers, ys):
            ax.add_patch(plt.Rectangle((0.03, y), 0.24, 0.92, facecolor=bg,
                                       edgecolor=edge, linewidth=1.6, zorder=2))
            ax.text(0.15, y + 0.46, name, ha="center", va="center",
                    fontsize=11, fontweight="bold", color=edge, zorder=3)
            n = len(items)
            w = 0.62 / n
            for i, it in enumerate(items):
                x = 0.33 + i * w
                ax.add_patch(plt.Rectangle((x + 0.012, y + 0.16), w - 0.024, 0.58,
                                           facecolor="white", edgecolor=edge,
                                           linewidth=1.1, zorder=3))
                ax.text(x + w / 2, y + 0.45, it, ha="center", va="center",
                        fontsize=9, color="#1e293b", zorder=4)
        # 数据流箭头
        for y0, y1 in ((1.37, 1.75), (2.67, 3.05)):
            ax.annotate("", xy=(0.65, y1), xytext=(0.65, y0),
                        arrowprops=dict(arrowstyle="-|>", color="#64748b", lw=1.6), zorder=5)
        ax.text(0.67, 1.56, "数据上传" if generic else "结构化指标上传",
                fontsize=8.5, color="#64748b", va="center")
        ax.text(0.67, 2.86, "结果返回" if generic else "模型下发 / 报告拉取",
                fontsize=8.5, color="#64748b", va="center")
        ax.set_xlim(0, 1)
        ax.set_ylim(0.3, 4.15)
        p = _save(fig, f"{project_id}_f{fig_no}")
        return {"no": fig_no, "path": p, "type": "arch",
                "caption": (f"图 {fig_no} 系统总体架构" if generic
                            else f"图 {fig_no} 课堂质量评估系统总体架构"),
                "note": ("注：展示层面向用户，业务层完成核心处理与评估，数据层负责接入、预处理与存储。"
                         if generic else
                         "注：边缘层完成实时推理，云端负责模型更新与历史分析，前端向教师呈现可读报告。"),
                "source": "本文设计"}
    except Exception:
        return None


def degradation_diagram(project_id: str, fig_no: int) -> dict | None:
    """随机退化测试集构造示意（四类退化 × 三档强度）。"""
    try:
        import numpy as np
        rng = np.random.default_rng(20260101)
        fig, axes = plt.subplots(1, 4, figsize=(8.8, 2.5))
        base = np.zeros((64, 64, 3), dtype=float)
        yy, xx = np.mgrid[0:64, 0:64]
        base[..., 0] = 0.55 + 0.25 * np.sin(xx / 9)
        base[..., 1] = 0.45 + 0.20 * np.cos(yy / 11)
        base[..., 2] = 0.60 + 0.15 * np.sin((xx + yy) / 13)
        base = np.clip(base, 0, 1)

        titles = ["原始", "亮度扰动", "运动模糊", "随机遮挡"]
        for ax_, t in zip(axes, titles):
            img = base.copy()
            if t == "亮度扰动":
                img = np.clip(img * 0.45 + 0.10, 0, 1)
            elif t == "运动模糊":
                k = 9
                kern = np.zeros((k, k)); kern[k // 2, :] = 1.0 / k
                from scipy.signal import convolve2d  # type: ignore
                for c in range(3):
                    img[..., c] = convolve2d(img[..., c], kern, mode="same", boundary="symm")
            elif t == "随机遮挡":
                for _ in range(5):
                    y0 = rng.integers(0, 48); x0 = rng.integers(0, 48)
                    img[y0:y0 + 16, x0:x0 + 16] = 0.5
            ax_.imshow(np.clip(img, 0, 1))
            ax_.set_title(t, fontsize=9.5)
            ax_.axis("off")
        p = _save(fig, f"{project_id}_f{fig_no}")
        return {"no": fig_no, "path": p, "type": "degrade",
                "caption": f"图 {fig_no} 随机退化测试集构造示意（亮度/模糊/遮挡）",
                "note": "注：每类退化设置三档强度，用于检验模型在真实课堂劣化条件下的稳定性。",
                "source": "本文构建"}
    except Exception:
        return None


def perf_table_skeleton(tbl_no: int) -> dict:
    """性能对比表骨架：只给指标口径，不填虚假数值。"""
    return {
        "no": tbl_no,
        "caption": f"表 {tbl_no} 检测与识别性能对比（本文方法 vs 基线）",
        "header": ["模型", "Precision", "Recall", "mAP@0.5", "参数量/M", "时延/ms"],
        "rows": [
            ["YOLO12n（基线）", "—", "—", "—", "—", "—"],
            ["+ C3k2_star", "—", "—", "—", "—", "—"],
            ["+ MCA", "—", "—", "—", "—", "—"],
            ["+ LRFE", "—", "—", "—", "—", "—"],
            ["+ ATFL（本文）", "—", "—", "—", "—", "—"],
        ],
        "note": "注：表中数值需以实际实验填充；评价口径为 IoU=0.5，时延在边缘设备上单帧测量。",
        "source": "本文实验设计",
    }


# ------------------------------------------------------------------ 公式与代码块
FORMULA_LIB = {
    "baseline": {
        "caption": "基准回归模型设定",
        "latex": r"Y_{it}=\beta_{0}+\beta_{1}D_{it}+\gamma X_{it}+\mu_{i}+\lambda_{t}+\varepsilon_{it}",
        "meaning": "其中 Y 为被解释变量，D 为核心解释变量，X 为控制变量组，μ 与 λ 分别为个体与时间固定效应，ε 为随机扰动项。",
    },
    "mediation": {
        "caption": "中介效应检验的基本方程",
        "latex": r"M_{it}=a_{0}+a_{1}D_{it}+\gamma_{1}X_{it}+\mu_{i}+\lambda_{t}+e_{it}",
        "meaning": "中介变量 M 对 D 的回归，系数 a1 刻画解释变量对中介渠道的作用强度；结合总效应与直接效应即可识别间接效应的占比。",
    },
    "did": {
        "caption": "双重差分估计量",
        "latex": r"Y_{it}=\alpha+\delta\left(T_{i}\times P_{t}\right)+\gamma X_{it}+\mu_{i}+\lambda_{t}+\varepsilon_{it}",
        "meaning": "T 为处理组虚拟变量，P 为政策实施期虚拟变量，交互项系数 δ 即双重差分估计量，度量政策净效应。",
    },
    "index": {
        "caption": "综合指数合成公式",
        "latex": r"I_{i}=\sum_{j=1}^{k}w_{j}\cdot\frac{x_{ij}-\min(x_{j})}{\max(x_{j})-\min(x_{j})}",
        "meaning": "先对各项指标作极差标准化，再按权重 w 加权求和，得到个体 i 的综合指数 I。",
    },
    "growth": {
        "caption": "定基指数与增长率换算",
        "latex": r"g_{t}=\left(\frac{I_{t}}{I_{t-1}}-1\right)\times 100\%",
        "meaning": "以相邻两期定基指数之比减一，得到第 t 期的增长率，用于消除量纲差异后的横向比较。",
    },
    # ---- 计算机视觉方向
    "atfl": {
        "caption": "自适应阈值焦点损失（ATFL）",
        "latex": r"L_{ATFL}=-\frac{1}{N}\sum_{i=1}^{N}\alpha_{i}\left(1-p_{i}\right)^{\gamma_{i}}\log p_{i},\quad \gamma_{i}=\gamma_{0}+\lambda\left(1-p_{i}\right)",
        "meaning": "p 为样本属于真实类别的预测概率，γ0 为基础聚焦参数，λ 控制阈值随难度的自适应强度；易分样本的 (1−p)^γ 更小，梯度被进一步压制，难分样本获得更大权重。",
    },
    "mca": {
        "caption": "多维协同注意力的权重计算",
        "latex": r"A=\sigma\left(\mathrm{Conv}_{1\times1}\left(\mathrm{GAP}(X)\oplus\mathrm{GSP}(X)\right)\right),\quad X'=X\otimes A",
        "meaning": "GAP 与 GSP 分别为全局均值池化与全局标准差池化，二者拼接后经一维卷积与 Sigmoid 得到通道权重 A；高、宽支路通过维度旋转复用同一计算流，⊗ 表示逐元素加权。",
    },
    "iou": {
        "caption": "跟踪关联的相似度与匹配代价",
        "latex": r"S_{ij}=\alpha\cdot\mathrm{IoU}\left(b_{i},b_{j}\right)+\left(1-\alpha\right)\cdot\cos\left(f_{i},f_{j}\right)",
        "meaning": "b 为检测框，f 为外观特征向量，α 为权重；以 S 构造代价矩阵后由匈牙利算法求解最优匹配，抑制遮挡造成的 ID 跳变。",
    },
    "headpose": {
        "caption": "抬头率的定义",
        "latex": r"H=\frac{1}{T}\sum_{t=1}^{T}\mathbb{I}\left(\left|\theta_{t}\right|<\theta_{0}\ \wedge\ c_{t}>\tau\right)",
        "meaning": "θ 为头部俯仰角，θ0 为抬头阈值，c 为姿态估计置信度，τ 为置信度下限；仅当角度与置信度同时满足条件时该帧计入，避免低质量帧污染指标。",
    },
    "quality": {
        "caption": "综合质量指数的加权合成",
        "latex": r"Q=\sum_{k=1}^{K}w_{k}\cdot\frac{x_{k}-\min(x_{k})}{\max(x_{k})-\min(x_{k})},\quad \sum_{k=1}^{K}w_{k}=1",
        "meaning": "x 为各子指标，先作极差标准化再加权求和；权重可按专家打分或熵权法确定，保证既反映专业经验又避免主观随意。",
    },

    # ---- 通用统计 / 跨学科常用公式
    "mean_std": {
        "caption": "样本均值与样本标准差",
        "latex": r"\bar{x}=\frac{1}{n}\sum_{i=1}^{n}x_i,\qquad s=\sqrt{\frac{1}{n-1}\sum_{i=1}^{n}\left(x_i-\bar{x}\right)^2}",
        "meaning": "x̄ 为 n 个观测的样本均值，s 为样本标准差（n−1 为无偏修正）；二者是最基础的集中趋势与离散程度度量。",
    },
    "corr": {
        "caption": "Pearson 相关系数",
        "latex": r"r=\frac{\sum_{i=1}^{n}\left(x_i-\bar{x}\right)\left(y_i-\bar{y}\right)}{\sqrt{\sum_{i=1}^{n}\left(x_i-\bar{x}\right)^2}\sqrt{\sum_{i=1}^{n}\left(y_i-\bar{y}\right)^2}}",
        "meaning": "r 取值 −1～1，度量两变量的线性相关强度；对离群值敏感，必要时可用 Spearman 秩相关加以检验。",
    },
    "cronbach": {
        "caption": "Cronbach's α 信度系数",
        "latex": r"\alpha=\frac{k}{k-1}\left(1-\frac{\sum_{i=1}^{k}s_i^2}{s_X^2}\right)",
        "meaning": "k 为题项数，s_i² 为第 i 项的方差，s_X² 为总分方差；α≥0.7 通常视为可接受。",
    },
    "sens_spec": {
        "caption": "灵敏度与特异度",
        "latex": r"\mathrm{Sens}=\frac{TP}{TP+FN},\qquad \mathrm{Spec}=\frac{TN}{TN+FP}",
        "meaning": "TP/FN/TN/FP 分别为真阳性、假阴性、真阴性与假阳性；二者分别刻画漏检与误检的控制水平，阈值需结合具体场景选择。",
    },
    "odds_ratio": {
        "caption": "比值比（OR）",
        "latex": r"\mathrm{OR}=\frac{ad}{bc}",
        "meaning": "以 2×2 列联表的四格频数 a、b、c、d 计算暴露与结局的关联强度；OR>1 表示暴露组结局发生风险更高。",
    },
    "cobb_douglas": {
        "caption": "柯布—道格拉斯生产函数",
        "latex": r"Y=A K^{\alpha} L^{\beta}",
        "meaning": "Y 为产出，K 与 L 分别为资本与劳动投入，A 为技术水平，α、β 为产出弹性；α+β>1 表示规模报酬递增。",
    },
    "logistic_growth": {
        "caption": "Logistic 增长模型",
        "latex": r"\frac{dN}{dt}=rN\left(1-\frac{N}{K}\right),\qquad N(t)=\frac{K}{1+e^{-r\left(t-t_0\right)}}",
        "meaning": "N 为种群（或个体数）规模，r 为内禀增长率，K 为环境容纳量；曲线先近似指数增长，后趋于饱和。",
    },
    "dilution": {
        "caption": "溶液稀释公式",
        "latex": r"C_1V_1=C_2V_2",
        "meaning": "稀释前后溶质的物质的量不变：C₁、V₁ 为稀释前浓度与体积，C₂、V₂ 为稀释后浓度与体积。",
    },
    "newton_second": {
        "caption": "牛顿第二定律",
        "latex": r"\vec{F}=m\vec{a}",
        "meaning": "物体所受合力 F 等于质量 m 与加速度 a 的乘积，方向与加速度方向相同。",
    },
}

CODE_LIB = {

    "ttest": {
        "caption": "两组均值差异 t 检验（SciPy）",
        "lang": "python",
        "code": """import numpy as np
from scipy import stats

def compare_two_groups(a, b):
    t, p = stats.ttest_ind(a, b, equal_var=False)
    return {"t": round(float(t), 3), "p": round(float(p), 4),
            "mean_a": round(float(np.mean(a)), 3), "mean_b": round(float(np.mean(b)), 3)}
""",
    },
    "chi2": {
        "caption": "列联表卡方检验（SciPy）",
        "lang": "python",
        "code": """import pandas as pd
from scipy.stats import chi2_contingency

def test_association(df, col_a, col_b):
    table = pd.crosstab(df[col_a], df[col_b])
    chi2, p, dof, expected = chi2_contingency(table)
    return {"chi2": round(float(chi2), 3), "p": round(float(p), 4), "dof": int(dof)}
""",
    },
    "describe": {
        "caption": "描述性统计与相关性检验（Python）",
        "lang": "python",
        "code": """import pandas as pd

def describe_panel(df, cols):
    \"\"\"输出描述性统计与 Pearson 相关系数矩阵\"\"\"
    desc = df[cols].agg(["count", "mean", "std", "min", "max"]).T
    desc.columns = ["样本量", "均值", "标准差", "最小值", "最大值"]
    corr = df[cols].corr(method="pearson")
    return desc.round(3), corr.round(3)

desc, corr = describe_panel(df, ["D", "Y", "M", "size", "lev", "age"])
print(desc)""",
    },
    "fe": {
        "caption": "双向固定效应回归（linearmodels）",
        "lang": "python",
        "code": """from linearmodels.panel import PanelOLS
import statsmodels.api as sm

def run_fe(df, y="Y", x=("D",), ctrl=("size", "lev", "age")):
    d = df.set_index(["firm", "year"])
    X = sm.add_constant(d[list(x) + list(ctrl)])
    model = PanelOLS(d[y], X, entity_effects=True, time_effects=True)
    return model.fit(cov_type="clustered", cluster_entity=True)

print(run_fe(df).summary.tables[1])""",
    },
    "mediate": {
        "caption": "Bootstrap 中介效应检验",
        "lang": "python",
        "code": """import numpy as np

def bootstrap_mediation(d, m, y, n_boot=2000, seed=42):
    rng = np.random.default_rng(seed)
    idx = np.arange(len(d))
    est = []
    for _ in range(n_boot):
        s = rng.choice(idx, len(idx), replace=True)
        a = np.polyfit(d[s], m[s], 1)[0]
        b = np.polyfit(m[s], y[s], 1)[0]
        est.append(a * b)
    est = np.array(est)
    lo, hi = np.percentile(est, [2.5, 97.5])
    return {"indirect": est.mean(), "ci_low": lo, "ci_high": hi}""",
    },
    "robust": {
        "caption": "稳健性检验：替换测量与缩尾处理",
        "lang": "python",
        "code": """def winsorize(s, lower=0.01, upper=0.99):
    lo, hi = s.quantile(lower), s.quantile(upper)
    return s.clip(lo, hi)

for c in ["Y", "D", "M"]:
    df[c] = winsorize(df[c])

res_alt = run_fe(df.assign(Y=df["Y_alt"]))
print(res_alt.params[["D"]])""",
    },
    # ---- 计算机视觉方向
    "atfl_impl": {
        "caption": "自适应阈值焦点损失（PyTorch 实现）",
        "lang": "python",
        "code": """import torch
import torch.nn as nn
import torch.nn.functional as F

class ATFL(nn.Module):
    \"\"\"Adaptive Threshold Focal Loss\"\"\"
    def __init__(self, gamma0=2.0, lam=1.0, alpha=None, reduction="mean"):
        super().__init__()
        self.gamma0, self.lam = gamma0, lam
        self.alpha, self.reduction = alpha, reduction

    def forward(self, logits, target):
        logp = F.log_softmax(logits, dim=1)
        p = logp.gather(1, target[:, None]).exp().squeeze(1)
        gamma = self.gamma0 + self.lam * (1.0 - p)      # 难度自适应
        loss = -(1.0 - p).pow(gamma) * logp.gather(1, target[:, None]).squeeze(1)
        if self.alpha is not None:
            loss = loss * self.alpha[target]
        return loss.mean() if self.reduction == "mean" else loss.sum()""",
    },
    "mca_impl": {
        "caption": "多维协同注意力模块（通道 / 高 / 宽三支路）",
        "lang": "python",
        "code": """class MCA(nn.Module):
    \"\"\"Multi-dimensional Collaborative Attention\"\"\"
    def __init__(self, channels, reduction=16):
        super().__init__()
        k = max(3, int(abs((channels / reduction) - 1) // 2 * 2 + 1))
        self.conv = nn.Conv1d(1, 1, kernel_size=k, padding=k // 2, bias=False)
        self.sig = nn.Sigmoid()

    def _pool(self, x):
        # 均值与标准差双池化，后者对小目标更敏感
        gap = x.mean(dim=(2, 3), keepdim=True)
        gsp = x.std(dim=(2, 3), keepdim=True)
        return torch.cat([gap, gsp], dim=1)

    def forward(self, x):
        b, c, h, w = x.shape
        # 通道支路
        a = self.sig(self.conv(self._pool(x).flatten(1).unsqueeze(1))).view(b, c, 1, 1)
        y = x * a
        # 高支路：旋转后复用同一计算流
        yh = y.permute(0, 1, 3, 2).reshape(b, c, w, h)
        ah = self.sig(self.conv(self._pool(yh).flatten(1).unsqueeze(1))).view(b, c, 1, 1)
        yh = (yh * ah).reshape(b, c, w, h).permute(0, 1, 3, 2)
        # 宽支路
        aw = self.sig(self.conv(self._pool(yh).flatten(1).unsqueeze(1))).view(b, c, 1, 1)
        return yh * aw""",
    },
    "headpose_impl": {
        "caption": "由关键点解算头部姿态与抬头率",
        "lang": "python",
        "code": """import cv2, numpy as np

# 六点三维参考模型（单位：毫米，近似成人均值）
MODEL_3D = np.array([
    [-30.0, 0.0, 0.0], [30.0, 0.0, 0.0],      # 双眼
    [0.0, -20.0, 30.0],                        # 鼻尖
    [-28.0, -10.0, 0.0], [28.0, -10.0, 0.0],   # 嘴角
    [0.0, 28.0, -10.0],                        # 下巴
], dtype=np.float64)

def solve_pose(kps2d, img_w, img_h):
    focal = img_w
    cam = np.array([[focal, 0, img_w / 2], [0, focal, img_h / 2], [0, 0, 1]])
    ok, rvec, tvec = cv2.solvePnP(
        MODEL_3D, np.asarray(kps2d, np.float64), cam, None,
        flags=cv2.SOLVEPNP_ITERATIVE)
    if not ok:
        return None
    R, _ = cv2.Rodrigues(rvec)
    pitch = np.degrees(np.arcsin(-R[2, 1]))
    return float(pitch)

def head_up_rate(pitches, confs, theta0=15.0, tau=0.6):
    valid = [(p, c) for p, c in zip(pitches, confs) if p is not None and c > tau]
    if not valid:
        return 0.0
    return sum(1 for p, _ in valid if abs(p) < theta0) / len(valid)""",
    },
    "pipeline": {
        "caption": "边缘推理管线：取流 → 检测 → 跟踪 → 指标聚合",
        "lang": "python",
        "code": """import time, collections

class EdgePipeline:
    \"\"\"按帧推进：检测→跟踪→姿态/表情→指标累加\"\"\"
    def __init__(self, detector, tracker, pose, expr, fps_target=15):
        self.det, self.trk, self.pose, self.expr = detector, tracker, pose, expr
        self.interval = 1.0 / fps_target
        self.stat = collections.defaultdict(lambda: {"frames": 0, "up": 0, "emo": collections.Counter()})

    def step(self, frame, ts):
        boxes, scores = self.det(frame)
        tracks = self.trk.update(boxes, frame)
        for tid, box in tracks.items():
            face = crop(frame, box)
            p = self.pose(face)
            e = self.expr(face)
            s = self.stat[tid]
            s["frames"] += 1
            if p is not None and abs(p) < 15.0:
                s["up"] += 1
            if e is not None:
                s["emo"][e] += 1
        return dict(self.stat)

    def run(self, stream):
        for frame, ts in stream:
            t0 = time.perf_counter()
            stat = self.step(frame, ts)
            cost = time.perf_counter() - t0
            if cost < self.interval:
                time.sleep(self.interval - cost)   # 控频，避免占满 CPU""",
    },
}


def formula_key(heading: str, classroom: bool = True) -> str:
    """按小节标题选择公式；classroom=False 时不会返回课堂/视觉专用公式。"""
    if classroom:
        if re.search(r"姿态|抬头", heading):
            return "headpose"
        if re.search(r"表情|损失|识别模型|训练", heading):
            return "atfl"
        if re.search(r"注意力|MCA|A2C2f|增强", heading, re.I):
            return "mca"
        if re.search(r"跟踪|关联|ID", heading):
            return "iou"
    if re.search(r"问卷|量表|信度|Cronbach", heading, re.I):
        return "cronbach"
    if re.search(r"诊断|灵敏度|特异度|检出|患病", heading):
        return "sens_spec"
    if re.search(r"比值比|风险比|logit|odds", heading, re.I):
        return "odds_ratio"
    if re.search(r"种群|生态|增长模型|细菌|细胞|病毒", heading):
        return "logistic_growth"
    if re.search(r"生产函数|柯布", heading):
        return "cobb_douglas"
    if re.search(r"稀释|溶液|浓度|摩尔", heading):
        return "dilution"
    if re.search(r"牛顿|力学|加速度|受力", heading):
        return "newton_second"
    if re.search(r"均值|标准差|描述统计|离散|分布", heading):
        return "mean_std"
    if re.search(r"相关(分析|性|系数|关系)", heading):
        return "corr"
    if re.search(r"回归|效应|实证", heading):
        return "baseline"
    if re.search(r"中介|机制", heading):
        return "mediation"
    if re.search(r"双重差分|政策|did", heading, re.I):
        return "did"
    if re.search(r"评估|融合|指标|权重|质量", heading):
        return "quality"
    if re.search(r"指数|测度", heading):
        return "index"
    return ""


def code_key(heading: str, classroom: bool = True) -> str:
    """按小节标题选择代码；classroom=False 时不会返回课堂/视觉专用代码。"""
    if classroom:
        if re.search(r"姿态|抬头", heading):
            return "headpose_impl"
        if re.search(r"表情|识别模型|训练", heading):
            return "atfl_impl"
        if re.search(r"注意力|MCA|增强", heading, re.I):
            return "mca_impl"
        if re.search(r"采集|预处理|数据|系统|实现|部署", heading):
            return "pipeline"
    if re.search(r"列联|卡方|交叉表", heading):
        return "chi2"
    if re.search(r"检验|显著|差异", heading):
        return "ttest"
    if re.search(r"描述|统计|样本|均值|相关", heading):
        return "describe"
    if re.search(r"中介|机制", heading):
        return "mediate"
    if re.search(r"稳健", heading):
        return "robust"
    if re.search(r"回归", heading):
        return "fe"
    return ""


def pick_formula(keys: list[str]) -> dict | None:
    for k in keys:
        if k in FORMULA_LIB:
            return {"key": k, **FORMULA_LIB[k]}
    return None


def pick_code(keys: list[str]) -> dict | None:
    for k in keys:
        if k in CODE_LIB:
            return {"key": k, **CODE_LIB[k]}
    return None


def latex_png(latex: str, name: str) -> str | None:
    """用 matplotlib mathtext 把公式渲染成 PNG（无需 LaTeX 环境）。"""
    try:
        fig = plt.figure(figsize=(0.01, 0.01))
        fig.text(0, 0, f"${latex}$", fontsize=15, color="#0f172a")
        path = CHART_DIR / f"{name}_eq.png"
        fig.savefig(path, dpi=200, bbox_inches="tight", pad_inches=0.12,
                    transparent=False, facecolor="white")
        plt.close(fig)
        return str(path)
    except Exception:
        return None
