import app as app_module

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
