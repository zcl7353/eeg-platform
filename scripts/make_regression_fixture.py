from pathlib import Path

import mne
import numpy as np

OUT = (Path(__file__).resolve().parents[1] / 'test/fixtures/regression.edf') #parents[1]代表第二级父文件夹
OUT_BAD = (Path(__file__).resolve().parents[1] / 'test/fixtures/regression_bad.edf')
OUT_NORMAL = (Path(__file__).resolve().parents[1] / 'test/fixtures/regression_normal.edf')


def main() -> None:
    sfreq = 100.0
    t = np.arange(300) / sfreq

    data =  np.vstack(
        [
            np.zeros_like(t),
            20e-6 * np.sin(2 * np.pi * 10 * t),
            30e-6 * np.sin(2 * np.pi * 12 * t),
        ]
    )

    data_bad =  np.vstack(
        [
            np.zeros_like(t),
            200e-6 * np.sin(2 * np.pi * 10 * t),
            30e-6 * np.sin(2 * np.pi * 12 * t),
        ]
    )

    data_normal = np.vstack(
        [
            10e-6 * np.sin(2 * np.pi * 10 * t),
            20e-6 * np.sin(2 * np.pi * 10 * t),
            30e-6 * np.sin(2 * np.pi * 12 * t),
        ]
    )

    info = mne.create_info(['Fz', 'Cz', 'Pz'], sfreq=sfreq, ch_types='eeg')
    raw = mne.io.RawArray(data, info, verbose='ERROR')
    raw_bad = mne.io.RawArray(data_bad, info, verbose='ERROR')
    raw_normal = mne.io.RawArray(data_normal,info,verbose='ERROR')

    OUT.parent.mkdir(parents=True, exist_ok=True)
    raw.export(OUT, fmt='edf', overwrite=True, verbose='ERROR')
    raw_bad.export(OUT_BAD, fmt='edf', overwrite=True, verbose='ERROR')
    raw_normal.export(OUT_NORMAL, fmt='edf', overwrite=True, verbose='ERROR')

    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")
    print(f"wrote {OUT_BAD} ({OUT_BAD.stat().st_size} bytes)")
    print(f'wrote {OUT_NORMAL} 'f'({OUT_NORMAL.stat().st_size} bytes)')

if __name__ == '__main__':
    main()