# FaceRecall 可行性分析与技术选型

2026 年 11 月 20 日 · 供个人及课题组内部试点选型讨论

手机离线人脸识别和 Rokid 眼镜拍照回显，目前分别都有公开案例可参考。但完整的「镜腿按键 → 手机离线比对 → 镜片显示授权信息」在真机上能否稳定做到 P95 1 秒以内，关键取决于取帧、无线传输和镜片实际刷新耗时。微信远程建库则是另一个独立问题，涉及小程序类目权限、跨端模型兼容和授权同步。建议按当前最想先验证的目标，分别决定识别运行链路和建库方式。[^requirements][^memorylens][^weather]

## 1. 四条可选运行路线

| 路线 | 适用场景 | 能验证什么 | 主要限制 |
| --- | --- | --- | --- |
| A. 安卓手机独立运行 | 先验证熟人提示是否实用、误认能否压住，或眼镜型号还没敲定 | 当面录入、离线 1:N 比对、拒识和资料提示 | 用手机相机和屏幕，没法代表眼镜视角、佩戴体验和真实端到端耗时 |
| B. CXR-L 手机应用 + 镜片回显 | 已有带显示的 Rokid，想尽快试跑眼镜交互，能接受依赖 Rokid AI App | 眼镜拍照、手机推理、镜片回显；如果按键和显示都够用，可省掉自建眼镜应用 | 受机型、固件、地区版本、可申请权限和 SDK 会话能力限制 |
| C. CXR-M 直连 + CXR-S 自建眼镜应用 | 需要自定义镜腿事件、短时多帧或镜片界面，且目标机允许侧载和直连 | 手机照常推理，眼镜端可按产品需要自行控制采集、交互和生命周期 | 两端开发与联调成本最高，需自行维护配对、重连、相机释放和版本兼容 |
| D. 胸牌或桌签 OCR | 会场普遍有可见名牌，或对方不愿录入人脸 | 手机或眼镜读名牌文字，匹配本地名片库补全职务和单位 | 强依赖名牌清晰度，遮挡、反光和重名会拉低覆盖率 |

```mermaid
flowchart LR
    phone_camera["A 手机相机"] --> face_match["安卓本地人脸比对"]
    cxr_l["B Rokid AI App 接入"] --> face_match
    cxr_s["C 自建眼镜应用"] --> face_match
    face_match --> phone_display["A 手机提示"]
    face_match --> glasses_display["B / C 镜片提示"]
    badge_camera["D 胸牌或桌签画面"] --> ocr_match["本地 OCR 与名片匹配"]
    ocr_match --> badge_display["名片信息提示"]
```

### 路线 A：安卓手机独立运行

当面征得同意后，在同一台手机上完成录入和推理，数据不出手机。这条路线适合先摸清正脸、侧脸和遮挡下的命中与拒识表现，也能顺带试跑字段展示和删除流程。公开项目 MemoryLens 的多样本录入、本地人员库、识别流水线和分段计时可以作为实现参考。但手机与眼镜的视角、构图和画质有差异，手机端测出来的数据迁到眼镜上后必须重测。[^memorylens]

### 路线 B：通过 CXR-L 接入眼镜

Rokid 开放平台把 CXR-L 定位为经由 Rokid AI App 调用眼镜图像、音频和显示能力的接口。开源天气应用作者已经实机走通了会话配置、手机请求拍照、接收 JPEG 和更新镜片文字的过程，可以作为回调顺序参考。对 FaceRecall 而言，路线 B 能不能成立，取决于四件事：目标设备能否把镜腿单击事件交给应用、采集窗口内能否拿到足够清晰的有效帧、手机断网后能否继续识别已授权熟人，以及伴侣 App 中间环节会不会留存照片或触发额外上传。[^rokid][^weather]

### 路线 C：自建眼镜应用

