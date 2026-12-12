# -*- coding: utf-8 -*-
"""
SeewoAutoReply 配置向导（图形界面）

用途：不用手改 JSON，直接填 / 粘贴：
  · 小程序 cookie
  · DeepSeek API Key
  · schoolUid / classUid / parentUid / childUid
  · 模型、思考强度、是否走系统代理

保存后会写入同目录的 config.json，并可一键检测 cookie 与 Key 是否可用。

命令行：
    SeewoConfig.exe            打开图形界面
    SeewoConfig.exe --check    只做检测（不开窗口，输出到控制台）
"""
from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
import traceback
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

APP_DIR = (Path(sys.executable).resolve().parent
           if getattr(sys, "frozen", False) else Path(__file__).resolve().parent)
sys.path.insert(0, str(APP_DIR))

import seewo_autoreply as M  # noqa: E402


# --------------------------------------------------------------------------- #
# 纯逻辑（不依赖窗口，方便命令行测试）
# --------------------------------------------------------------------------- #
def config_path(base: Path | None = None) -> Path:
    return (base or APP_DIR) / "config.json"


def hide_own_console() -> None:
    """控制台打包时，GUI 模式把自带的黑窗口藏起来（避免多一个空窗口）。"""
    if os.name != "nt":
        return
    try:
        import ctypes
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)      # SW_HIDE
    except Exception:
        pass


def attach_parent_console() -> bool:
    """无控制台打包时，若从终端启动就附加到父控制台，让 print 有地方去。"""
    if os.name != "nt":
        return sys.stdout is not None
    try:
        import ctypes
        if not ctypes.windll.kernel32.AttachConsole(-1):
            return sys.stdout is not None
        sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)   # type: ignore[assignment]
        sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)   # type: ignore[assignment]
        return True
    except Exception:
        return sys.stdout is not None


PREVIEW_LABELS = {
    "": "默认账号（学校…84b1 · 孩子…6551）",
    "同学B": "同学B（学校…22a0 · 孩子…9c31）",
    "表妹": "表妹（未配置）",
}

_DEMO_COOKIE = (
    "x-auth-appCode=seewo-campus-mobile-miniprogram-app; "
    "connect.magick=s%3ADEMO-DEMO-DEMO-DEMO; "
    "x-auth-schoolUid=demo-school-84b1; x-org-uid=demo-school-84b1; "
    "x-auth-userType=parents; x-auth-token=demoToken0123456789abcdef-0190"
)


def preview_demo_cfg(name: str) -> dict:
    """预览模式的示例数据（不读磁盘，避免泄露真实 cookie）。"""
    cfg = M.blank_config()
    if name == "表妹":
        return cfg
    cfg.update({
        "cookie": _DEMO_COOKIE,
        "deepseek_api_key": "sk-demo-preview-key-not-real",
        "tavily_api_key": "" if name == "同学B" else "tvly-demo-preview",
        "school_uid": "dem0school84b1" if not name else "dem0school22a0",
        "class_uid": "dem0class0000ff",
        "parent_uid": "dem0parent6551",
        "child_uid": "dem0child6551" if not name else "dem0child9c31",
        "deepseek_model": "deepseek-flash",
        "deepseek_thinking": "medium",
        "song_prefer_author": True,
        "song_prefer_author_name": "VV音乐局/JLRS-LeoFM" if not name else "",
        "song_max_seconds": 360,
    })
    return cfg


PROFILES_ROOT = APP_DIR / "profiles"       # 与主程序 app_dir() 保持一致


def list_profiles() -> list[str]:
    """列出已存在的账号名（不含默认账号，默认用 "" 表示）。"""
    out: list[str] = []
    try:
        if not PROFILES_ROOT.exists():
            return out
        for d in sorted(PROFILES_ROOT.iterdir()):
            if not d.is_dir() or d.name.startswith("_"):
                continue
            if (d / "config.json").exists() or any(d.iterdir()):
                out.append(d.name)
    except Exception:
        pass
    return out


def account_label(name: str) -> str:
    """下拉框里显示的文案：默认 / 名字（学校·班级·孩子uid尾号 / 未配置）。"""
    base = APP_DIR if not name else PROFILES_ROOT / name
    title = "默认账号" if not name else name
    try:
        path = base / "config.json"
        if not path.exists():
            return f"{title}（未配置）"
        cfg = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return f"{title}（未配置）"
    cookie = str(cfg.get("cookie") or "").strip()
    child = str(cfg.get("child_uid") or "").strip()
    if not cookie or not child:
        return f"{title}（未配置）"
    tail = child[-4:] if len(child) >= 4 else child
    pieces = [f"孩子…{tail}"]
    school = str(cfg.get("school_uid") or "").strip()
    if school:
        pieces.insert(0, f"学校…{school[-4:]}")
    return f"{title}（{' · '.join(pieces)}）"


