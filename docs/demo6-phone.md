# Demo6 · 手机离线相册与相机扫描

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

## Demo5 为什么慢

Demo3 和 Demo4 在电脑或服务器上跑 OpenCV，手机负责采集和显示。Demo5 的文件版在手机浏览器用单线程 WebAssembly 跑模型，首次选图还要从 HTML 解压模型并初始化。相册处理大图时，Demo5 先跑一遍整图检测，再跑多次相互重叠的分区检测，最后对每张脸单独提特征。

Demo6 沿用 YuNet 和 SFace，已有人员库可以继续导入。相册先跑一次整图检测。整图无结果时自动分区补检，合照漏掉小脸时可以手动补检。相册和相机直接传 Canvas 给检测模块，省去对整张图的像素读取和复制。相机每次最多处理一帧，不排队追赶旧画面。模型会在当前页面复用。

## 验证结果

在电脑 Chrome 的手机视口中，用同一张 1920 × 1080 双人合照测试。每版冷启动测一次、页面不刷新再测五次，计时从选图到页面更新结果。两版均匹配两人。

| 单文件版 | 首次选图 | 后续选图中位数 |
| --- | ---: | ---: |
| Demo5 | 2.89 秒 | 1.32 秒 |
| Demo6 | 2.48 秒 | 0.50 秒 |

单文件和静态网页都用桌面 Chrome 模拟摄像头验证了自动匹配、画框和停止后释放摄像头。静态网页从本机 HTTPS 子路径打开，完成缓存后停掉测试服务并断网，仍可重开、识别相册和扫描模拟相机。鸿蒙真机已能从部署后的 HTTPS 网页打开相机，更新后的取景范围和识别耗时仍待实测。

## 重新打包

在工作区已有 Demo5 依赖、模型和许可证的情况下执行以下命令。省略 `--gallery` 时只生成空库 HTML 和静态网页包。内置学院库的微信文件仅用于本次定向试用。

```powershell
python -B scripts/package_demo5.py --demo6 --gallery dist/FaceRecall-faculty-phone.json
```
