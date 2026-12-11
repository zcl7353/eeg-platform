import pytest
import app as app_module


def test_load_default_set():
    cfg, rule_hash = app_module.load_rule_set('default')

    assert cfg.qc.flat_std_uv == 0.5
    assert cfg.qc.peak_to_peak_uv == 150.0
    assert len(rule_hash) == 12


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
        files={'files': ('a.edf', b'x')},
    ).json()

    conn = app_module.connect_db()
    row = conn.execute(
        'SELECT rule_set, rule_hash FROM tasks WHERE id = ?',
        (created['task_id'],),
    ).fetchone()
    conn.close()

    assert row['rule_set'] == 'default'
    assert len(row['rule_hash']) == 12