眼镜端负责接管镜腿按键、短时采集和镜片卡片，安卓端负责本地比对。CXR-M 对应手机侧直连，CXR-S 对应眼镜侧应用开发，两者具体支持哪些机型要按实机核对。社区项目 xg-glass-sdk 的 CXR-M 适配层可参考直连、断连处理和取消超时请求的做法；ROKID SCAN 则展示了另一种局域网双端分工思路（不过它面向公安身份核查，用了外部比对接口且持久化照片，与 FaceRecall 的本地授权熟人库完全不同）。自建应用可控度更高，但实际能拿到多少按键、相机和系统权限，仍然受眼镜系统限制。[^rokid][^xg][^scan]

### 路线 D：基于名牌的文字提示

拍下清晰的胸牌或桌签，在手机端做 OCR 识别，再按姓名和单位匹配本地名片库。它可以单独用于正式会议，也能作为路线 B 或 C 的补充模式。有单位字段时能有效减少重名误判；仍有歧义时只展示识别到的原文即可。这条路线最适合低成本验证「抬头看到身份线索有没有用」，短板是脱离带名牌的场合就覆盖不了。

## 2. Rokid SDK 与真机接入调研

### 2.1 先核对机型和开发权限

FaceRecall 需要**带镜片显示且带相机的 Rokid Glasses**。官方 FAQ 明确区分了带单色 Micro-LED 显示的 Rokid Glasses 和无屏幕的 Rokid AI Glasses Style，采购或借测时务必按实际 SKU、销售地区、固件版本和伴侣 App 版本核对。如果拿到的是 Glass3 企业设备，需要走 Sprite Enterprise SDK，其示例所需的 AK/SK 要通过官方商务申请。[^rokid-models][^rokid-dev][^rokid-ent]

| 官方入口 | 开发与运行方式 | FaceRecall 接入前提 |
| --- | --- | --- |
| **CXR-L** | 开发安卓手机 App，经同地区 Rokid AI App / Hi Rokid 授权建链；镜片通过 Custom View 渲染手机下发的布局 JSON | 能用官方伴侣 App 配对并拿到相机权限。用 `CUSTOMVIEW` 验证拍照和回显时，可以先只做手机端工程[^rokid-dev][^weather] |
| **CXR-M** | 安卓手机直连 SDK，社区实践基于蓝牙和 Wi-Fi P2P 实现配对、传图、显示和重连 | 属于需审批的企业接入，且与 Hi Rokid 同机共存受限；申请前需明确型号、数量、交互和部署范围，SN 授权文件和密钥按获批项目确认[^rokid-dev][^xg] |
| **CXR-S / 原生 Android** | 面向 YodaOS-Sprite 构建眼镜端 APK，自行管理界面、相机和输入，经 CXR-S 与手机通信 | 需先确认实机开发者模式和安装方式：开放 ADB 时可用带数据功能的线缆核对设备并调试安装；官方 FAQ 也提供 Toolbox 安装入口，安装与 ADB 调试需分别验证[^rokid-dev][^rokid-models][^rokid-native] |
| **AIUI** | 乐奇 JS 智能体框架，在 AIUI Studio 预览卡片和交互后，打包为 AIX 通过伴侣 App 开发者入口更新试机 | 适合快速验证三行卡片样式，官方有拍照 API，但社区实测其相机帧率约 1 帧/秒；镜腿事件、能否把画面交给 FaceRecall 安卓端并离线运行均需真机确认[^rokid-aiui][^rokid-aiui-media][^rokid-native] |

### 2.2 CXR-L 接入与最小联调步骤

接入 CXR-L 只需在 Gradle 中添加 Rokid 公共 Maven 源并引入依赖。目前公开仓库中可查到 `client-l`（1.0.4、1.1.2）、`client-m`（1.1.0、1.2.2）和 `cxr-service-bridge`（1.8）等库包。下面以天气应用实机记录中的版本为例：[^rokid-maven][^weather][^xg]

```kotlin
// Gradle 仓库配置
maven { url = uri("https://maven.rokid.com/repository/maven-public/") }

// 手机端依赖
implementation("com.rokid.cxr:client-l:1.0.4")
```

> 仓库能拉到包只说明构建依赖可获取，具体运行权限和固件兼容性仍需真机验证。

最小联调可以直接用静物和固定测试文字跑通：

