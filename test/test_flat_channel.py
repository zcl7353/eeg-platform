from pathlib import Path
import mne
import numpy as np
import pandas as pd
import pytest

from eegqc.config import Config
from eegqc.pipeline import process_one


@pytest.mark.integration
def test_flat_channel_detected_before_preprocessing(tmp_path:Path):
    sfreq = 100.0
    n_times = 400
    t = np.arange(n_times) / sfreq

    # 模拟三通道数据
    data = np.vstack([
        np.zeros(n_times),                  # Fz:全零
        10e-6 * np.sin(2 * np.pi * 10 * t), # Cz:10Hz
        10e-6 * np.sin(2 * np.pi * 12 * t), # Pz:12Hz
    ])
    info = mne.create_info(['Fz', 'Cz', 'Pz'], sfreq=sfreq, ch_types='eeg')
    raw = mne.io.RawArray(data, info, verbose='ERROR')

    edf_path = tmp_path / 'flat_channel.edf'
    raw.export(edf_path, fmt='edf', verbose='ERROR')

    result = process_one(str(edf_path), Config(), str(tmp_path / 'out'))

    assert result['flat_channels'] == 1

    metrics = pd.read_csv(result['metrics_csv'])
    fz = metrics.loc[metrics['channel'] == 'Fz'].iloc[0]

    assert bool(fz['flat_raw']) is True
    assert bool(fz['flat_processed']) is False