import sqlite3
from pathlib import Path

import pytest

import app as app_module

def test_health(client):
    response = client.get('/health')
    assert response.status_code == 200
    assert response.json() == {'status':'ok'}


@pytest.mark.parametrize('filename', [
    'bad.txt',
    'bad.exe',
    'noext',
])
def test_create_task_rejects_unsupported_suffix(client, filename):
    response = client.post('/tasks', files={'file':(filename, b'hello')})
    assert response.status_code == 400
    assert response.json()['detail'] == 'unsupported file type'


def test_create_task_rejects_empty_file(client):
    response = client.post('/tasks', files={'file':('empty.edf', b'')})
    assert response.status_code == 400
    assert response.json()['detail'] == 'empty file'


def test_create_tasks_requires_file(client):
    response = client.post('/tasks')
    assert response.status_code == 422


def test_file_too_large(client, monkeypatch):
    monkeypatch.setattr(app_module, 'MAX_BYTES', 3)
    response = client.post('/tasks', files={'file':('big.edf', b'1234')})
    assert response.status_code == 413
    assert response.json()['detail'] == 'file too large'


def test_create_task_saves_file_and_record(client):
    response = client.post('/tasks', files={'file':('S001R01.edf', b'fake edf')})

    assert response.status_code == 201
    body = response.json()
    assert body['filename'] == 'S001R01.edf'
    assert body['status'] == 'queued'

    conn = app_module.connect_db()
    row = conn.execute(
        'SELECT status, stored_path from tasks WHERE id = ?',
        (body['task_id'],) #不加','会被误认为是元组
    ).fetchone()
    conn.close()

    assert row['status'] == 'succeeded'
    assert Path(row['stored_path']).exists()


def test_get_task_return_record(client):
    created = client.post('/tasks', files={'file':('a.edf', b'123')}).json()
    response = client.get(f"/tasks/{created['task_id']}")

    assert response.status_code == 200
    assert response.json()['task_id'] == created['task_id']


def test_get_task_missing_return_404(client):
    response = client.get('/tasks/999')
    assert response.status_code == 404
    assert response.json()['detail'] == 'task not found'


def test_report_not_ready_409(client):
    created = client.post('/tasks', files={'file':('a.edf', b'123')}).json()
    response = client.get(f"/tasks/{created['task_id']}/report")

    assert response.status_code == 409
    assert response.json()['detail'] == 'report not ready'


def test_report_returns_html(client, tmp_path):
    created = client.post('/tasks', files={'file':('a.edf', b'123')}).json()
    task_id = created['task_id']

    report = tmp_path / 'report.html'
    report.write_text('<html>ok</html>', encoding='utf-8')

    conn = app_module.connect_db()
    conn.execute(
        "UPDATE tasks SET status = 'succeeded', result_path = ? WHERE id = ?",
        (str(report), task_id)
    )
    conn.commit()
    conn.close()

    response = client.get(f'/tasks/{task_id}/report')
    assert response.status_code == 200
    assert response.headers['content-type'].startswith('text/html')
    assert 'ok' in response.text


def test_report_file_missing_404(client,tmp_path):
    created = client.post('/tasks', files={'file':('a.edf', b'123')}).json()
    task_id = created['task_id']

    conn = app_module.connect_db()
    conn.execute(
        "UPDATE tasks SET status = 'succeeded', result_path = ? WHERE id = ?",
        (str(tmp_path / 'missing.html'), task_id)
    )
    conn.commit()
    conn.close()

    response = client.get(f'/tasks/{task_id}/report')
    assert response.status_code == 404
    assert response.json()['detail'] == 'report file not found'


def test_index_return_html(client):
    response = client.get('/')

    assert response.status_code == 200
    assert response.headers['content-type'].startswith('text/html')
    assert 'EEG 质控平台' in response.text


def test_batch_create_tasks(client):
    response = client.post('/tasks/batch', files=[
        ('files', ('a.edf', b'a')),
        ('files', ('b.edf', b'b')),
    ])

    assert response.status_code == 201
    tasks = response.json()['tasks']
    assert len(tasks) == 2
    assert tasks[0]['filename'] == 'a.edf'
    assert tasks[1]['filename'] == 'b.edf'

    for task in tasks:
        status = client.get(f"/tasks/{task['task_id']}").json()
        assert status['status'] == 'succeeded'


