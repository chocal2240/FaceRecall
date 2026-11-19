# FaceRecall

FaceRecall 是一个面向会议、接待和学术交流的 AI 眼镜熟人提示项目，目标是在 Rokid 眼镜上显示已授权联系人的姓名、职务和单位。

目前处于原型阶段。微信小程序可用微信开发者工具打开，中转服务可在本地启动。人脸识别和 Rokid 联调仍待实现。

## 项目结构

| 路径 | 用途 |
| --- | --- |
| `minapp/` | 微信小程序基础工程，拟承接授权录入和原型验证 |
| `src/android/` | 安卓 App 预留，负责手机端离线识别和眼镜通信 |
| `src/glasses/` | 自建 Rokid 眼镜 APK 预留，是否启用由设备联调决定 |
| `src/relay/` | 授权中转服务，当前提供健康检查 |
| `configs/`、`scripts/evaluation/` | 非敏感配置与识别评测预留 |
| `docs/`、`img/` | 项目文档与配图 |

[需求文档](docs/requirements.md) · [技术栈与架构](docs/architecture.md) · [可行性分析](docs/feasibility-analysis.md)
