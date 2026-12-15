import app as app_module
from eegqc.config import load_config
import pytest



def test_upload_saves_rule_snapshot(client):
    response = client.post(
        '/tasks',
        files= {'file': ('a.edf', b'x')},
        data = {'rule_set': 'default'}
    )
    assert response.status_code == 201

    task_id = response.json()['task_id']

    conn = app_module.connect_db()
    try:
        row = conn.execute(
            "SELECT rule_hash FROM tasks WHERE id = ?",
            (task_id,)
        ).fetchone()
    finally:
        conn.close()

    snapshot = app_module.RULE_SNAPSHOT_DIR / f'{row['rule_hash']}.yaml'

    assert row['rule_hash'] is not None
    assert snapshot.is_file()
    assert app_module.compute_rule_hash(snapshot) == row['rule_hash']


def test_execute_task_uses_snapshot_after_rule_changes(monkeypatch, tmp_path):
    original_text = (
        app_module.BASE_DIR / 'rules' / 'default.yaml'
    ).read_text('utf-8')

    # original_text 要在替换 RULES_DIR 之前读取，否则读的是临时规则目录。
    rules_dir = tmp_path / 'rules'
    rules_dir.mkdir()
    (rules_dir / 'default.yaml').write_text(original_text, encoding='utf-8')

    snapshot_dir = tmp_path / 'rule_snapshots'

    monkeypatch.setattr(app_module, 'RULES_DIR', rules_dir)
    monkeypatch.setattr(app_module, 'RULE_SNAPSHOT_DIR', snapshot_dir)
    monkeypatch.setattr(app_module, 'REPORTS_DIR', tmp_path)

    _, rule_hash = app_module.load_rule_set_with_snapshots('default')

    changed_text = original_text.replace('peak_to_peak_uv: 150.0', 
                                         'peak_to_peak_uv: 20.0')
    (rules_dir / 'default.yaml').write_text(changed_text, encoding='utf-8')

    # 修改临时规则文件后，先确认当前规则哈希已经变化。
    assert app_module.compute_rule_hash(rules_dir / 'default.yaml') != rule_hash

    task_dir = tmp_path / '1'
    task_dir.mkdir()
    report = task_dir / 'report.html'
    report.write_text('<html>ok</html>', encoding='utf-8')

    captured = {}

    # FakeRunner 用来捕获传给子进程的 request，避免真的启动 MNE。
    class FakeRunner:
        def run(self, request, timeout):
            captured.update(request)
            return {'ok': True, 'report_path': str(report)}

    monkeypatch.setattr(app_module, 'get_task_runner', lambda: FakeRunner())

    result = app_module.execute_task('1', 'a.edf', 'a.edf', 'default', rule_hash)

    assert result == str(report)

    # 断言 request['rule_path'] 指向 rule_snapshots/<hash>.yaml。
    # 如果 execute_task() 仍然使用 RULES_DIR / f'{rule_set}.yaml'，这个断言会失败。
    assert captured['rule_path'] == str(snapshot_dir / f'{rule_hash}.yaml')
    assert captured['rule_hash'] == rule_hash

    # 最后用 load_config(request['rule_path']) 读取实际执行时会加载的规则，
    # 阈值仍然为 150.0，说明执行使用的是旧快照。
    assert load_config(captured['rule_path']).qc.peak_to_peak_uv == 150.0


def test_execute_task_rejects_missing_snapshot(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, 'RULE_SNAPSHOT_DIR', tmp_path)

    def unexpected_runner():
        raise AssertionError('runner should not be called')

    monkeypatch.setattr(app_module, 'get_task_runner', unexpected_runner)

    with pytest.raises(RuntimeError, match='rule snapshot not found'):
        # 'aaaaaaaaaaaa'是12位小写十六进制字符，可以通过格式校验
        app_module.execute_task(
            1, 'a.edf', 'a.edf', 'default', 'aaaaaaaaaaaa'
        )


def test_worker_passes_recorded_rule_hash(client, monkeypatch):
    captured = {}

    def fake_execute(
        task_id, stored_path, original_name, rule_set, rule_hash
    ):
        captured['rule_hash'] = rule_hash
        return None

    monkeypatch.setattr(app_module, 'execute_task', fake_execute)

    conn = app_module.connect_db()
    try:
        conn.execute(
            "INSERT INTO tasks "
            "(status, filename, stored_path, rule_set, rule_hash) "
            "VALUES ('queued', 'a.edf', 'uploads/a.edf', 'default', ?)",
            ('0123456789ab',),
        )
        conn.commit()
    finally:
        conn.close()

    assert app_module.worker_once() is True
    assert captured['rule_hash'] == '0123456789ab'
