from __future__ import annotations

import json
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from eegqc.runner_client import PersistentRunner

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import (  # noqa: E402
    BASE_DIR,
    REPORTS_DIR,
    RULES_DIR,
    load_rule_set,
)


def main() -> None:
    input_path = (
        ROOT
        / 'data/raw/eegmmidb/S002/S002R01.edf'
    )
    _, rule_hash = load_rule_set('default')
    rule_path = RULES_DIR / 'default.yaml'

    runner = PersistentRunner()

    try:
        for index in range(5):
            out_dir = REPORTS_DIR / f'persistent-bench-{index}'
            out_dir.mkdir(parents=True, exist_ok=True)

            request = {
                'task_id': index + 1,
                'stored_path': str(input_path),
                'original_name': input_path.name,
                'rule_set': 'default',
                'rule_hash': rule_hash,
                'rule_path': str(rule_path),
                'out_dir': str(out_dir),
            }

            started = time.perf_counter()
            response = runner.run(request)
            elapsed = time.perf_counter() - started

            print(
                f'task={index + 1} '
                f'elapsed={elapsed:.3f}s '
                f'ok={response["ok"]}'
            )

            if not response['ok']:
                print(response['error'])
                break
    finally:
        runner.close()


if __name__ == '__main__':
    main()