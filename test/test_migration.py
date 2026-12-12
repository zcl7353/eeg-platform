import sqlite3
import app as app_module


def test_init_db_adds_recovery_columns(tmp_path, monkeypatch):
    db_path = tmp_path / 'old.db'
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE taks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        status TEXT NOT NULL,
        filename TEXT NOT NULL,
        stored_path TEXT,
        error TEXT,
        result_path TEXT,
        rule_set TEXT NOT NULL DEFAULT 'default',
        rule_hash TEXT
        )
        """
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(app_module, 'DB_PATH', db_path)
    app_module.init_db()

    conn = sqlite3.connect(db_path)
    columns = {row[1] for row in conn.execute('PRAGMA table_info(tasks)')}
    conn.close()

    assert {'attempts', 'started_at', 'finished_at'} <= columns