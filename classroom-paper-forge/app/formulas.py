# -*- coding: utf-8 -*-
"""公式库（全部标明依据等级）

依据等级分三类：
  standard  经典文献，公式形式固定，写在教科书里
  paper     特定论文提出，有明确出处，公式按原文
  this      本文按设计需要定义，非引用
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

FORMULAS = {
    # ---------------- 经典 ----------------
    "conv": {
        "caption": "二维卷积运算",
        "latex": r"y_{i,j}=\sum_{c=1}^{C}\sum_{m=0}^{K-1}\sum_{n=0}^{K-1}"
                 r"w_{c,m,n}\cdot x_{c,i+m,j+n}+b",
        "meaning": "K 为卷积核尺寸，C 为输入通道数。局部连接与权值共享使参数量与图像尺寸解耦。",
        "source": "卷积网络的标准定义，见 LeCun 等 1998 年的经典表述",
        "evidence": "standard",
    },
    "residual": {
        "caption": "残差连接",
        "latex": r"y=\mathcal{F}(x,\{W_i\})+x",
        "meaning": "恒等映射使梯度可跨层回传，网络加深时至少不退步。",
        "source": "He 等，Deep Residual Learning for Image Recognition，CVPR 2016",
        "evidence": "standard",
    },
    "dilated_rf": {
        "caption": "空洞卷积的有效感受野",
        "latex": r"R_{eff}=\left(K-1\right)\cdot d+1",
        "meaning": "d 为膨胀率；不增加参数、不额外下采样即可扩大感受野。",
        "source": "Yu 与 Koltun，Multi-Scale Context Aggregation by Dilated Convolutions，ICLR 2016",
        "evidence": "standard",
    },
    "focal": {
        "caption": "焦点损失",
        "latex": r"L_{FL}=-\frac{1}{N}\sum_{i=1}^{N}\alpha_{i}"
                 r"\left(1-p_{t,i}\right)^{\gamma}\log p_{t,i}",
        "meaning": "γ 为固定的聚焦参数，调制因子压低易分样本的梯度贡献。",
        "source": "Lin 等，Focal Loss for Dense Object Detection，ICCV 2017",
        "evidence": "standard",
    },
    "kalman": {
        "caption": "卡尔曼滤波的位置预测与协方差更新",
        "latex": r"\hat{x}_{t}=F\hat{x}_{t-1},\qquad P_{t}=FP_{t-1}F^{\top}+Q",
        "meaning": "F 为状态转移矩阵，Q 为过程噪声协方差，用于预测目标在下一帧的位置。",
        "source": "卡尔曼滤波的标准形式，跟踪领域的通用写法",
        "evidence": "standard",
    },
    "entropy_w": {
        "caption": "熵权法权重",
        "latex": r"w_{j}=\frac{1-e_{j}}{\sum_{k=1}^{m}\left(1-e_{k}\right)},\quad "
                 r"e_{j}=-\frac{1}{\ln n}\sum_{i=1}^{n}p_{ij}\ln p_{ij}",
        "meaning": "离散程度大的指标携带更多区分信息，因而获得更高权重。",
        "source": "熵权法的通行形式，见多指标综合评价类文献",
        "evidence": "standard",
    },

    # ---------------- 有明确出处的论文 ----------------
    "star": {
        "caption": "星运算（star operation）",
        "latex": r"\left(W_{1}^{\top}X+B_{1}\right)\ast\left(W_{2}^{\top}X+B_{2}\right)",
        "meaning": "两支线性变换逐元素相乘。合并偏置后可展开为 "
                   r"$\sum_{i}\sum_{j}w_{1}^{i}w_{2}^{j}x^{i}x^{j}$，"
                   r"在 d 维输入上生成约 $(d/\sqrt{2})^{2}$ 个线性独立的隐式维度，"
                   "而计算开销与单支卷积相当。",
        "source": "Ma 等，Rewrite the Stars，CVPR 2024（StarNet）",
        "evidence": "paper",
    },
    "star_multi": {
        "caption": "星运算的多层堆叠",
        "latex": r"O_{l}=W_{l,1}^{\top}O_{l-1}\ast W_{l,2}^{\top}O_{l-1}"
                 r"\in\mathbb{R}^{\left(d/\sqrt{2}\right)^{2^{l}}}",
        "meaning": "隐式维度随层数指数增长，几层之后即接近无限维，这是星运算表达能力的主要来源。",
        "source": "同上，Ma 等 CVPR 2024 第 3 节",
        "evidence": "paper",
    },
    "coord_pool": {
        "caption": "坐标注意力的方向分解池化",
        "latex": r"z_{c}^{h}(h)=\frac{1}{W}\sum_{0\leq i<W}x_{c}(h,i),\qquad "
                 r"z_{c}^{w}(w)=\frac{1}{H}\sum_{0\leq j<H}x_{c}(j,w)",
        "meaning": "把全局池化拆成沿宽度与沿高度两个一维池化，分别保留竖直与水平方向的位置信息，"
                   "这是方向敏感注意力的基本做法。",
        "source": "Hou 等，Coordinate Attention for Efficient Mobile Network Design，CVPR 2021",
        "evidence": "paper",
    },
    "coord_out": {
        "caption": "坐标注意力的输出形式",
        "latex": r"y_{c}(i,j)=x_{c}(i,j)\times g_{c}^{h}(i)\times g_{c}^{w}(j)",
        "meaning": "两组方向权重分别作用于原特征的行与列，等价于给出坐标感知的注意力。",
        "source": "同上，Hou 等 CVPR 2021",
        "evidence": "paper",
    },
    "tfl_obj": {
        "caption": "阈值焦点损失：目标侧（p_t ≤ 0.5）",
        "latex": r"L_{TFL}=-\left(\lambda-p_{t}\right)^{\eta}\log p_{t},\quad p_{t}\leq 0.5",
        "meaning": "以 0.5 为界把样本分成两侧。目标侧用 (λ−p_t) 作底数，λ 为大于 1 的超参数，"
                   "使困难样本的梯度不被过度压制。",
        "source": "arXiv:2307.14723（红外小目标检测）",
        "evidence": "paper",
    },
    "tfl_bg": {
        "caption": "阈值焦点损失：背景侧（p_t > 0.5）",
        "latex": r"L_{TFL}=-\left(1-p_{t}\right)^{\gamma}\log p_{t},\quad p_{t}>0.5",
        "meaning": "背景侧沿用焦点损失的形式，γ 为固定的聚焦参数。",
        "source": "arXiv:2307.14723",
        "evidence": "paper",
    },
    "atfl_obj": {
        "caption": "自适应阈值焦点损失：目标侧（p_t ≤ 0.5）",
        "latex": r"L_{ATFL}=-\left(\lambda-p_{t}\right)^{-\ln p_{t}}\log p_{t},\quad p_{t}\leq 0.5",
        "meaning": r"指数取 $\eta=-\ln p_{t}$，由当前预测概率直接给出，不再手工设定。",
        "source": "arXiv:2307.14723；本文将其由红外小目标迁移至课堂表情分类",
        "evidence": "paper",
    },
    "atfl_bg": {
        "caption": "自适应阈值焦点损失：背景侧（p_t > 0.5）",
        "latex": r"L_{ATFL}=-\left(1-p_{t}\right)^{-\ln\hat{p}_{c}}\log p_{t},\quad p_{t}>0.5",
        "meaning": r"指数取 $\gamma=-\ln\hat{p}_{c}$，其中 "
                   r"$\hat{p}_{c}=0.05\cdot\frac{1}{t-1}\sum_{i=0}^{t-1}\overline{p_{i}}"
                   r"+0.95\cdot p_{t}$ 为历史预测均值与当前预测的滑动混合，随训练进程自动调整。",
        "source": "arXiv:2307.14723",
        "evidence": "paper",
    },

    # ---------------- 本文定义 ----------------
    "cost": {
        "caption": "跟踪关联代价（本文定义）",
        "latex": r"c_{ij}=\lambda\left(1-\mathrm{IoU}_{ij}\right)"
                 r"+\left(1-\lambda\right)\frac{1-\cos\left(f_{i},f_{j}\right)}{2}",
        "meaning": "λ 平衡空间连续性与外观相似度。课堂静坐场景下速度分量趋零，"
                   "需调高外观项权重以区分相邻座位。",
        "source": "本文按任务需要定义，形式参照检测驱动跟踪的通行做法",
        "evidence": "this",
    },
    "raise_rate": {
        "caption": "抬头率（本文定义）",
        "latex": r"R=\frac{\left|\left\{t:\theta_{t}<\theta_{0}\ \wedge\ c_{t}\geq c_{0}\right\}\right|}"
                 r"{\left|\left\{t:c_{t}\geq c_{0}\right\}\right|}",
        "meaning": "θ₀ 为抬头角阈值，c₀ 为置信度下限。不可判读帧从分子分母同时剔除，"
                   "避免长时间伏案的学生因分母被无效帧撑大而得到虚低的比例。",
        "source": "本文定义，用于把抬头判断转化为可复核的比例",
        "evidence": "this",
    },
    "quality": {
        "caption": "课堂质量指数的合成（本文定义）",
        "latex": r"Q=\sum_{k=1}^{m}\left(w_{k}^{s}\alpha+w_{k}^{o}\left(1-\alpha\right)\right)"
                 r"\tilde{x}_{k}",
        "meaning": r"$w^{s}$ 为专家打分权重，$w^{o}$ 为熵权法权重，α 为两者的混合系数；"
                   r"$\tilde{x}_{k}$ 为极差标准化后的子指标。",
        "source": "本文定义，组合赋权的思路参照多指标评价的常规做法",
        "evidence": "this",
    },
}

if __name__ == "__main__":
    for k, v in FORMULAS.items():
        print(f"{v['evidence']:9s} {k:12s} {v['caption']}")
