# -*- coding: utf-8 -*-
"""
B站 扫码登录。

两种用法：
  · 独立工具     双击 B站登录.exe → 自己开窗口 → 成功后写进 config.json
  · 嵌进配置向导   open_login_dialog(parent, on_success=回调) → 成功后把 cookie 交给调用方

登录态写进 config.json 的 bili_cookie 字段；主程序每次访问 B站 会自动续期。
"""
from __future__ import annotations

import json
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import requests

APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) \
    else Path(__file__).resolve().parent
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

GEN_URL = "https://passport.bilibili.com/x/passport-login/web/qrcode/generate"
POLL_URL = "https://passport.bilibili.com/x/passport-login/web/qrcode/poll"
NAV_URL = "https://api.bilibili.com/x/web-interface/nav"


def hide_console() -> None:
    """控制台打包时把自带的黑窗口藏起来。"""
    try:
        import ctypes
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except Exception:
        pass


def config_path() -> Path:
    return APP_DIR / "config.json"


def load_cfg() -> dict:
    try:
        p = config_path()
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def save_cookie(cookie: str) -> Path:
    cfg = load_cfg()
    cfg["bili_cookie"] = cookie
    p = config_path()
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)
    return p


class LoginDialog:
    """扫码登录对话框。parent 为空时自己开 Tk 窗口。"""

    def __init__(self, parent=None, on_success=None, on_close=None) -> None:
        self.on_success = on_success
        self.on_close = on_close
        self.done = False
        self.sess = requests.Session()
        self.sess.trust_env = False
        self.qrcode_key = ""
        self.img_path = APP_DIR / f"_bili_qr_{id(self)}.png"

        if parent is None:
            self.root = tk.Tk()
        else:
            self.root = tk.Toplevel(parent)
            try:
                self.root.transient(parent)
            except Exception:
                pass
        self.root.title("B站 扫码登录")
        self.root.geometry("420x560")
        self.root.minsize(380, 500)

        head = ttk.Frame(self.root, padding=(16, 14, 16, 4))
        head.pack(fill="x")
        ttk.Label(head, text="B站 扫码登录",
                  font=("Microsoft YaHei UI", 16, "bold")).pack(anchor="w")
        ttk.Label(head, text="手机 B站 App 扫码，确认后自动填入",
                  foreground="#555").pack(anchor="w")

        self.lbl_qr = ttk.Label(self.root, text="正在获取二维码…")
        self.lbl_qr.pack(pady=10)
        self.lbl_status = ttk.Label(self.root, text="", foreground="#0a7",
                                    font=("Microsoft YaHei UI", 10))
        self.lbl_status.pack()

        btns = ttk.Frame(self.root, padding=12)
        btns.pack(fill="x", side="bottom")
        ttk.Button(btns, text="刷新二维码", command=self.refresh).pack(side="left")
        ttk.Button(btns, text="关闭", command=self.close).pack(side="right")

        self.root.after(150, self.refresh)

    def refresh(self) -> None:
        self.done = False
        self.lbl_status.configure(text="")
        try:
            r = self.sess.get(GEN_URL, headers={"User-Agent": UA}, timeout=15)
            data = r.json()
        except Exception as e:      # noqa: BLE001
            self.lbl_qr.configure(image="", text=f"取二维码失败：{e}")
            return
        if data.get("code") != 0:
            self.lbl_qr.configure(image="", text=f"取二维码失败：{data.get('message')}")
            return
        info = data.get("data") or {}
        url = str(info.get("url") or "")
        self.qrcode_key = str(info.get("qrcode_key") or "")
        try:
            import qrcode
            from qrcode.image.pure import PyPNGImage
            img = qrcode.make(url, image_factory=PyPNGImage, box_size=7, border=2)
            img.save(str(self.img_path))
            self._photo = tk.PhotoImage(file=str(self.img_path))
            self.lbl_qr.configure(image=self._photo, text="")
        except Exception as e:      # noqa: BLE001
            self.lbl_qr.configure(text=f"二维码生成失败：{e}\n{url}")
            return
        self.lbl_status.configure(text="等待扫码…", foreground="#0a7")
        threading.Thread(target=self._poll, daemon=True).start()

    def _poll(self) -> None:
        for _ in range(240):          # 最多等 6 分钟
            if self.done:
                return
            time.sleep(1.5)
            try:
                r = self.sess.get(POLL_URL, params={"qrcode_key": self.qrcode_key},
                                  headers={"User-Agent": UA}, timeout=15)
                data = r.json()
            except Exception:
                continue
            code = (data.get("data") or {}).get("code")
            if code == 86101:
                self._set("等待扫码…")
            elif code == 86090:
                self._set("已扫码，请在手机上点确认…")
            elif code == 86038:
                self._set("二维码已过期，点「刷新二维码」")
                return
            elif code == 0:
                self._finish_success()
                return

    def _set(self, text: str) -> None:
        try:
            self.root.after(0, lambda: self.lbl_status.configure(text=text))
        except Exception:
            pass

    def _finish_success(self) -> None:
        self.done = True
        jar = self.sess.cookies.get_dict()
        cookie = "; ".join(f"{k}={v}" for k, v in jar.items() if v)
        nick = ""
        try:
            nav = self.sess.get(NAV_URL, headers={"User-Agent": UA}, timeout=15).json()
            nick = str((nav.get("data") or {}).get("uname") or "")
        except Exception:
            pass
        self._set(f"登录成功{('（' + nick + '）') if nick else ''} ✅")
        try:
            self.img_path.unlink(missing_ok=True)
        except Exception:
            pass
        if self.on_success:
            try:
                self.root.after(0, lambda: self.on_success(cookie))
            except Exception:
                pass
        self.root.after(1500, self.close)

    def close(self) -> None:
        try:
            self.img_path.unlink(missing_ok=True)
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass
        if self.on_close:
            try:
                self.on_close()
            except Exception:
                pass


def _save_and_notify(cookie: str) -> None:
    """独立模式：登录成功后写盘并弹提示。"""
    try:
        path = save_cookie(cookie)
        messagebox.showinfo("B站 登录成功", f"已写入：\n{path}")
    except Exception as e:      # noqa: BLE001
        messagebox.showerror("保存失败", str(e))


def main() -> int:
    hide_console()
    dlg = LoginDialog(parent=None, on_success=_save_and_notify)
    try:
        dlg.root.iconbitmap(default="")
    except Exception:
        pass
    dlg.root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
