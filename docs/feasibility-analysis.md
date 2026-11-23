# FaceRecall 实现路线参考

首个 Demo 先验证本地照片建库和鸿蒙手机显示。跑通后，乐奇设备选型重点看相机、图像取回和文字回显。两项工作可以各自验证。

## 手机与推理

| 路线 | 现阶段判断 | 实际要测 |
| --- | --- | --- |
| 手机网页 + 电脑或专用服务器计算 | 入口最轻。复用仓库里的 Python 服务骨架，手机只需浏览器。 | 老师的手机能否访问页面、选相册照片并看到结果。若演示要在会场做，再测网络。 |
| 鸿蒙轻量应用 + 手机计算 | 若网页交互不够用，或后续需要本机推理及眼镜通信，再比较。 | 先拿到具体型号和 HarmonyOS 版本，验证识别库、拍照、网络和蓝牙接口是否可用。原生工具链参考华为开发文档。[^harmony] |
| 眼镜 + 老师专用服务器 | 若眼镜或伴侣程序能稳定把图传到服务器，可以沿用 Demo 识别模块。 | 眼镜到服务端的实际路径、会场网络和结果回显。服务器能长期运行只解决计算位置，设备是否连得上仍须验证。 |

人脸识别可以先试 OpenCV 官方示例。YuNet 找人脸，SFace 提取特征，小库逐项计算相似度。样例里的阈值用于理解接口，Demo 要用自己的库内、库外照片看实际表现。一开始用同一套组件做录入和查询，免去跨端特征兼容的工作。[^opencv]

## Rokid 官方入口

- **CXR-L** 通过 Rokid AI App 使用眼镜拍照、显示和命令接口。官方 SDK 页和国内 App 下载页列出 Android 和 iOS。老师的鸿蒙手机能否安装、配对并调用接口，需要按具体型号和系统版本验证。[^rokid][^rokid-app]
- **CXR-M** 是 Android 企业直连接入，可和眼镜侧 **CXR-S** 配合。如果鸿蒙手机路线不通，可查目标眼镜的原生开发包，验证自建应用能否取图、访问服务器并回显。[^rokid][^rokid-dev]
- **AIUI** 有乐奇提供的示例和预览工具。可以先验证拍照和卡片显示，再在目标设备测试能否把图片交给自有服务并接收结果。[^rokid-aiui]

借到设备后，先核对型号是否带相机和镜片显示，以及官方样例能否在对应固件上跑起来。测试图可先用静物。以「按一次、取得一张图、镜片显示固定文本」确认链路。若走 CXR-L Custom View，已有公开样例记录了由手机触发拍照并接收 JPEG；镜腿按键交给应用仍要以目标设备为准。拿到图后才接识别接口。[^weather]

## 已查到的公开项目

| 项目 | 可以参考的部分 |
| --- | --- |
| RokidGlasses-Weather-for-Android | CXR-L 会话、拍照回调和镜片 Custom View 的联调记录。[^weather] |
| ROKID SCAN | 眼镜、手机和共享协议的组织方式。识别部分依赖该项目自己的外部接口或 Mock。[^scan] |
| Kavi | 在 Rokid 镜片显示姓名和备注的交互。其匹配依赖后端，实机输入部分的覆盖情况见作者记录。[^kavi] |
| xg-glass-sdk | Rokid CXR-M 配对和断线处理。适用于评估直连方案。[^xg] |
| MemoryLens | 手机端录入、查库和识别计时。其安卓工程能提供实现参考，鸿蒙适配需另外验证。[^memorylens] |

[^harmony]: [华为 HarmonyOS 开发入口](https://developer.huawei.com/consumer/en/harmonyos/develop/)
[^opencv]: [OpenCV 官方人脸检测和识别示例](https://docs.opencv.org/4.x/d0/dd4/tutorial_dnn_face.html)
[^rokid]: [Rokid 官方 SDK 概览](https://developerdoc.rokid.com/sdk?lang=en)
[^rokid-app]: [Rokid 中国官方 App 下载页](https://www.rokid.com/zh-CN/download)
[^rokid-dev]: [Rokid 官方开发者中心及 CXR-S 说明](https://kr.rokid.com/43)
[^rokid-aiui]: [Rokid AIUI 官方快速开始](https://js.rokid.com/AIUI/guide/quickstart/quickstart?version=latest)
[^weather]: [天气应用 CXR-L 联调记录](https://github.com/G0aT-Shen/RokidGlasses-Weather-for-Android/blob/main/ROKID_DEVELOPMENT_HANDOFF.md)
[^scan]: [ROKID SCAN 仓库](https://github.com/G0aT-Shen/rokid-ar-face-recognition)
[^kavi]: [Kavi 眼镜端验证范围](https://github.com/zrg-team/rokid-personal-assistant/blob/main/docs/10-aiui-on-glasses-flow.md)
[^xg]: [xg-glass-sdk 的 Rokid 适配器](https://github.com/hkust-spark/xg-glass-sdk/blob/main/devices/device-rokid/README.md)
[^memorylens]: [MemoryLens 仓库](https://github.com/adityashah841/MemoryLens)