1. 手机安装并配对 Rokid AI App，通过 Rokid 授权接口申请眼镜相机权限（注意它走的是 Rokid 的 `GlassPermission`，不是标准 Android 运行时权限）并拿到 token；
2. 创建 `CXRLink`，按固定顺序完成初始化：设置连接回调 → `configCXRSession(CUSTOMVIEW, ...)` → `setCXRImageCbk` → `setCXRCustomViewCbk` → `connect(token)`（若在配置会话前注册图像回调，SDK 会静默忽略，表现为拍照成功但收不到图）；
3. `connect` 返回 `true` 仅表示请求提交，需等 `onCXRLConnected(true)` 和 `onGlassBtConnected(true)` 都就绪后再调 `customViewOpen`，等 `onCustomViewOpened` 后再调 `takePhoto(width, height, quality)`；
4. 在 `onImageReceived(ByteArray)` 拿到内存 JPEG 后直接处理，再通过 `customViewUpdate` 发送增量 JSON 更新镜片文字（验收以镜片实际可见为准）。[^rokid-dev][^weather][^rokid-maven]

**镜腿触发是路线 B 能否成立的关键。** 官方功能表虽然列出了远程拍照、Custom View 和 `CUSTOMAPP` 双向自定义指令，但核对上述两个 `client-l` 库包的 `ICustomViewCbk` 接口发现，里面只有视图打开、更新、关闭、图标和错误回调。单击镜腿能否在所需会话中交给第三方应用，必须在目标机上实测。如果只能从手机端触发，这套流程就只适合先测画面往返和回显；如果镜腿触发是刚需，就要对比「CXR-L `CUSTOMAPP` + 自建眼镜应用」与「获批的 CXR-M / CXR-S 直连」两条路，并重点核对眼镜应用在前台、息屏及系统按键占用下的事件接收情况。[^rokid-dev][^rokid-maven]

如果准备自建眼镜 APK，建议先用原生示例验证三件事：普通 Android 界面能否正常显示、应用能否收到目标按键或手势事件、CameraX 能否短时稳定出图。通信验证可以先跑通一条文本消息往返，再单独测图像传输和显示耗时，借此判断传多张原图给手机会不会吃掉采集端省下来的时间。[^rokid-bare][^rokid-native]

### 2.3 真机对比检查项

| 检查项 | 要记录什么 | 对选型的意义 |
| --- | --- | --- |
| 开发与连接 | 型号、地区、固件、SDK、Android 及伴侣 App 版本；分测首次授权、重启重连和常驻连接 | 拿得到 SDK 但没拿到目标机型的授权或安装入口，路线就不算可用 |
| 取帧与镜腿交互 | 分测物理拍照键和触控板单击，看系统是否截获；同距离对比单张往返与 2–3 张有效帧耗时，确认拍摄指示灯 | 手机按钮只够验证传输链路。若单张回传已占掉大半预算，三次独立拍照很难压进 1 秒，需评估原生短时取帧 |
| 往返与镜片显示 | 分段记触发到首帧抵达、比对耗时、发指令到镜片实际可见时间，并记超时和成功率；外部录像确认镜片可见时刻、中文截断和清屏 | 接口返回值只能判断调用成功，端到端 P95 必须以实体镜片真正显示为准[^requirements][^xg][^weather] |
| 断网与数据去向 | 保留蓝牙或本地 Wi-Fi、只断互联网，分测已连断网、断网重启重连和 token 失效；静物测试中查眼镜、伴侣 App 相册、缓存和日志是否留图 | 路线 B 要先确认断网能否继续用、授权过期会不会影响会场体验，同时排查是否有违背数据边界的隐性留图[^requirements][^weather] |

目前 CXR-L 的公开资料足以支撑「手机发起拍照 → 收图 → 镜片显示」的联调；但镜腿按键和多帧能力才是它能否满足需求的决定因素。以上结论均基于官方文档、公开示例和 SDK 接口检查，FaceRecall 尚未在目标设备上完成端到端实测。

## 3. 录入方式与模型路线（可独立选型）

