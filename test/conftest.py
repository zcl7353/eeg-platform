import pytest
from fastapi.testclient import TestClient

import app as app_module


class DrainingTestClient(TestClient):
    # DrainingTestClient 在每次 HTTP 请求后手动把队列跑空。这样：
    # 上传接口仍然返回 queued
    # 测试读取数据库时任务已经处理完
    # 测试结果确定，不依赖线程调度
    def request(self, *args, **kwargs):
        response = super().request(*args, **kwargs)

        while app_module.worker_once():
            pass

        return response


@pytest.fixture()
def client_class():
    return DrainingTestClient


@pytest.fixture()
def client(client_class, tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, 'DB_PATH', tmp_path / 'tasks.db')
    monkeypatch.setattr(app_module, 'UPLOAD_DIR', tmp_path / 'uploads')
    monkeypatch.setattr(app_module, 'REPORTS_DIR', tmp_path / 'reports')
    monkeypatch.setattr(app_module, 'RULE_SNAPSHOT_DIR', tmp_path / 'rule_snapshots')
    app_module.UPLOAD_DIR.mkdir()
    app_module.REPORTS_DIR.mkdir()
    app_module.init_db()

    def fake_execute(task_id, stored_path, original_name, rule_set, rule_hash):
        return None

    monkeypatch.setattr(app_module, 'execute_task', fake_execute)
    return client_class(app_module.app)
