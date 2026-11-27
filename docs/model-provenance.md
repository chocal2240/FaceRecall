# 模型来源与预处理

## EdgeFace-XS

- 变体：`edgeface_xs_gamma_06`，512 维特征。
- 官方推理实现：https://github.com/otroshi/edgeface ，参考提交 `ba955538e06a03249ce4f6a3217a1031b44b631f`。
- 官方权重：https://huggingface.co/Idiap/EdgeFace-XS-GAMMA 。
- 文件：`edgeface_xs_gamma_06.pt`，7,170,425 字节。
- 官方校验文件给出的 MD5：`ebf343ca6930bd4d7cfea256cf14d703`。
- 本地初次下载核对 MD5 后记录并固定 SHA-256：`5ae7504cd9aee0a5d52c2115fd2eb66b0985dd1730f40134b5854e0cb658ce16`。
- 网络结构来源采用 BSD-3-Clause，保留在 `licenses/edgeface-BSD-3-Clause.txt`；权重的 Idiap 模型卡标注 CC-BY-NC-SA-4.0。当前用于研究 Demo，后续商业使用需按权重授权处理。

`edgeface.py` 保持上游 `TimmFRWrapperV2` / `LoRaLin` 的层级、参数名称和低秩替换规则；适配为单一 XS 变体，省去其他模型的入口。通过 `strict=True` 载入完整 state_dict，`weights_only=True` 读取权重，服务运行期间无需下载或执行远端源码。

## 检测与对齐

- YuNet：OpenCV Zoo 官方 `face_detection_yunet_2023mar.onnx`。
- 来源：https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet 。
- 大小：232,589 字节。
- SHA-256：`8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`。
- 许可：模型目录的 MIT License，副本见 `licenses/yunet-MIT.txt`。

官方 EdgeFace 样例使用 MTCNN；此 Demo 将检测器替换为 YuNet，使用五点相似变换对齐到 ArcFace 112×112 模板，随后保留 EdgeFace 的 RGB 与 `(x/255-0.5)/0.5` 归一化。这是检测前端适配，实际识别阈值需在这一完整管线上校准。

## 示例测试照片

本地 `.work/fixtures/` 中的 `face0.jpg`、`jf.jpg`、`office1.jpg` 来自上述固定版本仓库的 `face_alignment/mtcnn_pytorch/images/`。用于软件功能冒烟测试，保持在 Git 忽略目录中，正式人员库初始为空。测试记录使用“官方样例A/B”等测试标签。