@pytest.mark.parametrize('filename', [
    'bad.txt',
    'bad.exe',
    'noext',
])
def test_batch_rejects_unsupported_suffix_and_creates_nothing(client, filename):
    response = client.post('/tasks/batch', files=[
        ('files', ('a.edf', b'a')),
        ('files', (filename, b'b')),
    ])

    assert response.status_code == 400
    assert filename in response.json()['detail']

    conn = app_module.connect_db()
    count = conn.execute('SELECT count(*) FROM tasks').fetchone()[0]
    conn.close()
    assert count == 0


def test_batch_rejects_empty_file(client):
    response = client.post('/tasks/batch', files=[
        ('files', ('empty.edf', b'')),
    ])

    assert response.status_code == 400
    assert 'empty.edf' in response.json()['detail']


def test_batch_rejects_too_many_files(client, monkeypatch):
    monkeypatch.setattr(app_module, 'MAX_FILES', 1)

    response = client.post('/tasks/batch', files=[
        ('files', ('a.edf', b'a')),
        ('files', ('b.edf', b'b')),
    ])

    assert response.status_code == 400
    assert response.json()['detail'] == 'too many files, max 1'


def test_batch_rejects_too_large_file(client, monkeypatch):
    monkeypatch.setattr(app_module, 'MAX_BYTES', 3)

    response = client.post('/tasks/batch', files=[
        ('files', ('big.edf', b'1234')),
    ])

    assert response.status_code == 413
    assert 'big.edf' in response.json()['detail']


def test_batch_requires_files(client):
    response = client.post('/tasks/batch')
    assert response.status_code == 422


def test_batch_cleans_up_when_later_file_invalid(client):
    response = client.post('/tasks/batch', files=[
        ('files', ('a.edf', b'a')),
        ('files', ('b.txt', b'b'))
    ])

    assert response.status_code == 400
    assert list(app_module.UPLOAD_DIR.iterdir()) == []


def test_batch_cleans_up_when_file_too_large(client, monkeypatch):
    monkeypatch.setattr(app_module, 'MAX_BYTES', 3)

    response = client.post('/tasks/batch', files=[
        ('files', ('a.edf', b'aaa')),
        ('files', ('b.edf', b'bbbb'))
    ])

    assert response.status_code == 413
    assert list(app_module.UPLOAD_DIR.iterdir()) == []


def test_cancel_queued_task(client):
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

    response = client.post(f'/tasks/{task_id}/cancel')

    assert response.status_code == 200
    assert response.json()['status'] == 'cancelled'

    conn = app_module.connect_db()
    try:
        row = conn.execute(
            "SELECT status, finished_at FROM tasks WHERE id = ?",
            (task_id, ),
        ).fetchone()
    finally:
        conn.close()

    assert row['status'] == 'cancelled'
    assert row['finished_at'] is not None

    assert app_module.worker_once() is False


def test_cancel_running_task_returns_409(client):
    conn = app_module.connect_db()
    try:
        cur = conn.execute(
            "INSERT INTO tasks "
            "(status, filename, stored_path, rule_set) "
            "VALUES ('running', 'a.edf', 'uploads/a.edf', 'default')"
        )
        task_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()

    response = client.post(f'/tasks/{task_id}/cancel')

    assert response.status_code == 409


def test_cancel_missing_task_returns_404(client):
    response = client.post('/tasks/999/cancel')
    assert response.status_code == 404


def test_invalid_rule_leaves_no_upload_file(client):
    response = client.post(
        '/tasks',
        files={'file': ('a.edf', b'x')},
        data={'rule_set': 'missing'},
    )

    assert response.status_code == 400
    assert list(app_module.UPLOAD_DIR.iterdir()) == []


def test_batch_invalid_rule_leaves_no_upload_file(client):
    response = client.post(
        '/tasks/batch',
        files={'files': ('a.edf', b'x')},
        data={'rule_set': 'missing'},
    )

    assert response.status_code == 400
    assert list(app_module.UPLOAD_DIR.iterdir()) == []