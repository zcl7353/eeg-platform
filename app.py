import hashlib
from inspect import getargs
import sqlite3
import traceback
from pathlib import Path
from uuid import uuid4
from fastapi import (
    FastAPI, 
    File, 
    Form,
    UploadFile, 
    HTTPException, 
    Request
    )
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.templating import Jinja2Templates

from eegqc.config import Config, load_config_text, load_config
from eegqc.pipeline import process_one
from eegqc.report import write_report

from datetime import datetime, timezone
import threading
from contextlib import asynccontextmanager

import time

from eegqc.runner_client import PersistentRunner


# start_worker,stop_worker定义在后面。
# Python 在 lifespan 真正执行时才查找这两个名字，不会因为定义顺序报错。
@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    recover_interrupted_tasks()
    start_worker()

    # 用了try finally即使应用运行期间出现异常，关闭时也会执行 stop_worker()。
    try:
        yield
    finally:
        stop_worker()

app = FastAPI(lifespan=lifespan)

# __file__代表当前文件路径，resolve把路径转为绝对路径，让模板路径不受启动目录影响，测试从其他目录运行也能找到模板。
BASE_DIR = Path(__file__).resolve().parent

UPLOAD_DIR = BASE_DIR / 'uploads'
UPLOAD_DIR.mkdir(exist_ok=True)

ALLOWED_SUFFIXES = {'.edf', '.set', '.fif', '.bdf'}
MAX_BYTES = 50 * 1024 * 1024
MAX_FILES = 20
CHUNK_SIZE = 1024 * 1024 # 流式写入块大小，每次读1MB
DB_PATH = BASE_DIR / 'tasks.db'

MAX_ATTEMPTS = 3
TASK_TIMEOUT_SECONDS = 300

REPORTS_DIR = BASE_DIR / 'reports'
REPORTS_DIR.mkdir(exist_ok=True)

templates = Jinja2Templates(directory=str(BASE_DIR / 'templates'))

RULES_DIR = BASE_DIR / 'rules'
RULES_DIR.mkdir(exist_ok=True)
RULE_SNAPSHOT_DIR = BASE_DIR / 'rule_snapshots'

TASK_RUNNER: PersistentRunner | None = None
TASK_RUNNER_LOCK = threading.Lock()


def compute_rule_hash(path: Path) -> str:
    # 统一换行，避免同一份规则在 Windows(CRLF) 和 Linux(LF) 上算出不同 hash。
    content = path.read_bytes().replace(b'\r\n', b'\n')
    return hashlib.sha256(content).hexdigest()[:12]


def _rule_file_path(name: str) -> Path:
    """
    校验规则名并定位 YAML 文件路径
    """
    if not name.isidentifier():
        raise HTTPException(status_code=400, detail='invalid rule set name')

    path = (RULES_DIR / f'{name}.yaml').resolve()
    if path.parent != RULES_DIR.resolve() or not path.is_file():
        raise HTTPException(status_code=400, detail=f'unknown rule set: {name}')

    return path


def load_rule_set_with_snapshots(name: str) -> tuple[Config, str]:
    path = _rule_file_path(name)

    content = path.read_bytes().replace(b'\r\n', b'\n')
    cfg = load_config_text(content.decode('utf-8'))
    rule_hash = hashlib.sha256(content).hexdigest()[:12]

    RULE_SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    snapshot_path = RULE_SNAPSHOT_DIR / f'{rule_hash}.yaml'

    if snapshot_path.exists():
        if compute_rule_hash(snapshot_path) != rule_hash:
            raise RuntimeError(f'rule snapshot hash mismatch: {rule_hash}')
    else:
        temp_path = RULE_SNAPSHOT_DIR / f'.{rule_hash}.{uuid4().hex}.tmp'
        try:
            # 先写临时文件，再用 replace() 改成正式文件名。
            # 这样其他请求或 worker 不会读到写了一半的快照。
            temp_path.write_bytes(content)
            temp_path.replace(snapshot_path)
        finally:
            temp_path.unlink(missing_ok=True)

    return cfg, rule_hash


