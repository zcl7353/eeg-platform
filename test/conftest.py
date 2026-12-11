import pytest
from fastapi.testclient import TestClient

import app as app_module


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, 'DB_PATH', tmp_path / 'tasks.db')
    monkeypatch.setattr(app_module, 'UPLOAD_DIR', tmp_path / 'uploads')
    monkeypatch.setattr(app_module, 'REPORTS_DIR', tmp_path / 'reports')
    app_module.UPLOAD_DIR.mkdir()
    app_module.REPORTS_DIR.mkdir()
    app_module.init_db()

    def fake_process(task_id, stored_path, original_name, rule_set):
        app_module.update_task(task_id, 'succeeded')

    monkeypatch.setattr(app_module, 'process_task', fake_process)
    return TestClient(app_module.app)
