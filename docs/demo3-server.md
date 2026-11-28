# Demo3 技术文档 · 远程服务器和手机网页

## 老师在手机上怎么用

1. 打开手机浏览器，输入管理员给的 FaceRecall 网站地址。入口测试只要打开同一地址下的 `/readyz`，看到 `ready` 就回到首页。
2. 保持「识别」模式，点「从相册选照片」，选一张半身照或合照。选完会自动开始识别，页面把姓名和职位放在照片的人脸框旁。
3. 想录入一位熟人，就点「录入熟人」，重新选照片。点对应的人脸框，填姓名和可选职位，再点「保存录入信息」。

如果目前手里只有 SSH 地址，先按下文部署，然后选一种手机接入方式。**你提供的是服务器管理入口，老师要用的是网页地址。** 当前工作区的 `dist/手机试用操作.md` 代入了本次服务器的连接参数和上传命令。

## 服务运行在哪里

网页、YuNet/SFace 模型和 SQLite 在远程服务器运行。部署包内含 CPython 3.12、Linux Python 依赖、模型和网页资源。目标环境为 Linux x86_64、glibc 2.28 或更新版本。安装使用包内文件，无需远程服务器访问软件仓库、安装 Docker、使用 sudo 或 GPU。

## 功能和数据流

| 功能 | 实现 |
| --- | --- |
| 相册识别 | 浏览器打开 `/` 并选择照片。前端以表单字段 `file` 提交 `POST /api/analyze`。接口接收单张不超过 10 MB 的照片。服务端运行 YuNet 检测和 SFace 提特征，按余弦相似度查 SQLite。合照逐脸返回，未通过相似度或分差时显示未识别。 |
| 预览和结果 | 响应带方向校正后的预览、归一化脸框、状态、姓名和职位。页面用预览画框，优先把标签放在框旁的照片空白处，密集时用引线或底边标签区。 |
| 手动录入 | 切换到「录入熟人」，给选中的框填姓名和可选职位。`POST /api/enroll-faces` 接收照片和框标注，服务端重新核对框、提特征并写入 SQLite。 |
| 学院自动库 | 已有自动导入的 114 条人员记录可用种子库初始化。数据库存姓名、职位和特征。`FACERECALL_SEED` 只在目标库不存在时生效，已有录入由同一个运行目录继续使用。 |

实现见 [FastAPI 接口](../src/relay/main.py)、[检测和提特征](../src/relay/recognition.py)、[SQLite 查询与录入](../src/relay/gallery.py) 和 [照片网页](../src/relay/web/app.js)。

## 上传并部署

