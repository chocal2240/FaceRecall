# FaceRecall

FaceRecall 帮一名老师在学术会议和宴会上想起熟人的名字。先用已有照片建个小库，在老师的鸿蒙手机上验证识别结果。若实际有用，再试乐奇眼镜拍照和镜片提示。

## 版本演进与技术文档

- **Demo1**：本地网页单人照片识别与 SQLite 小库。见 [Demo1 技术文档](Demo1_网站实现人脸识别.md)。
- **Demo2**：半身照与多人合照逐脸识别、点人脸框补录。见 [启动说明](src/relay/README.md) 和 [Demo2 技术文档](Demo2_半身照与多人识别改良.md)。
- **Demo3–5**：Linux 服务器 CPU 部署、手机相机自动扫描、浏览器端断网离线识别。见 [演示说明](docs/demo3-5.md)（[Demo3](docs/demo3-server.md) · [Demo4](docs/demo4-phone-scan.md) · [Demo5](docs/demo5-offline.md)）。
- **Demo6**：浏览器端相册提速、手机实时相机取景优化与缓存回退。见 [Demo6 技术文档](docs/demo6-phone.md)。
- **Demo7**：熟人名录工作台重构（保留 YuNet + SFace 模型）、零方框礼貌人脸提示、院校与职称细粒度标注、ZIP/JSON 双格式批量导入及新版相机扫描页。见 [Demo7 技术文档](docs/demo7-workbench.md)。

## 项目结构

| 路径 | 用途 |
| --- | --- |
| `src/relay/` | 照片识别、熟人名录工作台、相机扫描、SQLite 与本地模型推理 |
| `src/glasses/` | 乐奇眼镜联调预留 |
| `configs/`、`scripts/evaluation/` | 配置和识别检查预留 |
| `minapp/`、`src/android/` | 微信小程序扫描原型与安卓预留 |
| `docs/`、`img/` | 当前需求、各版技术文档及历史方案和配图 |

[需求文档](docs/requirements.md) · [技术栈与架构](docs/architecture.md) · [可行性分析](docs/feasibility-analysis.md)