def resolve_rule_snapshot(rule_hash: str | None) -> Path:
    """
    根据输入的hash解析对应的rule快照
    """
    if(
        not rule_hash
        or len(rule_hash) != 12
        or any(ch not in '0123456789abcdef' for ch in rule_hash)
    ):
        raise RuntimeError('task has no valid rule snapshot hash')

    path = RULE_SNAPSHOT_DIR / f'{rule_hash}.yaml'
    if not path.is_file():
        raise RuntimeError(f'rule snapshot not found: {rule_hash}')
    if compute_rule_hash(path) != rule_hash:
        raise RuntimeError(f'rule snapshot hash mismatch: {rule_hash}')

    return path


def load_rule_set(name: str) -> tuple[Config, str]:
    if not name.isidentifier():
        raise HTTPException(status_code=400, detail='invalid rule set name')

    path = (RULES_DIR / f'{name}.yaml').resolve()
    if path.parent != RULES_DIR.resolve() or not path.is_file():
        raise HTTPException(status_code=400, detail=f'unknown rule set: {name}')

    cfg = load_config(path)
    return cfg, compute_rule_hash(path)


def list_rule_sets() -> list[dict[str, str]]:
    rules = []
    for path in sorted(RULES_DIR.glob('*.yaml')):
        if not path.stem.isidentifier():
            continue
        rules.append({'name': path.stem, 'hash': compute_rule_hash(path)})
    return rules


def connect_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory =sqlite3.Row
    return conn