def load_cfg(base: Path | None = None) -> dict:
    path = config_path(base)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    cfg = M.blank_config()
    return cfg


def save_cfg(cfg: dict, base: Path | None = None) -> Path:
    path = config_path(base)
    M.save_json(path, cfg)
    return path


def apply_form(cfg: dict, form: dict) -> dict:
    """把界面上的值合并进配置（保留其它未展示字段）。"""
    out = dict(cfg)
    cookie = M.normalize_cookie(form.get("cookie") or "")
    out["cookie"] = cookie
    out["deepseek_api_key"] = str(form.get("api_key") or "").strip()
    for key in ("school_uid", "class_uid", "parent_uid", "child_uid"):
        out[key] = str(form.get(key) or "").strip()
    out["deepseek_model"] = str(form.get("model") or "deepseek-flash").strip()
    out["deepseek_thinking"] = str(form.get("thinking") or "medium").strip()
    out["use_system_proxy"] = bool(form.get("use_proxy"))
    out["bili_cookie"] = str(form.get("bili_cookie") or "").strip()
    out["song_prefer_author"] = bool(form.get("song_prefer"))
    out["song_prefer_author_name"] = str(form.get("song_author") or "").strip()
    out["song_cooldown_seconds"] = 0      # 默认不限制，需要时可手改 config.json
    try:
        out["song_max_seconds"] = max(0, int(str(form.get("song_max") or "360")))
    except ValueError:
        out["song_max_seconds"] = 360
    mode = str(form.get("agent_mode") or "full").strip().lower()
    out["agent_mode"] = mode if mode in ("off", "basic", "full") else "full"
    out["agent_shell_enabled"] = bool(form.get("agent_shell"))
    out["agent_file_enabled"] = bool(form.get("agent_file"))
    out["agent_gui_enabled"] = bool(form.get("agent_gui"))
    try:
        out["agent_shell_timeout"] = max(5, min(600, int(str(form.get("agent_timeout") or "60"))))
    except ValueError:
        out["agent_shell_timeout"] = 60
    out["tavily_api_key"] = str(form.get("tavily_key") or "").strip()
    return out


def check_cookie(cfg: dict, base: Path | None = None) -> tuple[bool, str]:
    base = base or APP_DIR
    if not str(cfg.get("cookie") or "").strip():
        return False, "cookie 是空的"
    try:
        logger = M.setup_logging(base, cfg)
        bot = M.SeewoBot(cfg, base, logger)
        messages, path = bot.fetch_messages()
        if not messages:
            return True, f"登录态有效，但当前没有留言（{path}）"
        parent, child = str(cfg.get("parent_uid") or ""), str(cfg.get("child_uid") or "")
        matched = any(m.get("sender_uid") in (parent, child)
                      or m.get("receiver_uid") in (parent, child)
                      for m in messages) if (parent or child) else False
        tip = "" if (not parent or matched) else "；⚠ uid 可能填错了（留言里没出现）"
        return True, f"登录态有效，拿到 {len(messages)} 条留言（{path}）{tip}"
    except Exception as e:      # noqa: BLE001
        return False, f"检测失败：{e}"


def check_key(cfg: dict) -> tuple[bool, str]:
    key = str(cfg.get("deepseek_api_key") or "").strip()
    if M.is_placeholder_key(key):
        return False, "API Key 没填或还是占位符"
    base = str(cfg.get("deepseek_base_url") or "https://api.deepseek.com").rstrip("/")
    return M._check_deepseek_key(  # noqa: SLF001
        key, base, True,
        str(cfg.get("deepseek_model") or "deepseek-flash"),
        "off")


def parse_curl(text: str) -> dict:
    """
    从「Copy as cURL」得到的请求里提取 cookie 和四个 uid。

    兼容 cmd 的 ^ 续行、bash 的 \\ 续行、单双引号、以及 --data-raw。
    返回 {"cookie": ..., "school_uid": ..., ...}，没解析到的字段不出现。
    """
    import re

    raw = str(text or "")
    raw = raw.replace("^\r\n", " ").replace("^\n", " ")
    raw = raw.replace("\\\r\n", " ").replace("\\\n", " ")
    raw = raw.replace("\r", " ").replace("\n", " ")
    raw = re.sub(r"\s+", " ", raw)

    out: dict = {}

    m = re.search(r"""-H\s+(['"])cookie:\s*(.*?)\1""", raw, re.I | re.S)
    if not m:      # 兼容把 cookie 单独写成 -b '...'
        m = re.search(r"""-b\s+(['"])(.*?)\1""", raw, re.I | re.S)
    if m:
        cookie = M.normalize_cookie(m.group(2))
        if cookie:
            out["cookie"] = cookie

    body = ""
    m = re.search(r"""(?:-d|--data-raw|--data-binary|--data)\s+(['"])(.*?)\1""",
                  raw, re.I | re.S)
    if m:
        body = m.group(2).replace('\\"', '"').replace("\\/", "/")

    uid_map = {"schoolUid": "school_uid", "classUid": "class_uid",
               "parentUid": "parent_uid", "childUid": "child_uid"}
    if body:
        try:
            data = json.loads(body)
            params = data.get("params") if isinstance(data, dict) else {}
            if isinstance(params, dict):
                for src, dst in uid_map.items():
                    if params.get(src):
                        out[dst] = str(params[src])
        except Exception:
            for src, dst in uid_map.items():
                m2 = re.search(rf'"{src}"\s*:\s*"([^"]+)"', body)
                if m2:
                    out[dst] = m2.group(1)

    cookie = out.get("cookie", "")
    if cookie and not out.get("school_uid"):
        m3 = re.search(r"x-auth-schoolUid=([^;]+)", cookie, re.I)
        if m3:
            out["school_uid"] = m3.group(1).strip()
    return out


