# EEG 质控平台

基于 FastAPI 的 EEG 文件质控服务。用户在浏览器上传 EDF/BDF/FIF/SET 文件，服务创建任务、调用质控库计算通道指标，生成 CSV 和 HTML 报告，并支持按任务编号查询状态和打开报告。

## 功能

- 文件上传与校验：后缀白名单、空文件、单文件 50 MB 上限，批量最多 20 个，返回 400/413/422。
- 任务记录：SQLite 保存状态、原始文件名、存储路径、错误信息和报告路径。
- 状态流转：`queued -> cancelled`，以及 `queued -> running -> succeeded / failed`。
- 质控处理：MNE 读取文件，平均参考、0.5–30 Hz 带通滤波，计算通道峰峰值和标准差，标记异常通道和平坦通道。
- 报告：每个任务生成通道 CSV 和 HTML 汇总，`/tasks/{id}/report` 返回 HTML。
- 网页入口：一次选择多个文件，逐任务轮询状态、打开报告。
- 规则集：内置 `default` 和 `strict` 两套 YAML 规则。创建任务时生成内容寻址快照 `rule_snapshots/<hash>.yaml`，执行、排队和重试始终使用提交时的规则内容。
- 回归基线：固定三类合成 EDF：全部通道正常、单通道平坦、峰峰值超限；分别保存baseline，CI 独立检查并归档报告。
- 测试：80 个 pytest 用例，总覆盖率 85%，其中 `app.py` 覆盖率 92%。覆盖上传校验、批量上传、流式写入清理、任务查询、报告接口、真实 EDF 处理链路、规则集、回归容差、通道缺失、NaN 、超阈值固定样本、规则快照、中断恢复、尝试次数上限。
- 任务执行：SQLite 队列 + 单 worker 线程 + 常驻处理子进程；启动时恢复 running 任务，失败按次数重试，复用 MNE/SciPy 导入。
- 超时控制：子进程超过 300 秒会被终止并记录超时；异常或超时后在下一次任务重新启动。
- CI：pytest 生成 JUnit XML 和覆盖率 XML，回归检查输出文本报告，三者作为 artifact 上传。
- Docker：CI 构建镜像并检查 /health、/rules。
- 任务取消：支持取消排队中的任务；运行中的任务暂不支持取消。

## 快速开始

要求 Python 3.12 及以上。MNE 依赖较多，首次安装需要几分钟。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app:app --reload
```

打开 http://127.0.0.1:8000/。

开发和测试需要额外安装 pytest 和 httpx：

```powershell
pip install -r requirements-dev.txt
```

如果本机已有包含 MNE、FastAPI 的环境，可以直接指定解释器：

```powershell
E:\pyproject\eegqc\.venv\Scripts\python.exe -m uvicorn app:app --reload
```

## 目录

```text
app.py                    FastAPI 应用：上传、任务、报告、首页
eegqc/                    质控库：读取、预处理、指标、报告模板
rules/                    质控规则 YAML
scripts/                  回归 baseline 生成和检查脚本
baselines/                回归 baseline JSON
templates/index.html      网页入口
test/                     pytest 测试和固定 EDF
data/raw/                 本地公共数据，不提交
uploads/                  上传文件，不提交
reports/                  生成的报告，不提交
tasks.db                  SQLite 任务库，不提交
docs/                     数据来源、缺陷、性能与演示记录
Dockerfile                容器构建文件
requirements.txt          运行依赖
requirements-dev.txt      测试依赖
pytest.ini                pytest 配置
.github/workflows/ci.yml  GitHub Actions 测试流程
```

`eegqc/` 是从同作者的独立项目 eegqc 复制的核心模块，便于本仓库单独运行。原项目仍保留在本地，后续可改为 pip 依赖或独立仓库。

## 系统架构

```mermaid
flowchart LR
    Browser[浏览器] -->|上传文件 / 查询状态| API[FastAPI 应用]
    API -->|创建 queued 任务| DB[(SQLite tasks)]
    API -->|返回 HTML 报告| Browser

    Worker[单 worker 线程] -->|条件 UPDATE 领取任务| DB
    Worker -->|JSON Lines| Runner[PersistentRunner]
    Runner -->|stdin / stdout| Child[worker_server 子进程]
    Child -->|MNE / eegqc 处理| Report[CSV 与 HTML 报告]
    Report -->|写入 reports| FS[(reports 目录)]
    Worker -->|更新状态与错误| DB
```

请求处理分成两条路径：

1. 上传请求：校验后缀、大小和规则集，写入 `uploads/`，在 SQLite 创建 `queued` 任务。
2. 后台执行：worker 线程用条件更新领取任务，通过常驻子进程执行 MNE 处理，最后更新任务状态和报告路径。

## API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/` | 网页入口 |
| GET | `/health` | 健康检查 |
| GET | `/rules` | 返回可用规则集及其 hash |
| POST | `/tasks` | 上传单个文件并创建任务，返回 201 |
| POST | `/tasks/batch` | 上传多个文件并批量创建任务，返回 201 |
| GET | `/tasks/{task_id}` | 查询任务状态 |
| GET | `/tasks/{task_id}/report` | 返回 HTML 报告 |
| POST | `/tasks/{task_id}/cancel` | 取消排队中的任务 |

