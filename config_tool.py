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
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

APP_DIR = (Path(sys.executable).resolve().parent
           if getattr(sys, "frozen", False) else Path(__file__).resolve().parent)
sys.path.insert(0, str(APP_DIR))

import seewo_autoreply as M  # noqa: E402


# --------------------------------------------------------------------------- #
# 纯逻辑（不依赖窗口，方便命令行测试）
# --------------------------------------------------------------------------- #
def config_path(base: Path | None = None) -> Path:
    return (base or APP_DIR) / "config.json"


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
    def __init__(self, root: tk.Tk, base: Path | None = None) -> None:
        self.root = root
        self.base = base or APP_DIR
        self.cfg = load_cfg(self.base)
        self.ui_q: "queue.Queue[tuple[str, str]]" = queue.Queue()

        root.title("SeewoAutoReply 配置向导" + ("" if self.base == APP_DIR else f" · {self.base.name}"))
        root.geometry("760x640")
        root.minsize(680, 560)

        pad = {"padx": 10, "pady": 4}
        main = ttk.Frame(root, padding=10)
        main.pack(fill="both", expand=True)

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
    def load_into_form(self) -> None:
        cfg = self.cfg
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

    def collect(self) -> dict:
        form = {
            "cookie": self.txt_cookie.get("1.0", "end").strip(),
            "api_key": self.ent_key.get().strip(),
            "tavily_key": self.ent_tavily.get().strip(),
            "model": self.var_model.get(),
            "thinking": self.var_thinking.get(),
            "use_proxy": self.var_proxy.get(),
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

    def save(self, quiet: bool = False) -> bool:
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
    try:
        base = M.app_dir(profile) if profile else APP_DIR
    except ValueError as e:
        print(f"--profile 不合法：{e}")
        return 2

    if "--check" in sys.argv:
        cfg = load_cfg(base)
        ok = True
        for line in run_check(cfg, base):
            try:
                print(line)
            except UnicodeEncodeError:
                # GBK 控制台打不出 ✔ / ✘，退化成 ASCII
                print(line.encode("gbk", "replace").decode("gbk", "replace"))
            ok = ok and line.startswith("✔")
        return 0 if ok else 1
    if profile:
        print(f"配置账号：{profile}｜目录：{base}")
    root = tk.Tk()
    try:
        root.iconbitmap(default="")      # 没有图标也不报错
    except Exception:      # noqa: BLE001
        pass
    App(root, base)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
