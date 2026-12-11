"""HTML 报告：把汇总结果渲染成一张表。

用 Jinja2 而不是字符串拼接，原因是模板和数据分开，
改样式不用动 Python 代码，也不会漏掉转义。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jinja2 import Template

TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>EEG 质控报告</title>
  <style>
    body { font-family: -apple-system, "Microsoft YaHei", sans-serif; margin: 32px; color: #222; }
    h1 { font-size: 20px; }
    table { border-collapse: collapse; font-size: 13px; }
    th, td { border: 1px solid #ccc; padding: 4px 10px; text-align: left; }
    th { background: #f2f2f2; }
    .failed { color: #b00020; }
  </style>
</head>
<body>
  <h1>EEG 批处理质控报告</h1>
  <p>共 {{ rows|length }} 个文件，成功 {{ ok }} 个，失败 {{ failed }} 个。</p>
  <table>
    <tr>
      <th>文件</th><th>通道数</th><th>采样率</th>
      <th>异常通道</th><th>平坦通道</th><th>状态</th>
      <th>规则集</th>
    </tr>
    {% for r in rows %}
    <tr>
      <td>{{ r.file }}</td>
      <td>{{ r.n_channels if r.n_channels is defined else "-" }}</td>
      <td>{{ r.sfreq if r.sfreq is defined else "-" }}</td>
      <td>{{ r.bad_channels if r.bad_channels is defined else "-" }}</td>
      <td>{{ r.flat_channels if r.flat_channels is defined else "-" }}</td>
      <td class="{{ 'failed' if r.status == 'failed' else '' }}">{{ r.status }}</td>
      <td>{{ r.rule_set if r.rule_set is defined else "-"}}</td>
    </tr>
    {% endfor %}
  </table>
</body>
</html>
"""


def write_report(results: list[dict[str, Any]], path: str | Path) -> None:
    ok = sum(1 for r in results if r.get("status") == "ok")
    html = Template(TEMPLATE, autoescape=True).render(
        rows=results,
        ok=ok,
        failed=len(results) - ok,
    )
    Path(path).write_text(html, encoding="utf-8")
