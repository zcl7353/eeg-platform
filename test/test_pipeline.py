import mne
import numpy as np
import pytest

from eegqc.config import Config
from eegqc.pipeline import preprocess


@pytest.mark.parametrize('types', [
    ['eeg'],
    ['eeg', 'stim'],
])
def test_average_reference_rejects_one_eeg(types):

    # 创建通道信息
    info = mne.create_info(
        len(types),
        sfreq=100,
        ch_types=types
    )

    # 构造模拟数据
    data = np.zeros((len(types), 400))
    data[0, 20] = 200e-6

    raw = mne.io.RawArray(
        data,
        info,
        verbose='ERROR'
    )

    # 验证可用 EEG 通道不足时抛出异常
    with pytest.raises(
        ValueError,
        match='at least 2 usable EEG channels'
    ):
        preprocess(raw, Config())