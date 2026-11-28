# FaceRecall 实现路线参考

Demo2 的网页由电脑上的 FastAPI 提供。手机浏览器上传图片并显示框和姓名，YuNet、SFace 与 SQLite 人员库都在电脑上。后续三个 Demo 分别验证服务器部署、手机操作入口和手机断网识别。

## Demo3 把现有网页搬到专用服务器

可直接复用 Demo2 网页、FastAPI 和现有模型。部署由服务器使用者执行。模型权重和 SQLite 库放在服务账号可读写的 `FACERECALL_HOME`，代码与运行数据分开。移动现有库时，用 SQLite 备份或停服务后复制，避免带走不一致的库文件。已有特征继续由同版 SFace 比对。先用一个服务进程，分别检查网页、`/healthz` 和一张测试图，最后一步才会验证模型和库真的能用。

先用 CPU。项目安装的 `opencv-python-headless` 预编译包走 CPU，装有 NVIDIA 驱动也不会自动改用 CUDA。提供的快照中 GPU 0 正满载，GPU 1 虽显示 0% 利用率，也已占用约 28 GB 显存。这张快照只反映当时状态。等实测表明推理是主要瓶颈，再评估 GPU 运行时和配额。[^opencv-wheel]

影响现场能否使用的是手机到服务的网络。仅校内可达时，先确认老师手机在演示地点的 Wi‑Fi 或学校 VPN 内能访问。若要用手机流量，需有手机可达且有访问控制的 HTTPS 入口。预览取帧也需要浏览器认可的安全上下文，现有的局域网 HTTP 地址可以传照片，但不能作为相机扫描的验收入口。[^web-camera]

## Demo4 用手机相机扫描，对比网页和小程序

扫码式交互是点一次「开始识别」，打开后置相机预览，程序自动取帧并叠加「姓名 - 职位」，无需按快门或把帧存到相册。建议先验证画面中央一张清晰人脸，随后再做多人。预览保持流畅，识别先按每秒 1–2 帧试跑，同一时刻只发一个请求，上一帧处理完再取最新帧。连续结果一致后才显示，脸离开、切换目标或退出扫描时清除旧标签。

| 手机入口 | 适合拿来验证什么 | 额外工作 |
| --- | --- | --- |
| HTTPS 网页 | 首选基线。复用现成页面，加入 `getUserMedia()` 预览，验证老师手机是否愿意授权、取帧和回显是否顺畅。 | 手机信任的 HTTPS、真机授权、预览缩放与坐标映射。[^web-camera] |
| 微信小程序 | 第二个入口。`<camera>` 配合 `CameraContext.onCameraFrame()` 可取预览帧，继续用同一个识别后端。仓库 `minapp/` 有扫描原型。 | AppID 和体验访问权限、微信后台配置的 HTTPS 请求域名、帧压缩及鸿蒙微信真机验证。[^wechat-camera][^wechat-network] |
| 鸿蒙原生联网应用 | 若网页或小程序的取帧兼容性达不到要求，或者确定要做 Demo5，可用原生 Camera Kit 先跑联网版。 | 真机安装、相机权限和 ArkTS 开发。Camera Kit 支持读取预览帧，也有可用于判断画面中有没有脸的元数据输出。[^harmony-camera] |

现有 `/api/analyze` 回传含 Base64 图像的预览。自动扫描宜用同一个识别引擎，额外提供只回帧号、归一化框、姓名、职位和状态的接口。Demo2 的框 ID 依赖照片内容，跨帧要另关联。同一台鸿蒙手机、同一批人物和现场网络下比较网页与小程序的首次出名耗时、错认和拒识、标签抖动与弱网恢复。先按轮测试 2–3 米，再复测 5–8 米并记录脸框像素，静态高清照片的成绩不能直接换算成预览流表现。

## Demo5 在鸿蒙手机上离线识别

第一版已选用离线网页，便于在手机型号未定时先验证本机推理和断网交互。模型和网页通过浏览器缓存保留，本机人员库单独录入。若目标手机的浏览器取帧、推理性能或缓存稳定性不够，再测试下列原生路线。操作见 [Demo3–5 演示说明](demo3-5.md)。

