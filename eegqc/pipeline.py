"""处理流程：读取、预处理、算指标、写结果。

单文件处理和批量处理分成两层：
- process_one 只关心一个文件，方便单独测试；
- process_directory 负责遍历目录、并发、错误隔离。
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from .config import Config
from .loader import SUPPORTED_SUFFIXES, load_raw
from .qc import channel_metrics

import numpy as np
import mne



def preprocess(raw: mne.io.BaseRaw, cfg: Config) -> mne.io.BaseRaw:
    """按配置做重参考、滤波、降采样。
    """
    if cfg.preprocess.reference == "average":

        # 获取可以参与平均参考的 EEG 通道
        eeg_picks = mne.pick_types(
            raw.info,
            meg=False,
            eeg=True,
            exclude='bads'
        )
        # 为什么不直接使用 len(raw.ch_names)？
        # 因为文件中可能包含其他类型的通道, 如标记刺激的通道。
        if len(eeg_picks) < 2:
            raise ValueError(
                'Average reference requires at least 2 usable EEG channels'
            )

        raw.set_eeg_reference("average", verbose="ERROR")

    else:
        raw.set_eeg_reference(
            [cfg.preprocess.reference],
            verbose="ERROR"
        )

    raw.filter(
        cfg.preprocess.l_freq,
        cfg.preprocess.h_freq,
        verbose="ERROR"
    )

    if cfg.preprocess.resample:
        raw.resample(cfg.preprocess.resample, verbose="ERROR")

    return raw


def process_one(path: str, cfg: Config, out_dir: str) -> dict[str, Any]:
    """处理单个文件，返回一条汇总记录。"""
    path = Path(path)
    raw = load_raw(path)

    # 在平均参考和滤波之前，先算采集阶段的指标。
    raw_uv = raw.get_data() * 1e6

    # 平均参考和滤波之前检查数据有效性
    if not np.isfinite(raw_uv).all():
        raise ValueError('EEG data contains NaN or Inf')

    raw_std = raw_uv.std(axis=1)
    raw_flat = raw_std < cfg.qc.flat_std_uv

    raw = preprocess(raw, cfg)
    metrics = channel_metrics(
        raw,
        cfg.qc.peak_to_peak_uv,
        cfg.qc.flat_std_uv,
    )
    metrics = metrics.rename(columns={'flat':'flat_processed'})

    metrics['std_raw_uv'] = raw_std
    metrics['flat_raw'] = raw_flat

    # 采集阶段已经平坦的通道，不再因为平均参考放大而被标成异常。
    metrics.loc[metrics['flat_raw'], 'bad_ptp'] = False

    out_path = Path(out_dir) / f"{path.stem}_channels.csv"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    metrics.to_csv(out_path, index=False)

    return {
        "file": path.name,
        "n_channels": len(raw.ch_names),
        "sfreq": float(raw.info["sfreq"]),
        "bad_channels": int(metrics["bad_ptp"].sum()),
        "flat_channels": int(metrics["flat_raw"].sum()),
        'flat_channels_processed': int(metrics['flat_processed'].sum()),
        "metrics_csv": str(out_path),
        "status": "ok",
    }


def _safe_process(path: Path, cfg: Config, out_dir: Path) -> dict[str, Any]:
    """包一层异常处理：单个文件失败不能影响整批。"""
    try:
        return process_one(str(path), cfg, str(out_dir))
    except Exception as exc:  # noqa: BLE001
        return {
            "file": Path(path).name,
            "status": "failed",
            "error": f"{type(exc).__name__}: {exc}",
        }


def process_directory(
    input_dir: str | Path,
    output_dir: str | Path,
    cfg: Config,
    workers: int | None = None,
) -> list[dict[str, Any]]:
    """遍历目录并处理所有支持的文件。

    workers=1 时串行执行，便于调试和测试；
    workers>1 时用进程池，每个进程处理一个文件，互不阻塞。
    """
    input_dir = Path(input_dir)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    files = sorted(
        p for p in input_dir.rglob("*") if p.suffix.lower() in SUPPORTED_SUFFIXES
    )

    results: list[dict[str, Any]] = []
    if workers == 1:
        for f in files:
            results.append(_safe_process(f, cfg, output_dir))
        return results

    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_safe_process, f, cfg, output_dir): f for f in files}
        for fut in as_completed(futures):
            results.append(fut.result())

    return results
