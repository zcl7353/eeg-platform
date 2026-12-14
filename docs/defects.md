# 缺陷记录

## 1. 回归检查失败被 tee 掩盖

### 现象
回归脚本返回 1，但 CI 最终返回 0，流水线显示绿色。

### 根因
GitHub Actions 默认 bash 未启用 pipefail；管道退出码取最后一个命令 tee。

### 修复
回归步骤增加 `shell: bash` 和 `set -o pipefail`。

### 回归测试
临时修改 baseline，确认 CI 在回归步骤变红。

---

## 2. lifespan 调用未定义的 stop_worker

### 现象
服务启动后关闭时报 NameError。

### 根因
lifespan 中只定义了启动逻辑，没有定义关闭函数；现有测试只调用 worker_once，未进入完整生命周期。

### 修复
实现 stop_worker，设置 WORKER_STOP 并 join 线程；增加 with TestClient 生命周期测试。

### 回归测试
test_lifespan_starts_and_stops_worker。

---

## 3. 无效规则导致上传文件残留

### 现象
提交不存在的规则集时接口返回 400，但 uploads 目录留下文件。

### 根因
上传接口先写入文件，之后才调用 load_rule_set 验证规则。

### 修复
把规则验证移动到文件写入之前，单文件和批量接口都处理。

### 回归测试
test_invalid_rule_leaves_no_upload_file
test_batch_invalid_rule_leaves_no_upload_file