| 建库方式 | 优势 | 需要接受的条件 |
| --- | --- | --- |
| 当面授权 + 佩戴者手机本地录入 | 提取特征、入库和比对全在一台手机上完成，数据流向最干净，可搭配路线 A/B/C | 被录入者需在场；若要支持远程撤回，仍需额外提供撤回入口和同步机制 |
| 微信邀请授权 + 手机当面采集 | 保留联系人熟悉的微信确认流程，人脸处理仍集中在佩戴者手机 | 拍摄前要将身份、同意记录和当面采集会话做好关联；仍不支持远程自助录入 |
| 微信自助录入 + 小程序端提特征 | 完整实现远程自助建库体验，可搭配两种眼镜路线 | 需核实主体资质、服务类目、端侧模型兼容、接收方绑定、密文清理和撤回同步。微信官方示例只覆盖 VisionKit 和相机检测，完整特征提取与授权同步需另行验证[^wechat] |

**模型部署也有两条路：**
- **自行集成轻量模型**：对预处理、阈值和特征格式掌控最彻底，但画质适配、活体方案和权重许可都要团队自己兜底。以 InsightFace 为例，代码协议与官方预训练权重的商用条款并不相同，务必提前确认。
- **采购商用离线 SDK**：能省掉不少底层调优和维护成本，选型时重点核对是否支持离线 1:N、自定义拒识阈值、特征更新以及与小程序端的互通。
- **跨端兼容提醒**：只要小程序和安卓端都会提取特征，就必须用同一批知情同意的样本实测预处理、权重和格式是否一致，向量维度相同不代表两端可以混用。[^insightface][^memorylens]

**隐私与离线权衡：**
- 手机本地建库链路最短，跨设备、跨网络流转的数据最少。
- 启用微信远程录入时，特征密文中转仍需写入告知书和影响评估，说清接收方、留存期限和撤回方式。
- 手机断网期间收不到新的撤回指令：离线授权窗口设得越长，会场使用越省心，但撤回生效的最长等待也越长。多人参与的内部试点，建议统一按本人明确同意建库来做方案对照。[^requirements][^cac]

## 4. 决定选型的关键实测问题

| 核心问题 | 怎么测才有说服力 | 对决策的影响 |
| --- | --- | --- |
| 眼镜往返能不能留出推理时间 | 用固定测试卡片测按键、首帧抵手机、镜片实际可见三段耗时，区分热态、重连和断网，同时报失败和超时率 | 如果空跑链路就接近 1 秒，瓶颈首先在采集或传输；若单帧够快但多帧超时，就要在投票次数、拒识和延迟间做取舍 |
| 误认率目标能不能站得住 | 在相同图库和独立会话下对比单帧与多帧，同步报陌生人误认率、已录入错配率、正确率、拒识率和有效请求占比 | 小库和少量负样本只能看趋势，想验证 0.1% 的误认目标需要更充分的独立负样本，不能拿同一段视频的相邻帧凑数[^requirements] |
| 微信远程录入值不值得投入 | 观察联系人愿意扫码自助录入的比例，对比当面录入的实际成本，并实测在线撤回、离线到期和回连同步 | 如果多数熟人本来就能当面见，本地录入更轻快；如果远程邀请决定了建库覆盖率，小程序能力就是必选项 |
| 名牌 OCR 能覆盖多少会面 | 在真实会场测不同距离、角度、反光和重名条件下的可读率与匹配率 | 胸牌普遍且清晰时，路线 D 能独立派上用场；日常无名牌的熟人交流仍离不开人脸路线 |

## 5. 公开 GitHub 项目核对与参考

以下 8 个公开仓库均已直接核对源码与文档，按用途整理了核心实现、可借鉴点和局限边界，供各端选型和踩坑参考。

### 5.1 项目总览

