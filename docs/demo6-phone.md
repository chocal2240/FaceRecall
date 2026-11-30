# Demo6 技术文档 · 浏览器端人脸识别

对应 GitHub `demo6` 归档（`047a2d2`）和本地 `camera-v2.html` 入口。相册、相机取帧、特征提取和人员库比对都在当前设备的浏览器中执行。部署网页时，静态服务负责分发页面和模型。

## 模型和运行时

| 环节 | 选型 | 本版输入和输出 | 权重文件大小 |
| --- | --- | --- | ---: |
| 人脸检测 | OpenCV Zoo YuNet 2023mar，`face_detection_yunet_2023mar.onnx` | 输入 `1 × 3 × 640 × 640` 的 Float32 张量。前端解码输出得到候选脸框、检测分数及五个面部关键点。 | 232,589 字节，约 227 KiB |
| 特征提取 | OpenCV Zoo SFace 2021dec，`face_recognition_sface_2021dec.onnx` | 输入五点对齐后的 `1 × 3 × 112 × 112` Float32 张量，输出 128 维特征。 | 38,696,353 字节，约 36.90 MiB |

Demo6 沿用两份原始预训练 ONNX 权重。YuNet 体积小，一次推理就能给出脸框和 SFace 对齐所需的关键点。沿用 SFace 可以直接复用现有的人员库。网页里由 ONNX Runtime Web 1.22.0 的单线程 WebAssembly 执行推理，页面打开期间复用两个模型会话。 [YuNet 模型说明](https://raw.githubusercontent.com/opencv/opencv_zoo/main/models/face_detection_yunet/README.md) · [SFace 模型说明](https://raw.githubusercontent.com/opencv/opencv_zoo/main/models/face_recognition_sface/README.md) · [ONNX Runtime Web 部署文档](https://onnxruntime.ai/docs/tutorials/web/deploy.html)

两份权重合计约 37.13 MiB。WebAssembly 二进制另占 10.69 MiB。打包时按仓库锁定的 SHA-256 校验权重。网页版将 SFace 分成 20.00 MiB 和 16.90 MiB 两个文件，加载时拼回原始字节，以适应单个静态资源的大小限制。包中附有 YuNet（MIT）、SFace（Apache 2.0）及 ONNX Runtime 和 fflate 的许可证。 [模型下载与校验](../src/relay/cli.py) · [打包脚本](../scripts/package_demo5.py)

## 分发与界面

| 产物 | 本次实测大小 | 用户如何使用 |
| --- | ---: | --- |
| `FaceRecall-Demo6-web.zip` | 37.66 MiB，解包后约 47.95 MiB | 在手机上从 HTTPS 打开，在电脑上可用本机 HTTP 打开。首页包含相机扫描、相册识别和录入入口。人员库可在页面导入。 |
| `FaceRecall-Demo6-offline.html` | 49.75 MiB | 空库单文件版。浏览器打开后可导入人员库或手动录入，适合分发相册试用。 |
| `FaceRecall-Demo6-WeChat.html` | 50.04 MiB | 同一单文件版加上预载的学院库，经微信发给试用人。打开后可直接选相册照片。 |

表内大小来自工作区 `dist/` 实际文件，1 MiB 等于 1,048,576 字节。单文件 HTML 将模型和运行时压缩后以 Base64 嵌入页面，ZIP 则保存独立资源再压缩打包。

- **相册识别** 在选中的照片上画出带编号的人脸框。匹配成功时显示「姓名 - 职位」，职位为空时只显示姓名。未通过比对的人脸仍有框，标签显示「未识别」。标签优先放在脸框附近的空白处，照片上空间不足时移到下方标签区，并用引线保留对应关系。
- **相机扫描** 视频预览上最多显示一个框。先显示「正在确认」，匹配稳定后显示姓名和职位。标签优先放在框上方，其次放在框下方。放不下时可看预览上方的文字结果。浏览器提供多个可用镜头时，页面显示「镜头」选择框。
- **录入熟人** 切换到录入模式，选照片、点脸框，填写姓名和可选职位，再保存。录入与识别结果共用同一套脸框和标签。 [相册交互与展示](../src/relay/web/app.js) · [相机交互](../src/relay/web/scan/live-camera.mjs)

## 检测、识别与存储

1. **相册输入。** 选图后保留宽高比，较长边最多为 1920 像素。先对整图做一次检测。较长边超过 640 像素且整图没有候选脸时，自动分区补检。已有检测结果但漏掉小脸时，可点「补检小脸」。补检使用最大 `640 × 640` 的重叠区域，起点步长为 480 像素。
2. **相机输入。** 取得授权后从视频预览抽帧，保持宽高比，将用于推理的较长边限制到 640 像素。按约 350 毫秒的间隔尝试取新帧，推理较慢时由实际处理速度决定，同一时刻只处理一帧。每帧只提取距画面中央最近的人脸。连续两次取样都匹配到同一姓名和职位，且脸框位置接近，才显示身份。
3. **检测和对齐。** YuNet 的输入画布固定为 `640 × 640`，按比例缩放有效图像，空余区域补黑。候选检测分数至少为 0.60，换算回处理图像坐标后的脸框短边至少为 24 像素。按分数合并重叠框，交并比超过 0.30 时保留分数较高的框。用双眼、鼻尖和两侧嘴角做相似变换，裁出供 SFace 使用的人脸图。
4. **人员比对。** 将 SFace 的 128 维向量做 L2 归一化，再与人员库中的向量逐一计算余弦相似度。一个人有多条样本时取最高分。最高分至少为 0.50，且有第二候选时两者分差至少为 0.05，才给出姓名。阈值来自本版配置。
5. **人员库与模型资源。** 人员库保存在浏览器的 `localStorage`，记录姓名、职位和归一化特征。手动录入的新样本按人累积，保留最近五条。导入文件使用 `yunet-2023mar_sface-2021dec` 版本标记。网页版的模型放在 Cache Storage 中，由 Service Worker 支持离线重开。缓存写入失败时，页面会尝试直接从静态站点读取模型，图像和比对仍在设备端处理。 [图像处理与录入](../src/relay/web/scan/file-photo.mjs) · [端侧推理](../src/relay/web/scan/offline-engine.mjs) · [人员匹配](../src/relay/web/scan/offline-gallery.mjs) · [缓存准备](../src/relay/web/scan/demo6-offline.mjs)

## 手机上怎么用

1. **微信文件用于相册。** 把 `dist/FaceRecall-Demo6-WeChat.html` 发给试用的人。对方下载后，选「用其他应用打开」，再选 Chrome 或系统浏览器。文件内置学院库和模型，打开后可以直接选相册照片。手机地址栏出现 `content://` 时，浏览器打开的是微信交给它的文件。本次鸿蒙试用中，页面能打开，但浏览器拒绝了实时相机请求。遇到这个提示，请用下面的 HTTPS 入口。空库版是 `dist/FaceRecall-Demo6-offline.html`。 [Android 文件共享机制](https://developer.android.com/reference/androidx/core/content/FileProvider)
2. **HTTPS 链接用于实时扫描。** 将 `dist/FaceRecall-Demo6-web.zip` 部署到手机能访问的 HTTPS 静态站。例如在 Cloudflare 的 Workers & Pages 里选 Create application → Drag and drop your files，上传 ZIP 并部署。把平台给的 HTTPS 链接和 `dist/FaceRecall-faculty-phone.json` 分别发给试用的人。对方用浏览器打开链接，展开「导入人员库」选 JSON，然后点「相机扫描」并允许访问相机。如果之前点过拒绝，在地址栏的站点设置中重新允许，并检查系统给浏览器的相机权限。首次可先点「准备离线资源」，之后用同一个浏览器和网址断网重开。静态站只提供程序和模型，照片、相机画面和人员库在手机端处理。 [Cloudflare Pages 上传步骤](https://developers.cloudflare.com/pages/get-started/direct-upload/#drag-and-drop) · [浏览器相机权限](https://w3c.github.io/mediacapture-main/#dom-mediadevices-getusermedia)

相机预览一次跟踪画面中央的一张脸。连续两次匹配到同一人时，在框旁显示「姓名 - 职位」，无需按拍照键。相册可以同时识别多张脸。合照有小脸漏掉时，点照片下方的「补检小脸」。

## 在电脑上试用

生成网页包后，在仓库根目录打开 PowerShell。

```powershell
Expand-Archive -LiteralPath '.\dist\FaceRecall-Demo6-web.zip' -DestinationPath '.\dist\demo6-desktop' -Force
python -m http.server 8060 --bind 127.0.0.1 --directory '.\dist\demo6-desktop'
```

在 Chrome 或 Edge 打开 [本机 Demo6](http://127.0.0.1:8060/camera-v2.html)。通过「导入人员库」导入自己的人员库 JSON，或从清晰照片手动录入。测试相册时选一张照片。测试实时相机时点「相机扫描」并授权。保持 PowerShell 窗口打开，用完按 `Ctrl+C` 结束服务。

## 相机取景太近

把新版 ZIP 重新部署到原站点，再打开同一站点下的 `/camera-v2.html`，避开旧首页的离线缓存。首次可点「准备离线资源」更新缓存。网址域名和浏览器相同的话，原有人员库可继续使用。

新版优先选择后置相机和原生输出比例，预览按完整视频帧显示。浏览器若提供缩放控制，检测到倍率高于 1× 时会尝试调回 1× 或设备支持的最低倍率。如果预览仍太近，看看相机按钮旁边有没有「镜头」，有的话可以换另一个后置镜头。网页能否选到主摄或广角，取决于手机向浏览器提供了哪些镜头。 [相机输出与裁切](https://w3c.github.io/mediacapture-main/) · [Chrome 相机缩放接口](https://developer.chrome.com/blog/imagecapture/#capabilities-and-settings)

## 浏览器无法保存离线资源

旧版可能在相册或相机启动时显示 `Cache.put() encountered a network error`。新版在保存失败时会尝试直接从当前网页服务读取模型，服务在线就可继续检测。电脑本机试用时保持 Python 服务运行。要关掉服务后也能识别，再点「准备离线资源」，确认页面显示「离线资源已就绪」。

## 相册提速

Demo3 和 Demo4 在电脑或服务器上跑 OpenCV，手机负责采集和显示。Demo5 的文件版在手机浏览器用单线程 WebAssembly 跑模型，首次选图还要从 HTML 解压模型并初始化。相册处理大图时，Demo5 先跑一遍整图检测，再跑多次相互重叠的分区检测，最后对每张脸单独提特征。

Demo6 的提速主要来自按需分区。相册和相机直接传 Canvas 给检测模块，省去对整张图的额外像素读取和复制。

## 验证结果

归档前在电脑 Chrome 的手机视口中，用同一张 `1920 × 1080` 的双人测试图对比。每版冷启动测一次、页面不刷新再测五次，计时从选图到页面更新结果。测试图用库内参考照合成，两版都匹配到两人。

| 单文件版 | 首次选图 | 后续选图中位数 |
| --- | ---: | ---: |
| Demo5 | 3.28 秒 | 1.15 秒 |
| Demo6 | 1.53 秒 | 0.33 秒 |

桌面 Chrome 验证了单文件和静态网页的合照识别、相机自动匹配、画框，以及停止后释放模拟摄像头。静态版也通过了缓存后断网重开测试。注入 `Cache.put()` 写入错误时，相册和模拟相机仍能从本机服务加载模型并正常识别。

鸿蒙真机已能从部署后的 HTTPS 网页打开相机。新版的取景范围、识别延迟、持续运行表现和库外拒识仍待在目标手机实测。现场准确率需要用独立的库内和库外照片另测。

## 重新打包

工作区已有模型和许可证时，从仓库根目录执行以下命令生成静态网页包和空库 HTML。要额外生成内置学院库的微信文件，在最后一行加上 `--gallery dist/FaceRecall-faculty-phone.json`。

```powershell
npm.cmd install --prefix dist/demo5 --ignore-scripts --no-audit --no-fund onnxruntime-web@1.22.0 esbuild@0.25.12 fflate@0.8.2
python -B scripts/package_demo5.py --demo6
```

构建前需要安装仓库的 Python 依赖。两份权重默认从 `dist/demo3-runtime/models/` 读取，可用 [模型下载命令](demo3-5.md#本地开发验证) 并将 `FACERECALL_HOME` 指向 `dist/demo3-runtime` 来准备。许可证默认从 `dist/demo3-build/downloads/` 读取，其他目录可用 `--models` 与 `--licenses` 指定。
