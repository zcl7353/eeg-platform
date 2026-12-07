import sqlite3
import traceback
from pathlib import Path
from uuid import uuid4
from fastapi import FastAPI, BackgroundTasks, File, UploadFile, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.templating import Jinja2Templates

from eegqc.config import Config
from eegqc.pipeline import process_one
from eegqc.report import write_report


app = FastAPI()

UPLOAD_DIR = Path('uploads')
UPLOAD_DIR.mkdir(exist_ok=True)

ALLOWED_SUFFIXES = {'.edf', '.set', '.fif', '.bdf'}
MAX_BYTES = 50 * 1024 * 1024
MAX_FILES = 20
CHUNK_SIZE = 1024 * 1024 # 流式写入块大小，每次读1MB
DB_PATH = Path('tasks.db')

REPORTS_DIR = Path('reports')
REPORTS_DIR.mkdir(exist_ok=True)

# __file__代表当前文件路径，resolve把路径转为绝对路径，让模板路径不受启动目录影响，测试从其他目录运行也能找到模板。
BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / 'templates'))


def connect_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory =sqlite3.Row
    return conn

def init_db() -> None:
    conn = connect_db()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                status TEXT NOT NULL,
                filename TEXT NOT NULL,
                stored_path TEXT NOT NULL,
                error TEXT,
                result_path TEXT
            )
            """
        )
        conn.commit()
    finally:
        conn.close()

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

# 流式写入函数
async def save_upload(
        file:UploadFile,
        dest:Path,
        original_name:str
) -> int:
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
                    detail=f'{original_name}:file too large'
                )
            out.write(chunk)
    if total == 0:
        raise HTTPException(status_code=400, detail=f'{original_name}: empty file')
    return total

def process_task(task_id:int, stored_path:str, original_name:str) -> None:
    try:
        update_task(task_id, 'running')
        out_dir = REPORTS_DIR / str(task_id)
        result = process_one(stored_path, Config(), str(out_dir))

        display_name = Path(original_name).name
        result['file'] = display_name
        csv_path = Path(result['metrics_csv'])
        new_csv = out_dir / f'{Path(display_name).stem}_channels.csv'
        csv_path.rename(new_csv)
        result['metrics_csv'] = str(new_csv)

        report_path = out_dir / 'report.html'
        write_report([result], report_path)
        update_task(task_id, 'succeeded', result_path=str(report_path))
    except Exception as exc:
        update_task(task_id, 'failed', error=f'{type(exc).__name__}: {exc}')
        traceback.print_exc()


init_db()

@app.get('/health')
def health() -> dict[str, str]:
    return {'status':'ok'}


@app.get('/', response_class=HTMLResponse)
def index(request:Request):
    return templates.TemplateResponse(request=request, name='index.html')



@app.get('/tasks/{task_id}')
def get_task(task_id: int):
    conn = connect_db()
    try:
        row = conn.execute(
            'SELECT id, status, filename, error, result_path from tasks WHERE id = ?',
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
        'result_path':row['result_path']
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
    background_tasks:BackgroundTasks,
    file:UploadFile = File(...),
    ):
    original_name = Path(file.filename or '').name

    suffix = Path(original_name).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(status_code=400, detail='unsupported file type')
    
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail='empty file')
    if len(content) > MAX_BYTES:
        raise HTTPException(status_code=413, detail='file too large')
    
    dest = UPLOAD_DIR / f'{uuid4().hex}{suffix}'
    dest.write_bytes(content)

    conn = connect_db()
    try:
        cur = conn.execute(
            'INSERT INTO tasks (status, filename, stored_path) values (?, ?, ?)',
            ('queued', original_name, str(dest)),
        )
        conn.commit()
        task_id = cur.lastrowid
    finally:
        conn.close()

    background_tasks.add_task(process_task, task_id, str(dest), original_name)

    return {
            'task_id': task_id,
            'status': 'queued',
            'filename': original_name,
            }


@app.post('/tasks/batch', status_code=201)
async def create_tasks_batch(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
):
    if not files:
        raise HTTPException(status_code=400, detail='no files')
    if len(files) > MAX_FILES:
        raise HTTPException(
            status_code=400,
            detail=f'too many files, max {MAX_FILES}',
        )

    #逐个校验文件
    saved:list[tuple[str, Path]] = []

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
    #如果异常则清除所有文件        
    except Exception:
        for _, dest in saved:
            dest.unlink(missing_ok=True)
        raise

        
    conn = connect_db()
    try:
        rows: list[tuple[int, str, Path]] = []
        for original_name, dest in saved:
            cur = conn.execute(
                'INSERT INTO tasks (status, filename, stored_path) values (?, ?, ?)',
                ('queued', original_name, str(dest)),
            )
            rows.append((cur.lastrowid, original_name, dest))
        conn.commit()
    #如果异常则清除所有文件
    except Exception:
        conn.rollback()
        for _, dest in saved:
            dest.unlink(missing_ok=True)
        raise
    finally:
        conn.close()

    for task_id, original_name, dest in rows:
        background_tasks.add_task(process_task, task_id, str(dest), original_name)

    return {
        'tasks': [
            {
                'task_id': task_id,
                'status': 'queued',
                'filename': original_name,
            }
            for task_id, original_name, _ in rows
        ]
    }
