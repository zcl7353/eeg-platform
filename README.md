# EEG 质控平台

基于 FastAPI 的 EEG 文件质控服务。用户在浏览器上传 EDF/BDF/FIF/SET 文件，服务创建任务、调用质控库计算通道指标，生成 CSV 和 HTML 报告，并支持按任务编号查询状态和打开报告。

## 功能

- **文件上传与校验** 后缀白名单、空文件、单文件 50 MB 上限，批量最多 20 个，返回 400/413/422。
- **任务记录** SQLite 保存状态、原始文件名、存储路径、错误信息和报告路径。
- **状态流转** `queued -> cancelled`，以及 `queued -> running -> succeeded / failed`。
- **质控处理** 使用 MNE 读取信号，计算原始通道标准差以识别平坦通道，再做平均参考和 0.5–30 Hz 带通滤波，检测峰峰值超限。输入含 NaN 或无穷值时终止处理。平均参考要求至少有两个未标记为坏道的 EEG 通道。
- **报告** 每个任务生成通道 CSV 和 HTML 汇总，`/tasks/{id}/report` 返回 HTML。
- **网页入口** 一次选择多个文件，逐任务轮询状态、打开报告。
- **规则集** 内置 `default` 和 `strict` 两套 YAML 规则。创建任务时生成内容寻址快照 `rule_snapshots/<hash>.yaml`，执行、排队和重试始终使用提交时的规则内容。
- **回归测试** 为正常、单通道平坦、峰峰值超限三类合成 EDF 分别保存基线。校验文件和规则的哈希值后，逐通道比对指标及异常判定。CI 分别执行三组检查并归档报告。
- **本地测试** 86 个 pytest 用例全部通过，总覆盖率 **85.42%**，其中 `app.py` 覆盖率约 92%。[测试说明](#测试)列出了复现命令和 CI 跳过公开数据用例的条件。
- **任务执行** 单个 worker 线程从 SQLite 队列领取任务，常驻子进程复用 MNE 和 SciPy。服务启动时恢复中断任务。写入任务状态时遇到 SQLite 锁冲突，worker 仅重试状态写入，避免重复计算。
- **超时控制** 单次处理超过 300 秒时终止子进程，下次执行任务时重新启动。每个任务最多执行 3 次。
- **CI** GitHub Actions 归档 JUnit XML、覆盖率 XML 和三份回归报告。
- **Docker** CI 构建镜像并启动容器，检查 `/health` 和 `/rules`。
- **任务取消** 支持取消排队中的任务；运行中的任务暂不支持取消。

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
python -m pytest -q --cov=app --cov=eegqc --cov-report=term-missing --cov-fail-under=80
```

相关记录见[处理耗时对比](docs/performance.md)、[接口压测](docs/load_test.md)、[缺陷记录](docs/defects.md)和[演示步骤](docs/demo.md)。

本地使用 Windows 和 Python 3.13.5，测试数据包含公开样本 `data/raw/eegmmidb/S001/S001R01.edf`。仓库不附带该文件，缺少它时 pytest 自动跳过 1 个集成测试。GitHub Actions 使用 Python 3.12，要求总覆盖率至少达到 80%。

| 测试范围 | 关键检查 |
| --- | --- |
| 单元与接口 | 验证分块上传、任务查询、规则快照、报告访问、中断恢复和重试上限。 |
| 故障注入 | 用 SQLite 触发器让批量上传的第二条记录插入失败，检查事务回滚和文件清理。模拟数据库锁冲突，验证状态写入尝试两次时任务只执行一次。 |
| 信号处理 | 检查平均参考所需的 EEG 通道数。用合成 FIF 注入 NaN、正无穷和负无穷，验证任务失败且没有生成通道 CSV。 |
| 端到端处理 | 上传合成 EDF，经真实子进程处理后检查任务状态、HTML 报告和 CSV。存在公开 EDF 样本时额外验证真实数据处理。 |

三组回归检查独立于 pytest，使用 `test/fixtures/` 中的合成 EDF 和 `baselines/` 中的对应基线，无需下载公开样本。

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
