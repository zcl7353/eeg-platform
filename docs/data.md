# 公共 EEG 数据

开发测试使用 PhysioNet 的 EEG Motor Movement/Imagery Dataset（EEGMMIDB）。

## 数据集信息

- 名称：EEG Motor Movement/Imagery Dataset（EEGMMIDB）
- 版本：1.0.0
- 来源：https://physionet.org/content/eegmmidb/1.0.0/
- DOI：https://doi.org/10.13026/C28G6P
- 许可：Open Data Commons Attribution License v1.0（ODC-By 1.0）
- 引用：Schalk, G. (2009). EEG Motor Movement/Imagery Dataset (version 1.0.0). PhysioNet. RRID:SCR_007345. https://doi.org/10.13026/C28G6P

## 本地使用的记录

| 文件 | 受试者 | 内容 | 大小 |
| --- | --- | --- | --- |
| `S001/S001R01.edf` | S001 | 基线，睁眼 | 1,275,936 字节 |
| `S001/S001R02.edf` | S001 | 基线，闭眼 | 1,275,936 字节 |
| `S002/S002R01.edf` | S002 | 基线，睁眼 | 1,275,936 字节 |

校验结果：

- EDF+C 格式，65 个信号：64 个 EEG 通道和 1 个 EDF Annotations 通道。
- 每个文件 61 个数据记录，每条 1 秒，共 61 秒。
- EEG 通道每个记录 160 个采样点，即 160 Hz。

## 使用说明

原始文件放在 `data/raw/`，该目录已加入 `.gitignore`，不提交到 Git。使用和再分发需遵守 ODC-By 1.0，并在成果中注明来源和 DOI。
