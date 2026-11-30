# Demo7 技术文档 · 熟人名录工作台与零方框礼貌提示

对应 GitHub `demo7` 归档。本版本在完整保留主线 **YuNet 2023mar + SFace 2021dec（128 维 OpenCV ONNX）** 识别引擎与 Demo3–6 扫描/离线能力的前提下，借鉴 `feat/edgeface-xs-demo` 分支的工作台交互并重新打磨前端界面，重点解决**人像礼貌提示**、**院校与职称细粒度标注**、**完整人员名录管理**以及 **ZIP/JSON 双格式批量导入**。

## 核心改动概览

| 模块 | 本版实现 | 对应文件 |
| --- | --- | --- |
| 工作台前端 | 保留「照片识别、人员名录、批量导入、运行状态」四板块，移除「模型实验」与冗余装饰；采用内联 SVG 线性图标与纸白/墨青/玉青配色。 | [index.html](../src/relay/web/studio/index.html) · [style.css](../src/relay/web/studio/style.css) · [app.js](../src/relay/web/studio/app.js) |
| 礼貌人脸提示 | 彻底取消人头闭合方框，改为肩侧微光锚点 + 二次贝塞尔弧线 + 空白处侧边名牌 + 径向柔光焦点；完整资料集中在右侧档案栏。 | [face-labels.js](../src/relay/web/studio/face-labels.js) |
| 相机扫描页 | 与主工作台统一视觉语言，增加返回工作台顶栏、取景等待占位、右侧「当前识别结果」名片与「本次识别记录」列表（左右等高对齐），无方框柔光提示。 | [scan/index.html](../src/relay/web/scan/index.html) · [scan.css](../src/relay/web/scan/scan.css) · [scan.mjs](../src/relay/web/scan/scan.mjs) |
| 院校与职称标注 | SQLite 平滑迁移增加 `affiliation`、`notes`、时间戳与 `160×160` 人脸缩略图；组合显示如「某大学教授」，同步升级学院元数据同步与手机 JSON 导出。 | [gallery.py](../src/relay/gallery.py) · [cli.py](../src/relay/cli.py) · [recognition.py](../src/relay/recognition.py) |
| 后端接口与缓存 | 补齐人员 CRUD、合照一键补录、ZIP/JSON 双格式导入、JSON 导出与 SQLite 一致性备份；HTML 响应增加 `no-store` 防旧缓存干扰，保留全部 Demo1–6 历史接口。 | [main.py](../src/relay/main.py) · [offline-assets.mjs](../src/relay/web/scan/offline-assets.mjs) |

## 模型与推理链路（保持主线一致）

Demo7 不更换底层识别模型，也不引入 PyTorch 依赖，继续沿用主线经验证的轻量化 CPU 推理方案：

- **人脸检测**：OpenCV Zoo YuNet 2023mar（`face_detection_yunet_2023mar.onnx`），保留整图检测（1600 px）、无脸水平镜像重试以及大图分块补检（1280 px tile、256 px 重叠），支持低至 24 px 的小脸检测，并在 `/api/recognize/photo` 中输出归一化边界与 5 个面部关键点。
- **特征提取与比对**：OpenCV Zoo SFace 2021dec（`face_recognition_sface_2021dec.onnx`），提取 128 维 L2 归一化特征；余弦相似度按人员聚合取最高分，初始阈值 `0.50`、次优候选分差 `0.05`（与既有人员库 100% 兼容，无需重算特征）。
- **参考照缩略图**：录入和同步数据时在内存中生成 `160×160` 居中裁切 JPEG 缩略图写入 SQLite，供人员名录卡片展示；原始上传查询图与建库原图均在内存处理后立即释放。

## 零方框礼貌提示设计

在学术会议和宴会场景下，直接用矩形方框将人头框起容易带来冒犯感或监控感。Demo7 在照片识别与相机扫描两端统一采用非侵入式提示：

1. **照片识别页（`face-labels.js`）**：
   - 不绘制任何闭合矩形 `<rect>`，也不在人脸皮肤上叠加半透明遮罩色块。
   - 布局引擎在避开所有人脸外扩保护区的前提下，在照片空白处放置精简名牌胶囊（仅含「序号 + 姓名」或简短状态）。
   - 从人物肩侧/下颊外缘放置一枚小巧锚点，经平滑二次贝塞尔弧线连接到侧边名牌，并校验引线不穿过任何其他人的脸部；密集人群放不下时自动溢出至照片下方的紧凑人像切换条。
   - 选中某位人物时，仅以无硬边界的径向柔光焦点轻柔提示人物位置，并支持点击照片中人物、侧边名牌或键盘左右方向键切换右侧档案栏。
2. **相机扫描页（`scan.css`）**：
   - 取消原绿色矩形边框，改为极轻柔的径向光晕与圆角深色胶囊名牌，同时将识别到的院校、职称与姓名同步展示在右侧「当前识别结果」卡与「本次识别记录」时间线中。

## 细粒度院校与职称标注及数据库迁移

原有人员表仅有单个 `position` 字段（仅记录「教授」「副教授」等职称）。Demo7 在不破坏既有数据库和特征的前提下通过 `ALTER TABLE` 自动平滑迁移：

