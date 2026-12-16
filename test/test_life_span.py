import app as app_module

import time
import threading



def test_lifespan_initializes_database(
    client_class,
    monkeypatch,
    tmp_path,
):
    monkeypatch.setattr(app_module, 'DB_PATH', tmp_path / 'fresh.db')
    monkeypatch.setattr(app_module, 'start_worker', lambda: None)

    with client_class(app_module.app):
        conn = app_module.connect_db()
        try:
            row = conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name = 'tasks'"
            ).fetchone()
        finally:
            conn.close()

        assert row is not None


def test_lifespan_recovers_running_tasks(client_class, monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, 'DB_PATH', tmp_path / 'tasks.db')
    monkeypatch.setattr(app_module, 'start_worker', lambda: None)

    app_module.init_db()

    conn = app_module.connect_db()
    try:
        conn.execute(
            "INSERT INTO tasks "
            "(status, filename, stored_path, rule_set)"
            "VALUES ('running', 'a.edf', 'uploads/a.edf', 'default')"
        )
        conn.commit()
    finally:
        conn.close()

    # 用 with client_class(app_module.app) 触发 lifespan。
    # start_worker 被替换为空函数，避免 worker 在测试中马上把恢复的 queued 任务领走，影响断言。
    with client_class(app_module.app):
        conn = app_module.connect_db()
        try:
            row = conn.execute(
                "SELECT status FROM tasks WHERE filename = ?",
                ('a.edf',)
            ).fetchone()
        finally:
            conn.close()

        assert row['status'] == 'queued'


def test_stop_worker_waits_for_running_task(client, monkeypatch):
    """
    模拟超过旧代码 5 秒 join 超时的任务，
    验证 stop_worker() 会等待任务结束，并且数据库进入正确的最终状态。
    """
    started = threading.Event()
    finished = threading.Event()

    def slow_execute(*args, **kwargs):
        started.set()
        time.sleep(6)
        finished.set()
        return None

    monkeypatch.setattr(app_module, 'execute_task', slow_execute)

    conn = app_module.connect_db()
    try:
        cur = conn.execute(
            "INSERT INTO tasks " \
            "(status, filename, stored_path, rule_set) " \
            "VALUES ('queued', 'b.edf', 'uploads/b.edf', 'default')"
        )
        task_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    
    app_module.start_worker()
    try:
        assert started.wait(timeout=3)
        app_module.stop_worker()

        assert finished.is_set()
        assert app_module.WORKER_THREAD is not None
        assert not app_module.WORKER_THREAD.is_alive()

        conn = app_module.connect_db()
        try:
            row = conn.execute(
                "SELECT status, attempts FROM tasks WHERE id = ?",
                (task_id,)
            ).fetchone()
        finally:
            conn.close()
        
        assert row['status'] == 'succeeded'
        assert row['attempts'] == 1
    finally:
        app_module.WORKER_STOP.set()
        worker = app_module.WORKER_THREAD
        if worker is not None and worker.is_alive():
            worker.join(timeout=7)
        app_module.close_task_runner()
