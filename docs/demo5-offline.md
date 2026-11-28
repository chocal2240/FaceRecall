# Demo5 技术文档 · 手机离线识别

Demo5 在手机浏览器内运行 YuNet 和 SFace。发文件可以直接从相册识别。需要实时相机时，可以发 HTTPS 网页链接。两种形式都在收件人的手机上查库和推理。

## 发给异地的收件人

### 微信发一个文件

1. 用微信发 `dist/FaceRecall-Demo5-WeChat.html`，约 52 MB。文件已经带上模型、推理组件和当前学院库。接收方只需要这一个文件。学院库含姓名、职位和人脸特征，发给这次试用的收件人即可。
2. 收件人在微信里下载文件，点「用其他应用打开」，选 Chrome 或手机自带浏览器。打开后看到「熟人识别」和人员库人数，就可以点「从相册选照片」。这是网页文件，打开即用。
3. 如果微信只显示文件内容或打开提示一直留在页面上，先保存到手机，再从系统文件管理器选择浏览器打开。若这台手机的浏览器也无法运行本地网页，可用下面的 HTTPS 方式。

`dist/FaceRecall-Demo5-offline.html` 是同一页面的空库版。需要分享空白版时发这一份，由收件人展开「导入其他人员库」导入 JSON，或从照片录入。部分手机浏览器只能保留本次打开时的录入和导入数据。

### 分享 HTTPS 链接 · 相册与摄像头

