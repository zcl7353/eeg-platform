"""质控指标：从原始数据里算出每个通道的质量。

单位说明：MNE 内部用伏特（V）。人看的习惯是微伏（uV），所以要乘 1e6。
"""

from __future__ import annotations

import mne
import numpy as np
import pandas as pd
import scipy

def channel_metrics(
    raw: mne.io.BaseRaw,
    peak_to_peak_uv: float,
    flat_std_uv: float,
) -> pd.DataFrame:
    """计算通道级指标，返回一张表。

    列：
    - channel：通道名
    - peak_to_peak_uv：峰峰值，反映最大波动幅度
    - std_uv：标准差，反映整体能量
    - bad_ptp：峰峰值是否超过阈值
    - flat：标准差是否低于阈值（几乎无信号）
    """
    # get_data() 返回形状为 (通道数, 采样点数) 的二维数组
    data_uv = raw.get_data() * 1e6

    df = pd.DataFrame(
        {
            "channel": raw.ch_names,
            "peak_to_peak_uv": np.ptp(data_uv, axis=1),
            "std_uv": data_uv.std(axis=1),
        }
    )
    df["bad_ptp"] = df["peak_to_peak_uv"] > peak_to_peak_uv
    df["flat"] = df["std_uv"] < flat_std_uv
    return df


def bad_epoch_ratio(epochs: mne.Epochs, peak_to_peak_uv: float) -> float:
    """统计被标记为异常的试次比例。

    一个试次里只要有一个通道的峰峰值超过阈值，就认为这个试次异常。
    """
    data_uv = epochs.get_data() * 1e6          # (试次数, 通道数, 采样点数)
    per_channel = np.ptp(data_uv, axis=2)      # (试次数, 通道数)
    per_epoch = per_channel.max(axis=1)        # (试次数,)
    return float(np.mean(per_epoch > peak_to_peak_uv))
