# 本地 Demo 验证记录

验证日期：2026-11-25。验证对象为当前本地工作区，基于仓库提交 `53e365066b69ca18c3c34ebd52468cffe2f06f9a` 扩展。环境为 Windows、Python 3.11.15、PyTorch 2.11、CPU 推理。模型文件及校验值见[模型来源](model-provenance.md)。

## 当前实现

真实推理链路为 YuNet 检测、五点对齐、EdgeFace-XS 512 维归一化特征与按人员聚合的余弦匹配。网页提供人脸识别、人员库、批量导入及运行状态四个页面，支持桌面和手机宽度。

人员资料、参考照片预览与特征保存在 SQLite；提供多人多照片录入、资料编辑、照片移除、人员删除、一致性备份与新目录恢复。模型更换后按特征版本隔离，评测脚本使用独立查询清单。初始阈值 `0.55`、候选分差 `0.08` 均标记为待校准。

## 验证结果

| 验证项 | 实际结果与范围 |
| --- | --- |
| 自动化接口与业务测试 | **25 项通过**；覆盖人员增删改查、持久化、重复照片和编号冲突、按人员处理候选差距、模型版本隔离、缺失模型、批量导入部分失败、访问控制、Host 与客户端标记、流式请求大小限制、备份恢复、坏特征与评测数据检查 |
| 真实模型冒烟 | **14 项通过**；官方权重严格加载、空库、录入、同图匹配、亮度/JPEG 变体匹配、另一官方样例拒识、多脸、无脸、极小图片、损坏图片、真实批量导入、备份、删除后重新查询、服务重启持久化 |
| 特征输出 | 形状 `[512]`，L2 范数 `0.99999994` |
| 命令行 | 目录与 CSV 导入成功；独立输出评测报告；图库中原图与查询完全相同、未知人员标签等输入检查通过 |
| 浏览器操作 | 实际完成照片录入、真实模型查询、编辑人员备注和 ZIP 导入；ZIP 显示新增 1 条、缺失照片失败 1 条及逐条原因；运行状态正确显示真实引擎和待校准参数 |
| 响应式页面 | 1440×1000 桌面与 390×844 手机视口检查通过；手机内容宽度与页面宽度均为 375 px，无横向溢出；最终页面控制台未记录错误或警告 |
| 静态与依赖检查 | Python 编译、JavaScript 语法、`pip check` 与 `git diff --check` 通过；模型下载脚本复核两份文件的 SHA-256 |

自动化业务测试通过注入测试引擎覆盖确定性分支；生产启动入口始终使用真实 EdgeFace-XS。真实模型冒烟单独执行并记录输出。测试数据库和官方示例照片位于 Git 忽略的 `.work/` 中，与默认运行数据目录分开。

本地证据文件为 `.work/tests.xml`、`.work/model-smoke.json`、`.work/cli-import.json`、`.work/cli-evaluation.json`、`.work/demo-desktop.jpg` 与 `.work/demo-mobile.jpg`。这些运行产物保留在本机，仓库中的脚本可复现检查过程。

## 复现方式

按根目录 README 安装依赖并下载模型后运行：

```powershell
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m compileall -q src/relay scripts tests
node --check src/relay/web/app.js
.venv/Scripts/python.exe -m pip check
```

真实模型冒烟所用照片来自[模型来源文档](model-provenance.md#示例测试照片)中注明的固定版本官方仓库。将 `face0.jpg`、`jf.jpg`、`office1.jpg` 放入 `.work/fixtures/` 后运行：

```powershell
.venv/Scripts/python.exe scripts/smoke_model.py --fixtures .work/fixtures --output .work/model-smoke.json
```

该脚本创建独立临时图库，结束后释放。浏览器检查使用 `scripts/run_demo.py --port 8765 --data-dir .work/ui-data`，正式试用按默认启动入口创建空人员库。

## 后续验证范围

本次证据支持本地软件流程和预训练模型集成。官方样例及同源图像变体属于功能检查材料；实际识别准确率需要由独立采集、按身份和拍摄来源划分的数据评估。

设备型号确定后验证 HarmonyOS 相册、图片方向、网络与延迟，并联调眼镜采集和显示接口。真实数据到位后校准识别阈值、评估误认和拒识，再决定是否微调或调整架构。探索训练遵循固定单 seed；本阶段使用预训练权重，训练与微调留待设备和数据确定后开展。