1. 将 `dist/FaceRecall-Demo5-web.zip` 一次性部署到手机能访问的 HTTPS 静态托管平台。以 Cloudflare Pages 为例，在 Workers & Pages 新建 Direct Upload 项目，拖入 ZIP，部署后复制平台给出的 HTTPS 首页链接。部署包已把较大的 SFace 模型分成两个文件，单个资源不超过 25 MiB。也可以解压后把 `index.html` 所在目录上传到已有的 HTTPS 静态站。 [Cloudflare Pages 上传步骤与限制](https://developers.cloudflare.com/pages/get-started/direct-upload/)
2. 把网址发给收件人，把人员库 JSON 通过你选定的方式单独交给收件人。网页包含网页、程序和模型，收件人的照片、识别结果和人员库都在浏览器内处理。
3. 对方用自己的手机浏览器打开链接，点「准备离线资源」，等待下载约 50 MB 并显示「离线资源已就绪」。中途断线后再次点击，会继续获取缺失文件。在支持安装网页应用的浏览器里，可以从浏览器菜单「安装应用」或「添加到主屏幕」。导入人员库后可断网，用同一个浏览器重新打开原网址或由主屏幕图标启动。 [浏览器安装网页应用的要求](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable)

静态托管在首次准备或缓存被清除时提供文件，收件人的手机无需和发送方的电脑互通。普通 HTML 文件页无法注册用于 HTTPS 站点的 Service Worker，所以直接发文件版把模型嵌入页面。 [Service Worker 注册条件](https://developer.mozilla.org/en-US/docs/Web/API/ServiceWorkerContainer/register)

## 用现有本机入口测试

1. **第一次先联网。** 用手机打开 Demo3 首页，点顶部「离线识别」，或在站点地址后加 `/scan/offline`。点「准备离线资源」，等页面提示「离线资源已就绪」。大约需要下载 50 MB，可以先在 Wi-Fi 下做。
2. **告诉手机要认谁。** 将 `FaceRecall-faculty-phone.json` 放到手机的「文件」或「下载」目录。回到网页点「导入已有人员库」，选择这份 JSON，页面会显示已导入的人数。也可以在下面「录入本机」选一张清晰的单人照，填写姓名，再保存。导入人员库选 JSON，认人时的「相册试识别」选照片。
3. **断网试一次。** 打开飞行模式并关闭 Wi-Fi，用同一手机、同一浏览器重新打开刚才的完整地址。先点「相册试识别」，选一张库内人员的照片，再点「开始识别」并授权摄像头试实时扫描。当前页面聚焦画面中央的人脸。

可以把离线页加到浏览器书签。如果第一次通过手机 SSH 转发进入，也是在准备完成后用相同的 `http://127.0.0.1:8020/scan/offline` 重新打开。离线试用时可以先断开 SSH 隧道。缓存和人员库跟随浏览器及站点地址，清理站点数据后需要重新准备。 [Service Worker 离线缓存说明](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Offline_and_background_operation)

## 功能怎么实现

| 功能 | 实现 |
| --- | --- |
| 首次准备 | 在 `/scan/offline` 点「准备离线资源」。浏览器注册 Service Worker，将页面、脚本、ONNX Runtime Web 和两份 ONNX 模型放入 Cache Storage，总计约 50 MB。模型和 WASM 文件由 `/scan/asset/` 提供。 |
| 断网打开 | Service Worker 用同一网址命中缓存。推理引擎直接读取缓存中的模型和 WASM。首次准备需要可信 HTTPS 或浏览器认可的回环安全上下文。 |
| 保留学院库 | 「导入已有人员库」读取本机 JSON，检查模型版本及向量格式，将姓名、职位和归一化后的 128 维 SFace 向量写入站点 `localStorage`。已存在的同一学院记录标识按导入文件更新。 |
| 手动录入 | 用一张清晰单人参考照填姓名和可选职位，手机端提特征并保存。手动补录同一人的不同照片时，保留最近五个样本。 |
| 相册识别 | 微信文件版复用 Demo2 的页面、脸框和姓名职位标签。在手机端对全图及局部区域检测，逐张脸提取特征和比对。HTTPS 扫描页的相册入口沿用中央单脸流程。 |
| 相机扫描 | 授权后直接从实时预览抽帧。同样选中央脸，连续两帧确认后显示姓名。离线情况下相机画面无需上传。 |

推理使用 ONNX Runtime Web 的单线程 WASM。YuNet 以 `640 × 640` 填充输入检测，得到人脸框和五点坐标。SFace 接收对齐后 `112 × 112` 的人脸，生成并归一化 128 维向量。每人多个向量取最高余弦相似度，最高分达到 0.50 且比第二名至少高 0.05 才显示姓名。该阈值来自当前工程设置，真机表现需要用同人独立照片与库外样本检查。 [ONNX Runtime Web 部署文档](https://onnxruntime.ai/docs/tutorials/web/deploy.html) · [OpenCV 人脸检测和识别](https://docs.opencv.org/4.x/d0/dd4/tutorial_dnn_face.html) · [W3C 安全上下文](https://w3c.github.io/webappsec-secure-contexts/#is-origin-trustworthy)

实现见 [单文件相册](../src/relay/web/scan/file-photo.mjs)、[端侧推理](../src/relay/web/scan/offline-engine.mjs)、[缓存清单](../src/relay/web/scan/offline-assets.mjs) 和 [分发打包脚本](../scripts/package_demo5.py)。工作区备齐模型、ONNX Runtime Web 和许可证后，在仓库根目录执行以下命令。省略 `--gallery` 参数时只生成空库文件和静态网页包。

```powershell
npm.cmd install --prefix dist/demo5 --ignore-scripts --no-audit --no-fund esbuild@0.25.12 fflate@0.8.2
python -B scripts/package_demo5.py --gallery dist/FaceRecall-faculty-phone.json
```

## 怎么验收

先用一张未参与建库的库内人员照片确认姓名，再用库外人员照检查「未识别」。真机上记录首次加载、连续扫描几分钟后的延迟和发热，看看老师能否在正常交谈距离用起来。

已在电脑 Chrome 的手机视口中验证，微信文件版断网打开后直接读取内置库，合照中的两张脸均显示脸框和匹配标签。HTTPS 版的离线相机使用模拟视频流验证。微信转交文件、鸿蒙浏览器打开和真机耗时仍待实测。