建议用鸿蒙原生应用。**最快的试验**是 Camera Kit + Core Vision Kit `faceComparator`，在应用私有目录放少量参考照，先以 5–10 人验证飞行模式下自动出名。`faceComparator` 从 HarmonyOS 5.0.0（API 12）起有文档，仍须查目标机系统能力。该接口接收两张图片做 1:1 比对，遍历一百人的库时要反复调用，速度与小脸表现先在真机量。它不接收 Demo2 的 SFace 向量。[^harmony-camera][^harmony-compare]

**需要沿用现有特征库时**，用 Camera Kit 取帧，试 MindSpore Lite 转换和运行 YuNet/SFace，补齐检测后处理、五点对齐和归一化。模型随应用部署，姓名、职位和特征落到手机应用私有的本地库。先用桌面和真机跑同一裁脸图，对照向量与相似度后再决定能否导入旧库。若特征不兼容，就用原参考照重新提取。验收用飞行模式测第一次出名耗时、连续使用后的发热与延迟、库内错认和库外拒识。[^harmony-inference]

## Rokid 官方入口

- **CXR-L** 通过 Rokid AI App 使用眼镜拍照、显示和命令接口。官方 SDK 页和国内 App 下载页列出 Android 和 iOS。老师的鸿蒙手机能否安装、配对并调用接口，需要按具体型号和系统版本验证。[^rokid][^rokid-app]
- **CXR-M** 是 Android 直连接入，可和眼镜侧 **CXR-S** 配合。乐奇公开页面介绍了实时音视频能力，同时说明开发者站未公开提供 CXR-M。若鸿蒙端配对不通，可验证目标眼镜能否运行自有应用、用 Wi‑Fi 访问服务器并回显。[^rokid][^rokid-dev]
- **AIUI** 有乐奇提供的示例和预览工具。可以先验证拍照和卡片显示，再在目标设备测试能否把图片交给自有服务并接收结果。[^rokid-aiui]
- **Rokid Glass3 企业版** 的官方 `glass3_sdk_demo` 有眼镜端 NV21 取帧，以及 Android 伴侣端实时音视频。另有眼镜端直接走 Wi‑Fi 调用服务并显示结果的隐患识别工程，可参考它的取帧和回显。企业版还公开了人脸检测示例和 `IOfflineRecServer` 离线比对接口，有人员库更新与识别结果回调。官方产品手册描述的是经平台下发人脸库的方式。实际能否自建库、用哪种固件和授权、如何取得匹配结果，要按具体套件问厂商。[^glass3-demo][^glass3-detect][^glass3-api][^glass3-manual]
- **Rokid Glass 2** 有历史官方离线人脸识别 SDK 文档。旧工程可参考流程。选购消费版 Rokid Glasses 时，公开的 CXR-L、CXR-M、CXR-S 资料可支持评估相机、通信和显示，尚未确认消费版开放企业版的身份比对接口。[^glass2-face][^rokid]

借到设备后，先验证「取一张图、镜片显示固定文本」，再问清目标型号是否支持连续帧和鸿蒙配对，或眼镜能否直接走 Wi‑Fi 访问自建服务器。CXR-L 的公开联调记录可用于试单次 JPEG 和 Custom View。镜片要把标签贴在现实中人的头旁，还需验证相机坐标与镜片坐标的映射、佩戴视差和跟踪延迟。先让镜片稳定显示一个姓名即可验证回传。[^weather][^glass3-demo]

## 开始实施前需要确认

- 老师手机的具体型号、HarmonyOS 版本和微信版本。若要比较小程序，确认是否已有可用于体验版的 AppID。
- 服务器的 Linux 发行版、CPU 架构和 Python 版本。确认演示手机将通过校内 Wi‑Fi、学校 VPN 或外网访问，以及是否已有可用的 HTTPS 域名和入口。配置由服务器使用者在自己的终端核对。
- 乐奇眼镜的确切型号、消费版或企业版、固件版本，以及是否能借测。这决定使用 CXR 还是 Glass3 企业 SDK。

## 已查到的公开项目

