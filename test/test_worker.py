import app as app_module
import subprocess
import pytest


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


def test_execute_task_converts_timeout(monkeypatch):
    def fake_run(*args, **keyargs):
        raise subprocess.TimeoutExpired(cmd='task_runner', timeout=1)

    monkeypatch.setattr(app_module.subprocess, 'run', fake_run)

    with pytest.raises(TimeoutError):
        app_module.execute_task(1, 'a.edf', 'a.edf', 'default')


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

    def fake_run(cmd, **kwargs):
        return subprocess.CompletedProcess(
            cmd,
            returncode=0,
            stdout='',
            stderr='',
        )

    monkeypatch.setattr(app_module, 'REPORTS_DIR', tmp_path)
    monkeypatch.setattr(app_module.subprocess, 'run', fake_run)

    result = app_module.execute_task(
        1,
        'a.edf',
        'a.edf',
        'default',
    )

    assert result == str(report)


def test_lifespan_starts_and_stops_worker(client):
    # 普通写法：client = TestClient(app)只创建客户端，不触发 lifespan。
    with client:
        assert app_module.WORKER_THREAD is not None
        assert app_module.WORKER_THREAD.is_alive()

    assert not app_module.WORKER_THREAD.is_alive()