def run_check(cfg: dict, base: Path | None = None) -> list[str]:
    lines = []
    ok1, msg1 = check_cookie(cfg, base)
    lines.append(("✔ " if ok1 else "✘ ") + "登录态：" + msg1)
    ok2, msg2 = check_key(cfg)
    lines.append(("✔ " if ok2 else "✘ ") + "DeepSeek：" + msg2)
    return lines


# --------------------------------------------------------------------------- #
# 图形界面
# --------------------------------------------------------------------------- #
class App:
    def __init__(self, root: tk.Tk, base: Path | None = None,
                 profile: str = "", preview: bool = False) -> None:
        self.root = root
        self.preview = preview
        self.profile = profile
        self.base = base or (APP_DIR if not profile else APP_DIR / "profiles" / profile)
        self.cfg = preview_demo_cfg(profile) if preview else load_cfg(self.base)
        self.ui_q: "queue.Queue[tuple[str, str]]" = queue.Queue()

        root.title("SeewoAutoReply 配置向导"
                   + ("" if not self.profile else f" · {self.profile}")
                   + ("  [界面预览]" if preview else ""))
        root.geometry("780x700")
        root.minsize(620, 460)

        pad = {"padx": 10, "pady": 4}

        # ---------------- 账号栏 ----------------
        bar = ttk.Frame(root, padding=(10, 8, 10, 2))
        bar.pack(fill="x")
        ttk.Label(bar, text="账号", font=("Microsoft YaHei UI", 10, "bold")).pack(side="left")
        self.var_account = tk.StringVar()
        self.cmb_account = ttk.Combobox(bar, textvariable=self.var_account,
                                        state="readonly", width=42)
        self.cmb_account.pack(side="left", padx=(6, 6))
        self.cmb_account.bind("<<ComboboxSelected>>", self.on_account_changed)
        ttk.Button(bar, text="+ 新建", width=8,
                   command=self.create_account).pack(side="left")
        ttk.Button(bar, text="删除", width=6,
                   command=self.delete_account).pack(side="left", padx=(4, 0))
        self.lbl_account_hint = ttk.Label(bar, text="", foreground="#666")
        self.lbl_account_hint.pack(side="left", padx=(10, 0))
        ttk.Separator(root, orient="horizontal").pack(fill="x", padx=10, pady=(6, 0))
        self.refresh_account_list()

        # 内容区放进可滚动容器：窗口小的时候也能滑到底部设置
        _wrap = ttk.Frame(root)
        _wrap.pack(fill="both", expand=True)
        _canvas = tk.Canvas(_wrap, highlightthickness=0, borderwidth=0)
        _vsb = ttk.Scrollbar(_wrap, orient="vertical", command=_canvas.yview)
        _canvas.configure(yscrollcommand=_vsb.set)
        _vsb.pack(side="right", fill="y")
        _canvas.pack(side="left", fill="both", expand=True)

        main = ttk.Frame(_canvas, padding=10)
        _main_id = _canvas.create_window((0, 0), window=main, anchor="nw")

        self._scroll_canvas = _canvas
        self._scroll_main = main

        def _sync_scroll(_event=None) -> None:
            _canvas.configure(scrollregion=_canvas.bbox("all"))
            try:
                _canvas.itemconfigure(_main_id, width=_canvas.winfo_width())
            except Exception:
                pass

        main.bind("<Configure>", _sync_scroll)
        _canvas.bind("<Configure>", _sync_scroll)

        def _on_wheel(event) -> None:
            try:
                _canvas.yview_scroll(int(-event.delta / 120), "units")
            except Exception:
                pass

        _canvas.bind_all("<MouseWheel>", _on_wheel)

        # ---- 快速填写 ----
        f0 = ttk.LabelFrame(main, text=" 0. 快速填写（推荐）：粘贴抓包得到的 cURL ")
        f0.pack(fill="x", **pad)
        ttk.Label(
            f0,
            text="Reqable / Fiddler 里右键请求 →「复制为 cURL」→ 粘到下面 → 点解析。"
                 "建议贴「发送留言 POST_KIDNOTE」那条（四个 uid 最全）",
            foreground="#666",
        ).pack(anchor="w", padx=8, pady=(6, 2))
        self.txt_curl = tk.Text(f0, height=3, wrap="char", font=("Consolas", 9))
        self.txt_curl.pack(fill="x", padx=8, pady=4)
        row0 = ttk.Frame(f0)
        row0.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(row0, text="解析并填入", command=self.parse_curl_into_form).pack(side="left")
        ttk.Label(row0, text="  只解析不联网，填错了再改下面就行",
                  foreground="#666").pack(side="left")

        # ---- cookie ----
        f1 = ttk.LabelFrame(main, text=" 1. 小程序登录态 cookie（必填） ")
        f1.pack(fill="x", **pad)
        ttk.Label(
            f1,
            text="微信里打开希沃云班小程序 → 进家校留言 → 抓包取 m-campus.seewo.com 请求头里的 cookie",
            foreground="#666",
        ).pack(anchor="w", padx=8, pady=(6, 2))
        self.txt_cookie = tk.Text(f1, height=4, wrap="char", font=("Consolas", 9))
        self.txt_cookie.pack(fill="x", padx=8, pady=4)
        row = ttk.Frame(f1)
        row.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(row, text="从剪贴板粘贴", command=self.paste_cookie).pack(side="left")
        ttk.Label(row, text="  （会自动去掉开头的「Cookie:」和换行）",
                  foreground="#666").pack(side="left")

        # ---- api key ----
        f2 = ttk.LabelFrame(main, text=" 2. DeepSeek API Key（必填） ")
        f2.pack(fill="x", **pad)
        row2 = ttk.Frame(f2)
        row2.pack(fill="x", padx=8, pady=8)
        self.var_show_key = tk.BooleanVar(value=False)
        self.ent_key = ttk.Entry(row2, show="*")
        self.ent_key.pack(side="left", fill="x", expand=True)
        ttk.Checkbutton(row2, text="显示", variable=self.var_show_key,
                        command=self.toggle_key).pack(side="left", padx=6)
        ttk.Button(row2, text="从剪贴板粘贴",
                   command=lambda: self.paste_into(self.ent_key)).pack(side="left")

        # ---- tavily key（可选）----
        f2b = ttk.LabelFrame(main, text=" 2b. Tavily API Key（可选，填了才启用图文兜底搜索） ")
        f2b.pack(fill="x", **pad)
        row2b = ttk.Frame(f2b)
        row2b.pack(fill="x", padx=8, pady=8)
        self.var_show_tavily = tk.BooleanVar(value=False)
        self.ent_tavily = ttk.Entry(row2b, show="*")
        self.ent_tavily.pack(side="left", fill="x", expand=True)
        ttk.Checkbutton(row2b, text="显示", variable=self.var_show_tavily,
                        command=self.toggle_tavily).pack(side="left", padx=6)
        ttk.Button(row2b, text="从剪贴板粘贴",
                   command=lambda: self.paste_into(self.ent_tavily)).pack(side="left")

        # ---- uid ----
        f3 = ttk.LabelFrame(main, text=" 3. 账号 UID（必填，抓包请求体里能看到） ")
        f3.pack(fill="x", **pad)
        grid = ttk.Frame(f3)
        grid.pack(fill="x", padx=8, pady=8)
        self.ents: dict[str, ttk.Entry] = {}
        labels = [("school_uid", "schoolUid（学校）"), ("class_uid", "classUid（班级）"),
                  ("parent_uid", "parentUid（家长）"), ("child_uid", "childUid（孩子）")]
        for i, (key, text) in enumerate(labels):
            r, c = divmod(i, 2)
            ttk.Label(grid, text=text).grid(row=r, column=c * 2, sticky="e", padx=4, pady=3)
            ent = ttk.Entry(grid, width=34)
            ent.grid(row=r, column=c * 2 + 1, sticky="we", padx=4, pady=3)
            self.ents[key] = ent
        grid.columnconfigure(1, weight=1)
        grid.columnconfigure(3, weight=1)

        # ---- options ----
        f4 = ttk.LabelFrame(main, text=" 4. 运行选项 ")
        f4.pack(fill="x", **pad)
        row4 = ttk.Frame(f4)
        row4.pack(fill="x", padx=8, pady=8)
        ttk.Label(row4, text="模型").pack(side="left")
        self.var_model = tk.StringVar()
        ttk.Combobox(row4, textvariable=self.var_model, width=20, state="readonly",
                     values=["deepseek-flash", "deepseek-v4-pro"]).pack(side="left", padx=(4, 14))
        ttk.Label(row4, text="思考强度").pack(side="left")
        self.var_thinking = tk.StringVar()
        ttk.Combobox(row4, textvariable=self.var_thinking, width=10, state="readonly",
                     values=["off", "low", "medium", "high", "max"]).pack(side="left", padx=(4, 14))
        self.var_proxy = tk.BooleanVar(value=False)
        ttk.Checkbutton(row4, text="走系统代理（本机开了 Clash 等才勾）",
                        variable=self.var_proxy).pack(side="left")

        # ---- B站 账号 ----
        f4c = ttk.LabelFrame(main, text=" 4c. B站 登录态（可选，填了搜索结果更贴近你的口味） ")
        f4c.pack(fill="x", **pad)
        row4c = ttk.Frame(f4c)
        row4c.pack(fill="x", padx=8, pady=8)
        ttk.Label(row4c, text="Cookie").pack(side="left")
        self.ent_bili = ttk.Entry(row4c, show="*")
        self.ent_bili.pack(side="left", padx=(4, 6), fill="x", expand=True)
        self.var_show_bili = tk.BooleanVar(value=False)
        ttk.Checkbutton(row4c, text="显示", variable=self.var_show_bili,
                        command=lambda: self.ent_bili.configure(
                            show="" if self.var_show_bili.get() else "*")).pack(side="left")
        ttk.Button(row4c, text="从剪贴板粘贴",
                   command=lambda: self.paste_into(self.ent_bili)).pack(side="left", padx=(6, 0))
        ttk.Button(row4c, text="扫码登录",
                   command=self.scan_login_bili).pack(side="left", padx=(6, 0))
        ttk.Label(f4c, text="浏览器 F12 → Application → Cookies → bilibili.com → 复制 SESSDATA 的值，"
                            "填成 SESSDATA=xxx 即可（也可以整串粘）",
                  foreground="#666").pack(anchor="w", padx=8, pady=(0, 8))

        # ---- 放歌 ----
        f5 = ttk.LabelFrame(main, text=" 4b. 放歌（B站搜歌 → 语音留言） ")
        f5.pack(fill="x", **pad)
        row5 = ttk.Frame(f5)
        row5.pack(fill="x", padx=8, pady=(8, 2))
        self.var_song_prefer = tk.BooleanVar(value=True)
        ttk.Checkbutton(row5, text="优先同一位 UP 主", variable=self.var_song_prefer).pack(side="left")
        ttk.Label(row5, text="   优先 UP 主").pack(side="left")
        self.ent_song_author = ttk.Entry(row5, width=52)
        self.ent_song_author.pack(side="left", padx=(4, 6), fill="x", expand=True)
        ttk.Label(row5, text="多个用 / 分隔，留空=自动记住", foreground="#666").pack(side="left")

        row5b = ttk.Frame(f5)
        row5b.pack(fill="x", padx=8, pady=(2, 8))
        ttk.Label(row5b, text="最长时长（秒）").pack(side="left")
        self.var_song_max = tk.StringVar(value="360")
        ttk.Entry(row5b, textvariable=self.var_song_max, width=8).pack(side="left", padx=(4, 6))
        ttk.Label(row5b, text="默认 360，滤掉循环歌单；0=不限").pack(side="left")

        # ---- AI 工具 ----
        f6 = ttk.LabelFrame(main, text=" 5. AI 工具（模型能自己决定用这些） ")
        f6.pack(fill="x", **pad)
        row6a = ttk.Frame(f6)
        row6a.pack(fill="x", padx=8, pady=(8, 2))
        ttk.Label(row6a, text="能力档位").pack(side="left")
        self.var_agent_mode = tk.StringVar(value="full")
        for text, val in (("只聊天（无工具）", "off"),
                          ("基础（联网/发图/放歌/动图）", "basic"),
                          ("完整（含命令/文件/屏幕）", "full")):
            ttk.Radiobutton(row6a, text=text, value=val,
                            variable=self.var_agent_mode).pack(side="left", padx=(10, 0))

        row6 = ttk.Frame(f6)
        row6.pack(fill="x", padx=8, pady=(6, 2))
        self.var_agent_shell = tk.BooleanVar(value=True)
        ttk.Checkbutton(row6, text="执行命令（run_command）",
                        variable=self.var_agent_shell).pack(side="left")
        self.var_agent_file = tk.BooleanVar(value=True)
        ttk.Checkbutton(row6, text="读写文件", variable=self.var_agent_file).pack(side="left", padx=(14, 0))
        self.var_agent_gui = tk.BooleanVar(value=True)
        ttk.Checkbutton(row6, text="屏幕操控（看屏/点击/打字）",
                        variable=self.var_agent_gui).pack(side="left", padx=(14, 0))

        row6b = ttk.Frame(f6)
        row6b.pack(fill="x", padx=8, pady=(2, 8))
        ttk.Label(row6b, text="命令超时（秒）").pack(side="left")
        self.var_agent_timeout = tk.StringVar(value="60")
        ttk.Entry(row6b, textvariable=self.var_agent_timeout, width=8).pack(side="left", padx=(4, 6))
        ttk.Label(row6b, text="执行命令的最大等待时间（5~600）",
                  foreground="#666").pack(side="left")

        # ---- buttons ----
        fbtns = ttk.Frame(main)
        fbtns.pack(fill="x", **pad)
        self.btn_save = ttk.Button(fbtns, text="保存", command=self.save)
        self.btn_save.pack(side="left")
        self.btn_test = ttk.Button(fbtns, text="保存并检测", command=self.save_and_test)
        self.btn_test.pack(side="left", padx=6)
        ttk.Button(fbtns, text="打开所在文件夹",
                   command=self.open_dir).pack(side="left")
        ttk.Button(fbtns, text="退出", command=root.destroy).pack(side="right")

        # ---- log ----
        f5 = ttk.LabelFrame(main, text=" 检测结果 ")
        f5.pack(fill="both", expand=True, **pad)
        self.txt_log = tk.Text(f5, height=8, wrap="word", state="disabled")
        self.txt_log.pack(fill="both", expand=True, padx=8, pady=8)

        self.load_into_form()
        self.log(f"配置文件：{config_path(self.base)}")
        self.log("填好后点「保存并检测」。程序本体用 deploy.bat 启动。")

    # ---------- 表单 ----------
    # ---------------- 账号切换 ----------------
    def _account_names(self) -> list[str]:
        if self.preview:
            return ["", "同学B", "表妹"]
        return [""] + list_profiles()

    def refresh_account_list(self) -> None:
        names = self._account_names()
        if self.preview:
            labels = [PREVIEW_LABELS.get(n, n) for n in names]
        else:
            labels = [account_label(n) for n in names]
        self.cmb_account.configure(values=labels)
        try:
            idx = names.index(self.profile)
        except ValueError:
            idx = 0
        self.cmb_account.current(idx)
        if self.preview:
            self.lbl_account_hint.configure(text="预览版 · 不写盘")
        else:
            self.lbl_account_hint.configure(text=f"目录：{self.base.name}")

    def on_account_changed(self, _event=None) -> None:
        idx = self.cmb_account.current()
        names = self._account_names()
        if idx < 0 or idx >= len(names):
            return
        name = names[idx]
        if name == self.profile:
            return
        self.profile = name
        self.base = APP_DIR if not name else PROFILES_ROOT / name
        self.cfg = preview_demo_cfg(name) if self.preview else load_cfg(self.base)
        self.load_into_form()
        self.root.title("SeewoAutoReply 配置向导"
                        + ("" if not name else f" · {name}")
                        + ("  [界面预览]" if self.preview else ""))
        self.refresh_account_list()
        self.log_line(f"已切换到账号：{name or '默认账号'}")

    def create_account(self) -> None:
        if self.preview:
            messagebox.showinfo("预览版", "预览版不能真的新建账号。")
            return
        name = simpledialog.askstring("新建账号", "给这个账号起个名字（字母/数字/中文）：",
                                      parent=self.root)
        if not name:
            return
        try:
            slug = M.profile_slug(name)
        except ValueError as e:
            messagebox.showerror("名字不合法", str(e))
            return
        folder = PROFILES_ROOT / slug
        if folder.exists():
            messagebox.showwarning("已存在", f"账号「{name}」已经存在了。")
            return
        try:
            folder.mkdir(parents=True, exist_ok=True)
            M.save_json(folder / "config.json", M.blank_config())
        except Exception as e:      # noqa: BLE001
            messagebox.showerror("创建失败", str(e))
            return
        self.profile = slug
        self.base = folder
        self.cfg = load_cfg(self.base)
        self.load_into_form()
        self.refresh_account_list()
        self.log_line(f"已新建账号：{name}（目录 {folder}）")

    def delete_account(self) -> None:
        if not self.profile:
            messagebox.showinfo("不能删除", "默认账号不能删。")
            return
        if self.preview:
            messagebox.showinfo("预览版", "预览版不能真的删除账号。")
            return
        name = self.profile
        if not messagebox.askyesno("删除账号",
                                   f"确定删除账号「{name}」？\n\n"
                                   "配置、存档、日志都会一起移走（不是彻底删掉，"
                                   "会改名成 _已删除_ 开头的文件夹，可手动恢复）。"):
            return
        src = PROFILES_ROOT / name
        dst = PROFILES_ROOT / f"_已删除_{name}_{time.strftime('%Y%m%d_%H%M%S')}"
        try:
            src.rename(dst)
        except Exception as e:      # noqa: BLE001
            messagebox.showerror("删除失败", str(e))
            return
        self.profile = ""
        self.base = APP_DIR
        self.cfg = load_cfg(self.base)
        self.load_into_form()
        self.refresh_account_list()
        self.log_line(f"已删除账号：{name} → {dst.name}")

    def load_into_form(self) -> None:
        cfg = self.cfg
        # 先清空（切换账号时复用同一个窗口）
        self.txt_cookie.delete("1.0", "end")
        for ent in self.ents.values():
            ent.delete(0, "end")
        self.ent_key.delete(0, "end")
        self.ent_tavily.delete(0, "end")
        self.ent_song_author.delete(0, "end")
        self.txt_cookie.delete("1.0", "end")
        self.txt_cookie.insert("1.0", str(cfg.get("cookie") or ""))
        key = str(cfg.get("deepseek_api_key") or "")
        self.ent_key.insert(0, "" if M.is_placeholder_key(key) else key)
        for k, ent in self.ents.items():
            ent.insert(0, str(cfg.get(k) or ""))
        self.ent_tavily.insert(0, str(cfg.get("tavily_api_key") or ""))
        self.var_model.set(str(cfg.get("deepseek_model") or "deepseek-flash"))
        self.var_thinking.set(str(cfg.get("deepseek_thinking") or "medium"))
        self.var_proxy.set(bool(cfg.get("use_system_proxy", False)))
        self.ent_bili.insert(0, str(cfg.get("bili_cookie") or ""))
        self.var_song_prefer.set(bool(cfg.get("song_prefer_author", True)))
        self.ent_song_author.insert(0, str(cfg.get("song_prefer_author_name") or ""))
        self.var_song_max.set(str(cfg.get("song_max_seconds", 360)))
        self.var_agent_mode.set(str(cfg.get("agent_mode") or "full"))
        self.var_agent_shell.set(bool(cfg.get("agent_shell_enabled", True)))
        self.var_agent_file.set(bool(cfg.get("agent_file_enabled", True)))
        self.var_agent_gui.set(bool(cfg.get("agent_gui_enabled", True)))
        self.var_agent_timeout.set(str(cfg.get("agent_shell_timeout", 60)))

    def collect(self) -> dict:
        form = {
            "cookie": self.txt_cookie.get("1.0", "end").strip(),
            "api_key": self.ent_key.get().strip(),
            "tavily_key": self.ent_tavily.get().strip(),
            "model": self.var_model.get(),
            "thinking": self.var_thinking.get(),
            "use_proxy": self.var_proxy.get(),
            "bili_cookie": self.ent_bili.get().strip(),
            "song_prefer": self.var_song_prefer.get(),
            "song_author": self.ent_song_author.get().strip(),
            "song_max": self.var_song_max.get().strip(),
            "agent_mode": self.var_agent_mode.get(),
            "agent_shell": self.var_agent_shell.get(),
            "agent_file": self.var_agent_file.get(),
            "agent_gui": self.var_agent_gui.get(),
            "agent_timeout": self.var_agent_timeout.get().strip(),
        }
        for k, ent in self.ents.items():
            form[k] = ent.get().strip()
        return apply_form(self.cfg, form)

    # ---------- 操作 ----------
    def toggle_key(self) -> None:
        self.ent_key.configure(show="" if self.var_show_key.get() else "*")

    def toggle_tavily(self) -> None:
        self.ent_tavily.configure(show="" if self.var_show_tavily.get() else "*")

    def paste_cookie(self) -> None:
        try:
            text = self.root.clipboard_get()
        except Exception:
            self.log("剪贴板是空的")
            return
        self.txt_cookie.delete("1.0", "end")
        self.txt_cookie.insert("1.0", M.normalize_cookie(text))
        self.log("已粘贴 cookie（%d 字符）" % len(M.normalize_cookie(text)))

    def paste_into(self, entry: ttk.Entry) -> None:

        try:
            text = self.root.clipboard_get().strip()
        except Exception:
            self.log("剪贴板是空的")
            return
        entry.delete(0, "end")
        entry.insert(0, text)

    def parse_curl_into_form(self) -> None:
        text = self.txt_curl.get("1.0", "end").strip()
        if not text:
            self.log("请先把 cURL 粘到上面第 0 栏的输入框里")
            return
        try:
            got = parse_curl(text)
        except Exception as e:      # noqa: BLE001
            self.log(f"解析失败：{e}")
            return
        filled = []
        if got.get("cookie"):
            self.txt_cookie.delete("1.0", "end")
            self.txt_cookie.insert("1.0", got["cookie"])
            filled.append("cookie")
        for k in ("school_uid", "class_uid", "parent_uid", "child_uid"):
            value = got.get(k)
            if value:
                ent = self.ents[k]
                ent.delete(0, "end")
                ent.insert(0, value)
                filled.append(k)
        self.log("已填入：" + ("、".join(filled) if filled else "无"))
        missing = [k for k in ("cookie", "school_uid", "class_uid", "parent_uid", "child_uid")
                   if k not in filled]
        if missing:
            self.log("没解析到：" + "、".join(missing)
                     + "（换另一条请求试试：必须是「读取留言」或「发送留言」那两条）")
        else:
            self.log("五个都齐了，点「保存并检测」验证一下")

    def scan_login_bili(self) -> None:
        """弹 B站 扫码登录窗；成功后把 cookie 填进 4c 并保存。"""
        if self.preview:
            messagebox.showinfo("预览版", "预览版不能真的扫码登录。")
            return
        try:
            import bili_login
        except Exception as e:      # noqa: BLE001
            messagebox.showerror("打不开", f"缺少扫码组件：{e}")
            return

        def done(cookie: str) -> None:
            self.ent_bili.delete(0, "end")
            self.ent_bili.insert(0, cookie)
            self.log("B站 登录成功，cookie 已填入（记得点保存）")
            if self.save(quiet=True):
                self.log("已保存到 config.json")

        try:
            bili_login.LoginDialog(parent=self.root, on_success=done)
        except Exception as e:      # noqa: BLE001
            messagebox.showerror("打开失败", str(e))

    def save(self, quiet: bool = False) -> bool:
        if self.preview:
            self.log_line("[预览版] 没有写任何文件。")
            return False
        cfg = self.collect()
        warnings = []
        if "x-auth-token" not in cfg["cookie"]:
            warnings.append("cookie 里没找到 x-auth-token")
        if M.is_placeholder_key(cfg["deepseek_api_key"]):
            warnings.append("API Key 没填")
        for k in ("school_uid", "class_uid", "parent_uid", "child_uid"):
            if not cfg[k]:
                warnings.append(f"{k} 是空的")
        if warnings and not quiet:
            if not messagebox.askyesno("确认保存", "以下内容可能不完整：\n\n"
                                      + "\n".join("· " + w for w in warnings)
                                      + "\n\n仍然保存吗？"):
                return False
        try:
            path = save_cfg(cfg, self.base)
        except Exception as e:      # noqa: BLE001
            messagebox.showerror("保存失败", str(e))
            return False
        self.cfg = cfg
        self.log(f"已保存：{path}")
        if warnings:
            self.log("提醒：" + "；".join(warnings))
        return True

    def save_and_test(self) -> None:
        if not self.save():
            return
        cfg = self.cfg
        self.btn_test.configure(state="disabled")
        self.btn_save.configure(state="disabled")
        self.log("开始检测（大约需要几秒）…")

        def work() -> None:
            try:
                for line in run_check(cfg, self.base):
                    self.ui_q.put(("log", line))
            except Exception as e:      # noqa: BLE001
                self.ui_q.put(("log", f"检测异常：{e}"))
            finally:
                self.ui_q.put(("done", ""))

        threading.Thread(target=work, daemon=True).start()
        self.root.after(200, self.pump)

    def pump(self) -> None:
        try:
            while True:
                kind, text = self.ui_q.get_nowait()
                if kind == "log":
                    self.log(text)
                elif kind == "done":
                    self.btn_test.configure(state="normal")
                    self.btn_save.configure(state="normal")
                    return
        except queue.Empty:
            pass
        self.root.after(200, self.pump)

    def open_dir(self) -> None:
        import subprocess
        try:
            subprocess.Popen(["explorer", str(self.base)])
        except Exception as e:      # noqa: BLE001
            self.log(f"打开文件夹失败：{e}")

    def log(self, text: str) -> None:
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", text + "\n")
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")