| 项目 | 可以参考的部分 |
| --- | --- |
| RokidGlasses-Weather-for-Android | CXR-L 会话、拍照回调和镜片 Custom View 的联调记录。[^weather] |
| ROKID SCAN | 眼镜、手机和共享协议的组织方式。识别部分依赖该项目自己的外部接口或 Mock。[^scan] |
| Kavi | 在 Rokid 镜片显示姓名和备注的交互。其匹配依赖后端，实机输入部分的覆盖情况见作者记录。[^kavi] |
| xg-glass-sdk | Rokid CXR-M 配对和断线处理。适用于评估直连方案。[^xg] |
| MemoryLens | 手机端录入、查库和识别计时。其安卓工程能提供实现参考，鸿蒙适配需另外验证。[^memorylens] |

[^opencv-wheel]: [OpenCV Python 预编译包说明](https://github.com/opencv/opencv-python#opencv-on-wheels)
[^web-camera]: [W3C Media Capture and Streams](https://www.w3.org/TR/mediacapture-streams/#dom-mediadevices-getusermedia)
[^wechat-camera]: [微信小程序官方类型仓库的相机帧示例](https://github.com/wechat-miniprogram/api-typings/blob/master/test/api-doc.test.ts)
[^wechat-network]: [微信小程序网络配置](https://developers.weixin.qq.com/miniprogram/dev/framework/ability/network.html)
[^harmony-camera]: [华为 Camera Kit 预览开发指南](https://developer.huawei.com/consumer/cn/doc/HarmonyOS-Guides/camera-preview/)
[^harmony-compare]: [华为 Core Vision Kit 人脸比对 API](https://developer.huawei.com/consumer/cn/doc/harmonyos-references/core-vision-facecomparator-api/)
[^harmony-inference]: [华为 MindSpore Lite Kit](https://developer.huawei.com/consumer/cn/sdk/mindspore-lite-kit)
[^rokid]: [Rokid 官方 SDK 概览](https://developerdoc.rokid.com/sdk?lang=en)
[^rokid-app]: [Rokid 中国官方 App 下载页](https://www.rokid.com/zh-CN/download)
[^rokid-dev]: [Rokid 官方开发者中心及 CXR-S 说明](https://kr.rokid.com/43)
[^rokid-aiui]: [Rokid AIUI 官方快速开始](https://js.rokid.com/AIUI/guide/quickstart/quickstart?version=latest)
[^glass3-demo]: [Rokid 官方 Glass3 SDK Demo](https://github.com/RokidSupport/glass3_sdk_demo/blob/main/README.zh-CN.md)
[^glass3-detect]: [Glass3 人脸检测示例](https://x-docs.rokid.com/docs/%E4%BB%A3%E7%A0%81%E7%A4%BA%E4%BE%8B/40-vision/01-%E4%BA%BA%E8%84%B8%E6%A3%80%E6%B5%8B.html)
[^glass3-api]: [Glass3 眼镜端 SDK API](https://x-docs.rokid.com/docs/terminal-sdk/api-reference/Glass3%20%20SDK%28%E7%9C%BC%E9%95%9C%E7%AB%AF%29%20API%E6%96%87%E6%A1%A3.html)
[^glass3-manual]: [Glass3 企业版产品手册](https://x-docs.rokid.com/docs/terminal-sdk/resources/%E4%BA%A7%E5%93%81%E6%89%8B%E5%86%8C.html)
[^glass2-face]: [Rokid Glass 2 离线人脸识别 SDK](https://github.com/RokidGlass/glass2-docs/blob/master/zh/2-sdk/1-face-sdk/index.md)
[^weather]: [天气应用 CXR-L 联调记录](https://github.com/G0aT-Shen/RokidGlasses-Weather-for-Android/blob/main/ROKID_DEVELOPMENT_HANDOFF.md)
[^scan]: [ROKID SCAN 仓库](https://github.com/G0aT-Shen/rokid-ar-face-recognition)
[^kavi]: [Kavi 眼镜端验证范围](https://github.com/zrg-team/rokid-personal-assistant/blob/main/docs/10-aiui-on-glasses-flow.md)
[^xg]: [xg-glass-sdk 的 Rokid 适配器](https://github.com/hkust-spark/xg-glass-sdk/blob/main/devices/device-rokid/README.md)
[^memorylens]: [MemoryLens 仓库](https://github.com/adityashah841/MemoryLens)
