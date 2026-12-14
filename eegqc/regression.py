from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pandas as pd

from .config import Config
from .pipeline import process_one


NUMERIC_METRICS = ('peak_to_peak_uv', 'std_uv', 'std_raw_uv')
LABEL_METRICS = ('bad_ptp', 'flat_raw', 'flat_processed')


# 先用同一份输入跑两次，测出最大差异，再把这里的容差调到略高于它。
DEFAULT_TOLERANCE = {
    'peak_to_peak_uv': (1e-6, 1e-6), # 绝对误差, 相对误差
    'std_uv':(1e-6, 1e-6),
    'std_raw_uv':(1e-6, 1e-6),
}


def file_hash256(path:str | Path, chunk_size:int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as f:
        while chunk := f.read(chunk_size): #这一行相当于chunk = ...; while chunk:
            digest.update(chunk)
    return digest.hexdigest()


def build_baseline(
        edf_path:str | Path,
        cfg:Config,
        rule_set:str,
        rule_hash:str,
) -> dict[str, Any]:
    
    edf_path = Path(edf_path)
    # 这里用 TemporaryDirectory 的原因：
    # process_one 会写一个 CSV，我们只需要 CSV 的内容，不需要把它留在仓库里。读完就随临时目录删除。
    with TemporaryDirectory() as out_dir:
        result = process_one(str(edf_path), cfg, out_dir)
        metrics = pd.read_csv(result['metrics_csv'])

    # 读取csv文件里各通道的结果
    channels = []
    for row in metrics.to_dict(orient='records'):
        channels.append(
            {
                'channel':str(row['channel']),
                'peak_to_peak_uv':float(row['peak_to_peak_uv']),
                'std_uv':float(row['std_uv']),
                'std_raw_uv':float(row['std_raw_uv']),
                'bad_ptp':bool(row['bad_ptp']),
                'flat_raw':bool(row['flat_raw']),
                'flat_processed':bool(row['flat_processed']),
            }
        )

    return {
        'schema_version': 1,
        'file': {
            'name': edf_path.name,
            'sha256': file_hash256(edf_path),
        },
        'rule_set': rule_set,
        'rule_hash': rule_hash,
        'summary': {
            'n_channels': int(result['n_channels']),
            'sfreq': float(result['sfreq']),
        },
        'channels': channels,
    }


def save_baseline(baseline:dict[str, Any], path:str | Path) -> None:
    Path(path).write_text(
        json.dumps(baseline, ensure_ascii=False, indent=2) + '\n', # indent:缩进
        encoding='utf-8'
    )


def compare_baseline(
        baseline:dict[str, Any],
        candidate:dict[str, Any],
        tolerance:dict[str, tuple[float, float]] | None = None,
) -> list[str]:
    """
    比较回归测试baseline和candidate的结果差异，返回具体差异说明
    """
    tolerance = tolerance or DEFAULT_TOLERANCE
    issues: list[str] = []

    if baseline['schema_version'] != candidate['schema_version']:
        return [
            f"schema_version changed:"
            f"{baseline['schema_version']} -> {candidate['schema_version']}"
        ]

    if baseline['file']['sha256'] != candidate['file']['sha256']:
        return ['file sha256 changed: baseline和当前输入文件不是同一份文件']

    if baseline['rule_hash'] != candidate['rule_hash']:
        return ['rule hash changed: 当前输入是规则变更，应做影响分析']

    if baseline['summary'] != candidate['summary']:
        issues.append(
            f"summary changed: {baseline['summary']} -> {candidate['summary']}"
        )

    base = {item['channel']: item for item in baseline['channels']}
    cand = {item['channel']: item for item in candidate['channels']}

    for channel in sorted(base.keys() | cand.keys()):
        if channel not in base or channel not in cand:
            issues.append(f"{channel}: 通道只出现在一侧")
            continue

        for metric in NUMERIC_METRICS:
            expected = base[channel][metric]
            actual = cand[channel][metric]
            abs_tol, rel_tol = tolerance[metric]

            if math.isnan(expected) or math.isnan(actual):
                if not (math.isnan(expected) and math.isnan(actual)):
                    issues.append(
                        f"{channel}.{metric}: NaN状态变化" # NaN: Not a Number
                        f"{expected} -> {actual}"
                    )
                continue

            delta = abs(actual - expected)
            limit = abs_tol + rel_tol * abs(expected)

            if delta > limit:
                issues.append(
                    f"{channel}.{metric}: {expected:.6g} -> {actual:.6g}"
                    f"(delta={delta:.6g}, limit={limit:.6g})"
                )

        for metric in LABEL_METRICS:
            expected = bool(base[channel][metric])
            actual = bool(cand[channel][metric])
            if expected != actual:
                issues.append(
                    f"{channel}.{metric}: {expected} -> {actual}"
                )

    return issues