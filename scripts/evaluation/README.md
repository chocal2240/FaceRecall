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
