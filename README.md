# FaceRecall

FaceRecall 帮一名老师在学术会议和宴会上想起熟人的名字。先用已有照片建个小库，在老师的鸿蒙手机上验证识别结果。若实际有用，再试乐奇眼镜拍照和镜片提示。

Demo2 支持半身照和合照逐脸识别，以及点人脸框补录。见 [启动说明](src/relay/README.md) 和 [Demo2 技术文档](Demo2_半身照与多人识别改良.md)。

Demo3–5 分别验证服务器部署、相机自动扫描和本机断网识别。见 [演示说明](docs/demo3-5.md)。

Demo6 在本机离线识别的基础上加快相册检测，并加入实时相机。见 [手机试用说明](docs/demo6-phone.md)。

## 项目结构

| 路径 | 用途 |
| --- | --- |
| `src/relay/` | 照片识别、相机扫描、SQLite 和本地模型推理 |
| `src/glasses/` | 乐奇眼镜联调预留 |
| `configs/`、`scripts/evaluation/` | 配置和识别检查预留 |
| `minapp/`、`src/android/` | 微信小程序扫描原型与安卓预留 |
| `docs/`、`img/` | 当前需求、技术说明及历史方案和配图 |

[需求文档](docs/requirements.md) · [技术栈与架构](docs/architecture.md) · [可行性分析](docs/feasibility-analysis.md)
