# SeewoAutoReply · 希沃云班家校留言自动回复

一个 Windows 上开箱即用的后台程序：定时轮询**希沃云班（校班牌）**的家校留言，发现新消息后用
**DeepSeek** 生成回复并自动发送。支持联网搜索、发送图片、会话存档、人设切换，带看门狗自动重启。

> 仅供个人学习与自用。请使用**你自己的账号登录态**，不要用于骚扰、刷屏或冒充他人。

---

## 功能

| 功能 | 说明 |
|---|---|
| 自动回复 | 轮询家校留言，发现学生/老师新消息 → DeepSeek 生成回复 → 发回去 |
| 分时段轮询 | 日间 06:30–22:30 每 6 秒，夜间每 300 秒；来消息后 2 分钟内自动提速到 3 秒 |
| 联网搜索 | 模型可调用 DeepSeek 官方 `search` / `fetch` 工具查实时信息 |
| 发图片 | `#图 关键词` → 三级图源（Tavily → B站图文 → Bing）→ 5 张并行审查打分 → 上传 → 图片留言 |
| 放歌 | `#放歌 歌名 [秒数]` → B站 搜歌 → ffmpeg 转 mp3 → 语音留言；优先 UP 主、6 分钟上限 |
| 图片审查 | 相关 / 清晰 / 大字封面 / **安全底线**（裸露·内衣·泳装·透视·走光·性暗示；床·浴室·卧室场景）；不合格换图，全不合格发文字 |
| 多关键词搜图 | 模型可一次给 1~3 个关键词，程序自己挨个试，减少往返 |
| 会话存档 | `#保存#名字` / `#加载#名字` / `#删除#名字` / `#寻找#all` |
| 长记忆 | 上下文不设上限，超过 30 轮自动压缩成摘要，保留最近 20 轮原文 |
| 多人隔离 | `--profile 名字` 让多个账号共用一台电脑，数据完全隔离 |
| 一键安装 | `SeewoSetup.exe` 三步装完：选目录 → 填配置 → 自动自启、建桌面快捷方式、清安装包 |
| 稳定运行 | 看门狗自动拉起、日志轮转、配置热加载、断网/超时全部捕获不退出 |
| 学生端工具 | 附赠 `SeewoStudentSender.exe`：以学生身份收发消息、发图、实时监听 |

## 快速开始

### 方式一：一键安装向导（推荐）

1. 下载 Release 里的 `SeewoAutoReply-*.zip`
2. 解压到**本地磁盘**（不要放网盘同步目录、不要放共享盘）
3. 双击 **`SeewoSetup.exe`**，跟着向导走三步：

   | 步骤 | 做什么 |
   |---|---|
   | 1/3 | 选安装目录（默认 `D:\SeewoAutoReply`，没有 D 盘自动用 `C:\`） |
   | 2/3 | 填配置：粘 cURL 自动解析 cookie + 四个 uid，填 DeepSeek Key，可当场「测试连接」 |
   | 3/3 | 点「开始安装」：复制文件 → 写开机自启 → 建桌面快捷方式 → 启动 → 向导自动退出 |

   装完桌面会多一个 `SeewoAutoReply` 快捷方式；安装包文件默认会被清理，只保留安装目录那一份。

### 方式一·旧：批处理部署

不想用向导的话，也可以直接双击 `deploy.bat`（效果一样，只是要自己填配置）。

### 方式二：从源码运行

```bat
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python seewo_autoreply.py --doctor
.venv\Scripts\python seewo_autoreply.py
```

要求 Python 3.9+（推荐 3.11/3.12）。依赖只有 `requests` 和 `truststore`。

## 配置

**推荐用配置向导**：Release 版双击 `SeewoConfig.exe`，源码版运行 `python config_tool.py`。

最省事的方式：抓包工具里右键请求 →「复制为 cURL」→ 粘进向导第 0 栏 →「解析并填入」，
cookie 和四个 uid 一次到位；再填个 API Key，点「保存并检测」验证。

也可以手改 `config.json`。程序首次运行会自动生成该文件，但**必须填四项**才能工作：

| 字段 | 从哪来 |
|---|---|
| `cookie` | 抓包得到的小程序登录态（含 `x-auth-token`） |
| `school_uid` | 抓包里 `x-auth-schoolUid` 或请求参数里的 `schoolUid` |
| `class_uid` | 读取留言请求里的 `classUid` |
| `parent_uid` / `child_uid` | 读取留言请求里的 `parentUid` / `childUid` |
| `deepseek_api_key` | <https://platform.deepseek.com> 申请 |

详细步骤见 [docs/配置与抓包.md](docs/配置与抓包.md)。

改配置有三种方式：

```bat
SeewoAutoReply.exe --set-cookie          :: 复制好新 cookie 后运行，自动写入并验证
SeewoAutoReply.exe --set-key sk-xxxx     :: 换 API Key
SeewoAutoReply.exe --set school_uid=xxx  :: 改任意字段
```

保存后**一个轮询周期内自动热加载**，不用重启。

## 指令

在家长端或学生端发送以 `#` 开头的消息即可：

