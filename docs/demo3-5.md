# Demo3–5 演示说明

[Demo3 · 远程部署和手机连接](demo3-server.md) · [Demo4 · 相机与相册](demo4-phone-scan.md) · [Demo5 · 本机离线识别](demo5-offline.md)

## 在手机上打开

三个 Demo 都以手机为使用端。先按 [Demo3 远程服务器部署](demo3-server.md) 将服务放到远程服务器，然后用手机可达的入口访问以下页面。第一轮可在能建立本地 SSH 转发的手机上试用。用校园 HTTPS 入口时，将下面的路径接在服务域名后。

| 入口 | 怎么试 |
| --- | --- |
| `/` | 从相册选一张照片，查看半身照或合照里的人脸与姓名职位。 |
| `/scan/online` | 选「开始识别」调用相机扫描，也可选「相册试识别」。合照可以从页面顶部进入「照片识别」。 |
| `/scan/offline` | 联网准备资源，导入人员库 JSON 或手动用单人照录入，再断网刷新。可从相册查人，也可用相机自动扫描。首版识别画面中央的人脸。 |

## 本地开发验证

仓库根目录运行以下命令。示例复用已有的运行目录。初次运行时先确保 [Python 依赖已安装](../src/relay/README.md)，`relay.cli models` 会检查或下载模型。

```powershell
$env:FACERECALL_HOME = 'D:\FaceRecallRuntime'
$env:PYTHONPATH = 'src'
python -m relay.cli models
npm.cmd install --prefix dist/demo5 --ignore-scripts --no-audit --no-fund onnxruntime-web@1.22.0
python -m uvicorn --app-dir src relay.main:app --host 127.0.0.1 --port 8020
```

| 入口 | 怎么试 |
| --- | --- |
| [照片识别](http://127.0.0.1:8020/) | 用相册照片检查人员库、合照和姓名职位。 |
| [相机扫描](http://127.0.0.1:8020/scan/online) | 点「开始识别」，授权相机，把已录入的人脸放在画面中央。也可以用相册试识别。 |
| [本机离线识别](http://127.0.0.1:8020/scan/offline) | 点「准备离线资源」，成功后用清晰单人照录入，再断网刷新并试识别。 |

## Demo4 · 比较网页与小程序

两个入口共用 `/api/scan`。它接收 JPEG 帧，只返回归一化人脸框、匹配状态、姓名、职位。两端约每 550 毫秒最多处理一帧，优先选画面中央的人脸，连续两帧的结果一致才显示姓名。停用或页面退到后台时关闭相机。网页标签贴框显示，小程序先在预览上方显示姓名职位。

小程序用微信开发者工具导入 `minapp/`，填写服务地址，可选「开始扫描」或「相册识别」。相册识别沿用 Demo2 的多人分析接口，照片按编号画框，信息显示在预览下方。手机体验版需要 AppID、体验成员和微信已配置的 HTTPS 请求域名。网页调用相机要用浏览器信任的 HTTPS 入口，或手机建立的回环 SSH 转发地址。先比较近距离首次出名耗时、标签稳定性和网络恢复。

## Demo5 · 本机模型和人员库

异地试用时，可直接发单文件相册版，或把静态网页包上传到可访问的 HTTPS 站点后分享链接。操作见 [Demo5 分发说明](demo5-offline.md#发给异地的收件人)。

首次联网准备时，浏览器缓存网页、ONNX Runtime Web 和两个 ONNX 模型，总计约 50 MB。断网后仍在原浏览器打开同一地址。YuNet 检测、SFace 特征提取在浏览器内运行。姓名、职位和本机生成的特征保存在浏览器站点存储，可为同一人录入多张参考照。相机帧和查库都在本机。测试时换一张同人的照片，再试一张库外照片。

本版离线库可从相册手动录入，也可以在「导入已有人员库」选择 `FaceRecall-faculty-phone.json`，继续使用自动导入的人物资料。JSON 含姓名、职位和 SFace 特征，单独保管。清除浏览器站点数据会清掉模型和人员库。手机真机要核对相机、WebAssembly 和离线缓存支持，再测连续取帧时的耗时与温度。

离线实现参考了 [ONNX Runtime Web 部署文档](https://onnxruntime.ai/docs/tutorials/web/deploy.html)、[OpenCV 的 YuNet 后处理](https://github.com/opencv/opencv/blob/4.x/modules/objdetect/src/face_detect.cpp) 和 [SFace 五点对齐](https://github.com/opencv/opencv/blob/4.x/modules/objdetect/src/face_recognize.cpp)。
