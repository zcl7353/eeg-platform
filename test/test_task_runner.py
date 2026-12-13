import sys

from eegqc import task_runner


def test_task_runner_main(monkeypatch, tmp_path):
    captured = {}

    monkeypatch.setattr(
        sys,
        'argv',
        [
            'task_runner',
            '--task-id', '7',
            '--input', str(tmp_path / 'input.edf'),
            '--original-name', 'input.edf',
            '--rule-set', 'default',
            '--rule-path', str(tmp_path / 'default.yaml'),
            '--rule-hash', 'abc123',
            '--out-dir', str(tmp_path / 'out'),
        ]
    )

    monkeypatch.setattr(task_runner, 'load_config', lambda path: {'rule_path': str(path)})

    def fake_run_task_file(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(task_runner, 'run_task_file', fake_run_task_file)

    task_runner.main()

    assert captured['task_id'] == 7
    assert captured['stored_path'] == str(tmp_path / 'input.edf')
    assert captured['original_name'] == 'input.edf'
    assert captured['rule_set'] == 'default'
    assert captured['rule_hash'] == 'abc123'
    assert captured['cfg'] == {
        'rule_path': str(tmp_path / 'default.yaml')
    }
    assert captured['out_dir'] == str(tmp_path / 'out')