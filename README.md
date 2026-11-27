# FaceRecall

FaceRecall 面向学术会议等交流场景，提供人脸检索与人员信息提示。使用已有照片建立人员库，通过鸿蒙手机上的网页完成识别验证，后续接入乐奇眼镜的图像采集与信息显示能力。

当前已实现本地 Demo：**YuNet 检测与对齐 → EdgeFace-XS 提特征 → SQLite 人员库匹配 → 手机网页显示**。支持手动录入、多照片补充、人员管理、批量导入、未知人员拒识和备份恢复。当前使用官方预训练权重，设备型号与真实数据集到位后再进行训练、阈值校准和架构调整。

## 项目结构

| 路径 | 用途 |
| --- | --- |
| `src/relay/` | FastAPI 服务、识别引擎、SQLite 人员库、业务逻辑与网页 |
| `src/glasses/` | 乐奇眼镜联调预留 |
| `configs/`、`scripts/evaluation/` | 配置示例、独立查询照片评测入口 |
| `minapp/`、`src/android/` | 旧版小程序模板与安卓预留，留作参考 |
| `docs/`、`img/` | 当前需求、技术说明及历史方案和配图 |

[需求文档](docs/requirements.md) · [技术栈与架构](docs/architecture.md) · [可行性分析](docs/feasibility-analysis.md)

## 快速启动

使用 Python 3.11 或 3.12。在仓库根目录运行：

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe scripts/download_models.py
.venv/Scripts/python.exe scripts/run_demo.py
```

打开 **http://127.0.0.1:8000**。Windows 完成安装后也可双击 `start-demo.cmd`。Linux/macOS 将命令中的 `.venv/Scripts/python.exe` 换为 `.venv/bin/python`。

首次启动保持人员库为空。在「录入人员」中填写姓名、选择一张清晰单人照片，再用另一张照片识别。人员库支持改名、备注、补图、移除照片和删除人员。合照、无脸、过小或模糊照片会返回具体提示。

模型与人员库默认保存在仓库同级的 `FaceRecall-local/models/` 和 `FaceRecall-local/data/`。查询原图处理后释放；建库只保存特征、图片摘要与对齐后的人脸预览。访问口令、照片、数据库、模型权重和测试临时文件均不进入 Git。

## 从手机访问

电脑与手机处于同一个可信局域网。将下列示例 IP 替换为电脑的实际局域网 IP：

```powershell
$env:FACERECALL_ACCESS_TOKEN = Read-Host '设置至少 24 字符的访问口令' -MaskInput
.venv/Scripts/python.exe scripts/run_demo.py --host 192.168.1.10
```

手机访问 `http://192.168.1.10:8000`，输入口令即可使用。`Read-Host -MaskInput` 需要 PowerShell 7；其他 shell 可通过安全的本地环境配置设置同名变量。本机默认监听回环地址；局域网监听要求显式设置口令。公网部署应配合 HTTPS 反向代理、访问限制与备份策略。浏览器口令仅保存在当前标签页的 sessionStorage，运行状态页可清除。

手机型号与 HarmonyOS 版本确定后，需要在实机核对相册选图、图片方向、网络和响应时间。眼镜联调入口见 `src/glasses/README.md`。

## 批量导入与备份

网页接受 ZIP：根目录包含 UTF-8 的 `manifest.csv`，照片路径相对 ZIP 根目录。每条记录需要 `person_key,name,photo`，可选 `notes`；同一人多张照片沿用同一 `person_key`。

```csv
person_key,name,photo,notes
P001,示例老师,photos/person-001.jpg,研究方向
P001,示例老师,photos/person-001-side.jpg,研究方向
```

成功项逐条保存，失败项列明原因；同一人员的重复照片跳过，同一编号对应不同姓名会报冲突。每包最多 200 行、32 MB 压缩体积、100 MB 解压体积；单张照片最多 10 MB。也支持本地目录导入：

```powershell
.venv/Scripts/python.exe scripts/import_people.py --manifest D:/资料/manifest.csv --photos D:/资料 --report ../FaceRecall-local/import-report.json
```

「人员库」页可下载一致性 SQLite 备份。恢复到**新的数据目录**后，用启动参数切换目录：

```powershell
.venv/Scripts/python.exe scripts/restore_backup.py D:/备份/facerecall-backup.sqlite3 ../FaceRecall-local/restored
.venv/Scripts/python.exe scripts/run_demo.py --data-dir ../FaceRecall-local/restored
```

## 验证与后续开发

```powershell
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
.venv/Scripts/python.exe -m pytest -q
```

接口定义位于受访问控制保护的 `/api/openapi.json`。模型缺失时页面和人员管理仍可访问，识别返回 `model_not_ready`；生产入口始终使用真实引擎。

- [配置与模型替换](configs/README.md)
- [评测清单与指标](scripts/evaluation/README.md)
- [本地验证记录](docs/demo-validation.md)
- [模型来源与许可证](docs/model-provenance.md)

初始余弦阈值为 `0.55`，不同人员第一、第二候选分差为 `0.08`，均为待校准参数。当前 Demo 的功能验证适用于软件流程；真实人员准确率、会场条件和硬件兼容性由后续独立数据及实机验证。探索阶段沿用固定单 seed，训练工作在数据和任务配置确定后开展。
