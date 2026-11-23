# Python 服务骨架

当前实现 FastAPI 入口和 `GET /healthz`。首个 Demo 可复用这个骨架实现本地照片录入、小库识别和手机页面。详见[工程架构](../../docs/architecture.md)。

在仓库根目录的 Python 虚拟环境中运行以下命令。

```sh
python -m pip install -r requirements.txt
python -m uvicorn --app-dir src relay.main:app --host 127.0.0.1
```

浏览器打开 `http://127.0.0.1:8000/healthz`，预期返回 `{"status":"ok"}`。
