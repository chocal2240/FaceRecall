# 授权中转服务

当前实现 FastAPI 入口和 `GET /healthz`，用于验证服务可以启动。授权记录、加密特征包中转、回执和撤回同步是该模块的后续职责。

在仓库根目录的 Python 虚拟环境中运行以下命令。

```sh
python -m pip install -r requirements.txt
python -m uvicorn --app-dir src relay.main:app --host 127.0.0.1
```

浏览器打开 `http://127.0.0.1:8000/healthz`，预期返回 `{"status":"ok"}`。
