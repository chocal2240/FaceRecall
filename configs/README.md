# 项目配置

此目录用于存放可共享的非敏感配置，例如模型版本、输入规格、特征维度和评测参数的示例。设备凭据、密钥、真实人员数据和模型权重存放在工作区外，通过各模块的本地配置引用。

## Demo 运行配置

程序直接读取环境变量，`demo.env.example` 是字段说明示例；不会自动加载 `.env`。

| 环境变量 | 默认值 / 用途 |
| --- | --- |
| `FACERECALL_DATA_DIR` | 仓库同级 `FaceRecall-local/data` |
| `FACERECALL_MODEL_DIR` | 仓库同级 `FaceRecall-local/models` |
| `FACERECALL_DEVICE` | `cpu`；可选 `cuda` / `cuda:0`，需相应硬件和 PyTorch |
| `FACERECALL_THRESHOLD` | `0.55`，初始余弦匹配阈值 |
| `FACERECALL_MARGIN` | `0.08`，不同人员前两名的初始分差 |
| `FACERECALL_ACCESS_TOKEN` | 本机默认留空；远程 API 访问必须显式配置至少 24 字符 |
| `FACERECALL_ALLOWED_HOSTS` | 接受的主机名/IP，逗号分隔；启动脚本可按具体 LAN IP 设置 |
| `FACERECALL_CHECKPOINT` | 可选：自行微调后的同结构 EdgeFace-XS state_dict 绝对路径 |

模型使用 RGB、112×112 五点对齐输入、像素缩放到 `[-1,1]`，输出 L2 归一化的 512 维特征。当前默认 CPU；本次验证也在 CPU 进行。

## 后续训练与架构调整

当前阶段使用官方预训练模型，训练尚未开展。后续先确定设备与数据划分，固定单 seed（项目新实验默认记录为 42；若项目随后确定其他 seed 则统一沿用）。保存训练配置、数据版本、日志和权重。

同结构微调权重可通过 `FACERECALL_CHECKPOINT` 接入，使用 `weights_only=True` 严格加载。权重 SHA-256 与预处理版本构成特征版本 ID；旧版本样本保留，但与新版本分开匹配，页面会提示补图。由于原始照片默认不留存，重新提取特征需要重新提供原图。

更换网络结构时，扩展引擎并保持 `load()`、`ready`、`reason`、`model_id`、`extract(bytes) -> FaceSample` 接口，同时更新维度约束、数据迁移和验证。目标设备先调用同一 HTTP 接口，推理迁移到手机或眼镜后再实现对应引擎。
