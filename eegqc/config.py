"""配置读取：把 YAML 文件解析成 Python 对象。

为什么用 dataclass：
- 字段有类型和默认值，IDE 能补全，写错字段名会在构造时立刻报错；
- 比到处传 dict 更安全，读取 cfg.qc.peak_to_peak_uv 比 cfg["qc"]["peak_to_peak_uv"] 清楚。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class PreprocessConfig:
    l_freq: float = 0.5
    h_freq: float = 30.0
    resample: float | None = None
    reference: str = "average"


@dataclass
class QCConfig:
    peak_to_peak_uv: float = 150.0
    flat_std_uv: float = 0.5


@dataclass
class Config:
    preprocess: PreprocessConfig = field(default_factory=PreprocessConfig)
    qc: QCConfig = field(default_factory=QCConfig)


def load_config_text(text: str) -> Config:
    """解析 YAML文本，返回 Config 对象。
    """
    data: dict[str, Any] = yaml.safe_load(text) or {}

    unknown = set(data) - {'preprocess', 'qc'} 
    if unknown:
        raise ValueError(f"配置文件中有未知字段: {sorted(unknown)}")

    return Config(
        preprocess=PreprocessConfig(**data.get("preprocess", {})),
        qc=QCConfig(**data.get("qc", {})),
    )


def load_config(path: str | Path) -> Config:
    text = Path(path).read_text(encoding="utf-8")
    return load_config_text(text)