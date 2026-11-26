# FaceRecall 工程架构

Demo2 在现有 SQLite 人员库上提供半身照与合照识别、网页逐框标注录入。启动与数据目录见 [网页启动说明](../src/relay/README.md)。

## 首次演示怎么接

`鸿蒙手机浏览器选图 → Python 服务 → 小库比对 → 手机网页显示姓名`

开发机可先跑全链路。手机与开发机在同一可访问网络时，用老师的手机完成演示。老师专用服务器也是可选运行位置，后续可继续提供计算。先确认手机能打开页面并从相册选图，这一步用文件选择即可。

| 模块 | 任务和技术选择 | 代码位置 |
| --- | --- | --- |
| 录入与人员库 | 手动录入与学院批量导入共用 SQLite 人员库。 | `src/relay/gallery.py`、`src/relay/cli.py` |
| 本地照片识别 | YuNet 检测并将各脸框映回原图，SFace 逐脸对齐并提取 128 维特征，Python 按余弦相似度查库。 | `src/relay/recognition.py`、`src/relay/gallery.py` |
| 服务与显示 | FastAPI 和单页 HTML 处理选图、提交和结果展示。 | `src/relay/main.py`、`src/relay/web/` |
| 眼镜取图与回显 | 用目标乐奇型号的官方示例先验证取一张图、接收固定文本。通过后将图片接入同一识别流程，把姓名回传镜片。 | `src/glasses/`，待联调 |

OpenCV 官方示例已给出检测和特征比对接口，可直接检查样例能否在现有机器复现。[^opencv]

## 眼镜接入后的两种走法

- **服务器计算**可复用 Demo 的 Python 识别逻辑。眼镜经支持的连接把图片交给老师的服务器，服务器返回姓名。需要实测会场网络，以及眼镜是否需要伴侣 App 中转。
- **手机计算**适用于希望减少会场网络依赖的情况。眼镜把图交给手机，手机在本机查库，再把结果回显到眼镜。需要分别验证鸿蒙端的眼镜通信和本地推理。

眼镜端算力暂未确认，首个硬件原型只要求眼镜取图和显示结果。库内名字来自录入资料，现成的人脸特征模型配合小库比对即可，不需要先接通用视觉大模型。

`minapp/` 和 `src/android/` 是之前留下的模板或预留目录。当前鸿蒙 Demo 不依赖这两处。若网页实测不合适，再根据手机型号和系统版本评估轻量鸿蒙原生程序。[^harmony]

[^opencv]: [OpenCV 官方人脸检测和识别示例](https://docs.opencv.org/4.x/d0/dd4/tutorial_dnn_face.html)
[^harmony]: [华为 HarmonyOS 开发入口](https://developer.huawei.com/consumer/en/harmonyos/develop/)
