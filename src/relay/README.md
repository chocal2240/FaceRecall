# Demo1 网站实现人脸识别

版本标记 `Demo1_网站实现人脸识别`。

网页可以选择照片查库，也可以填写姓名录入。YuNet 检测并定位人脸，SFace 提取 128 维特征，由 Python 在 SQLite 人员库中做余弦比对。无匹配显示「未识别」，无脸、多人脸和过小人脸会提示换照片。

在仓库根目录启动。以下命令使用 PowerShell 和 Python 3.12，`--app-dir src` 保留原有 FastAPI 启动入口。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:FACERECALL_HOME = 'D:\FaceRecallRuntime'
$env:PYTHONPATH = 'src'
python -m relay.cli models
python -m relay.cli import-faculty data/faculty_photos/manifest.csv
python -m uvicorn --app-dir src relay.main:app --host 127.0.0.1
```

浏览器打开 `http://127.0.0.1:8000/`。服务健康检查为 `GET /healthz`。手头只有手动录入照片时，可跳过批量导入。Linux 上可将 `FACERECALL_HOME` 设为服务账户可写的运行目录。默认运行目录是用户主目录下的 `FaceRecallRuntime`。

手机同一局域网演示时，可将 Uvicorn 的监听地址改为开发机的局域网 IP，然后在手机浏览器访问该 IP 的 8000 端口。通过手机流量访问时需要另有可达的部署地址。

## 数据和复测

- 模型保存在运行目录的 `models/`，下载命令会核对 SHA-256。人名与特征位于 `data/people.sqlite3`。用户上传的查询照片用完即释放。建库原照留在输入目录。
- 学院导入读现有 CSV。相对照片路径以清单所在目录为准。重复运行会跳过同一人员已入库的同一张照片。
- 初始余弦阈值是 0.50，榜首还需比第二名高至少 0.05。它们是 Demo 初始值。验收时用不同于录入照片的库内照片，再用库外照片测试拒识。

[OpenCV 官方人脸识别示例](https://docs.opencv.org/4.x/d0/dd4/tutorial_dnn_face.html) · [工程架构](../../docs/architecture.md)
