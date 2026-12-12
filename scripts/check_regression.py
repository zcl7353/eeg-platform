from __future__ import annotations # annotations:注释

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import load_rule_set  # noqa: E402
from eegqc.regression import build_baseline, compare_baseline  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('edf', type=Path)
    parser.add_argument('--rule', default='default')
    parser.add_argument('--baseline', type=Path, required=True)
    args = parser.parse_args()

    baseline = json.loads(args.baseline.read_text(encoding='utf-8'))
    cfg, rule_hash = load_rule_set(args.rule)
    candidate = build_baseline(args.edf, cfg, args.rule, rule_hash)

    issues = compare_baseline(baseline, candidate)
    if not issues:
        print('PASS: no metric changes')
        return 0

    for issue in issues:
        print(f'FAIL: {issue}')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())