# -*- coding: utf-8 -*-
"""
学生端发消息工具（SeewoStudentSender）

以「孩子」的身份往家长的家校留言里发消息，用来：
  · 在学校电脑上模拟班牌/学生端发言
  · 触发主程序的自动回复（主程序把学生消息当成新留言处理）

用法：
  1) 双击 SeewoStudentSender.exe（或 学生发消息.bat）
  2) 输入内容回车即发送；输入 /q 退出
  3) /img 橘猫    → 以学生身份发一张网图
  4) 也可以带参数直接发一条后退出：
       SeewoStudentSender.exe "这样啊"
       SeewoStudentSender.exe /img 橘猫

依赖同目录的 config.json（cookie、uid、appId 全从里面读）。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

# 打包成单文件时，源码被解到临时目录；配置必须取 exe 所在目录
if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
else:
    APP_DIR = Path(__file__).resolve().parent

sys.path.insert(0, str(APP_DIR))

import seewo_autoreply as M  # noqa: E402


def make_logger():
    logger = M.logging.getLogger("student-sender")
    if not logger.handlers:
        h = M.logging.StreamHandler(sys.stdout)
        h.setFormatter(M.logging.Formatter("[%(levelname)s] %(message)s"))
        logger.addHandler(h)
        logger.setLevel(M.logging.WARNING)      # 屏蔽底层的原始 JSON 日志，只留自己的输出
        logger.propagate = False
    return logger


def text_of(payload) -> str:
    return M.short_json(payload, 200)


def fmt_msg(m: dict) -> str:
    """把一条留言格式化成一行：时间 发送方[图] 内容"""
    try:
        ts = float(m.get("ts") or 0)
        stamp = time.strftime("%m-%d %H:%M", time.localtime(ts)) if ts else "--"
    except Exception:      # noqa: BLE001
        stamp = "--"
    who = {"parent": "家长", "student": "学生"}.get(str(m.get("sender_type")), "老师")
    pic = " [图]" if (m.get("type") == 4 or m.get("resFileKey")) else ""
    content = str(m.get("content") or "")
    if len(content) > 80:
        content = content[:80] + "…"
    if not content.strip():
        content = "（无文字）"
    return f"{stamp}  {who}{pic}: {content}"


def print_recent(bot: M.SeewoBot, n: int = 5) -> list:
    """打印最近 n 条留言，返回完整列表（按时间升序）。"""
    messages, _ = bot.fetch_messages()
    messages = sorted(messages, key=lambda x: float(x.get("ts") or 0))
    for m in messages[-n:]:
        print("  " + fmt_msg(m))
    return messages


_INVISIBLE = "\ufeff\u200b\u200c\u200d\u2060"


def clean_text(s: str) -> str:
    """去掉管道/输入法带进来的 BOM、零宽字符和首尾空白。"""
    return str(s or "").translate({ord(c): None for c in _INVISIBLE}).strip()


def poll_new(bot: M.SeewoBot, seen: set, skip_text: str = "",
             only_parent: bool = False) -> int:
    """拉一次，把没见过的消息打印出来并记入 seen，返回新增条数。"""
    messages, _ = bot.fetch_messages()
    messages = sorted(messages, key=lambda x: float(x.get("ts") or 0))
    count = 0
    for m in messages:
        uid = m["uid"]
        if uid in seen:
            continue
        seen.add(uid)
        sender = str(m.get("sender_type"))
        if only_parent and sender == "student":
            continue          # 自己做测试时，只关心对方（家长）回什么
        if skip_text and clean_text(m.get("content")) == clean_text(skip_text) \
                and sender == "student":
            continue          # 自己刚发出去的那条，不重复显示
        print("  ← " + fmt_msg(m))
        count += 1
    return count


def wait_reply(bot: M.SeewoBot, seen: set, own_text: str = "",
               seconds: float = 20.0, interval: float = 1.5,
               tail_seconds: float = 5.0) -> int:
    """
    发送后等回复。

    收到第一条后不立刻返回：机器人把长回复拆成 (1/4)(2/4)… 连发时，
    两条之间隔 1~2 秒，这里继续多等 tail_seconds 秒，把后续分段都收进来。
    """
    deadline = time.time() + seconds
    got = 0
    last_new_at = 0.0
    while True:
        now = time.time()
        if got and (now - last_new_at) >= tail_seconds:
            return got
        if not got and now >= deadline:
            print(f"  （{seconds:g} 秒内没等到回复，可用 /ls 查看）")
            return 0
        try:
            n = poll_new(bot, seen, skip_text=own_text, only_parent=True)
        except Exception as e:      # noqa: BLE001
            print(f"  [警告] 拉取失败: {e}")
            time.sleep(max(interval, 5.0))
            continue
        if n:
            got += n
            last_new_at = time.time()
        else:
            time.sleep(interval)


def watch_forever(bot: M.SeewoBot, interval: float = 5.0) -> int:
    """持续接收：启动时只记录当前已有消息，之后新到的实时打印。"""
    seen = set()
    first = True
    print(f"[监听] 每 {interval:g} 秒拉取一次，新消息会实时显示，Ctrl+C 退出。")
    try:
        while True:
            try:
                messages, _ = bot.fetch_messages()
            except Exception as e:      # noqa: BLE001
                print(f"[警告] 拉取失败: {e}")
                time.sleep(max(interval, 10.0))
                continue
            messages = sorted(messages, key=lambda x: float(x.get("ts") or 0))
            if first:
                seen = {m["uid"] for m in messages}
                print(f"[就绪] 当前 {len(messages)} 条，静候新消息 ...")
                if messages:
                    print("  最近一条: " + fmt_msg(messages[-1]))
                first = False
            else:
                fresh = [m for m in messages if m["uid"] not in seen]
                for m in fresh:
                    seen.add(m["uid"])
                    print("  " + fmt_msg(m))
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\n已停止监听。")
        return 0


def send_text(bot: M.SeewoBot, cfg: dict, text: str) -> bool:
    params = {
        "schoolUid": cfg["school_uid"],
        "classUid": cfg["class_uid"],
        "senderUid": cfg["child_uid"],
        "receiverUid": cfg["parent_uid"],
        "senderType": "student",
        "type": 1,
        "content": text,
    }
    try:
        data = bot._request(M.ACTION_SEND, params, retries=1, timeout=(10, 30))
    except Exception as e:      # noqa: BLE001
        print(f"[失败] 网络异常: {e}")
        return False
    ok = M.is_api_success(data, bot.ok_codes)
    print(f"{'[已发送]' if ok else '[失败]'} {text[:60]}  ← {text_of(data)}")
    return ok


def send_image(bot: M.SeewoBot, cfg: dict, keyword: str) -> bool:
    keyword = keyword.strip()
    if not keyword:
        print("[失败] 请给个关键词，例如：/img 橘猫")
        return False
    print(f"正在搜索「{keyword}」的图片 ...")
    urls = M.search_image_urls(keyword, 1,
                               use_proxy=bool(cfg.get("use_system_proxy", True)))
    if not urls:
        print("[失败] 没搜到图片")
        return False
    url = urls[0]
    print(f"图片: {url}")
    try:
        got = bot._upload_session().get(url, timeout=(10, 40),
                                        headers={"User-Agent": M._IMAGE_SEARCH_UA})
        if got.status_code != 200 or not got.content:
            print(f"[失败] 下载图片 HTTP {got.status_code}")
            return False
        upload = bot.upload_image(got.content, got.headers.get("Content-Type") or "image/jpeg")
    except Exception as e:      # noqa: BLE001
        print(f"[失败] 上传异常: {e}")
        return False
    if not upload:
        print("[失败] 上传返回异常")
        return False
    params = {
        "schoolUid": cfg["school_uid"],
        "classUid": cfg["class_uid"],
        "senderUid": cfg["child_uid"],
        "receiverUid": cfg["parent_uid"],
        "senderType": "student",
        "type": int(cfg.get("image_note_type", 4)),
        "content": keyword[:100],
        "resFileKey": upload["fileKey"],
        "resUrl": upload["downloadUrl"],
        "appId": int(cfg.get("seewo_app_id", 32475)),
    }
    try:
        data = bot._request(M.ACTION_SEND, params, retries=1, timeout=(10, 30))
    except Exception as e:      # noqa: BLE001
        print(f"[失败] 发送图片异常: {e}")
        return False
    ok = M.is_api_success(data, bot.ok_codes)
    print(f"{'[已发送]' if ok else '[失败]'} 图片「{keyword}」← {text_of(data)}")
    return ok


def main() -> int:
    M.enable_system_trust_store()
    try:
        sys.stdout.reconfigure(line_buffering=True, errors="replace")
    except Exception:      # noqa: BLE001
        pass
    print("=" * 58)
    print(" 希沃云班 · 学生端收发工具")
    print(" 以孩子身份发留言（会触发主程序自动回复），也能直接看消息")
    print(" 发送：直接输入内容回车    发图：/img 关键词")
    print(" 发完会自动等回复并显示    看历史：/ls [条数]")
    print(" 纯监听：SeewoStudentSender.exe --watch   退出：/q")
    print("=" * 58)

    cfg_path = APP_DIR / "config.json"
    if not cfg_path.exists():
        print(f"[错误] 同目录找不到 config.json：{cfg_path}")
        input("按回车退出...")
        return 1

    cfg = M.load_config(APP_DIR)
    logger = make_logger()
    try:
        bot = M.SeewoBot(cfg, APP_DIR, logger)
    except Exception as e:      # noqa: BLE001
        print(f"[错误] 初始化失败: {e}")
        input("按回车退出...")
        return 1

    # 先拉一次，确认登录态
    try:
        messages, path = bot.fetch_messages()
        print(f"[就绪] 登录态有效，当前 {len(messages)} 条留言（{path}）")
    except Exception as e:      # noqa: BLE001
        print(f"[警告] 拉取留言失败: {e}")
        print("        继续发送仍可能成功；若提示 40105/40106 请先更新 cookie。")

    print(f"[身份] 学生 uid = {cfg['child_uid']}")
    print(f"       家长 uid = {cfg['parent_uid']}")
    print("-" * 58)
    seen: set = set()
    try:
        print("最近留言：")
        recent = print_recent(bot, 3)
        seen = {m["uid"] for m in recent}
    except Exception:      # noqa: BLE001
        pass
    print("-" * 58)

    # 命令行一次性发送 / 监听
    args = [clean_text(a) for a in sys.argv[1:] if clean_text(a)]
    if args:
        head = args[0].lower()
        if head in ("--watch", "-w", "--listen", "/watch"):
            interval = 5.0
            if len(args) > 1:
                try:
                    interval = max(2.0, float(args[1]))
                except (TypeError, ValueError):
                    pass
            return watch_forever(bot, interval)
        if head in ("--list", "-l", "/ls"):
            n = 10
            if len(args) > 1:
                try:
                    n = max(1, int(args[1]))
                except (TypeError, ValueError):
                    pass
            print("最近留言：")
            print_recent(bot, n)
            return 0
        no_wait = "--nowait" in [a.lower() for a in args]
        send_args = [a for a in args if a.lower() != "--nowait"]
        if head in ("/img", "-img", "--image"):
            ok = send_image(bot, cfg, " ".join(send_args[1:]))
        else:
            ok = send_text(bot, cfg, " ".join(send_args))
        if ok and not no_wait:
            wait_reply(bot, seen)
        return 0 if ok else 1

    while True:
        try:
            line = clean_text(input("学生端> "))
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        low = line.lower()
        if low in ("/q", "/quit", "/exit", "exit", "quit"):
            break
        if low == "/ls" or low.startswith("/ls "):
            n = 10
            if low.startswith("/ls "):
                try:
                    n = max(1, int(line[4:].strip()))
                except (TypeError, ValueError):
                    n = 10
            print("最近留言：")
            try:
                msgs = print_recent(bot, n)
                seen.update(m["uid"] for m in msgs)
            except Exception as e:      # noqa: BLE001
                print(f"[失败] {e}")
            continue
        if low in ("/watch", "/w", "/监听"):
            print("进入监听模式：用 SeewoStudentSender.exe --watch 打开（或 --watch 10 改间隔）")
            continue
        if low.startswith("/img ") or low.startswith("/图 "):
            keyword = line.split(" ", 1)[1]
            if send_image(bot, cfg, keyword):
                wait_reply(bot, seen)
        else:
            if send_text(bot, cfg, line):
                wait_reply(bot, seen, own_text=line)
        time.sleep(0.2)

    print("已退出。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

