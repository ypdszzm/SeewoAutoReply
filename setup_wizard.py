# -*- coding: utf-8 -*-
"""
SeewoAutoReply 安装向导（一个 exe 搞定：安装 → 配置 → 启动 → 自动退出）

流程：
  第 1 步  选择安装位置（默认 D:\\SeewoAutoReply，没有 D 盘用 C:\\SeewoAutoReply）
  第 2 步  填配置（粘贴 cURL 自动解析 cookie + 四个 uid，再填 API Key），可当场测试
  第 3 步  点「安装并启动」→ 复制文件 → 写开机自启 → 拉起 SeewoAutoReply 看门狗
           → 向导自动退出，之后由 SeewoAutoReply 与看门狗接管

隐藏参数（自测用）：
    SeewoSetup.exe --target 目录 --dry-run
"""
from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NEW_CONSOLE = 0x00000010

EXE_NAME = "SeewoAutoReply.exe"
# 这些是用户数据：覆盖安装时一律保留，不拿包里的覆盖
KEEP_ON_UPGRADE = ["sessions.json", "state.json", "run.log", "config.json", "worker.pid", "watchdog.pid"]

COPY_FILES = [
    EXE_NAME, "SeewoConfig.exe", "SeewoStudentSender.exe", "config.json",
    "Setsuna-Chinese.md", "deploy.bat", "stop.bat", "强关.bat", "更新cookie.bat",
    "学生端发消息.bat", "学生端监听.bat", "添加账号.bat", "说明.txt",
    "ffmpeg.exe", "B站登录.exe", "B站登录.bat",
]


PAYLOAD_MAGIC = b"SEEWOPAY"
PAYLOAD_TAIL = 24          # magic(8) + offset(8) + length(8)


def read_embedded_payload() -> bytes | None:
    """从自己的 exe 尾部读出 payload.zip（没有就返回 None）。"""
    if not getattr(sys, "frozen", False):
        return None
    try:
        exe = Path(sys.executable)
        total = exe.stat().st_size
        if total <= PAYLOAD_TAIL:
            return None
        with exe.open("rb") as f:
            f.seek(total - PAYLOAD_TAIL)
            tail = f.read(PAYLOAD_TAIL)
            if not tail.startswith(PAYLOAD_MAGIC):
                return None
            offset = int.from_bytes(tail[8:16], "big")
            length = int.from_bytes(tail[16:24], "big")
            if length <= 0 or offset <= 0 or offset + length > total - PAYLOAD_TAIL:
                return None
            f.seek(offset)
            return f.read(length)
    except Exception:
        return None


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def default_target() -> Path:
    return Path("D:/SeewoAutoReply") if Path("D:/").exists() else Path("C:/SeewoAutoReply")


