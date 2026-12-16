from pathlib import Path

import mne
import numpy as np
import pytest
from fastapi.testclient import TestClient

import app as app_module

PUBLIC_EDF = (
    Path(__file__).resolve().parents[1]
    / "data/raw/eegmmidb/S001/S001R01.edf"
)


@pytest.fixture()
def real_client(client_class, tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "DB_PATH", tmp_path / "tasks.db")
    monkeypatch.setattr(app_module, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(app_module, "REPORTS_DIR", tmp_path / "reports")
    monkeypatch.setattr(app_module, 'RULE_SNAPSHOT_DIR', tmp_path / 'rule_snapshots')
    app_module.UPLOAD_DIR.mkdir()
    app_module.REPORTS_DIR.mkdir()
    app_module.init_db()
    client = client_class(app_module.app)

    try:
        yield client
    # 不加清理的话，测试结束后常驻子进程会留在后台。
    finally:
        app_module.close_task_runner()


@pytest.fixture()
def synthetic_edf(tmp_path):
    info = mne.create_info(["Fz", "Cz", "Pz"], sfreq=100.0, ch_types="eeg")
    data = np.zeros((3, 200))
    raw = mne.io.RawArray(data, info, verbose="ERROR")

    path = tmp_path / "synthetic.edf"
    raw.export(path, fmt="edf", verbose="ERROR")
    return path


@pytest.mark.integration
def test_real_edf_processing(real_client, synthetic_edf):
    with synthetic_edf.open("rb") as file:
        response = real_client.post(
            "/tasks",
            files={
                "file": (
                    "synthetic.edf",
                    file,
                    "application/octet-stream",
                )
            },
        )

    assert response.status_code == 201
    task_id = response.json()["task_id"]

    task = real_client.get(f"/tasks/{task_id}").json()
    assert task["status"] == "succeeded"
    assert task["error"] is None
    assert task["result_path"]

    report = real_client.get(f"/tasks/{task_id}/report")
    assert report.status_code == 200
    assert "synthetic.edf" in report.text
    assert "100.0" in report.text

    csv_path = Path(task["result_path"]).parent / "synthetic_channels.csv"
    assert csv_path.exists()
    rows = csv_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(rows) == 4
    assert "Fz" in rows[1]


@pytest.mark.integration
@pytest.mark.skipif(
    not PUBLIC_EDF.exists(),
    reason="public EEGMMIDB EDF not downloaded",
)
def test_public_edf_processing(real_client):
    with PUBLIC_EDF.open("rb") as file:
        response = real_client.post(
            "/tasks",
            files={
                "file": (
                    "S001R01.edf",
                    file,
                    "application/octet-stream",
                )
            },
        )

    assert response.status_code == 201
    task_id = response.json()["task_id"]

    task = real_client.get(f"/tasks/{task_id}").json()
    assert task["status"] == "succeeded"
    assert task["error"] is None

    report = real_client.get(f"/tasks/{task_id}/report")
    assert report.status_code == 200
    assert "S001R01.edf" in report.text
    assert "160.0" in report.text



@pytest.mark.integration
@pytest.mark.parametrize('value', [np.nan, np.inf, -np.inf])
def test_reject_nonfinite_eeg(real_client, tmp_path, value):

    # 构造三个 EEG 通道
    info = mne.create_info(
        ['Fz', 'Cz', 'Pz'],
        100.0,
        'eeg'
    )

    data = np.zeros((3, 400))

    # 在第一个通道注入异常值
    data[0, 20] = value

    raw = mne.io.RawArray(data, info, verbose='ERROR')

    path = tmp_path / 'invalid_raw.fif'
    raw.save(path, verbose='ERROR')

    # 上传文件
    response = real_client.post(
        '/tasks',
        files={'file': (path.name, path.read_bytes())}
    )

    assert response.status_code == 201

    # 查询任务状态
    task_id = response.json()['task_id']
    task = real_client.get(f'/tasks/{task_id}').json()

    assert task['status'] == 'failed'
    assert 'EEG data contains NaN or Inf' in task['error']
    assert task['result_path'] is None

    # 不应该生成无效的 CSV
    assert not list(app_module.REPORTS_DIR.rglob('*.csv'))