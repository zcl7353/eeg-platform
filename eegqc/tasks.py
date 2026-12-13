from __future__ import annotations

from pathlib import Path

from .config import Config
from .pipeline import process_one
from .report import write_report


def run_task_file(
        task_id: int,
        stored_path: str,
        original_name: str,
        rule_set: str,
        rule_hash: str,
        cfg: Config,
        out_dir: str | Path,
) -> str:
    out_dir = Path(out_dir)
    result = process_one(stored_path, cfg, str(out_dir))

    result['file'] = Path(original_name).name
    result['rule_set'] = rule_set
    result['rule_hash'] = rule_hash

    csv_path = Path(result['metrics_csv'])
    new_csv = out_dir / f'{Path(original_name).stem}_channels.csv'
    # 这里把原来的 rename 改成 replace。
    # 重试时目标 CSV 可能已经存在，rename 在 Windows 上可能失败，replace 会覆盖。
    csv_path.replace(new_csv)  #.replace只会替代csv_path对应的文件，而不会影响csv_path本身
                               # 所以下一行更新result仍然要用new_csv
    result['metrics_csv'] = str(new_csv)

    report_path = out_dir / 'report.html'
    write_report([result], report_path)

    return str(report_path)