class Wizard:
    def __init__(self, root: tk.Tk, target: Path, dry_run: bool = False) -> None:
        self.root = root
        self.src = app_dir()
        self.target = target
        self.dry_run = dry_run
        self.q: "queue.Queue[tuple[str, str]]" = queue.Queue()
        self.cfg: dict = {}
        self._payload_dir: Path | None = None
        self._cookie_value = ""
        self.step = 0

        root.title("SeewoAutoReply 安装向导")
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        win_w = max(600, min(780, sw - 40))
        win_h = max(460, min(660, sh - 90))
        root.geometry(f"{win_w}x{win_h}")
        root.minsize(min(600, win_w), min(440, win_h))

        # 顶部标题
        head = ttk.Frame(root, padding=(18, 14, 18, 6))
        head.pack(fill="x")
        ttk.Label(head, text="SeewoAutoReply", font=("Microsoft YaHei UI", 20, "bold")).pack(anchor="w")
        self.lbl_sub = ttk.Label(head, text="安装向导 · 三步完成", foreground="#555")
        self.lbl_sub.pack(anchor="w")

        # 步骤指示
        self.lbl_step = ttk.Label(root, text="第 1 步 / 共 3 步：选择安装位置",
                                  font=("Microsoft YaHei UI", 11, "bold"), padding=(18, 8))
        self.lbl_step.pack(fill="x")

        # 底部按钮区先占位，保证任何窗口高度下都能看到「下一步」
        self._foot_holder = ttk.Frame(root)
        self._foot_holder.pack(side="bottom", fill="x")

        # 内容区放进可滚动 Canvas，小屏也能滑到底
        _wrap = ttk.Frame(root)
        _wrap.pack(fill="both", expand=True)
        self._canvas = tk.Canvas(_wrap, highlightthickness=0, borderwidth=0)
        _vsb = ttk.Scrollbar(_wrap, orient="vertical", command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=_vsb.set)
        _vsb.pack(side="right", fill="y")
        self._canvas.pack(side="left", fill="both", expand=True)

        self.body = ttk.Frame(self._canvas, padding=(18, 4, 18, 8))
        self._body_id = self._canvas.create_window((0, 0), window=self.body, anchor="nw")

        def _sync(_e=None) -> None:
            self._canvas.configure(scrollregion=self._canvas.bbox("all"))
            try:
                self._canvas.itemconfigure(self._body_id, width=self._canvas.winfo_width())
            except Exception:
                pass

        self.body.bind("<Configure>", _sync)
        self._canvas.bind("<Configure>", _sync)

        def _wheel(event) -> None:
            try:
                self._canvas.yview_scroll(int(-event.delta / 120), "units")
            except Exception:
                pass

        self._canvas.bind_all("<MouseWheel>", _wheel)

        self.frames = {}
        for name, builder in (("dir", self.build_dir), ("cfg", self.build_cfg), ("done", self.build_done)):
            f = ttk.Frame(self.body)
            self.frames[name] = f
            builder(f)

        # 底部按钮
        foot = ttk.Frame(self._foot_holder, padding=(18, 6, 18, 14))
        foot.pack(fill="x")
        self.btn_back = ttk.Button(foot, text="上一步", command=self.go_back)
        self.btn_next = ttk.Button(foot, text="下一步", command=self.go_next)
        self.btn_cancel = ttk.Button(foot, text="退出", command=self.root.destroy)
        self.btn_cancel.pack(side="left")
        self.btn_next.pack(side="right", ipadx=20, ipady=4)
        self.btn_back.pack(side="right", padx=8, ipady=4)

        self.show_step(0)
        self.root.after(200, self.pump)

    # ---------------- 第 1 步 ----------------
    def build_dir(self, f: ttk.Frame) -> None:
        ttk.Label(f, text="程序会安装到这里，并在这里保存配置、日志和会话存档。").pack(anchor="w", pady=(4, 10))
        row = ttk.Frame(f)
        row.pack(fill="x")
        self.var_dir = tk.StringVar(value=str(self.target))
        ent = ttk.Entry(row, textvariable=self.var_dir, font=("Consolas", 10))
        ent.pack(side="left", fill="x", expand=True, ipady=4)
        ttk.Button(row, text="浏览…", command=self.pick_dir).pack(side="left", padx=8)

        box = ttk.LabelFrame(f, text="说明", padding=10)
        box.pack(fill="x", pady=14)
        for line in (
            "· 有 D 盘（数据盘）就装 D，没有就装 C；建议 40G 系统盘 + 2G 数据盘那种配置。",
            "· 装好后会自动写开机自启，重启电脑也会自己起来。",
            "· 配置、日志、存档都在这个目录里，删掉目录等于卸载。",
        ):
            ttk.Label(box, text=line).pack(anchor="w", pady=2)

        self.lbl_src = ttk.Label(f, text=f"安装包位置：{self.src}", foreground="#777")
        self.lbl_src.pack(anchor="w", pady=(6, 0))
        # 单文件包：安装文件就在 exe 自己肚子里，这种情况也算正常
        has_local = (self.src / EXE_NAME).exists()
        embedded = False
        if not has_local:
            try:
                embedded = read_embedded_payload() is not None
            except Exception:
                embedded = False
        if embedded:
            ttk.Label(f, text="[✓] 安装文件已内置在本程序里，点「下一步」即可",
                      foreground="#080").pack(anchor="w", pady=(6, 0))
        elif not has_local:
            ttk.Label(f, text=f"[!] 当前目录找不到 {EXE_NAME}，安装包可能不完整",
                      foreground="#b00").pack(anchor="w", pady=(6, 0))

    def pick_dir(self) -> None:
        d = filedialog.askdirectory(title="选择安装目录", initialdir=str(self.target.parent))
        if d:
            self.var_dir.set(str(Path(d) / "SeewoAutoReply") if Path(d).name.lower() != "seewoautoreply"
                             else d)

    # ---------------- 第 2 步 ----------------
    def build_cfg(self, f: ttk.Frame) -> None:
        ttk.Label(f, text="① 粘贴抓包得到的 cURL（推荐，自动解析 cookie 和四个 uid）").pack(anchor="w")
        self.txt_curl = tk.Text(f, height=3, font=("Consolas", 9), wrap="char")
        self.txt_curl.pack(fill="x", pady=(4, 4))
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Button(bar, text="解析并填入", command=self.parse_curl).pack(side="left")
        ttk.Label(bar, text="  Reqable / Fiddler → 右键请求 → 复制为 cURL", foreground="#777").pack(side="left")

        ttk.Label(f, text="② 账号信息").pack(anchor="w")
        grid = ttk.Frame(f)
        grid.pack(fill="x", pady=(4, 8))
        self.ents: dict[str, ttk.Entry] = {}
        rows = [("school_uid", "学校 uid"), ("class_uid", "班级 uid"),
                ("parent_uid", "家长 uid"), ("child_uid", "孩子 uid")]
        for i, (key, label) in enumerate(rows):
            ttk.Label(grid, text=label, width=10).grid(row=i // 2, column=(i % 2) * 2, sticky="w", pady=3)
            e = ttk.Entry(grid, font=("Consolas", 9))
            e.grid(row=i // 2, column=(i % 2) * 2 + 1, sticky="we", padx=(0, 14), pady=3)
            self.ents[key] = e
        grid.columnconfigure(1, weight=1)
        grid.columnconfigure(3, weight=1)

        ttk.Label(f, text="账号 cookie（解析后自动填入，不用手改）").pack(anchor="w")
        self.var_cookie = tk.StringVar(value="")
        self.lbl_cookie = ttk.Label(f, text="（还没填入）", foreground="#777", wraplength=700)
        self.lbl_cookie.pack(anchor="w", pady=(2, 8))

        ttk.Label(f, text="③ DeepSeek API Key（必填）").pack(anchor="w")
        row2 = ttk.Frame(f)
        row2.pack(fill="x", pady=(4, 8))
        self.var_key = tk.StringVar(value="")
        self.ent_key = ttk.Entry(row2, textvariable=self.var_key, show="*", font=("Consolas", 9))
        self.ent_key.pack(side="left", fill="x", expand=True, ipady=3)
        self.var_show = tk.BooleanVar(value=False)
        ttk.Checkbutton(row2, text="显示", variable=self.var_show,
                        command=self.toggle_key).pack(side="left", padx=6)

        row3 = ttk.Frame(f)
        row3.pack(fill="x", pady=(0, 8))
        ttk.Label(row3, text="模型").pack(side="left")
        self.var_model = tk.StringVar(value="deepseek-flash")
        ttk.Combobox(row3, textvariable=self.var_model, width=18, state="readonly",
                     values=["deepseek-flash", "deepseek-v4-pro"]).pack(side="left", padx=(6, 18))
        ttk.Label(row3, text="思考强度").pack(side="left")
        self.var_thinking = tk.StringVar(value="medium")
        ttk.Combobox(row3, textvariable=self.var_thinking, width=10, state="readonly",
                     values=["off", "low", "medium", "high", "max"]).pack(side="left", padx=6)

        ttk.Label(f, text="④ Tavily API Key（可选，填了才启用图文兜底搜索）").pack(anchor="w")
        row3b = ttk.Frame(f)
        row3b.pack(fill="x", pady=(4, 8))
        self.var_tavily = tk.StringVar(value="")
        self.ent_tavily = ttk.Entry(row3b, textvariable=self.var_tavily, show="*",
                                    font=("Consolas", 9))
        self.ent_tavily.pack(side="left", fill="x", expand=True, ipady=3)
        self.var_show_tavily = tk.BooleanVar(value=False)
        ttk.Checkbutton(row3b, text="显示", variable=self.var_show_tavily,
                        command=self.toggle_tavily).pack(side="left", padx=6)

        row4 = ttk.Frame(f)
        row4.pack(fill="x")
        ttk.Button(row4, text="测试连接", command=self.test_config).pack(side="left")
        ttk.Label(row4, text="  （检查 cookie、留言接口、DeepSeek、本机时间）", foreground="#777").pack(side="left")

        self.txt_log = tk.Text(f, height=7, font=("Consolas", 9), wrap="word")
        self.txt_log.pack(fill="both", expand=True, pady=(8, 0))
        self.txt_log.configure(state="disabled")

    def load_existing_config(self) -> None:
        """包里或目标目录有 config.json 就直接回填，省得重填。"""
        import config_tool as C
        self._cfg_loaded = True
        for base in (Path(self.var_dir.get()), self.src):
            cfg_file = base / "config.json"
            if not cfg_file.exists():
                continue
            try:
                cfg = C.load_cfg(base)
            except Exception:
                continue
            self.apply_cfg(cfg, cfg_file)
            return
        self.lbl_cookie.configure(text="（这个包里没有 config.json，需要手填）", foreground="#777")

    def apply_cfg(self, cfg: dict, path: Path) -> None:
        self._cookie_value = str(cfg.get("cookie") or "")
        if self._cookie_value:
            self.lbl_cookie.configure(
                text=f"已从 {path} 读取（{len(self._cookie_value)} 字符）", foreground="#080")
        else:
            self.lbl_cookie.configure(text="（配置里没有 cookie）", foreground="#777")
        for k, e in self.ents.items():
            e.delete(0, "end")
            v = str(cfg.get(k) or "")
            if v:
                e.insert(0, v)
        key = str(cfg.get("deepseek_api_key") or "")
        if key.startswith("sk-") and "x" not in key.lower():
            self.var_key.set(key)
        self.var_tavily.set(str(cfg.get("tavily_api_key") or ""))
        self.var_model.set(str(cfg.get("model") or "deepseek-flash"))
        self.var_thinking.set(str(cfg.get("thinking") or "medium"))
        self.log(f"已读取现有配置：{path}")

    def toggle_key(self) -> None:
        self.ent_key.configure(show="" if self.var_show.get() else "*")

    def toggle_tavily(self) -> None:
        self.ent_tavily.configure(show="" if self.var_show_tavily.get() else "*")

    def parse_curl(self) -> None:
        text = self.txt_curl.get("1.0", "end").strip()
        if not text:
            messagebox.showinfo("提示", "先把 cURL 粘到上面的框里")
            return
        try:
            import config_tool as C
            got = C.parse_curl(text)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("解析失败", str(e))
            return
        filled = []
        if got.get("cookie"):
            self._cookie_value = got["cookie"]
            self.lbl_cookie.configure(text=f"已填入 cookie（{len(got['cookie'])} 字符）", foreground="#080")
            filled.append("cookie")
        for k in ("school_uid", "class_uid", "parent_uid", "child_uid"):
            if got.get(k):
                self.ents[k].delete(0, "end")
                self.ents[k].insert(0, got[k])
                filled.append(k)
        missing = [k for k in ("cookie", "school_uid", "class_uid", "parent_uid", "child_uid")
                   if k not in filled]
        if missing:
            messagebox.showwarning("解析不完整", "没解析到：" + "、".join(missing)
                                   + "\n\n换一条请求试试（「读取留言」或「发送留言」那两条）")
        else:
            self.log("解析完成，五个信息都齐了")

    def collect_cfg(self, base: Path) -> dict:
        import config_tool as C
        cfg = C.load_cfg(base)
        cookie = self._cookie_value
        cfg["cookie"] = cookie or str(cfg.get("cookie") or "")
        cfg["deepseek_api_key"] = self.var_key.get().strip() or str(cfg.get("deepseek_api_key") or "")
        cfg["model"] = self.var_model.get()
        cfg["thinking"] = self.var_thinking.get()
        for k, e in self.ents.items():
            v = e.get().strip()
            if v:
                cfg[k] = v
        tavily = self.var_tavily.get().strip()
        if tavily:
            cfg["tavily_api_key"] = tavily
        return cfg

    def test_config(self) -> None:
        import config_tool as C
        base = Path(self.var_dir.get())
        base.mkdir(parents=True, exist_ok=True)
        cfg = self.collect_cfg(base)
        self.log("开始测试（几秒钟）…")

        def work() -> None:
            try:
                for line in C.run_check(cfg, base):
                    self.q.put(("log", line))
            except Exception as e:  # noqa: BLE001
                self.q.put(("log", f"测试出错：{e}"))
            self.q.put(("log", "—— 测试结束 ——"))

        threading.Thread(target=work, daemon=True).start()

    # ---------------- 第 3 步 ----------------
    def build_done(self, f: ttk.Frame) -> None:
        ttk.Label(f, text="准备就绪", font=("Microsoft YaHei UI", 14, "bold")).pack(anchor="w", pady=(6, 8))
        self.lbl_summary = ttk.Label(f, text="", justify="left")
        self.lbl_summary.pack(anchor="w")
        self.var_cleanup = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="安装完成后删除安装包文件（只保留安装目录那一份）",
                        variable=self.var_cleanup).pack(anchor="w", pady=(0, 8))

        box = ttk.LabelFrame(f, text="点「开始安装」之后", padding=10)
        box.pack(fill="x", pady=14)
        for line in (
            "1. 把程序复制到安装目录",
            "2. 写入开机自启（重启也会自己起来）",
            "3. 启动 SeewoAutoReply 看门狗",
            "4. 本向导自动退出，之后由 SeewoAutoReply 接管",
        ):
            ttk.Label(box, text=line).pack(anchor="w", pady=2)
        self.txt_out = tk.Text(f, height=9, font=("Consolas", 9), wrap="word")
        self.txt_out.pack(fill="both", expand=True, pady=(4, 0))
        self.txt_out.configure(state="disabled")

    # ---------------- 步骤控制 ----------------
    def show_step(self, idx: int) -> None:
        self.step = idx
        for f in self.frames.values():
            f.pack_forget()
        name = ("dir", "cfg", "done")[idx]
        self.frames[name].pack(fill="both", expand=True)
        titles = ("第 1 步 / 共 3 步：选择安装位置",
                  "第 2 步 / 共 3 步：填写配置",
                  "第 3 步 / 共 3 步：安装并启动")
        self.lbl_step.configure(text=titles[idx])
        try:
            self._canvas.yview_moveto(0)
        except Exception:
            pass
        self.btn_back.configure(state="normal" if idx > 0 else "disabled")
        self.btn_next.configure(text=("下一步", "下一步", "开始安装")[idx])
        if idx == 1 and not getattr(self, "_cfg_loaded", False):
            self.load_existing_config()
        if idx == 2:
            self.refresh_summary()

    def refresh_summary(self) -> None:
        base = Path(self.var_dir.get())
        cookie_len = len(self._cookie_value)
        key = self.var_key.get().strip()
        lines = [
            f"安装位置：{base}",
            f"cookie：{'已填入（%d 字符）' % cookie_len if cookie_len else '（未填入，配置里可能已有）'}",
            f"API Key：{'已填入' if key else '（未填入，配置里可能已有）'}",
            f"模型：{self.var_model.get()}　思考强度：{self.var_thinking.get()}",
            f"Tavily：{'已填入' if self.var_tavily.get().strip() else '（未填，不启用兜底）'}",
        ]
        for k, label in (("school_uid", "学校 uid"), ("class_uid", "班级 uid"),
                         ("parent_uid", "家长 uid"), ("child_uid", "孩子 uid")):
            v = self.ents[k].get().strip()
            lines.append(f"{label}：{v[:8] + '…' if v else '（空）'}")
        self.lbl_summary.configure(text="\n".join(lines))

    def go_back(self) -> None:
        if self.step > 0:
            self.show_step(self.step - 1)

    def go_next(self) -> None:
        if self.step == 0:
            self.target = Path(self.var_dir.get().strip())
            try:
                self.target.mkdir(parents=True, exist_ok=True)
                test = self.target / ".w"
                test.write_text("ok", encoding="utf-8")
                test.unlink()
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("目录不可写", f"{self.target}\n{e}\n换个目录试试。")
                return
            self.show_step(1)
            return
        if self.step == 1:
            import config_tool as C
            base = Path(self.var_dir.get())
            cfg = self.collect_cfg(base)
            if "x-auth-token" not in str(cfg.get("cookie") or ""):
                if not messagebox.askyesno("cookie 看起来不完整", "配置里没找到 x-auth-token，仍然继续吗？"):
                    return
            if not str(cfg.get("deepseek_api_key") or "").strip():
                if not messagebox.askyesno("缺少 API Key", "还没填 DeepSeek API Key，继续吗？"):
                    return
            try:
                C.save_cfg(cfg, base)
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("保存配置失败", str(e))
                return
            self.cfg = cfg
            self.show_step(2)
            return
        self.install()

    # ---------------- 安装 ----------------
    def install(self) -> None:
        self._target_for_install = Path(self.var_dir.get())   # 主线程取值
        self.btn_next.configure(state="disabled")
        self.btn_back.configure(state="disabled")
        threading.Thread(target=self._install_worker, daemon=True).start()

    def ensure_source(self) -> bool:
        """如果安装包是“单文件自解压”形式，先把 payload 解到临时目录。"""
        if (self.src / EXE_NAME).exists():
            return True
        data = read_embedded_payload()
        if not data:
            return False
        import tempfile
        import zipfile
        tmp = Path(tempfile.mkdtemp(prefix="seewo_setup_"))
        try:
            zp = tmp / "payload.zip"
            zp.write_bytes(data)
            with zipfile.ZipFile(zp) as z:
                z.extractall(tmp)
            zp.unlink(missing_ok=True)
        except Exception as e:      # noqa: BLE001
            self.q.put(("out", f"[!] 解包安装文件失败：{e}"))
            return False
        self._payload_dir = tmp
        self.src = tmp
        return True

    def _install_worker(self) -> None:
        ok = False
        try:
            if not self.ensure_source():
                self.q.put(("out", "[!] 找不到要安装的文件（安装包可能不完整）"))
                self.q.put(("done", "0"))
                return
            base = getattr(self, "_target_for_install", self.target)
            existed = base.exists() and any(base.iterdir()) if base.exists() else False
            base.mkdir(parents=True, exist_ok=True)

            # 覆盖安装：先备份旧存档，再跳过所有用户数据
            if existed:
                stamps = time.strftime("%Y%m%d")
                for name in ("sessions.json", "state.json"):
                    src_old = base / name
                    if src_old.exists():
                        try:
                            bak = base / f"{src_old.stem}_backup_{stamps}.json"
                            shutil.copy2(src_old, bak)
                            self.q.put(("out", f"　　　已备份旧 {name} → {bak.name}"))
                        except Exception:
                            pass
                self.q.put(("out", "[!] 检测到已有安装：存档、配置、日志都会保留，只更新程序文件"))

            copied = 0
            kept = []
            names = list(COPY_FILES)
            if getattr(sys, "frozen", False):
                names.append(Path(sys.executable).name)
            for name in names:
                s = self.src / name
                dst = base / name
                if not s.exists() or s.resolve() == dst.resolve():
                    continue
                if existed and name in KEEP_ON_UPGRADE and dst.exists():
                    kept.append(name)
                    continue
                shutil.copy2(s, dst)
                copied += 1
            if kept:
                self.q.put(("out", f"[1/4] 保留 {len(kept)} 个数据文件：{', '.join(kept)}"))
            self.q.put(("out", f"[1/4] 复制 {copied} 个程序文件 → {base}"))

            exe = base / EXE_NAME
            if not exe.exists():
                self.q.put(("out", f"[!] 安装目录里没有 {EXE_NAME}"))
                return

            if self.dry_run:
                self.q.put(("out", "[dry-run] 跳过自启与启动"))
                ok = True
                return

            self._run([str(exe), "--stop"], base, 60)
            self.q.put(("out", "[2/4] 已停止旧进程"))

            rc, out = self._run([str(exe), "--install-autostart"], base, 60)
            self.q.put(("out", f"[3/4] 写开机自启：{'成功' if rc == 0 else '失败'} {out.strip()[:120]}"))
            if self._make_shortcut(base):
                self.q.put(("out", "　　　已在桌面创建快捷方式：SeewoAutoReply"))

            # 给它一个自己的控制台窗口：日志实时可见，关掉窗口才会停
            flags = CREATE_NEW_CONSOLE
            subprocess.Popen([str(exe), "--watchdog"], cwd=str(base), creationflags=flags)
            self.q.put(("out", "[4/4] 已启动 SeewoAutoReply（看门狗）"))
            ok = True
        except Exception as e:  # noqa: BLE001
            self.q.put(("out", f"[!] 安装失败：{e}"))
        finally:
            self.q.put(("done", "1" if ok else "0"))

    def _make_shortcut(self, base: Path) -> bool:
        """在桌面创建指向已安装主程序的快捷方式。"""
        if os.name != "nt":
            return False
        exe = base / EXE_NAME
        desktop = None
        try:
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders")
            desktop = Path(winreg.QueryValueEx(key, "Desktop")[0])
        except Exception:
            desktop = Path(os.path.expanduser("~")) / "Desktop"
        try:
            desktop.mkdir(parents=True, exist_ok=True)
            lnk = desktop / "SeewoAutoReply.lnk"
            ps = (
                "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
                "$s.TargetPath='%s';$s.WorkingDirectory='%s';"
                "$s.IconLocation='%s,0';$s.Description='希沃云班家校留言自动回复';$s.Save()"
                % (lnk, exe, base, exe)
            )
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                               capture_output=True, timeout=40,
                               creationflags=CREATE_NO_WINDOW)
            return lnk.exists() and r.returncode == 0
        except Exception:
            return False

    def _run(self, args: list[str], cwd: Path, timeout: int) -> tuple[int, str]:
        try:
            p = subprocess.run(args, cwd=str(cwd), capture_output=True, timeout=timeout,
                               creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
                               env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            return p.returncode, ((p.stdout or b"") + (p.stderr or b"")).decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            return 1, str(e)

    # ---------------- 队列 ----------------
    def log(self, text: str) -> None:
        self.q.put(("log", text))

    def pump(self) -> None:
        try:
            while True:
                kind, text = self.q.get_nowait()
                if kind == "log":
                    self._append(self.txt_log, text)
                elif kind == "out":
                    self._append(self.txt_out, text)
                elif kind == "done":
                    self._finish(text == "1")
        except queue.Empty:
            pass
        self.root.after(200, self.pump)

    def cleanup_payload_dir(self) -> None:
        """删掉解包用的临时目录。"""
        if not self._payload_dir:
            return
        try:
            shutil.rmtree(self._payload_dir, ignore_errors=True)
            self._append(self.txt_out, "已清理安装临时文件")
        except Exception:
            pass
        self._payload_dir = None

    def cleanup_source(self) -> None:
        """删掉安装包里的文件（已经复制到安装目录了），最后把自己也删掉。"""
        base = getattr(self, "_target_for_install", self.target)
        removed = 0
        names = list(COPY_FILES) + ["SeewoSetup.exe", "云电脑部署.bat"]
        for name in names:
            src = self.src / name
            dst = base / name
            if not src.exists():
                continue
            if name != "SeewoSetup.exe" and not dst.exists():
                continue          # 目标里没有，就别删源
            try:
                if name == "SeewoSetup.exe":
                    continue      # 自己最后用 cmd 删
                src.unlink()
                removed += 1
            except Exception:
                pass
        self._append(self.txt_out, f"已删除安装包内 {removed} 个文件")

        pack_dir = app_dir()          # 安装包所在目录（不是解包临时目录）
        exe = pack_dir / "SeewoSetup.exe"
        if exe.exists() and getattr(sys, "frozen", False):
            cfg = pack_dir / "config.json"
            parts = [f'ping -n 3 127.0.0.1 >nul',
                     f'del /f /q "{exe}"']
            if cfg.exists():
                parts.append(f'del /f /q "{cfg}"')
            parts.append(f'rmdir /q "{pack_dir}"')
            cmd = "cmd /c " + " & ".join(parts)
            try:
                subprocess.Popen(cmd, shell=True, creationflags=CREATE_NO_WINDOW)
                self._append(self.txt_out, "安装包（含 config.json）将在窗口关闭后自动删除")
            except Exception:
                pass

    def _append(self, widget: tk.Text, text: str) -> None:
        widget.configure(state="normal")
        widget.insert("end", text + "\n")
        widget.see("end")
        widget.configure(state="disabled")

    def _finish(self, ok: bool) -> None:
        if not ok:
            self.btn_next.configure(state="normal")
            self.btn_back.configure(state="normal")
            return
        if self.dry_run:
            self._append(self.txt_out, "（dry-run 完成，未启动）")
            self.btn_next.configure(state="normal")
            return
        try:
            if getattr(self, "var_cleanup", None) is not None and self.var_cleanup.get():
                self.cleanup_payload_dir()      # 先清临时解包目录
                self.cleanup_source()           # 再删安装包本身
        except Exception:
            pass
        self.btn_next.configure(text="完成并退出", state="normal",
                                command=self.root.destroy)
        self.btn_back.configure(state="disabled")
        self._append(self.txt_out, "\n安装完成。点「完成并退出」，之后由 SeewoAutoReply 接管。")
        self.root.after(1200, self.root.destroy)


def parse_args() -> tuple[Path, bool]:
    target, dry = None, False
    argv = sys.argv[1:]
    if "--target" in argv:
        i = argv.index("--target")
        if i + 1 < len(argv):
            target = Path(argv[i + 1])
    if "--dry-run" in argv:
        dry = True
    return (target or default_target()), dry


def main() -> int:
    target, dry = parse_args()
    root = tk.Tk()
    Wizard(root, target, dry)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
