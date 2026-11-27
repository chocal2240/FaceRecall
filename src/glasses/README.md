# Rokid 眼镜端

此目录预留给乐奇眼镜联调。拿到目标型号后，从官方示例验证取一张图和镜片显示固定文本，再试在手机或老师专用服务器上识别后回显姓名。详见[可行性分析](../../docs/feasibility-analysis.md)。

## 已实现的设备侧接入契约

- `POST /api/recognize`：multipart 字段 `file`，JPEG/PNG/WebP，最大 10 MB。
- 请求头：`X-FaceRecall-Client: 1`；配置口令后增加 `Authorization: Bearer <口令>`。
- 成功响应状态：`matched`、`unknown`、`ambiguous`、`empty_gallery`。仅 `matched` 包含 `person` 的姓名、ID 和备注。
- 图片问题：HTTP 422，`error.code` 可为 `no_face`、`multiple_faces`、`blurred_face` 等；模型尚未就绪为 HTTP 503。
- 设备适配器负责取图、压缩、超时、断线重连、结果文本长度以及请求序号。新请求发起时清除旧姓名；只显示最新请求对应的结果，避免延迟返回覆盖当前人物。

当前网页完成上述上传与显示路径，眼镜 SDK 接入及实机测试待型号确定后进行。
