"""文件读取：按扩展名选择 MNE 的读取函数。"""

from __future__ import annotations

from pathlib import Path

import mne

# 扩展名 -> 读取函数。新增格式只需要在这里加一行。
READERS = {
    ".edf": mne.io.read_raw_edf,
    ".bdf": mne.io.read_raw_bdf,
    ".fif": mne.io.read_raw_fif,
    ".set": mne.io.read_raw_eeglab,
}

SUPPORTED_SUFFIXES = tuple(READERS)


def load_raw(path: str | Path) -> mne.io.BaseRaw:
    """读取一个脑电文件，返回统一格式的对象。

    preload=True 表示把数据一次性读进内存，后续滤波和统计都在内存里做，
    避免反复读磁盘。代价是内存占用随文件大小增长。
    """
    path = Path(path)
    reader = READERS.get(path.suffix.lower())
    if reader is None:
        raise ValueError(f"不支持的文件格式: {path.suffix}")

    return reader(str(path), preload=True, verbose="ERROR")
