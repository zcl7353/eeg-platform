from __future__ import annotations

import argparse
from pathlib import Path

from .config import load_config
from .tasks import run_task_file


# runner这个模块只处理文件，不修改数据库。进程退出码表示成功或失败。
def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--task-id', type=int, required=True)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--original-name', required=True)
    parser.add_argument('--rule-set', required=True)
    parser.add_argument('--rule-path', type=Path, required=True)
    parser.add_argument('--rule-hash', required=True)
    parser.add_argument('--out-dir', type=str, required=True)
    # add_argument里的type不是约束输入的，而是约束parser.parse_args的
    # task-id设置了是int，传入的是str，parse_args会把str转为int
    args = parser.parse_args()

    cfg = load_config(args.rule_path)
    run_task_file(
        task_id=args.task_id,
        stored_path=str(args.input),
        original_name=args.original_name,
        rule_set=args.rule_set,
        rule_hash=args.rule_hash,
        cfg=cfg,
        out_dir=args.out_dir, 
    )


if __name__ == '__main__':
    main()