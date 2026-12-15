import app as app_module


def test_recovery_interrupted_tasks(client):
    conn = app_module.connect_db()
    try:
        cur = conn.execute(
            "INSERT INTO tasks "
            "(status, filename, stored_path, rule_set, attempts) "
            "VALUES ('running', 'a.edf', 'uploads/a.edf', 'default', 1)"
        )
        task_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()

    recovered = app_module.recover_interrupted_tasks()
    assert recovered == 1

    conn = app_module.connect_db()
    try:
        row = conn.execute(
            "SELECT status, error, attempts, started_at, finished_at "
            "FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
    finally:
        conn.close()

    assert row['status'] == 'queued'
    assert row['error'] == 'recovered after restart'
    assert row['attempts'] == 1
    assert row['started_at'] is None
    assert row['finished_at'] is None


def test_recover_is_idempotent(client):
    conn = app_module.connect_db()
    try:
        conn.execute(
            "INSERT INTO tasks "
            "(status, filename, stored_path, rule_set) "
            "VALUES ('running', 'b.edf', 'uploads/b.edf', 'default')"
        )
        conn.commit()
    finally:
        conn.close()

    assert app_module.recover_interrupted_tasks() == 1
    assert app_module.recover_interrupted_tasks() == 0


def test_interrupted_tasks_over_max_attempts_recovered_as_failed(client):
    conn = app_module.connect_db()
    try:
        started_at = app_module.utc_now()
        cur = conn.execute(
            "INSERT INTO tasks "
            "(status, filename, stored_path, rule_set, attempts, started_at)"
            "VALUES ('running', 'a.edf', 'uploads/a.edf', 'default', ?, ?)",
            (app_module.MAX_ATTEMPTS, started_at)
        )
        task_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()

    assert app_module.recover_interrupted_tasks() == 1

    conn = app_module.connect_db()
    try:
        row = conn.execute(
            "SELECT status, attempts, error, started_at, finished_at " \
            "FROM tasks WHERE id = ?",
            (task_id,)
        ).fetchone()
    finally:
        conn.close()

    assert row['status'] == 'failed'
    assert row['attempts'] == app_module.MAX_ATTEMPTS
    assert row['error'] == 'interrupted after max attempts'
    assert row['started_at'] == started_at
    assert row['finished_at'] is not None

    assert app_module.claim_next_task() is None
    assert app_module.recover_interrupted_tasks() == 0
    