def has_preview(argv: list[str]) -> bool:
    """--preview：空壳预览模式，只显示界面，不读写配置。"""
    return "--preview" in argv


def parse_profile(argv: list[str]) -> str:
    """从命令行取 --profile 名字；没有就返回空串（=默认账号）。"""
    if "--profile" in argv:
        i = argv.index("--profile")
        if i + 1 < len(argv):
            return argv[i + 1].strip()
    return ""


def main() -> int:
    M.enable_system_trust_store()
    profile = parse_profile(sys.argv)
    preview = has_preview(sys.argv)
    if preview:
        base = APP_DIR
        profile = ""
    try:
        base = M.app_dir(profile) if profile else APP_DIR
    except ValueError as e:
        print(f"--profile 不合法：{e}")
        return 2

    if "--check" in sys.argv:
        cfg = load_cfg(base)
        lines = list(run_check(cfg, base))
        ok = all(line.startswith("✔") for line in lines)
        text = "\n".join(lines)
        try:                                  # 无控制台时也能拿到结果
            (base / "check_result.txt").write_text(text, encoding="utf-8")
        except Exception:
            pass
        if attach_parent_console():
            try:
                print(text)
            except Exception:
                pass
        return 0 if ok else 1
    if profile:
        print(f"配置账号：{profile}｜目录：{base}")
    hide_own_console()          # GUI 模式：把自己那个黑控制台藏掉
    root = tk.Tk()
    try:
        root.iconbitmap(default="")      # 没有图标也不报错
    except Exception:      # noqa: BLE001
        pass
    App(root, base, profile=profile, preview=preview)
    root.mainloop()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except BaseException:
        try:
            (APP_DIR / "config_error.log").write_text(
                traceback.format_exc(), encoding="utf-8")
        except Exception:
            pass
        raise
