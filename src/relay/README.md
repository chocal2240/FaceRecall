# FaceRecall 网页启动说明

打开 Demo2 网页后选一张半身照或合照，页面会把「姓名 - 职位」与脸框一起显示在照片预览里。照片内没有空位时，标签放在预览画布的底边。切换到「录入熟人」后，点击脸框，在对应输入框填姓名和可选职位，再点「保存录入信息」。姓名留空会跳过这一框。

在仓库根目录启动。以下命令使用 PowerShell 和 Python 3.12，`--app-dir src` 保留原有 FastAPI 启动入口。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:FACERECALL_HOME = 'D:\FaceRecallRuntime'
$env:PYTHONPATH = 'src'
python -m relay.cli models
python -m relay.cli import-faculty data/faculty_photos/manifest.csv
python -m uvicorn --app-dir src relay.main:app --host 127.0.0.1 --port 8001
```

浏览器打开 `http://127.0.0.1:8001/`。服务健康检查为 `GET /healthz`。手头只有手动录入照片时，可跳过批量导入。Linux 上可将 `FACERECALL_HOME` 设为服务账户可写的运行目录。默认运行目录是用户主目录下的 `FaceRecallRuntime`。

手机同一局域网演示时，可将 Uvicorn 的监听地址改为开发机的局域网 IP，然后在手机浏览器访问该 IP 的 8001 端口。通过手机流量访问时需要另有可达的部署地址。

## 数据和复测

- 模型保存在运行目录的 `models/`，下载命令会核对 SHA-256。人名与特征位于 `data/people.sqlite3`。用户上传的查询照片用完即释放。建库原照留在输入目录。
- 学院导入读现有 CSV。相对照片路径以清单所在目录为准。重复运行会跳过同一人员已入库的同一张照片。
- 已有学院库可用 `python -m relay.cli sync-positions data/faculty_photos/manifest.csv` 填补空缺职位。只更新人员信息，已有职位和特征样本保留。
- 原图脸框最短边达到 24 像素才尝试查库。初始余弦阈值仍为 0.50，榜首还需比第二名高至少 0.05。验收时用不同于录入照片的库内照片，再用库外照片测试拒识。

[Demo2 技术文档](../../Demo2_半身照与多人识别改良.md) · [Demo1 技术文档](../../Demo1_网站实现人脸识别.md) · [工程架构](../../docs/architecture.md)