先用 SCP 把 `FaceRecall-Demo3-linux-x86_64.tar.gz` 上传到服务器家目录。若要沿用已有的自动导入人员库，一并上传单独提供的 `FaceRecall-faculty.sqlite3`。以下 PowerShell 命令从仓库 `dist/` 目录执行，先填自己的服务器参数。 [OpenSSH SCP 参数](https://man.openbsd.org/scp.1)

```powershell
$gpuSsh = '用户名@服务器地址'
$gpuPort = 22
$gpuKey = 'C:\Users\你的用户名\.ssh\id_ed25519'
scp -P $gpuPort -i $gpuKey -o IdentitiesOnly=yes FaceRecall-Demo3-linux-x86_64.tar.gz FaceRecall-faculty.sqlite3 "${gpuSsh}:~/"
ssh -p $gpuPort -i $gpuKey -o IdentitiesOnly=yes $gpuSsh
```

登录后执行以下命令。先用 `uname -m` 和 `getconf GNU_LIBC_VERSION` 确认服务器满足部署包要求。用下面的方式启动，可以退出 SSH 后继续用手机演示。已有实例运行时先检查 `/readyz`，避免重复启动。

```bash
uname -m
getconf GNU_LIBC_VERSION
cd "$HOME"
tar -xzf FaceRecall-Demo3-linux-x86_64.tar.gz
cd facerecall-demo3
FACERECALL_SEED="$HOME/FaceRecall-faculty.sqlite3" nohup bash start.sh > facerecall.log 2>&1 < /dev/null &
```

想先看安装过程，可以省掉 `nohup` 和重定向，用 `FACERECALL_SEED="$HOME/FaceRecall-faculty.sqlite3" bash start.sh` 前台运行，另开一条 SSH 会话做检查。首次启动会在解压目录创建 `.venv`，并将模型复制到 `~/FaceRecallRuntime/models`。SQLite 保存在 `~/FaceRecallRuntime/data/people.sqlite3`。已有库会继续使用，种子只在目标库不存在时导入。如果只上传了部署包，去掉 `FACERECALL_SEED=...`，用网页手动录入。

把部署包解压到服务器账号的 `$HOME` 下。启动脚本会拒绝指向家目录外的部署目录、`FACERECALL_HOME`、种子库和项目目录中的符号链接。安装、上传缓存及 SQLite 的临时文件统一使用运行目录下的 `tmp/`。`facerecall.log` 随启动命令写在解压目录里。请用普通账号执行，系统证书、系统库及设备文件属于 Linux 正常的运行环境。路径检查约束的是项目文件和数据，进程级隔离需要另由系统配置。

在服务器上看到启动完成后再查 `/readyz`。如果第一次运行还在装依赖，可以用 `tail -n 30 facerecall.log` 查看进度。

```bash
tail -n 30 facerecall.log
curl -fsS http://127.0.0.1:8020/readyz
```

## 手机访问方式

**手机无需有服务器的 SSH 登录权限。** SSH 用于部署，也可以用来临时转发。老师日常使用时，只要手机能访问一个 HTTPS 地址。服务器默认只监听自己的 `127.0.0.1:8020`，需要通过同机反向代理或网关把网页交给手机。手机连校园网或 VPN 可以获得访问校内地址的路由，但服务的回环端口仍需要代理。 [OpenSSH 端口转发](https://man.openbsd.org/ssh.1) · [Caddy HTTPS 反向代理](https://caddyserver.com/docs/quick-starts/reverse-proxy)

| 已有条件 | 手机怎么连 | 服务怎么接 |
| --- | --- | --- |
| 校园网或校园 VPN，管理员可以提供 HTTPS | 连校园 Wi-Fi 或打开 VPN，再用手机浏览器打开校内域名。 | 服务器同机的 HTTPS 代理接 `127.0.0.1:8020`，或由校内现有网关接入。 |
| 会场或手机流量也要可用 | 打开学院或团队控制的外部 HTTPS 域名。 | HTTPS 网关限制访问人员，将流量转到服务。若 GPU 服务器只开放 SSH，可由网关建立 SSH 转发。 |
| 目前只有 SSH，可临时试用 | 手机能访问 SSH，并且手机 SSH 客户端支持本地转发时，手机浏览器打开自身的回环地址。 | 手机 SSH 客户端把本地 `8020` 转到 GPU 服务器 `127.0.0.1:8020`。 |
| 只有电脑有 SSH 权限，先用手机试相册 | 电脑和手机连在允许互访的可信局域网。手机浏览器打开电脑局域网 IP 的 `18020` 端口。 | 电脑用现有密钥做 SSH 转发，识别和数据库继续在 GPU 服务器上。 |

### 方案 A · 手机走校园网或 VPN，HTTPS 代理与服务同机

1. 将 Demo3 启动在 `127.0.0.1:8020`，先在服务器上检查 `curl -fsS http://127.0.0.1:8020/readyz`。
2. 请管理员分配一个手机可解析的校内域名，指向代理所在的服务器。使用手机浏览器信任的证书，在校园网或 VPN 可达的 `443` 上接入。请管理员把访问范围限制在批准的网络或账户。
3. 管理员在同机代理中将整个站点转给应用。以 Caddy 为例，示例域名换成实际域名，证书由学校现有配置提供。使用整站代理可同时转发网页、`/api/` 和 `/scan/`。

   ```caddyfile
   facerecall.example.edu {
       reverse_proxy 127.0.0.1:8020
   }
   ```

4. 手机连校园 Wi-Fi 或学校 VPN，依次打开 `https://实际域名/readyz`、`https://实际域名/`。看到 `ready` 后上传一张已有库内人员的照片，再到 `/scan/online` 验证相机授权。

该方案要求网络管理员允许运行代理并提供可达的 HTTPS。校内域名、证书和访问规则按学校现有设施配置。 [Caddy 反向代理配置](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy) · [Caddy 自动 HTTPS 与证书信任](https://caddyserver.com/docs/automatic-https)

### 方案 B · GPU 服务器只开放 SSH，使用独立 HTTPS 网关

适合已有学院网关，且网关能连到 GPU 服务器的 SSH 端口。由有权限的管理员在网关建立并维护连接。手机只访问网关的 HTTPS 域名。

1. 在 GPU 服务器启动 Demo3，检查本机 `8020/readyz`。网关需要能走现有路由访问 GPU 服务器的 SSH 端口，SSH 服务需允许该账号本地端口转发。
2. 在**网关机器**运行以下命令。`gpu-host` 是网关上已配置的 SSH 主机别名，包含主机地址、SSH 端口、账号与获准的身份配置。左侧 `18020` 在网关上，右侧 `8020` 在 GPU 服务器上。

   ```bash
   ssh -NT -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -L 127.0.0.1:18020:127.0.0.1:8020 gpu-host
   ```

3. 在网关执行 `curl -fsS http://127.0.0.1:18020/readyz`。成功后，在网关上按方案 A 配置域名与可信证书，把代理目标换成 `127.0.0.1:18020`。若入口可从公网访问，先接入学院现有认证或限制访问范围，当前 FastAPI 自身没有登录功能。
4. 用手机打开网关的 `/readyz`、`/` 和 `/scan/online`。如果要在会场使用手机流量，就关闭 Wi-Fi 后再试一次。微信小程序走同一个 HTTPS 地址，并按 [Demo4 技术文档](demo4-phone-scan.md) 配置上传域名。

链路为「手机 → HTTPS 网关 → SSH 隧道 → GPU 服务器 FastAPI」。断开网关的 SSH 隧道会让网站失去上游。正式试用时由网关管理员设置持续运行和自动重连。 [OpenSSH `-L` 与连接保活](https://man.openbsd.org/ssh.1)

### 方案 C · 手机临时通过 SSH 转发

1. 在 GPU 服务器启动 Demo3。用手机连能到达 SSH 主机的校园网或 VPN。
2. 在支持本地转发的手机 SSH 客户端配置服务器地址、端口、获准账号和凭据。新增 **Local forward**，本地绑定 `127.0.0.1:8020`，目标 `127.0.0.1:8020`。目标地址由 SSH 服务器解释。保持会话连接，手机切出客户端时也要保持隧道运行。
3. 用**同一台手机**浏览器打开 `http://127.0.0.1:8020/readyz`，成功后打开 `/` 试相册。在支持回环安全上下文且已授权的浏览器中，可以试 `/scan/online`。微信体验版使用方案 A 或 B 的可用 HTTPS 域名。 [OpenSSH 本地端口转发](https://man.openbsd.org/ssh.1) · [W3C 安全上下文与回环地址](https://w3c.github.io/webappsec-secure-contexts/#is-origin-trustworthy)

### 方案 D · 手机无 SSH 密钥，借电脑临时转发

1. 先启动远程服务。让电脑和手机接入同一可信局域网，电脑用 `ipconfig` 查看手机同网段网卡的 IPv4 地址。电脑仍需能 SSH 到远程服务器。
2. 在电脑 PowerShell 执行下面的命令。把 `192.168.1.20` 换成电脑的实际局域网 IP，`gpu-host` 换成电脑上已经配好的 SSH 主机别名。带实际服务器参数的可复制命令见本地 `dist/手机试用操作.md`。

   ```powershell
   ssh -g -NT -o ExitOnForwardFailure=yes -L 192.168.1.20:18020:127.0.0.1:8020 gpu-host
   ```

3. 保持窗口开着，在手机浏览器打开 `http://电脑的局域网IP:18020/readyz`。看到 `ready` 后回到首页选相片。测试完在电脑按 Ctrl+C 关掉转发。若电脑能打开但手机打不开，检查 Wi-Fi 是否隔离设备，或请管理员确认 Windows 的入站策略。

这个临时 HTTP 地址适合试 Demo3 和 Demo4 的相册。要让手机网页调用摄像头、给 Demo5 首次缓存资源，仍需手机信任的 HTTPS 入口。普通局域网 IP 的 HTTP 地址属于非安全上下文。 [OpenSSH `-L` 与 `-g`](https://man.openbsd.org/ssh.1) · [W3C 网页相机接口](https://www.w3.org/TR/mediacapture-streams/#dom-mediadevices-getusermedia)

## 联调顺序与现状

1. **服务器本机** `readyz` 返回 503 时，检查启动日志、模型校验和运行目录权限。返回 `ready` 说明模型可加载、数据库可查询，空库也可以处于就绪状态。
2. **手机网络** 服务器本机正常但手机打不开时，检查校园网或 VPN 路由、DNS、证书和网关转发。网关返回 502 时，先在网关检查它的上游地址是否能访问。
3. **功能** 用一张库内人物的独立照片和一张合照测识别，再用一张库外人物照核对拒识。网关如有上传大小限制，需容纳 10 MB 文件及表单额外字节。

部署包已在无外网的隔离 Linux 环境中以普通用户安装并识别学院库照片。远程发布、校园网络、网关与鸿蒙真机待现场验证。