def init_db() -> None:
    conn = connect_db()
    try:
        # attempts 表示任务已经被领取或执行过几次。
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                status TEXT NOT NULL,
                filename TEXT NOT NULL,
                stored_path TEXT NOT NULL,
                error TEXT,
                result_path TEXT,
                rule_set TEXT NOT NULL DEFAULT 'default',
                rule_hash TEXT,
                attempts INTEGER NOT NULL DEFAULT 0,
                started_at TEXT,
                finished_at TEXT
            )
            """
        )
        conn.commit()

        columns = {row['name'] for row in conn.execute('PRAGMA table_info(tasks)')}
        if 'rule_set' not in columns:
            conn.execute(
                "ALTER TABLE tasks ADD COLUMN rule_set TEXT NOT Null DEFAULT 'default'"
            )
        if 'rule_hash' not in columns:
            conn.execute(
                "ALTER TABLE tasks ADD COLUMN rule_hash TEXT"
            )
        if 'attempts' not in columns:
            conn.execute(
                'ALTER TABLE tasks ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0'
            )
        if 'started_at' not in columns:
            conn.execute(
                'ALTER TABLE tasks ADD started_at TEXT'
            )
        if 'finished_at' not in columns:
            conn.execute(
                'ALTER TABLE tasks ADD finished_at TEXT'
            )
        conn.commit()
    finally:
        conn.close()


def recover_interrupted_tasks() -> int:
    conn = connect_db()
    try:
        #这里不增加 attempts。恢复动作只是把上次崩溃时没结束的任务放回队列。
        #真正的尝试次数应该在 worker 领取任务时加 1。
        cur = conn.execute(
            "UPDATE tasks "
            "SET status = 'queued', "
            "   error = 'recovered after restart', "
            "   started_at = NULL, "
            "   finished_at = NULL "
            "WHERE status = 'running' AND attempts < ?",
            (MAX_ATTEMPTS,)
        )
        requeued = cur.rowcount

        cur = conn.execute(
            "UPDATE tasks "
            "SET status = 'failed', "
            "   error = 'interrupted after max attempts', "
            "   finished_at = ? "
            "WHERE status = 'running' AND attempts >= ?",
            (utc_now(), MAX_ATTEMPTS)
        )
        failed = cur.rowcount

        conn.commit()
        return requeued + failed
    finally:
        conn.close()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def claim_next_task() -> sqlite3.Row | None:
    """
    领取排队中的任务
    """
    conn = connect_db()
    try:
        row = conn.execute(
            "SELECT id, filename, stored_path, rule_set, rule_hash, attempts "
            "FROM tasks "
            "WHERE status = 'queued' "
            "ORDER BY id "
            "LIMIT 1"
        ).fetchone()

        if row is None:
            return None
        
        cur = conn.execute(
            "UPDATE tasks "
            "SET status = 'running', "
            "    attempts = attempts + 1, "
            "    started_at = ?, "
            "    finished_at = NuLL, "
            "    result_path = NULL, "
            "    error = NULL "
            "WHERE id = ? AND status = 'queued'",
            (utc_now(), row['id']),
        )
        conn.commit()

        if cur.rowcount == 0:
            return None

        return row
    finally:
        conn.close()


def finish_task(
        task_id:int, 
        status:str, 
        error:str | None = None, 
        result_path:str | None =None
) -> None:
    conn = connect_db()
    try:
        conn.execute(
            "UPDATE tasks "
            "SET status = ?, error = ?, result_path = ?, finished_at = ? "
            "WHERE id = ?",
            (status, error, result_path, utc_now(), task_id)
        )
        conn.commit()
    finally:
        conn.close()


def requeue_task(task_id:int, error:str) -> None:
    conn = connect_db()
    try:
        # requeue_task 不增加 attempts。下一次 claim_next_task 领取时会加 1。
        conn.execute(
            "UPDATE tasks "
            "SET status = 'queued', "
            "    error = ?, "
            "    result_path = NULL, "
            "    started_at = NULL, "
            "    finished_at = NULL "
            "WHERE id = ?",
            (error, task_id),
        )
        conn.commit()
    finally:
        conn.close()


def retry_state_write(write, task_id, *args, **kwargs):
    """
    数据库被锁定时，重试任务状态写入，防止任务一直卡在running无法结束。
    write是函数参数
    """
    while True:
        try:
            return write(task_id, *args, **kwargs)
        except sqlite3.OperationalError as exc:
            code = getattr(exc, 'sqlite_errorcode', None)

            # 只重试数据库锁定相关异常
            if code not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise

            print(f'任务{task_id}状态写入遇到数据库锁，等待重试')

            # 等待0.2秒，如果服务正在关闭则停止重试
            if WORKER_STOP.wait(0.2):
                raise


def worker_once() -> bool:
    """
    执行一次领取任务-处理任务-完成任务的流程
    """
    row = claim_next_task()
    if row is None:
        return False

    attempts = row['attempts'] + 1
    started = time.perf_counter()

    try:
        report_path = execute_task(
            row['id'],
            row['stored_path'],
            row['filename'],
            row['rule_set'],
            row['rule_hash'],
            )
    except Exception as exc:
        error = f'{type(exc).__name__}: {exc}'
        traceback.print_exc()

        # 有了重试函数碰到数据库临时被其他程序锁定时就会一直尝试保证任务不会被略过
        if attempts < MAX_ATTEMPTS:
            retry_state_write(requeue_task, row['id'], error)
        else:
            retry_state_write(finish_task, row['id'], 'failed', error=error)
    else:
        retry_state_write(finish_task, row['id'], 'succeeded', result_path=report_path)
    finally:
        elapsed = time.perf_counter() - started
        print(f'task_id={row['id']} elapsed={elapsed:.3f}s')

    return True



WORKER_POLL_SECONDS = 1.0
WORKER_STOP = threading.Event()
WORKER_THREAD: threading.Thread | None = None


def worker_loop() -> None:
    """
    在启动后负责持续处理任务
    """
    while not WORKER_STOP.is_set():
        try:
            did_work = worker_once()
        except Exception:
            traceback.print_exc()
            did_work = False

        # 没有任务时等待 1 秒，避免空转占 CPU。
        if not did_work:
            WORKER_STOP.wait(WORKER_POLL_SECONDS)


def start_worker() -> None:
    """
    创建并启动负责处理任务的子线程
    """
    global WORKER_THREAD

    # 防止重复启动
    if WORKER_THREAD is not None and WORKER_THREAD.is_alive():
        return

    WORKER_STOP.clear()
    WORKER_THREAD = threading.Thread(
        target=worker_loop,
        name = 'task-worker',
        daemon=True,  # daemon=True：进程退出时不阻塞。
    )
    WORKER_THREAD.start()


def stop_worker() -> None:
    WORKER_STOP.set()

    worker = WORKER_THREAD
    if worker is not None and worker.is_alive():
        # 不再领取新任务，等待当前任务执行完并退出 worker_loop。
        # 如果设置了timeout，则在timeout之后自动退出，不管是否有任务正在执行
        worker.join()

    close_task_runner()


def get_task_runner() -> PersistentRunner:
    global TASK_RUNNER

    with TASK_RUNNER_LOCK:
        if TASK_RUNNER is None:
            TASK_RUNNER = PersistentRunner()
        return TASK_RUNNER


def close_task_runner() -> None:
    global TASK_RUNNER

    with TASK_RUNNER_LOCK:
        runner = TASK_RUNNER
        TASK_RUNNER = None

    # 等待lock释放后再关闭实例
    if runner is not None:
        runner.close()


def execute_task(
        task_id: int, 
        stored_path: str, 
        original_name: str, 
        rule_set: str,
        rule_hash: str,
) -> str:
    """
    调用子进程执行任务并返回报告地址
    """
    rule_path = resolve_rule_snapshot(rule_hash)
    out_dir = REPORTS_DIR / str(task_id)

    request = {
        'task_id': task_id,
        'stored_path': stored_path,
        'original_name': original_name,
        'rule_set': rule_set,
        'rule_hash': rule_hash,
        'rule_path': str(rule_path), # PersistentRunner.run里写报告的json.dumps不认识Path，所以转成str
        'out_dir': str(out_dir),
    }

    response = get_task_runner().run(request, timeout=TASK_TIMEOUT_SECONDS)

    report_path = Path(response['report_path'])
    if not report_path.exists():
        raise RuntimeError('task runner did not produce report.html')

    return str(report_path)


def update_task(
        task_id:int, 
        status:str, 
        error:str|None = None, 
        result_path:str | None = None
    ) -> None:
    conn = connect_db()
    try:
        conn.execute(
            'UPDATE tasks SET status = ?, error = ?, result_path = ? WHERE id = ?',
            (status, error, result_path, task_id)
        )
        conn.commit()
    finally:
        conn.close()


async def save_upload(
        file:UploadFile,
        dest:Path,
        original_name:str
) -> int:
    """
    流式写入文件
    """
    total = 0

    with dest.open('wb') as out:

        # := 是 Python 的赋值表达式，通常叫 walrus operator。它在同一个表达式里完成两件事：
        # 把右边的值赋给左边的变量。
        # 把这个值作为整个表达式的结果返回。
        while chunk := await file.read(CHUNK_SIZE):
            total += len(chunk)
            if total > MAX_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=f'{original_name}: file too large'
                )
            out.write(chunk)
    if total == 0:
        raise HTTPException(status_code=400, detail=f'{original_name}: empty file')
    return total



@app.get('/health')
def health() -> dict[str, str]:
    return {'status':'ok'}


@app.get('/', response_class=HTMLResponse)
def index(request:Request):
    return templates.TemplateResponse(request=request, name='index.html')


@app.get('/rules')
def get_rules() -> dict[str, list[dict[str, str]]]:
    return {'rules': list_rule_sets()}


@app.get('/tasks/{task_id}')
def get_task(task_id: int):
    conn = connect_db()
    try:
        row = conn.execute(
            'SELECT id, status, filename, error, result_path, rule_set, rule_hash,' \
            'attempts, started_at, finished_at '
            'FROM tasks WHERE id = ?',
            (task_id,),
        ).fetchone()
    finally:
        conn.close()
    
    if row is None:
        raise HTTPException(status_code=404, detail='task not found')
    return {
        'task_id':row['id'],
        'status':row['status'],
        'filename':row['filename'],
        'error':row['error'],
        'result_path':row['result_path'],
        'rule_set':row['rule_set'],
        'rule_hash':row['rule_hash'],
        'attempts':row['attempts'],
        'started_at':row['started_at'],
        'finished_at':row['finished_at'],
    }


@app.get('/tasks/{task_id}/report')
def get_report(task_id:int):
    conn = connect_db()
    try:
        row = conn.execute(
            'SELECT status, result_path from tasks WHERE id = ?',
            (task_id,),
        ).fetchone()
    finally:
        conn.close()

    if row is None:
        raise HTTPException(status_code=404, detail='task not found')
    if row['status'] != 'succeeded' or not row['result_path']:
        raise HTTPException(status_code=409, detail='report not ready')

    path = Path(row['result_path'])
    if not path.exists():
        raise HTTPException(status_code=404, detail='report file not found')

    return FileResponse(path, media_type='text/html')


@app.post('/tasks', status_code=201)
async def create_task(      
    file:UploadFile = File(...),
    rule_set:str = Form('default'), 
    ):
    original_name = Path(file.filename or '').name

    suffix = Path(original_name).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(status_code=400, detail='unsupported file type')
    
    # load_rule_set会校验当前rule_set是否有效，如果在load_rule_set就把content写入文件了这个校验就无效了。
    _cfg, rule_hash = load_rule_set_with_snapshots(rule_set) 
    
    dest = UPLOAD_DIR / f'{uuid4().hex}{suffix}'
    saved = [dest] 
    conn = None

    try:
        await save_upload(file, dest, original_name)

        conn = connect_db()
        cur = conn.execute(
            "INSERT INTO tasks "
            "(status, filename, stored_path, rule_set, rule_hash) "
            "VALUES (?, ?, ?, ?, ?)",
            ('queued', original_name, str(dest), rule_set, rule_hash),
        )
        conn.commit()
        task_id = cur.lastrowid
    except Exception:
        # 如果写入文件的过程出错就回滚数据库事务和清理已保存的文件
        if conn is not None:
            conn.rollback()
        for path in saved:
            path.unlink(missing_ok=True)
        raise
    finally:
        if conn is not None:
            conn.close()

    return {
            'task_id': task_id,
            'status': 'queued',
            'filename': original_name,
            'rule_set': rule_set,
            }


@app.post('/tasks/batch', status_code=201)
async def create_tasks_batch(
    files: list[UploadFile] = File(...),
    rule_set: str = Form('default')
):
    if not files:
        raise HTTPException(status_code=400, detail='no files')
    if len(files) > MAX_FILES:
        raise HTTPException(
            status_code=400,
            detail=f'too many files, max {MAX_FILES}',
        )
    
    # load_rule_set会校验当前rule_set是否有效，如果在load_rule_set就把content写入文件了这个校验就无效了。
    _cfg, rule_hash = load_rule_set_with_snapshots(rule_set)

    #逐个校验文件格式并保存文件
    saved: list[tuple[str, Path]] = []
    rows: list[tuple[int, str, Path]] = []
    conn = None

    try:
        for file in files:
            original_name = Path(file.filename or '').name
            suffix = Path(original_name).suffix.lower()
            if suffix not in ALLOWED_SUFFIXES:
                raise HTTPException(
                    status_code=400,
                    detail=f'{original_name}: unsupported file type',
                    )

            dest = UPLOAD_DIR / f'{uuid4().hex}{suffix}'
            saved.append((original_name, dest))
            await save_upload(file, dest, original_name)

        conn = connect_db()
        for original_name, dest in saved:
            cur = conn.execute(
                'INSERT INTO tasks (status, filename, stored_path, rule_set, rule_hash) '
                'values (?, ?, ?, ?, ?)',
                ('queued', original_name, str(dest), rule_set, rule_hash),
            )
            rows.append((cur.lastrowid, original_name, dest))
        conn.commit()
    except Exception:
        if conn is not None:
            conn.rollback()
        for _, dest in saved:
            dest.unlink(missing_ok=True)
        raise
    finally:
        if conn is not None:
            conn.close()


    return {
        'tasks': [
            {
                'task_id': task_id,
                'status': 'queued',
                'filename': original_name,
                'rule_set': rule_set,
            }
            for task_id, original_name, _ in rows
        ],
    }


@app.post('/tasks/{task_id}/cancel')
def cancel_task(task_id: int):
    conn = connect_db()
    try:
        cur = conn.execute(
            "UPDATE tasks "
            "SET status = 'cancelled', finished_at = ? "
            "WHERE id = ? AND status = 'queued'",
            (utc_now(), task_id),
        ) # WHERE status = 'queued' 保证取消和 worker 领取之间不会同时成功。
        conn.commit()

        # 如果 worker 已经先领取，rowcount 是 0
        if cur.rowcount == 1:
            return {'task_id': task_id, 'status': 'cancelled'}
        
        row = conn.execute(
            "SELECT status FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
    finally:
        conn.close()
    
    if row is None:
        raise HTTPException(status_code=404, detail='task not found')

    # 409-冲突状态码
    raise HTTPException(
        status_code=409,
        detail=f'task is {row["status"]}'
    )