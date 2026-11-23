# FaceRecall

FaceRecall 帮一名老师在学术会议和宴会上想起熟人的名字。先用已有照片建个小库，在老师的鸿蒙手机上验证识别结果。若实际有用，再试乐奇眼镜拍照和镜片提示。

目前只有可启动的 Python 服务骨架。建库、识别和手机页面待实现。

## 项目结构

| 路径 | 用途 |
| --- | --- |
| `src/relay/` | Python 服务骨架，当前只有健康检查，可用于 Demo |
| `src/glasses/` | 乐奇眼镜联调预留 |
| `configs/`、`scripts/evaluation/` | 配置和识别检查预留 |
| `minapp/`、`src/android/` | 旧版小程序模板与安卓预留，留作参考 |
| `docs/`、`img/` | 当前需求、技术说明及历史方案和配图 |

[需求文档](docs/requirements.md) · [技术栈与架构](docs/architecture.md) · [可行性分析](docs/feasibility-analysis.md)
