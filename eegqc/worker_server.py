import json
import sys
import queue
import subprocess
import threading

from .config import load_config
from .tasks import run_task_file

# 用 JSON Lines 协议从 stdin 读任务，从 stdout 写结果
def main() -> None:
    for line in sys.stdin:
        request = json.loads(line)

        try:
            cfg = load_config(request['rule_path'])
            report_path = run_task_file(
                task_id=request['task_id'],
                stored_path=request['stored_path'],
                original_name=request['original_name'],
                rule_set=request['rule_set'],
                rule_hash=request['rule_hash'],
                cfg=cfg,
                out_dir=request['out_dir'],
            )
            response = {'ok':True, 'report_path': report_path}
        except Exception as exc:
            response = {'ok':False, 'error': f'{type(exc).__name__}: {exc}'}

        print(json.dumps(response), flush=True) # flush：无需等待缓存区满或程序结束，实时显示


if __name__ == '__main__':
    main()