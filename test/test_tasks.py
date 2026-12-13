from pathlib import Path

from eegqc import tasks
from eegqc.config import Config


def test_run_task_file_moves_csv_and_writes_report(tmp_path, monkeypatch):
    out_dir = tmp_path / 'out'
    out_dir.mkdir()

    old_csv = tmp_path / 'old.csv'
    old_csv.write_text("channel\nCz\n", encoding='utf-8')

    def fake_process_one(stored_path, cfg, output_dir):
        assert stored_path == 'input.edf'
        assert isinstance(cfg, Config)
        return{
            'metrics_csv': str(old_csv),
            'n_channels': 1,
            'sfreq': 100.0,
        }

    written = {}

    def fake_write_report(rows, path):
        written['rows'] = rows
        Path(path).write_text('<html>ok{/html>}', encoding='utf-8')

    monkeypatch.setattr(tasks, 'process_one', fake_process_one)
    monkeypatch.setattr(tasks, 'write_report', fake_write_report)

    result = tasks.run_task_file(
        task_id=1,
        stored_path='input.edf',
        original_name='S001.edf',
        rule_set='default',
        rule_hash='abc123',
        cfg=Config(),
        out_dir=out_dir,
    )

    assert result == str(out_dir / 'report.html')
    assert (out_dir / 'S001_channels.csv').exists()
    assert not old_csv.exists()

    row = written['rows'][0]
    assert row['file'] == 'S001.edf'
    assert row['rule_set'] == 'default'
    assert row['rule_hash'] == 'abc123'
    assert row['metrics_csv'] == str(out_dir / 'S001_channels.csv')

