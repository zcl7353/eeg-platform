from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import (  # noqa: E402
    BASE_DIR,
    REPORTS_DIR,
    RULES_DIR,
    TASK_TIMEOUT_SECONDS,
    load_rule_set,
)
from eegqc.runner_client import PersistentRunner


def main() -> None:
    parser = argparse.ArgumentParser(
        description='Benchmark persistent worker task processing',
    )
    parser.add_argument(
        '--input',
        type=Path,
        default=(
            ROOT
            / 'data/raw/eegmmidb/S001/S001R01.edf'
        ),
    )
    parser.add_argument('--rule', default='default')
    parser.add_argument('--runs', type=int, default=5)
    args = parser.parse_args()

    input_path = args.input.resolve()
    if not input_path.is_file():
        raise SystemExit(f'input file not found: {input_path}')
    if args.runs < 1:
        raise SystemExit('--runs must be at least 1')
    
    _, rule_hash = load_rule_set(args.rule)
    rule_path = RULES_DIR / f'{args.rule}.yaml'

    runner = PersistentRunner()
    timings: list[float] = []

    try:
        for index in range(args.runs):
            out_dir = REPORTS_DIR / f'persistent-bench-{index}'
            out_dir.mkdir(parents=True, exist_ok=True)

            request = {
                'task_id': index + 1,
                'stored_path': str(input_path),
                'original_name': input_path.name,
                'rule_set': args.rule,
                'rule_hash': rule_hash,
                'rule_path': str(rule_path),
                'out_dir': str(out_dir),
            }

            started = time.perf_counter()
            response = runner.run(request, timeout=TASK_TIMEOUT_SECONDS)
            elapsed = time.perf_counter() - started
            timings.append(elapsed)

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

    if len(timings) > 1:
        warm = timings[1:] # 已预热后的处理时间
        print(
            f'warm median={statistics.median(warm):.3f}s'
            f'warm max={max(warm):.3f}s'
            f'runs={len(warm)}'
        )

if __name__ == '__main__':
    main()