任务状态：

```text
queued -> cancelled
queued -> running -> succeeded
                  -> failed
```

`GET /tasks/{id}` 的返回示例：

```json
{
  "task_id": 1,
  "status": "succeeded",
  "filename": "S001R01.edf",
  "error": null,
  "result_path": "reports/1/report.html",
  "rule_set": "default",
  "rule_hash": "a1b2c3d4e5f6"
}
```

`POST /tasks/batch` 的请求字段名是 `files`，可以重复；返回示例：

```json
{
  "tasks": [
    {"task_id": 1, "status": "queued", "filename": "S001R01.edf", "rule_set": "default"},
    {"task_id": 2, "status": "queued", "filename": "S001R02.edf", "rule_set": "default"}
  ]
}
```

批量接口先校验整批文件，任一文件不合法就整批拒绝，不会创建部分任务。

## 测试

```powershell
pip install -r requirements-dev.txt
python -m pytest -q
```

只跑单元/API 测试，不跑真实处理：

```powershell
python -m pytest -q -m "not integration"
```

覆盖率：

```powershell
python -m pytest --cov=app --cov=eegqc --cov-report=term-missing
```
性能测试记录见 `docs/performance.md`，接口压测记录见 `docs/load_test.md`，缺陷记录见 `docs/defects.md`，演示步骤见 `docs/demo.md`。

测试分两层：

- 单元/API 测试使用 `tmp_path` 隔离数据库和文件，用 `monkeypatch` 替换真实处理函数。
- 集成测试用 MNE 生成一个 3 通道合成 EDF，走真实的 `process_one` 处理链路，断言任务成功、报告可下载、CSV 存在。
- 本地存在 `data/raw/eegmmidb/S001/S001R01.edf` 时，额外跑一个公开 EDF 集成测试；CI 没有该文件时自动跳过。
- 回归检查使用 `test/fixtures/regression_normal.edf`、`test/fixtures/regression.edf`、`test/fixtures/regression_bad.edf` 和对应 baseline，分别覆盖全部正常、单通道平坦、峰峰值超限，不依赖公开数据。

本地覆盖率 85%，其中 `app.py` 91%。CI 覆盖率门禁为 80%。

回归检查需要和 baseline 相同的数值环境。`requirements.txt` 固定了 MNE、NumPy、Pandas 和 SciPy 版本；升级这些依赖时，要同时评估并重新生成 baseline。

## Docker

```powershell
docker build -t eeg-platform .
docker run --rm -p 8000:8000 eeg-platform
```

容器内使用 SQLite 和本地目录，重建容器会丢失任务记录和报告。需要保留时，把 `tasks.db`、`uploads/`、`reports/`、`rule_snapshots/` 挂载到宿主机。

## CI

`.github/workflows/ci.yml` 在每次 push 和 pull request 时执行：

1. 安装 `libgomp1`。
2. 安装 `requirements-dev.txt`。
3. 运行 `pytest --cov=app --cov=eegqc --cov-fail-under=80`，生成 JUnit 和覆盖率 XML。
4. 分别检查正常、平坦通道、超阈值三个回归样本的 baseline，输出三个独立报告。
5. 上传测试与回归报告 artifact。
6. 构建 Docker 镜像，启动容器并检查 `/health`、`/rules`。

## 数据来源

开发测试使用 PhysioNet 的 EEG Motor Movement/Imagery Dataset（EEGMMIDB）1.0.0：

- DOI：https://doi.org/10.13026/C28G6P
- 许可：Open Data Commons Attribution License v1.0（ODC-By 1.0）
- 本地只下载了 `S001R01`、`S001R02`、`S002R01` 三个记录，原始数据不提交到 Git。

详细信息和文件校验见 [docs/data.md](docs/data.md)。

## 设计说明

- 文件内容存 `uploads/`，任务元数据存 SQLite；数据库不存 EDF 二进制。
- 上传文件用随机名保存，避免重名覆盖和路径穿越；原始文件名只用于展示。
- 报告用 Jinja2 `autoescape=True` 渲染，防止文件名中的 HTML 注入。
- SQLite 适合单机；多用户、多实例部署时换 PostgreSQL。
- QC 默认阈值 150 µV / 0.5 µV 是示例值，实际研究需要按数据调整；`strict` 规则集只用于演示规则选择，不代表临床标准。
- 上传时保存规则快照，任务执行和重试通过 `rule_hash` 定位快照；规则文件后续修改或删除不影响已经创建的任务。

## 已知限制

- 没有用户认证和权限控制。
- 上传按 1 MB 分块写入，内存占用受块大小限制；同步写磁盘会短暂阻塞事件循环，高并发时需要 `aiofiles` 或线程池。
- 进程崩溃可能留下未清理的临时文件。
- 报告只包含单文件汇总，没有通道波形和可视化。
- 公开 EDF 集成测试在 CI 中跳过，因为原始数据不提交；CI 用合成 EDF 覆盖真实处理链路。
- 单 worker 串行处理，还没有并发。
- 只支持取消 queued 任务，running 任务需要等待完成或超时。
- 常驻子进程目前只在单 worker 下使用，连续处理和长时间运行的内存变化还需要观察。