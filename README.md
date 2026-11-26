# FaceRecall

FaceRecall 帮一名老师在学术会议和宴会上想起熟人的名字。先用已有照片建个小库，在老师的鸿蒙手机上验证识别结果。若实际有用，再试乐奇眼镜拍照和镜片提示。

Demo1 提供网页选图识别、手动录入和学院照片批量建库。见 [Demo1 启动说明](src/relay/README.md)。

## 项目结构

| 路径 | 用途 |
| --- | --- |
| `src/relay/` | Demo1 网页、SQLite 和本地模型推理 |
| `src/glasses/` | 乐奇眼镜联调预留 |
| `configs/`、`scripts/evaluation/` | 配置和识别检查预留 |
| `minapp/`、`src/android/` | 旧版小程序模板与安卓预留，留作参考 |
| `docs/`、`img/` | 当前需求、技术说明及历史方案和配图 |

[需求文档](docs/requirements.md) · [技术栈与架构](docs/architecture.md) · [可行性分析](docs/feasibility-analysis.md)
