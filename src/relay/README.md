# Python Demo 服务

当前实现 FastAPI 入口、照片录入、EdgeFace-XS 识别、人员管理、批量导入和网页。详见[工程架构](../../docs/architecture.md)。

在仓库根目录的 Python 虚拟环境中运行以下命令。

```sh
python -m pip install -r requirements.txt
python scripts/download_models.py
python scripts/run_demo.py
```

浏览器打开 `http://127.0.0.1:8000/healthz`，预期返回 `{"status":"ok"}`。

主页为 `http://127.0.0.1:8000`。`/healthz` 检查进程存活，`/readyz` 检查模型是否加载。识别和数据 API 统一受访问控制保护，详情见根目录 README。

模块分工：`config.py` 配置与领域错误；`engine.py` 图片校验、YuNet 和 EdgeFace 推理；`edgeface.py` 官方模型结构；`database.py` 持久化；`service.py` 建库、匹配、批量导入；`main.py` HTTP 适配；`web/` 网页。实际运行无 mock 开关，单元测试通过工厂参数注入专用测试引擎。
