import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app as app_module

# fixture是预先准备函数，可以直接作为其他函数的参数，自动调用并用返回的对象参与其他函数
@pytest.fixture()
def client(tmp_path, monkeypatch):
    '''
    tmp_path：pytest 给每个测试一个临时目录，数据库、上传文件、报告都写在这里，不会碰到真实数据。
    monkeypatch：临时替换模块里的变量或函数，测试结束后自动恢复。
    TestClient：不启动 uvicorn，直接把请求发给 FastAPI 应用，速度快。
    fake_process：替换真实处理函数，测试 API 时不跑文件的处理相关过程；上传测试只关心接口和数据库。
    '''
    monkeypatch.setattr(app_module, 'DB_PATH', tmp_path / 'tasks.db') # 测试时把app.py里的变量DB_PATH替换为临时测试生成的文件
    monkeypatch.setattr(app_module, 'UPLOAD_DIR', tmp_path / 'uploads')
    monkeypatch.setattr(app_module, 'REPORTS_DIR', tmp_path / 'reports')
    app_module.UPLOAD_DIR.mkdir()
    app_module.REPORTS_DIR.mkdir()
    app_module.init_db()

    def fake_process(task_id, stored_path, original_name):
        app_module.update_task(task_id, 'succeeded')

    # 测试时把app.py里的process_task函数替换为fake_process，因为当前只测试EEG平台，不测试EEGqc的功能
    monkeypatch.setattr(app_module, 'process_task', fake_process)
    return TestClient(app_module.app)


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