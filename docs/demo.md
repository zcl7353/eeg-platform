# 演示流程

## 1. 启动服务

```powershell
cd E:\pyproject\EEG_Platform
E:\pyproject\eegqc\.venv\Scripts\python.exe -m uvicorn app:app
```

打开 `http://127.0.0.1:8000/`。

## 2. 上传与质控

1. 在页面选择 `default` 规则。
2. 选择 `data/raw/eegmmidb/S001/S001R01.edf`。
3. 点击上传。
4. 等待任务从 `queued` 变为 `succeeded`。
5. 打开 HTML 报告，展示通道 CSV 和汇总指标。

命令行也可以演示：

```powershell
curl.exe -X POST http://127.0.0.1:8000/tasks `
  -F "file=@data/raw/eegmmidb/S001/S001R01.edf"
```

## 3. 演示规则集

```powershell
curl.exe http://127.0.0.1:8000/rules
```

返回 `default` 和 `strict` 及其规则 hash。创建任务时会保存规则快照，后续执行和重试使用该快照。

## 4. 演示任务取消

取消排队中的任务：

```powershell
curl.exe -X POST http://127.0.0.1:8000/tasks/1/cancel
```

运行中任务取消接口会返回 409；当前只支持取消 `queued` 状态。

## 5. 演示回归基线

```powershell
E:\pyproject\eegqc\.venv\Scripts\python.exe scripts/check_regression.py `
  test/fixtures/regression_normal.edf `
  --rule default `
  --baseline baselines/regression_normal_default.json
```

预期输出：

```text
PASS: no metric changes
```

超阈值样本：

```powershell
E:\pyproject\eegqc\.venv\Scripts\python.exe scripts/check_regression.py `
  test/fixtures/regression_bad.edf `
  --rule default `
  --baseline baselines/regression_bad_default.json
```

平坦通道样本

```powershell
E:\pyproject\eegqc\.venv\Scripts\python.exe scripts/check_regression.py `
  test/fixtures/regression.edf `
  --rule default `
  --baseline baselines/regression_default.json
```

## 6. 演示 CI

打开 GitHub Actions 页面，展示：

- pytest 与覆盖率门禁
- 三个回归 baseline 检查（正常、平坦通道、超阈值）
- JUnit、覆盖率和回归报告 artifact
- Docker 镜像构建与 `/health`、`/rules` 冒烟检查

## 7. 面试时重点解释

- 上传接口只创建 `queued` 任务，worker 用条件 `UPDATE` 防止重复领取。
- 上传时按规则内容哈希保存快照，执行和重试只读取快照，避免排队期间规则被修改导致记录哈希和实际规则不一致。
- 任务在常驻子进程中执行，超时或崩溃后下一次任务重启子进程。
- 回归检查比较文件 hash、规则 hash、通道指标和标签。
- 正常运行结果和错误状态都写入 SQLite，支持查询和恢复。

## 8. 注意事项

- 第一个任务包含常驻子进程启动和 MNE/SciPy 导入，耗时会高于后续任务。
- worker 空闲时每秒轮询一次，客户端看到的总时间包含排队等待。
- 不要现场修改 `main` 分支的 baseline；验证 CI 失败时使用临时分支。
- Docker 快速验证依赖 CI；本机没有 Docker 时演示网页和 pytest 即可。