- **`people` 表新增字段**：`affiliation`（院校/单位）、`notes`（所属学院、研究方向与备注）、`created_at`、`updated_at`。
- **`face_samples` 表新增字段**：`thumbnail`（可选 160×160 JPEG 缩略图）、`created_at`，利用 SQLite `rowid` 作为样本编号 `sample_id`。
- **抬头组合规则**：`format_display_title(affiliation, position)` 自动将单位与职称自然拼接为如「某大学教授」的完整抬头（若 `position` 已含单位前缀则不重复拼接）；右侧档案栏同步显示完整抬头、大号姓名、独立单位/职称标签与学院研究方向备注，旧接口 `/api/analyze` 与 `/api/scan` 也会自动返回带单位的完整抬头。
- **CLI 元数据同步与导出**：
  - `python -m relay.cli sync-positions <manifest.csv>`：读取学院清单中的 `院校`、`学院`、`职称`（覆盖全部师资类别）、`研究方向` 与 `备注`，补全已有人员信息并为缺少缩略图的样本回填头像。
  - `python -m relay.cli export-phone-json <output.json> [--faculty-only]`：将最新带院校职称的人员库导出为 Demo5/6 兼容的离线 JSON。

## 接口清单与双格式批量导入

| 接口 | 方法 | 用途 |
| --- | --- | --- |
| `/` | `GET` | 新版熟人名录与照片识别工作台（`Cache-Control: no-store`） |
| `/scan/online`、`/scan/offline` | `GET` | 升级版相机实时扫描与本机离线识别页（`Cache-Control: no-store`） |
| `/api/status` | `GET` | 返回 YuNet + SFace 就绪状态、人员/样本数、阈值与运行目录 |
| `/api/recognize/photo` | `POST` | 多人/单人照片识别，返回归一化坐标、关键点、完整档案与相似度依据 |
| `/api/people`、`/api/people/{id}` | `GET` / `POST` / `PATCH` / `DELETE` | 人员名录查询、新建、补照、合照按 `face_id` 一键建档、编辑与删除 |
| `/api/samples/{id}`、`/api/samples/{id}/thumbnail` | `DELETE` / `GET` | 移除单条特征样本或读取参考头像缩略图 |
| `/api/import` | `POST` | **同时支持 ZIP 照片包与 128 维特征库 JSON** 批量导入，返回逐条明细 |
| `/api/export/json`、`/api/backup` | `GET` | 导出兼容离线页的 JSON 人员库，或下载一致性 SQLite 备份 |
| `/api/analyze`、`/api/scan`、`/api/enroll-faces`、`/api/recognize`、`/api/enroll` | `POST` | 完整保留 Demo1–6 与微信小程序兼容接口 |

### 批量导入支持的两种格式
1. **ZIP 照片包**（上限 32 MB、解压 100 MB、最多 300 条，带防路径穿越与加密条目校验）：根目录放 UTF-8 `manifest.csv` 与照片目录，兼容标准列 `person_key, name, affiliation, position, photo, notes` 及学院导出清单列。
2. **JSON 人员库**（支持本页导出或 Demo5/6 离线 JSON）：校验 `modelVersion` 与 128 维有效特征向量，按向量内容哈希自动去重，重复跳过、新增入库。

## 本地启动方式

在仓库根目录执行（沿用既有虚拟环境与 `FACERECALL_HOME` 运行目录）：

```powershell
$env:FACERECALL_HOME = 'D:\FaceRecallRuntime'
$env:PYTHONPATH = 'src'

# 首次或更新学院元数据与缩略图（可选）
.\.venv\Scripts\python.exe -m relay.cli sync-positions data/faculty_photos/manifest.csv

# 启动本地服务
.\.venv\Scripts\python.exe -m uvicorn --app-dir src relay.main:app --host 127.0.0.1 --port 8001
```

打开 `http://127.0.0.1:8001/` 使用工作台，点击「相机扫描」进入 `http://127.0.0.1:8001/scan/online`。

## 验证结果与待验证项

- **静态与单元测试**：Python 全量编译检查、`node --check`（`app.js`、`face-labels.js`、`scan.mjs`）、桌面与手机端 `face-labels.js` 防重叠布局单测、`git diff --check` 全部通过。
- **隔离库 HTTP 全链路测试**：使用真实 YuNet + SFace 模型在临时目录验证页面路由（无「模型实验」）、`Cache-Control: no-store` 响应头、人员增删改查、缩略图、合成双人合照识别、合照未匹配人物一键建档、ZIP 导入、JSON 首次导入与重复跳过、JSON 导出、SQLite 备份及 `/api/analyze`、`/api/scan` 历史接口，全部通过。
- **浏览器实地核验（`1366×860` 与 `390×844`）**：主工作台与 `/scan/online` 控制台 **0 报错**，手机端无横向溢出；确认内联 SVG 图标渲染清晰、照片上 0 个矩形 `<rect>` 元素、右侧档案栏展示完整院校与职称且无「档案参考照」、相机页左右等高对齐并正确更新识别结果与记录列表。
- **待真机验证**：鸿蒙手机真机浏览器实操、真实摄像头取景与独立会议合照准确率及阈值校准。
