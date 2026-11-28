# 识别评测

此目录提供 `evaluate.py`。用独立查询照片核对已录入人员和库外人员，再通过目标手机复测交互流程。检查口径见[当前需求](../../docs/requirements.md#第一个-demo)。

先在独立数据目录建立评测人员库，避免改变试用人员库。准备 UTF-8 CSV：

```csv
photo,expected_person
queries/person-001-other.jpg,P001
queries/unknown-001.jpg,
```

`expected_person` 填批量导入使用的人员编号 `person_key`；手动录入人员可填 `/api/people` 返回的 `id`。留空表示库外人员。查询照片应来自与建库不同的实际拍摄；脚本会拒绝与建库原图摘要完全相同的查询，变换后的同源照片仍须由数据划分阶段排除。

```powershell
.venv/Scripts/python.exe scripts/evaluation/evaluate.py --manifest D:/评测/queries.csv --images D:/评测 --data-dir ../FaceRecall-local/evaluation-gallery --output ../FaceRecall-local/evaluation.json
```

报告包含模型版本、阈值、样本数量、库内正确识别率、库内误认/拒识率、库外误认率、不可用图片数量、延迟中位数与 P95 及逐项结果。识别率的分母为对应类别中成功提取特征的查询数，不可用图片单独计数；空分母指标记为 `null`。校准集用于选择阈值；最终测试集在参数确定后评估。当前默认阈值未经实际人员数据校准。

`scripts/smoke_model.py` 使用官方示例图检查真实模型与软件链路，输出明确标记为功能冒烟结果。该脚本中的亮度/JPEG 变体仅用于检查输入扰动后的流程，人员识别准确率由独立照片评测。

## 整图分割替换定位实验

安装可选依赖与模型后，启动 Demo，在「模型实验」上传照片即可并排查看结果：

```powershell
.venv/Scripts/python.exe -m pip install -r requirements-experiments.txt
.venv/Scripts/python.exe scripts/download_segmentation.py
.venv/Scripts/python.exe scripts/run_demo.py
```

命令行支持相同实验，输出默认写入仓库外的 `FaceRecall-local/experiments/segmentation`：

```powershell
.venv/Scripts/python.exe scripts/evaluation/compare_localizers.py --images D:/评测/portrait.jpg D:/评测/group.jpg
```

基线为 YuNet 2023mar，候选为 [BiSeNet 面部语义分割](https://github.com/zllrunning/face-parsing.PyTorch)的 [clibdev ONNX 1.0.0 转换版本](https://github.com/clibdev/face-parsing.PyTorch/releases/tag/1.0.0)，SHA256 为 `37cc52ffdf0ccb45a555a4a1a52d59266959da5cee981c244177d9768447ff37`。原模型许可证保存在 `licenses/face-parsing-LICENSE.txt`。

两分支使用同一张经 EXIF 校正、长边最多 960 像素的图像。分割分支独立将整图缩放为 512×512，采用 RGB 和 ImageNet 均值/标准差归一化，直接预测 19 类语义区域。其输入没有使用 YuNet 裁剪框或关键点。区域后处理取面部连通区域、双眼中心、鼻部中心和口部两端作为近似对齐点；这些点与识别模型训练时的关键点定义存在差异。多张人脸的语义区域可能相连，连通区域数仅作为候选区域计数。

仅当两分支均得到唯一面部及完整估计点时，计算两种对齐裁剪的 EdgeFace 特征余弦相似度。该数值衡量同图对齐变化，识别准确率仍由独立查询照片评估。实验只读，不修改人员记录、特征或正式推理路径。

CLI 固定 seed=42、CPU 4 线程；每张图记录一次预热后的定位耗时，包括对应分支的输入转换、推理和定位后处理，排除模型加载、结果编码、EdgeFace 特征提取及检索。此结果适用于功能筛查；稳定延迟需另行重复计时。当前分割候选在近景示例上可产生完整估计点，合成小脸与双人图的关键部位存在缺失，正式流程保留 YuNet。

## 界面组件来源

新版工作区保留原生 HTML/CSS/JavaScript。`studio.js` 的局部聚光交互适配自 [React Bits SpotlightCard](https://reactbits.dev/components/spotlight-card)，完整许可保存在 `licenses/react-bits-LICENSE.txt`。卡片布局参考 [Aceternity Bento Grid](https://ui.aceternity.com/components/bento-grid)的设计方式，布局与样式由本项目实现；加载圆环适配自 [Uiverse / terenceodonoghue](https://uiverse.io/terenceodonoghue/rare-cow-16)，许可保存在 `licenses/uiverse-loader-LICENSE.txt`。OriginKit 作为设计参考，未引入其组件代码。前端资源均在本地提供。

本地设计打磨使用 Anthropic 官方 `frontend-design` skill；skill 文件放在忽略的 `.work/frontend-skills` 下，仅用于开发指导。界面新增人员卡片/列表切换、照片清除、匹配依据展开与人员资料入口，显示的相似度和耗时来自服务端实际响应。

## 人物侧边标签

识别工作台使用 `POST /api/recognize/photo`，支持单人及最多 32 人的合照查询。响应中的 `faces` 为逐人结果；每项包含本次查询内的 `id`、`status`、`person`、`score` 与 `bounds`。`bounds` 是经 EXIF 方向校正后的归一化 `[x, y, width, height]`，仅用于标签布局。人物分别使用原有 YuNet 对齐及 EdgeFace-XS 特征匹配；小脸或模糊等局部质量问题单独标记为 `quality_issue`，其余人物继续匹配。空白图返回空列表。该查询只读，原单人 `/api/recognize` 和录入接口保持现有约定。

前端保留原始照片，在面部之外放置姓名或状态标签；多人标签避让、靠边换位，较远标签使用细连接线。拥挤情况下，无法安全放置的标签移至照片下方并带上对应缩略图。点击标签切换对应结果及匹配详情，照片更换、清除或重新查询时清空旧标签。界面标注独立于「模型实验」中的检测与分割诊断图。

布局与接口回归分别运行 `node --test tests/face_labels.test.cjs` 和 `.venv/Scripts/python.exe -m pytest -q`。布局随机场景固定 seed=42。人工浏览器验证覆盖多人标签、详情联动、390 像素窄屏与清除状态；合成双人照片使用同一人物的两份图像，仅验证位置与交互链路。
