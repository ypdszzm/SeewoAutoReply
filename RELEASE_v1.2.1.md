# v1.2.1

## 新增

- **一键安装向导 `SeewoSetup.exe`**（三步装完）
  - 第 1 步：选安装目录（默认 D:\SeewoAutoReply，无 D 盘自动 C:\）
  - 第 2 步：粘 cURL 自动解析 cookie + 四个 uid，填 API Key，可当场「测试连接」
  - 第 3 步：复制 → 写开机自启 → 建桌面快捷方式 → 启动 → 向导自动退出
  - 安装完成后可选「删除安装包文件」，避免装完留两份
- **自动读取已有配置**：安装包里或目标目录有 `config.json` 时，向导会直接回填，不用重填
- **桌面快捷方式**：装完自动创建，双击即可启动（已在运行时双击会变成监视窗口）
- **多账号**：`SeewoConfig.exe --profile 名字`，配置与数据隔离到 `profiles\名字\`

## 修复

- 程序退出时**还原控制台代码页**，不再把调用它的 .bat 中文输出变成方块乱码
- `强关.bat` / `stop.bat` / `deploy.bat` 在调用 exe 后补 `chcp 936`，双保险
- `send_image` 工具描述去掉「希沃班牌」字样，普通模式下模型不再自称「运行在希沃班牌上的助手」
- `SeewoConfig.exe --check` 在 GBK 控制台不再因 ✔/✘ 字符崩溃

## 变更

- 模型下拉改为实测可用的两个：`deepseek-flash`（V4.1 Flash）、`deepseek-v4-pro`（V4 Pro）
- 思考强度下拉：`off` / `low` / `medium` / `high` / `max`（`off` 自动翻译为 `thinking.type=disabled`）

## 升级方式

- 已在用旧版：删掉旧的安装目录 → 解压新包 → 双击 `SeewoSetup.exe`（会读到你原来的 `config.json`）
- 或直接覆盖 `SeewoAutoReply.exe` / `SeewoConfig.exe`，再双击 `deploy.bat`
