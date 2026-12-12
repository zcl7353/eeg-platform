import app as app_module


def test_claim_next_task_marks_running(client):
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

    first = app_module.claim_next_task()
    assert first['filename'] == 'a.edf'

    conn = app_module.connect_db()
    try:
        row = conn.execute(
            'SELECT status, attempts, started_at, finished_at '
            'FROM tasks WHERE id = ?',
            (first['id'],),
        ).fetchone()
    finally:
        conn.close()

    assert row['status'] == 'running'
    assert row['attempts'] == 1
    assert row['started_at'] is not None
    assert row['finished_at'] is None

    second = app_module.claim_next_task()
    assert second['filename'] == 'b.edf'

    assert app_module.claim_next_task() is None


def test_claim_increments_attempts_on_retry(client):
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

    app_module.claim_next_task()

    conn = app_module.connect_db()
    try:
        conn.execute(
            "UPDATE tasks SET status = 'queued' WHERE id = ?",
            (task_id,),
        )
        conn.commit()
    finally:
        conn.close()

    app_module.claim_next_task()

    conn = app_module.connect_db()
    try:
        row = conn.execute(
            "SELECT attempts FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
    finally:
        conn.close()

    assert row['attempts'] == 2
    