| 项目 | 对应方向 | 主要技术栈与许可 | 核对状态与价值 |
| --- | --- | --- | --- |
| [RokidGlasses-Weather-for-Android](https://github.com/G0aT-Shen/RokidGlasses-Weather-for-Android)[^weather] | CXR-L 手机联调与回显 | Kotlin、CXR-L 1.0.4、AIUI（MIT） | 有真机实测记录和关键避坑指南 |
| [ROKID SCAN](https://github.com/G0aT-Shen/rokid-ar-face-recognition)[^scan] | 眼镜 + 手机局域网直连识别 | Kotlin、Compose、CameraX、ML Kit（MIT） | 双端拆分和 Mock 调试架构清晰，但数据边界不同 |
| [Kavi](https://github.com/zrg-team/rokid-personal-assistant)[^kavi] | Rokid 熟人记忆交互 | Rokid AIUI、Supabase、pgvector、Composio（无声明许可） | 熟人卡片与问候触发设计贴切，但纯云端且未真机全验 |
| [xg-glass-sdk](https://github.com/hkust-spark/xg-glass-sdk)[^xg] | CXR-M 直连封装与多眼镜抽象 | Kotlin Multiplatform、CXR-M 1.2.2（Apache-2.0） | 断连清理和防回调串扰做法扎实，需企业授权文件 |
| [rokid-glasses（Gesture Lab）](https://github.com/sses79/rokid-glasses)[^rokid-native] | 原生 Android 与 AIUI 实机对比 | Kotlin、Android SDK 35、MediaPipe、AIUI（MIT） | 实测出 AIUI 与原生相机帧率差距及镜腿交互 |
| [MemoryLens](https://github.com/adityashah841/MemoryLens)[^memorylens] | 安卓纯离线熟人识别 | Kotlin、CameraX、ML Kit、TFLite、Room（MIT） | 最接近路线 A 和安卓本地引擎的完整离线骨架 |
| [微信官方小程序示例](https://github.com/wechat-miniprogram/miniprogram-demo)[^wechat] | 小程序相机、VisionKit 与端侧 AI | 微信小程序原生框架 | 官方单点接口参考，覆盖检测、OCR 和轻量模型示例 |
| [InsightFace](https://github.com/deepinsight/insightface)[^insightface] | 人脸检测、识别与活体模型 | Python / ONNX Runtime（代码 MIT，权重限非商用） | 明确区分代码与权重许可，直接影响商用模型路线 |

### 5.2 逐项详细说明

#### 1. RokidGlasses-Weather-for-Android（CXR-L 实机联调参考）[^weather]

- **项目定位**：面向 Rokid 眼镜的安卓天气显示示例，通过公开 CXR-L SDK 把手机定位查到的天气下发到镜片 Custom View 显示，并附带一个独立的 AIUI 天气卡片示例（支持浏览器预览）。
- **核心实测内容**：交接文档记录了作者在真机（Rokid Glasses 固件 `1.22.009` + Rokid AI App `1.10.12`）上跑通的完整链路——授权拿 token → `CXRLink.connect` → 配置 `CUSTOMVIEW` 会话 → 打开 Custom View → 手机调用 `takePhoto(1280, 720, 70)` 拍图 → 经 `IImageStreamCbk` 收到 JPEG → `customViewUpdate` 更新镜片文字。
- **可直接复用的避坑点**：
  - `connect` 返回 `true` 不算连上，必须等 `onCXRLConnected(true)` 和 `onGlassBtConnected(true)`；
  - 拍照前会话不能是 `NONE`，且 `setCXRImageCbk` 必须在 `configCXRSession` 之后、`connect` 之前注册，否则图像回调会被静默丢弃；
  - 需等 `onCustomViewOpened` 再调拍照；眼镜相机权限走 Rokid 的 `GlassPermission`，不是标准 Android 运行时权限；
  - Custom View 采用官方 JSON Schema（根节点 `LinearLayout`，文字用 `TextView`，节点需唯一 `id`，尺寸带 `dp`、字号带 `sp`，`customViewUpdate` 传增量更新数组）。
- **局限与边界**：天气主功能本身不申请相机权限，且 CXR-L 必须依赖 Rokid AI App 不能独立直连；作者只验证了手机按钮触发单次拍照，未验证镜腿按键触发、短时多帧和断网离线运行。

#### 2. ROKID SCAN（眼镜 + 手机局域网双端识别原型）[^scan]

- **项目定位**：面向一线民警的 AR 眼镜人脸核查原型，按「眼镜端应用 + 手机端应用 + 共享协议库」拆为三个 Android 模块。
- **核心实现**：眼镜端基于 CameraX 拍 JPEG，通过局域网 UDP 自动发现手机、经 TCP 8765 直连上传，附带 SHA-256 完整性校验、TLS 双向认证和请求防重放签名；手机端通过前台服务持续监听，使用 ML Kit 做人脸检测后调用外部核查接口，再回传 JSON 给眼镜展示。接口不可用时自动切本地 Mock 模式，方便离线调试整条交互链路。
- **对 FaceRecall 的借鉴点**：三模块拆分方式、局域网设备发现与传输加密思路，以及可切换的本地 Mock 调试方案都适合路线 C 参考。
- **局限与边界**：它的业务是公安核查——依赖外部远程比对接口，且用 MediaStore 本地持久化保存拍摄照片，与 FaceRecall「不留原图、纯本地授权熟人库」的数据边界完全不同；README 中提到的「3 秒内」是产品设计目标，不是可照搬的实测耗时基准。

#### 3. Kavi（Rokid AIUI 熟人记忆语音助理）[^kavi]

- **项目定位**：面向 Rokid Glasses 的语音个人助理，除对接日历、邮件和 Slack 外，专门设计了「熟人记忆」功能。
- **核心实现**：眼镜端是极薄的 AIUI 客户端（Ink / QuickJS，按单色绿屏 `480×352` 渲染，支持本地浏览器模拟运行）；所有重计算放在云端 Supabase Edge Functions（YuNet 检测 → SFace 提取 128 维特征 → Postgres `pgvector` 检索），并由 Composio 代理日历权限。识别后除姓名和备注外，还会提示双方当天的共同日程。交互上用自然问候语触发（如说 `Kavi halo` 认人、说 `Kavi halo <姓名>` 现场录入），避免当面直白地说「这是谁」；陌生人不留原图也不存特征（服务端仅暂存约 5 分钟便于追认），并配有网页端手机控制台管理熟人、备注和删除。
- **对 FaceRecall 的借鉴点**：单色绿屏卡片排版、自然触发思路、陌生人不留痕的设计以及配套的手机端管理台，都很有参考价值。
- **局限与边界**：属于纯云端识别且默认眼镜联网，不符合 FaceRecall 离线识别要求；作者在文档中明确标出，目前只在模拟器和静态测试照片上验证了界面、日历与人脸比对，真机相机、唤醒词、语音播报、镜腿触控和端侧 AI 均尚未在实体眼镜上实测。

#### 4. xg-glass-sdk / xg.glass（多品牌智能眼镜统一 SDK 与 CXR-M 适配）[^xg]

- **项目定位**：由港科大 Spark Lab 维护的跨厂商智能眼镜开发库，把不同品牌眼镜统一抽象为相机输入、麦克风输入、显示输出和音频输出四套接口，支持 Rokid、RayNeo、INMO、Meta、Omi、Even Realities 及模拟器。
- **Rokid 适配实现**：其 Rokid 模块基于 **CXR-M 1.2.2 (`com.rokid.cxr:client-m`)**，通过蓝牙和 Wi-Fi P2P 直连眼镜，要求调用方传入设备 SN 授权文件（`.lc`）和开发者密钥。代码针对 CXR-M 做了较完善的边界处理：过滤旧连接的过期回调、蓝牙或 P2P 任一中断时立即作废连接并取消挂起的显示更新、连续追加文本时先聚合再发并在失败时抛出告警，同时已检查 1.2.2 原生库的 16 KB ELF 页对齐。
- **对 FaceRecall 的借鉴点**：如果走路线 C（CXR-M 直连），它的状态机、过期回调拦截、断连清理和显示节流写法可以直接参考，避免联调踩坑。
- **局限与边界**：仓库明确标注 Rokid 适配目前**不支持连续视频流和电量事件**，且显示接口返回成功只代表请求被 SDK 受理，不代表镜片已实际渲染；现有自动化测试属于基于模拟传输层的 JVM 回归测试，真机鉴权连接、缓存重连和拍照下载仍需按其检查清单在实体眼镜上复验。

#### 5. rokid-glasses / Gesture Lab（Rokid 原生 Android 与 AIUI 真机对比）[^rokid-native]

- **项目定位**：开发者在同一副带显示的 Rokid Glasses 上对比 AIUI 与标准原生 Android（官方称 bare-metal）两种开发方式的实机实验仓库。
- **核心实测发现**：
  - 同为手势识别场景，**AIUI 相机接口实测约 1 帧/秒**，作者因此搁置 AIUI 分支；改用标准原生 Android APK 在眼镜端直接跑 MediaPipe 手部关键点后，实机帧率达到 **14–28 帧/秒**；
  - 整理了明确的真机调试门槛：眼镜固件需升至 `1.26.011` 及以上，在 Hi Rokid 手机 App 中打开开发者/ADB 开关后即可 USB 直连，使用 `adb` 安装调试 APK、截屏和看日志；
  - 实机验证了原生应用的镜腿交互：右镜腿单击切页、双击返回退出。
- **局限与边界**：该仓库验证的是眼镜单机本地推理的相机帧率与镜腿事件，不涉及与安卓手机无线传图和人脸库比对，传多帧回手机的带宽和耗时仍需另测。

#### 6. MemoryLens（安卓全离线熟人记忆助手）[^memorylens]

- **项目定位**：面向认知衰退人群的纯离线安卓熟人识别与记忆提示应用，完全不申请网络权限，开启飞行模式也能运行（实测机型 Samsung Galaxy A34）。
- **核心实现**：CameraX 取帧并配合繁忙丢帧节流 → ML Kit 检测人脸并裁剪 `112×112` → 运行本地 MobileFaceNet TFLite 模型（约 5.2 MB，GPU 优先、CPU 回退）输出 192 维特征 → 与 Room SQLite 本地库做余弦相似度比对 → 识别后展示姓名和关系卡片，并支持本地语音播报和会话转写。建库采用每人连续采集 5 张样本；应用内建线程安全的分段耗时追踪器和可折叠延迟面板，便于直接观察各环节毫秒级开销。
- **对 FaceRecall 的借鉴点**：非常贴合路线 A（安卓独立原型）和安卓本地引擎的实现思路，尤其是离线库设计、繁忙丢帧、多样本录入和分段耗时埋点。
- **局限与边界**：仅支持手机相机且未接入眼镜通信、加密密钥托管或远程授权撤回；使用 192 维特征，其手机端精度与延迟不能直接等价于 Rokid 眼镜链路。

#### 7. 微信官方小程序示例（miniprogram-demo）[^wechat]

- **项目定位**：微信团队维护的小程序官方全能力演示源码。
- **核心相关模块**：除常规 `camera` 组件和扫码页面外，实际包含 **VisionKit AR/AI 示例**（2D/3D 人脸检测、眼镜佩戴检测、相机帧缓冲 `cameraBuffer` 实时检测与转图、OCR 文字检测）以及**小程序端侧 AI 推理示例**（MobileNet 及 INT8 量化模型运行）。
- **局限与边界**：只覆盖单点能力演示（取帧、检测、OCR 和轻量模型推理），不包含人脸对齐裁剪、高精度特征提取、本地 1:N 检索、活体防伪和加密同步逻辑；端侧运行人脸特征模型的实际兼容性和耗时，需在目标微信基础库和手机上单独验证。

#### 8. InsightFace（人脸检测、识别与许可边界）[^insightface]

- **项目定位**：主流开源 2D/3D 人脸分析项目，涵盖 SCRFD 人脸检测、ArcFace / MobileFaceNet 识别模型、2.0+ 新增的 RGB 活体检测插件，以及基于 ONNX Runtime 的本地服务和 PersonAnalysis 工具链。
- **许可核对（核心约束）**：官方 README 明确区分两类授权——**代码本身采用 MIT 协议**，学术和商用均无限制；但**带标注的训练数据及官方发布的预训练模型权重**（无论手动下载还是通过 Python 库自动拉取，包括 `buffalo_l` 等开源识别包）**均仅限非商业研究使用**。若要商用开源识别权重或使用官方商业 SDK（如 InspireFace），必须单独联系官方获取授权。
- **对 FaceRecall 的影响**：课题组内部研究和原型验证可以参照其模型体系；一旦计划对外发布或进入商业产品，必须提前改用商业授权、国内商用离线人脸 SDK 或合规自训模型。

## 6. 选型建议

- **最想先验证「认得准不准、大家愿不愿意用」**：选 **路线 A（手机独立运行）**，试错成本最低。
- **手头已有适配眼镜，最关心佩戴体验是否自然**：优先跑 **路线 B（CXR-L 接入）**，先看真实回显和镜腿触发能不能满足预期。
- **镜腿按键、短时多帧或自定义界面是硬需求，且路线 B 在目标固件上走不通**：再投入 **路线 C（自建眼镜应用）**，避免过早承担双端维护成本。
- **主要用在带胸牌的正式会议**：**路线 D（名牌 OCR）** 值得单独验证或作为补充入口。

总体来看，现有公开资料已能证明各个环节在技术上可行，但端到端时延、误认率和离线稳定性等核心指标，最终都要靠目标真机和知情同意的试用数据给出答案。

[^requirements]: [FaceRecall 需求文档](requirements.md)
[^rokid]: [Rokid 开放平台 SDK 入口](https://open.rokid.com/?lang=en)
[^weather]: [RokidGlasses-Weather-for-Android 开发交接与实测记录](https://github.com/G0aT-Shen/RokidGlasses-Weather-for-Android/blob/main/ROKID_DEVELOPMENT_HANDOFF.md)
[^xg]: [xg-glass-sdk Rokid 适配器说明](https://github.com/hkust-spark/xg-glass-sdk/blob/main/devices/device-rokid/README.md)
[^scan]: [ROKID SCAN 项目与架构](https://github.com/G0aT-Shen/rokid-ar-face-recognition)
[^kavi]: [Kavi 项目](https://github.com/zrg-team/rokid-personal-assistant)及[眼镜端验证范围](https://github.com/zrg-team/rokid-personal-assistant/blob/main/docs/10-aiui-on-glasses-flow.md)
[^memorylens]: [MemoryLens 项目与代码结构](https://github.com/adityashah841/MemoryLens)
[^wechat]: [微信官方小程序示例页面索引](https://github.com/wechat-miniprogram/miniprogram-demo/blob/master/miniprogram/app.json)
[^insightface]: [InsightFace 官方许可说明](https://github.com/deepinsight/insightface#license)
[^cac]: [中国网信网《人脸识别技术应用安全管理办法》](https://www.cac.gov.cn/2025-03/21/c_1744174262156096.htm)
[^rokid-dev]: [Rokid 官方开发者中心的 SDK 对照、CXR-L 会话、CXR-M 企业接入与 CXR-S 说明](https://kr.rokid.com/43)
[^rokid-models]: [Rokid 官方 FAQ 的机型显示差异与 Toolbox 说明](https://global.rokid.com/pages/faq)
[^rokid-ent]: [Rokid Sprite Enterprise 官方 Demo 运行指南](https://x-docs.rokid.com/docs/downloads/demo-guide.html)
[^rokid-maven]: [Rokid CXR-L Maven 元数据](https://maven.rokid.com/repository/maven-public/com/rokid/cxr/client-l/maven-metadata.xml)、[CXR-M 元数据](https://maven.rokid.com/repository/maven-public/com/rokid/cxr/client-m/maven-metadata.xml)及[CXR-S bridge 元数据](https://maven.rokid.com/repository/maven-public/com/rokid/cxr/cxr-service-bridge/maven-metadata.xml)
[^rokid-native]: [原生手势示例的设备与 ADB 调试说明](https://github.com/sses79/rokid-glasses/blob/main/gesture-native/README.md)
[^rokid-bare]: [Rokid Glasses 官方原生开发入口](https://custom.rokid.com/prod/rokid_web/ff28c865a9634876be98cbc293588460/pc/us/index.html)
[^rokid-aiui]: [Rokid AIUI Studio 官方快速开始](https://js.rokid.com/AIUI/guide/quickstart/quickstart?version=latest)
[^rokid-aiui-media]: [Rokid 官方 AIUI 运行时概览与拍照示例](https://js.rokid.com/blog/002-aiui-beta-overview)
