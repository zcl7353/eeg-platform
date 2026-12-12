from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import load_rule_set  # noqa: E402
from eegqc.regression import build_baseline, save_baseline  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("edf", type=Path)
    parser.add_argument("--rule", default="default")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    cfg, rule_hash = load_rule_set(args.rule)
    baseline = build_baseline(args.edf, cfg, args.rule, rule_hash)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    save_baseline(baseline, args.out)
    print(f"wrote {args.out} ({len(baseline['channels'])} channels)")


if __name__ == "__main__":
    main()