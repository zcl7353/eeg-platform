# 接口压测记录

## 环境

- 服务：uvicorn 单进程，单 worker，常驻处理子进程
- 系统：Windows 11
- Python：3.13.5
- 压测工具：Locust 2.48.0
- 输入文件：`test/fixtures/regression_normal.edf`（约 3 KB 的合成 EDF）
- 压测方式：独立项目副本，避免污染本地任务数据库
- 参数：5 个用户，每秒启动 1 个用户，持续 30 秒

## 场景

| 场景 | 请求 |
|---|---|
| 健康检查 | `GET /health` |
| 规则查询 | `GET /rules` |
| 单文件上传 | `POST /tasks` |
| 批量上传 | `POST /tasks/batch` |
| 任务状态查询 | `GET /tasks/{id}` |

## 运行命令

```powershell
E:\pyproject\eegqc\.venv\Scripts\locust.exe `
  -f locustfile.py `
  --host http://127.0.0.1:8012 `
  --headless `
  -u 5 `
  -r 1 `
  -t 30s `
  --csv reports/locust `
  --only-summary
```

## HTTP 压测结果

| 类型 | 名称 | 请求数 | 失败数 | QPS | 中位数 | 平均 | P95 | 最大 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| GET | `/health` | 28 | 0 | 0.95 | 2 ms | 1.60 ms | 2 ms | 2.23 ms |
| GET | `/rules` | 10 | 0 | 0.34 | 2 ms | 1.97 ms | 2 ms | 2.39 ms |
| POST | `/tasks` | 26 | 0 | 0.88 | 11 ms | 13.20 ms | 23 ms | 39.18 ms |
| POST | `/tasks/batch` | 14 | 0 | 0.47 | 11 ms | 11.74 ms | 14 ms | 14.84 ms |
| GET | `/tasks/{id}` | 66 | 0 | 2.24 | 1 ms | 1.54 ms | 2 ms | 2.22 ms |
| 汇总 | 全部请求 | 144 | 0 | 4.89 | 2 ms | 4.68 ms | 15 ms | 39.18 ms |

整体错误率：0%。

## 任务处理结果

压测结束后等待队列清空，数据库状态统计：

```text
succeeded: 54
```

单文件上传 26 次、批量上传 14 次，每次批量 2 个文件，共创建：

```text
26 + 14 * 2 = 54 个任务
```

54 个任务全部完成，没有失败任务。

服务端日志中，预热后的任务处理耗时约为 `0.017s` 到 `0.018s`。首个任务仍包含常驻子进程启动和 MNE/SciPy 导入成本。

## 观察

- 接口错误率为 0，健康检查、规则查询和状态查询的 P95 都在 2 ms 左右。
- 单文件上传 P95 为 23 ms，批量上传 P95 为 14 ms，最大上传耗时约 39 ms。
- 上传接口返回 201 只表示任务已经入队，不代表质控处理完成。
- 单 worker 下处理能力受 worker 串行执行限制；任务量增大时主要压力会出现在任务排队和任务处理阶段。
- 本次使用的是小体积合成 EDF，压测结果主要反映接口、数据库和队列路径，不能代表真实 1.28 MB、64 通道 EDF 的处理吞吐量。

## 结果文件

Locust 生成的结果在 `reports/` 下：

```text
reports/locust_stats.csv
reports/locust_failures.csv
reports/locust_stats_history.csv
```

`reports/` 不提交到 Git，结果摘要保存在本文档中。
