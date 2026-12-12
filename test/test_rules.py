import pytest
import app as app_module


def test_load_default_set():
    cfg, rule_hash = app_module.load_rule_set('default')

    assert cfg.qc.flat_std_uv == 0.5
    assert cfg.qc.peak_to_peak_uv == 150.0
    assert len(rule_hash) == 12


def test_rule_hash_ignores_line_endings(tmp_path):
    lf = tmp_path / 'lf.yaml'
    crlf = tmp_path / 'crlf.yaml'
    lf.write_bytes(b'qc:\n  flat_std_uv: 0.5\n')
    crlf.write_bytes(b'qc:\r\n  flat_std_uv: 0.5\r\n')

    assert app_module.compute_rule_hash(lf) == app_module.compute_rule_hash(crlf)


def test_list_rule_sets(client):
    response = client.get('/rules')

    assert response.status_code == 200
    rules = {item['name']: item for item in response.json()['rules']}
    assert 'default' in rules
    assert 'strict' in rules
    assert len(rules['default']['hash']) == 12


def test_unknown_rule_rejected(client):
    response = client.post(
        '/tasks',
        files={'file': ('a.edf', b'x')},
        data={'rule_set': 'missing'},
    )

    assert response.status_code == 400
    assert 'unknown rule set' in response.json()['detail']


def test_default_rule_is_recorded(client):
    created = client.post(
        '/tasks',
        files={'file': ('a.edf', b'x')},
    ).json()

    conn = app_module.connect_db()
    row = conn.execute(
        'SELECT rule_set, rule_hash FROM tasks WHERE id = ?',
        (created['task_id'],),
    ).fetchone()
    conn.close()

    assert row['rule_set'] == 'default'
    assert len(row['rule_hash']) == 12


def test_selected_rule_is_recorded(client):
    created = client.post(
        '/tasks/batch',
        files={'files': ('a.edf', b'x')},
        data={'rule_set': 'strict'},
    ).json()

    assert created['tasks'][0]['rule_set'] == 'strict'

    conn = app_module.connect_db()
    row = conn.execute(
        'SELECT rule_set, rule_hash FROM tasks WHERE id = ?',
        (created['tasks'][0]['task_id'],),
    ).fetchone()
    conn.close()

    assert row['rule_set'] == 'strict'
    assert row['rule_hash'] != app_module.load_rule_set('default')[1]
