import app as app_module
import subprocess
import pytest
import sqlite3
import threading

def test_worker_once_processes_one_task(client):
    conn = app_module.connect_db()
    try:
        cur = conn.execute(
            "INSERT INTO tasks "
            "(status, filename, stored_path, rule_set) "
            "VALUES ('queued', 'a.edf', 'uploads/a.edf', 'default')"
        )
        task_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()

    assert app_module.worker_once() is True

    conn = app_module.connect_db()
    try:
        row = conn.execute(
            "SELECT status, attempts FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
    finally:
        conn.close()

    assert row['status'] == 'succeeded'
    assert row['attempts'] == 1

    assert app_module.worker_once() is False


def test_worker_once_processes_only_one_task(client):
    conn = app_module.connect_db()
    try:
        conn.execute(
            "INSERT INTO tasks "
            "(status, filename, stored_path, rule_set) "
            "VALUES ('queued', 'a.edf', 'uploads/a.edf', 'default')"
        )
        conn.execute(
            "INSERT INTO tasks "
            "(status, filename, stored_path, rule_set) "
            "VALUES ('queued', 'b.edf', 'uploads/b.edf', 'default')"
        )
        conn.commit()
    finally:
        conn.close()

    assert app_module.worker_once() is True
    assert app_module.worker_once() is True
    assert app_module.worker_once() is False


def test_worker_retries_then_succeeds(client, monkeypatch):
    calls = {'count': 0}

    def flaky_execute(*args, **kwargs):
        calls['count'] += 1
        if calls['count'] == 1:
            raise RuntimeError('boom')
        return '/tmp/report/html'

    monkeypatch.setattr(app_module, 'execute_task', flaky_execute)

    conn = app_module.connect_db()
    try:
        cur = conn.execute(
            "INSERT INTO tasks "
            "(status, filename, stored_path, rule_set) "
            "VALUES ('queued', 'retry.edf', 'uploads/retry.edf', 'default')"
        )
        task_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()

    assert app_module.worker_once() is True

    conn = app_module.connect_db()
    try:
        row = conn.execute(
            "SELECT status, attempts, error FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
    finally:
        conn.close()

    assert row['status'] == 'queued'
    assert row['attempts'] == 1
    assert 'RuntimeError' in row['error']

    assert app_module.worker_once() is True

    conn = app_module.connect_db()
    try:
        row = conn.execute(
            "SELECT status, attempts FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
    finally:
        conn.close()

    assert row['status'] == 'succeeded'
    assert row['attempts'] == 2


def test_worker_fails_after_max_attempts(client, monkeypatch):
    monkeypatch.setattr(app_module, 'MAX_ATTEMPTS', 2)

    def always_fail(*args, **kwargs):
        raise RuntimeError('boom')

    monkeypatch.setattr(app_module, 'execute_task', always_fail)

    conn = app_module.connect_db()
    try:
        cur = conn.execute(
            "INSERT INTO tasks "
            "(status, filename, stored_path, rule_set) "
            "VALUES ('queued', 'bad.edf', 'uploads/bad.edf', 'default')"
        )
        task_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()

    assert app_module.worker_once() is True
    assert app_module.worker_once() is True

    conn = app_module.connect_db()
    try:
        row = conn.execute(
            "SELECT status, attempts, finished_at "
            "FROM tasks WHERE id =?",
            (task_id,),
        ).fetchone()
    finally:
        conn.close()

    assert row['status'] == 'failed'
    assert row['attempts'] == 2
    assert row['finished_at'] is not None


def test_execute_task_converts_timeout(monkeypatch, tmp_path):
    class FakeRunner:
        def run(*args, **keyargs):
            raise TimeoutError('task exceeded 300s')

    monkeypatch.setattr(app_module, 'get_task_runner', lambda: FakeRunner())
    monkeypatch.setattr(app_module, 'resolve_rule_snapshot', lambda rule_hash: tmp_path / 'rule.yaml')

    with pytest.raises(TimeoutError):
        app_module.execute_task(1, 'a.edf', 'a.edf', 'default', 'aaaaaaaaaaaa')


def test_worder_retries_on_timeout(client, monkeypatch):
    def timeout_execute(*args, **kwargs):
        raise TimeoutError('task exceeded 300 seconds')

    monkeypatch.setattr(app_module, 'execute_task', timeout_execute)

    conn = app_module.connect_db()
    try:
        cur = conn.execute(
            "INSERT INTO tasks "
            "(status, filename, stored_path, rule_set) "
            "VALUES ('queued', 'slow.edf', 'uploads/slow.edf', 'default')"
        )
        task_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()

    assert app_module.worker_once() is True

    conn = app_module.connect_db()
    try:
        row = conn.execute(
            "SELECT status, attempts, error FROM tasks WHERE id =?",
            (task_id, ),
        ).fetchone()
    finally:
        conn.close()

    assert row['status'] == 'queued'
    assert row['attempts'] == 1
    assert 'TimeoutError' in row['error']


def test_execute_task_returns_report(monkeypatch, tmp_path):
    task_dir = tmp_path / '1'
    task_dir.mkdir()
    report = task_dir / 'report.html'
    report.write_text('<html>ok</html>', encoding='utf-8')

    snapshot_dir = tmp_path / 'rule_snapshots' 
    snapshot_dir.mkdir()

    monkeypatch.setattr(app_module, 'REPORTS_DIR', tmp_path)
    monkeypatch.setattr(app_module, 'RULE_SNAPSHOT_DIR', snapshot_dir)

    source = app_module.BASE_DIR / 'rules' / 'default.yaml'
    rule_hash = app_module.compute_rule_hash(source)
    snapshot = snapshot_dir / f'{rule_hash}.yaml'
    snapshot.write_bytes(source.read_bytes())

    captured = {}
    class FakeRunner:
        def run(self, request, timeout):
            captured.update(request)
            return {'ok': True, 'report_path': str(report)}

    monkeypatch.setattr(app_module, 'get_task_runner', lambda: FakeRunner())

    result = app_module.execute_task(
        task_id=1,
        original_name='a.edf',
        stored_path='a.edf',
        rule_set='default',
        rule_hash=rule_hash,
    )

    assert result == str(report)
    assert captured['rule_path'] == str(snapshot)
    assert captured['rule_hash'] == rule_hash


def test_lifespan_starts_and_stops_worker(client):
    # 普通写法：client = TestClient(app)只创建客户端，不触发 lifespan。
    with client:
        assert app_module.WORKER_THREAD is not None
        assert app_module.WORKER_THREAD.is_alive()

    assert not app_module.WORKER_THREAD.is_alive()


def test_worker_retries_state_write(client, monkeypatch):

    monkeypatch.setattr(app_module, 'WORKER_STOP', threading.Event())

    original = app_module.finish_task
    writes = 0

    def locker_once(*args, **kwargs):
        nonlocal writes
        writes += 1

        # 第一次写入时模拟数据库被锁定
        if writes == 1:
            exc = sqlite3.OperationalError('database is locked')
            exc.sqlite_errorcode = sqlite3.SQLITE_BUSY
            raise exc
        
        # 第二次正常写入
        return original(*args, **kwargs)

    monkeypatch.setattr(app_module, 'finish_task', locker_once)

    response = client.post(
        '/tasks',
        files={'file': ('a.edf', b'a')}
    )
    
    task_id = response.json()['task_id']
    task = client.get(f'/tasks/{task_id}').json()

    assert writes == 2
    assert task['status'] == 'succeeded'
    assert task['attempts'] == 1