| 指令 | 作用 |
|---|---|
| `#清空` | 清空当前对话上下文（不动存档；`#clear` 也能用） |
| `#图 关键词` | 搜一张图发过来（`#图片` / `#找图` 同义） |
| `#猫娘` / `#普通` / `#切换` | 切换人设提示词 |
| `#保存#名字` | 把当前对话存档 |
| `#加载#名字` | 载入存档（当前对话自动备份成"临时对话N"） |
| `#删除#名字` / `#删除#all` | 删除单个 / 全部存档 |
| `#寻找#all` / `#寻找#名字` | 列出存档 / 查单个（`#search` 也能用） |

完整说明见 [docs/指令.md](docs/指令.md)。

## 命令行

```bat
SeewoAutoReply.exe                  :: 正常常驻运行
SeewoAutoReply.exe --watchdog       :: 带看门狗（推荐，deploy.bat 就是用它）
SeewoAutoReply.exe --stop           :: 停止当前账号
SeewoAutoReply.exe --doctor         :: 环境自检
SeewoAutoReply.exe --dump           :: 拉一次留言看结构
SeewoAutoReply.exe --show-context   :: 查看当前上下文与摘要
SeewoAutoReply.exe --watch          :: 实时显示留言（只读，不回复）
SeewoAutoReply.exe --profile name   :: 指定账号（多人隔离）
SeewoAutoReply.exe --allow-multi    :: 允许多开（一般不要用）
```

## 项目结构

```
seewo_autoreply.py     主程序（单文件，含轮询/发送/AI/上下文/存档/图片）
setup_wizard.py        一键安装向导（选目录 / 填配置 / 装完自启 + 桌面快捷方式 + 清安装包）
config_tool.py         配置向导（图形界面，填 cookie / Key / uid，带连通性检测）
student_sender.py      学生端收发工具
selftest_offline.py    离线自测（150+ 用例，不需要网络和账号）
config.example.json    配置模板（已脱敏）
deploy.bat             部署并后台启动（看门狗模式）
stop.bat               停止
强关.bat               兜底强杀
学生端发消息.bat / 学生端监听.bat
docs/                  配置抓包、指令说明
```

## 常见问题

**日志一直报 `40105 请求未授权`**
登录态失效了。重新抓一次 cookie，用 `--set-cookie` 写入即可，不用重启。

**提示"已有实例在运行"**
程序是单实例的。要停先 `stop.bat`，或者确认旧电脑已经关掉。

**桌面上有代理软件（Clash/Reqable 等）连不上**
把 `config.json` 里的 `"use_system_proxy"` 改成 `false`。

**关掉控制台窗口，程序还在跑**
窗口只是日志显示器，真正的进程在后台。要停请用 `stop.bat` 或 `强关.bat`。

**杀毒软件报毒**
PyInstaller 打包的无窗口 exe 常被误报，加入信任即可。

**能发中文但收到的是乱码**
基本是抓包/复制时的编码问题，重新抓一次并确认 cookie 是原样粘贴。

## 隐私与免责声明

- 程序只在你本机运行，消息经由 DeepSeek API 生成；`config.json` 里保存着**账号登录态和 API Key**，
  等同于密码，请勿提交、截图或分享。
- 项目依赖的是学校未公开的接口，**可能随时失效或变更**，作者不保证长期可用。
- 请仅用于**你自己或已获授权的账号**，不要用于骚扰、刷屏、冒充他人或任何违反校规、法律的行为。
- 使用本项目的全部后果由使用者自行承担。

## License

[MIT](LICENSE)

