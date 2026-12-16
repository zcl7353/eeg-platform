from __future__ import annotations

import json
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


class PersistentRunner:
    def __init__(self) -> None:
        self._process: subprocess.Popen[str] | None = None
        self._responses: queue.Queue[str] = queue.Queue()
        self._lock = threading.RLock()
        self._start()

    def _start(self) -> None:
        self._responses = queue.Queue()
        self._process = subprocess.Popen(
            [sys.executable, '-u', '-m', 'eegqc.worker_server'],
            cwd=str(ROOT), # current working directory
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        threading.Thread(
            target=self._read_stdout,
            args=(self._process, self._responses),
            daemon=True,
        ).start()

    @staticmethod
    def _read_stdout(
        process: subprocess.Popen[str],
        responses: queue.Queue[str],
    ) -> None:
        assert process.stdout is not None
        for line in process.stdout:
            responses.put(line)

    def _ensure_started(self) -> None:
        if self._process is None or self._process.poll() is not None:
            self._start()

    def run(
        self,
        request: dict[str, Any],
        timeout:float,
        ) -> dict[str, Any]:
            with self._lock:
                self._ensure_started()
                assert self._process is not None
                assert self._process.stdin is not None

                try:
                    self._process.stdin.write(json.dumps(request) + '\n')
                    self._process.stdin.flush()
                except (BrokenPipeError, OSError) as exc:
                    self.kill()
                    raise RuntimeError('worker pipe closed') from exc

                deadline = time.monotonic() + timeout
                while True:
                    remaining = deadline - time.monotonic()
                    # 超时后杀掉子进程，下一次重新创建。
                    if remaining <= 0:
                        self.kill()
                        raise TimeoutError(f'tasks exceeded {timeout}s')

                    try:
                        line = self._responses.get(timeout=min(0.5, remaining))
                        break
                    except queue.Empty:
                        if self._process.poll() is not None:
                            self.kill()
                            raise RuntimeError('worker process exited')

                try:
                    response = json.loads(line)
                except json.JSONDecodeError as exc:
                    self.kill()
                    raise RuntimeError('worker returned invalid JSON') from exc

                if not response.get('ok'):
                    raise RuntimeError(response.get('error', 'worker task failed'))

                return response

        
    def kill(self) -> None:
        # run() 内部的 kill() 通过 RLock 可以正常重入。
        with self._lock:
            process = self._process
            # 直接清除原变量， 确保其他代码不会再操作已死亡的进程对象
            self._process = None
            # 在 kill 过程中，可能有其他线程同时访问 self._process，赋值给它临时变量更安全
            if process is not None and process.poll() is None:
                # 发送信号，强制终止进程
                process.kill()
                # 等待退出，回收资源
                process.wait()


    def close(self) -> None:
        # run() 正在等待结果时持有锁。
        # 另一个线程调用 close() 会等待 run() 结束，然后才取得锁并关闭进程。
        with self._lock:
            process = self._process
            self._process = None
            if process is None:
                return

            if process.stdin is not None:
                try:
                    process.stdin.close()
                except OSError:
                    pass

            try:
                process.wait(timeout=5)
            # 设定等待时间，超时就强制杀死进程
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


