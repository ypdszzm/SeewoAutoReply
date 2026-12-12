# -*- coding: utf-8 -*-
"""离线自测：解析鲁棒性 + 防循环逻辑（不联网）"""
import json
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import seewo_autoreply as M

M.time.sleep = lambda s: None   # 测试中跳过所有等待

ok_cnt = 0
fail_cnt = 0


def check(name, cond, extra=""):
    global ok_cnt, fail_cnt
    if cond:
        ok_cnt += 1
        print(f"  PASS  {name}")
    else:
        fail_cnt += 1
        print(f"  FAIL  {name} {extra}")


def close_logs():
    lg = logging.getLogger(M.APP_NAME)
    for h in list(lg.handlers):
        lg.removeHandler(h)
        try:
            h.close()
        except Exception:
            pass


print("== 1. 通用消息数组解析 ==")
shapes = {
    "data.list": {"code": 0, "data": {"list": [{"uid": "u1", "content": "a", "senderType": "teacher", "createTime": 1700000000000}], "total": 1}},
    "data.page.records": {"success": True, "data": {"page": {"records": [{"noteUid": "u2", "noteContent": "b", "senderType": "student", "createTime": 1700000001000}]}}},
    "result.notNotes": {"result": {"notNotes": [{"id": "u3", "message": "c", "from": "parent", "timestamp": 1700000002}]}},
    "root list": [{"id": "u4", "content": "d", "senderType": "parent", "createTime": 1700000003}],
}
for name, payload in shapes.items():
    lst, path = M.find_message_list(payload)
    check(f"{name} -> {len(lst)} 条 @ {path}", len(lst) == 1)

noisy = {"code": 0, "data": {"attachments": [{"url": "x.png", "size": 12}],
                             "notes": [{"uid": "n1", "content": "hi", "createTime": 1700000000000}]}}
lst, path = M.find_message_list(noisy)
check("干扰项(附件列表)排除", bool(lst) and lst[0]["uid"] == "n1", str(path))

print("== 2. 字段归一化 / 富文本 ==")
m = M.normalize_message({"uid": "u9", "content": {"text": "**加粗** 内容"},
                         "senderType": "parents", "createTime": "2026-10-31 09:00:00"}, 0)
check("富文本 content 提取", m["content"] == "**加粗** 内容", m["content"])
check("sender 别名归并 parents->parent", m["sender_type"] == "parent", m["sender_type"])
check("字符串时间解析", m["ts"] is not None and M.datetime.fromtimestamp(m["ts"]).year == 2026)
m2 = M.normalize_message({"noteContent": "无 id", "senderType": "student"}, 3)
m3 = M.normalize_message({"noteContent": "无 id", "senderType": "student"}, 3)
check("缺 id 时生成稳定指纹", m2["uid"].startswith("h_") and m2["uid"] == m3["uid"])

print("== 3. 最新一条选择 ==")
msgs = [M.normalize_message(x, i) for i, x in enumerate([
    {"uid": "new", "content": "新", "createTime": 1700000900000},
    {"uid": "old", "content": "旧", "createTime": 1700000000000},
])]
check("按时间取最新（列表顺序打乱也对）", M.pick_latest(msgs)["uid"] == "new")
no_ts = [M.normalize_message(x, i) for i, x in enumerate([{"uid": "first", "content": "a"},
                                                          {"uid": "second", "content": "b"}])]
check("无时间戳取第一条", M.pick_latest(no_ts)["uid"] == "first")

print("== 4. 接口成功判定 ==")
check("code=0", M.is_api_success({"code": 0}, {"0", "200"}))
check("code='200'", M.is_api_success({"code": "200"}, {"0", "200"}))
check("code=10001 判失败", not M.is_api_success({"code": 10001}, {"0", "200"}))
check("success=false 判失败", not M.is_api_success({"success": False, "code": 0}, {"0", "200"}))
check("无 code 视为成功", M.is_api_success({"data": []}, {"0", "200"}))
check("401 识别为登录态问题", M.looks_like_auth_error({"code": 401, "message": "未授权登录"}))

print("== 5. 回复清洗 / 截断 ==")
t = M.clean_reply("**好的，老师！**\n\n- 已收到通知\n- 我会督促孩子按时完成作业，谢谢老师的提醒，麻烦老师多关照一下孩子，感谢！", 80)
check("无 Markdown 符号", not any(c in t for c in "*`#>"), t)
check("无换行", "\n" not in t, t)
check("80 字以内", len(t) <= 80, f"{len(t)} 字: {t}")
check("去前缀", M.clean_reply("回复：收到") == "收到")

print("== 6. 配置自动生成 ==")
with tempfile.TemporaryDirectory() as td:
    cfg = M.load_config(Path(td))
    p = Path(td) / "config.json"
    check("config.json 已生成", p.exists())
    saved = json.loads(p.read_text(encoding="utf-8"))
    check("含 cookie", "x-auth-token" in saved["cookie"])
    check("含四个 Uid 字段", all(k in saved for k in
                             ("school_uid", "class_uid", "parent_uid", "child_uid")))
    check("轮询间隔 6 秒", saved["poll_interval"] == 6)
    check("API Key 为占位符", M.is_placeholder_key(saved["deepseek_api_key"]))
    logger = M.setup_logging(Path(td), cfg)
    check("run.log 已生成", (Path(td) / "run.log").exists())
    close_logs()

print("== 7. 端到端防循环模拟 ==")


class FakeServer:
    def __init__(self):
        self.notes = []
        self.uid_seq = 0
        self.mode = "normal"

    def add(self, content, sender="teacher"):
        self.uid_seq += 1
        n = {"uid": f"n{self.uid_seq}", "content": content, "senderType": sender,
             "createTime": int(time.time() * 1000) + self.uid_seq}   # 毫秒级不回绕
        self.notes.append(n)
        return n

    def request(self, action, params, retries=3, timeout=None):
        if action == M.ACTION_LIST:
            ordered = list(reversed(self.notes))     # 接口倒序返回
            if self.mode == "nested":
                return {"code": 0, "data": {"pageInfo": {"page": 1}, "list": ordered}}
            return {"code": 0, "success": True, "data": {"list": ordered, "total": len(ordered)}}
        self.uid_seq += 1
        self.notes.append({"uid": f"n{self.uid_seq}", "content": params["content"],
                           "senderType": params["senderType"],
                           "createTime": int(time.time() * 1000) + self.uid_seq})
        return {"code": 0, "success": True, "data": {"noteUid": f"n{self.uid_seq}"}}


with tempfile.TemporaryDirectory() as td:
    base = Path(td)
    cfg = M.load_config(base)
    cfg["deepseek_api_key"] = "sk-test"
    cfg["max_message_age_seconds"] = 0
    logger = M.setup_logging(base, cfg)
    bot = M.SeewoBot(cfg, base, logger)
    srv = FakeServer()
    bot._request = srv.request
    bot.ask_ai = lambda q: f"收到，{q[:12]}已了解，谢谢老师。"

    s1 = srv.add("明天下午三点家长会，请准时参加")
    bot.poll_once()
    check("首次启动不回复历史留言", len(srv.notes) == 1, f"notes={len(srv.notes)}")
    check("基线游标 = 历史最新", bot.state["last_id"] == s1["uid"], bot.state["last_id"])

    srv.mode = "nested"
    srv.add("请明天带跳绳")
    bot.poll_once()
    check("学校新留言触发回复", len(srv.notes) == 3, f"notes={len(srv.notes)}")
    check("回复内容是 AI 生成的", srv.notes[-1]["content"].startswith("收到，"), srv.notes[-1]["content"])
    check("回复以 parent 身份发送", srv.notes[-1]["senderType"] == "parent")
    check("发送后游标顶到自己那条", bot.state["last_id"] == srv.notes[-1]["uid"], bot.state["last_id"])

    n_before = len(srv.notes)
    for _ in range(5):
        bot.poll_once()
    check("连续轮询不回复自己的话（无回环）", len(srv.notes) == n_before, f"{n_before}->{len(srv.notes)}")

    srv.notes.append({"uid": "mirror-1", "content": srv.notes[-1]["content"],
                      "senderType": "parent", "createTime": int(time.time() * 1000)})
    bot.poll_once()
    check("自身内容指纹识别（换 uid 的回显也不回）", len(srv.notes) == n_before + 1)

    srv.add("好的收到", sender="parent")
    bot.poll_once()
    check("家长普通消息不触发", len(srv.notes) == n_before + 2, f"{len(srv.notes)}")

    srv.add("#你好，测试一下", sender="parent")
    bot.poll_once()
    check("# 开头自测消息触发回复", len(srv.notes) == n_before + 4, f"{len(srv.notes)}")

    n_now = len(srv.notes)
    bot.ask_ai = lambda q: None
    srv.add("明天停课一天")
    bot.poll_once()
    check("AI 失败时不发送", len(srv.notes) == n_now + 1, f"{len(srv.notes)}")
    check("AI 失败进入重试队列", len(bot.pending) == 1, str(bot.pending))

    bot.ask_ai = lambda q: "收到，谢谢老师告知。"
    bot.poll_once()
    check("重试队列补发成功", len(srv.notes) == n_now + 2, f"{len(srv.notes)}")
    check("补发后队列清空", not bot.pending)

    def boom(*a, **k):
        raise RuntimeError("模拟断网")
    bot._request = boom
    for _ in range(3):
        bot.poll_once()
    check("接口异常被吞掉，进程不崩", True)

    bot._request = srv.request
    old_msg = M.normalize_message({"uid": "very-old", "content": "三天前的留言",
                                   "senderType": "teacher",
                                   "createTime": int((time.time() - 3 * 86400) * 1000)}, 0)
    cfg["max_message_age_seconds"] = 1800
    bot4 = M.SeewoBot(cfg, base, logger)
    check("超时旧留言被判定为不回复", bot4._build_plan(old_msg) is None)
    cfg["max_message_age_seconds"] = 0
    bot4.max_age = 0
    check("关闭时效限制后同一消息可回复", bot4._build_plan(old_msg) is not None)

    cfg["dry_run"] = True
    bot3 = M.SeewoBot(cfg, base, logger)
    bot3._request = srv.request
    bot3.ask_ai = lambda q: "空跑回复"
    srv.add("再来一条学校留言")
    n_before = len(srv.notes)
    bot3.poll_once()
    check("dry_run 不写入服务器", len(srv.notes) == n_before, f"{len(srv.notes)}")

    close_logs()

print("== 8. 真实响应形态（scData + senderUid 推断）==")
import base64

PARENT = "parent-uid-placeholder"
CHILD = "child-uid-placeholder"


def sc(payload):
    return {"data": "scData:" + base64.b64encode(
        json.dumps(payload, ensure_ascii=False).encode("utf-8")).decode("ascii"),
        "message": "操作成功", "statusCode": 200}


real = sc({"result": [
    {"id": "2116342254711488513", "content": "1111", "senderUid": PARENT,
     "receiverUid": CHILD, "createTime": 1793410287000, "type": 1, "status": 2,
     "replies": [], "options": []},
    {"id": "2116345680571772930", "content": "1111", "senderUid": PARENT,
     "receiverUid": CHILD, "createTime": 1793411104000, "type": 1, "status": 2,
     "replies": [], "options": []},
], "pageSize": 20, "page": 1, "totalCount": 2})

check("scData 解包", isinstance(M.unwrap_payload(real).get("data"), dict))
lst, path = M.find_message_list(M.unwrap_payload(real))
check(f"解析结果数组 @ {path}", path == "$.data.result" and len(lst) == 2)
check("statusCode=200 判成功", M.is_api_success(real, {"0", "200"}))
check("scData 内容是合法 JSON 字符串(不被误伤)",
      isinstance(M.unwrap_payload({"content": '{"a":1}'}).get("content"), str))

with tempfile.TemporaryDirectory() as td:
    base = Path(td)
    cfg = M.load_config(base)
    cfg["parent_uid"] = PARENT
    cfg["child_uid"] = CHILD
    logger = M.setup_logging(base, cfg)
    b = M.SeewoBot(cfg, base, logger)
    ms = b._normalize_all(lst)
    check("无 senderType 时按 senderUid 推断为家长", all(m["sender_type"] == "parent" for m in ms),
          str([m["sender_type"] for m in ms]))
    check("家长普通消息不触发", b._build_plan(M.pick_latest(ms)) is None)

    child_raw = {"id": "9001", "content": "老师说明天带彩笔", "senderUid": CHILD,
                 "receiverUid": PARENT, "createTime": int(time.time() * 1000), "type": 1}
    cm = b._normalize_all([child_raw])[0]
    check("孩子从班牌发的消息推断为 student", cm["sender_type"] == "student", cm["sender_type"])
    plan = b._build_plan(cm)
    check("孩子消息触发回复", plan is not None and plan["question"] == "老师说明天带彩笔", str(plan))

    teacher_raw = {"id": "9002", "content": "请明天带跳绳", "senderUid": "teacher-uid-xxx",
                   "receiverUid": PARENT, "createTime": int(time.time() * 1000), "type": 1}
    tm = b._normalize_all([teacher_raw])[0]
    check("老师消息（未知 senderUid）也触发回复", b._build_plan(tm) is not None)

    self_test = {"id": "9003", "content": "#你好", "senderUid": PARENT,
                 "receiverUid": CHILD, "createTime": int(time.time() * 1000), "type": 1}
    stm = b._normalize_all([self_test])[0]
    st_plan = b._build_plan(stm)
    check("# 自测在真实 senderUid 结构下也触发", st_plan is not None and st_plan["question"] == "你好")
    close_logs()

print("== 9. cookie 规整 / 打码 / 参数脱敏 ==")
raw_cookie = '  Cookie: x-auth-appCode=abc; x-auth-token=<抓包复制这一段>; x-auth-userType=parents \r\n'
nc = M.normalize_cookie(raw_cookie)
check("去 Cookie: 前缀与换行", nc.startswith("x-auth-appCode=abc"), nc)
check("分号后单空格规整", nc.count("; ") == 2 and "\n" not in nc, nc)
check("保留 token", "x-auth-token=<抓包复制这一段>" in nc)
check("空 cookie 安全", M.normalize_cookie("   ") == "")
check("长串打码", "****" in M.mask_secret("a" * 400) and "a" * 400 not in M.mask_secret("a" * 400))
check("短串打码", "****" in M.mask_secret("abc"))
check("空串打码", M.mask_secret("") == "(空)")
argv = ["--set-cookie", "x-auth-token=<抓包复制这一段>", "--once"]
masked = M.masked_argv(argv)
check("启动参数脱敏", "SECRET1234567890" not in " ".join(masked) and "--once" in masked, str(masked))
eq = M.masked_argv(["--set-key=sk-SECRET1234567890"])
check("等号写法脱敏", "SECRET1234567890" not in " ".join(eq), str(eq))

print("== 10. 配置热加载 / 未配 Key 的跳过策略 ==")
with tempfile.TemporaryDirectory() as td:
    base = Path(td)
    cfg = M.load_config(base)
    logger = M.setup_logging(base, cfg)
    bot = M.SeewoBot(cfg, base, logger)
    data = json.loads((base / "config.json").read_text(encoding="utf-8"))
    data["cookie"] = ("x-auth-appCode=seewo-campus-mobile-miniprogram-app; "
                      "connect.magick=<抓包复制这一段>; x-auth-token=<抓包复制这一段>; "
                      "x-auth-schoolUid=<抓包复制这一段>; x-org-uid=<抓包复制这一段>; "
                      "x-auth-userType=parents")
    data["deepseek_api_key"] = "sk-new-key-123456"
    data["poll_interval"] = 9
    time.sleep(0.05)
    M.save_json(base / "config.json", data)
    bot._cfg_mtime = 0          # 直接清掉上次记录，避免文件系统时间精度影响
    bot._maybe_reload_config()
    check("热加载 DeepSeek Key", bot._has_ai_key())
    check("热加载轮询间隔", bot.interval == 9, str(bot.interval))
    check("会话头带 cookie", "x-auth" in str(bot.session.headers.get("Cookie", "")))

    # 未配 Key：新消息直接跳过，不发、不进重试队列
    (base / "state.json").unlink(missing_ok=True)
    cfg3 = M.load_config(base)
    cfg3["deepseek_api_key"] = M.PLACEHOLDER_KEY
    cfg3["max_message_age_seconds"] = 0
    bot3 = M.SeewoBot(cfg3, base, logger)
    srv3 = FakeServer()
    bot3._request = srv3.request
    bot3.ask_ai = lambda q: "不该被调用"
    hello = srv3.add("明天带水彩笔", sender="student")
    bot3.poll_once()
    n0 = len(srv3.notes)
    srv3.add("记得交作业", sender="student")
    bot3.poll_once()
    check("未配 Key 时不发送", len(srv3.notes) == n0 + 1, f"{n0}->{len(srv3.notes)}")
    check("未配 Key 时不进重试队列", not bot3.pending, str(bot3.pending))
    check("未配 Key 时游标仍推进", bot3.state.get("last_id") != hello["uid"])
    close_logs()

print("== 11. 对话上下文 + #clear 指令 ==")
with tempfile.TemporaryDirectory() as td:
    base = Path(td)
    cfg = M.load_config(base)
    cfg["deepseek_api_key"] = "sk-test"
    cfg["max_message_age_seconds"] = 0
    logger = M.setup_logging(base, cfg)
    bot = M.SeewoBot(cfg, base, logger)
    srv = FakeServer()
    bot._request = srv.request
    canned = iter(["第一条回复内容", "第二条回复内容"])
    bot.ask_ai = lambda q: next(canned, "兜底回复")

    srv.add("学校通知一", sender="student")
    bot.poll_once()                                     # 建基线
    srv.add("问题一", sender="student")
    bot.poll_once()
    check("回复成功后写入上下文(一问一答)", len(bot.history) == 2, str(bot.history))
    check("上下文内容正确",
          bot.history[0] == {"role": "user", "content": "问题一"} and
          bot.history[1] == {"role": "assistant", "content": "第一条回复内容"},
          str(bot.history))

    for word in ("clear", "CLEAR", " clear! ", "清空", "清除上下文"):
        check(f"识别 #{word}", bot._is_clear_command(word) is True)
    check("普通文本不误判",
          bot._is_clear_command("clearx") is False and bot._is_clear_command("你好") is False)

    school_clear = M.normalize_message(
        {"id": "sc1", "content": "#clear", "senderUid": "teacher-x",
         "createTime": int(time.time() * 1000)}, 0)
    plan = bot._build_plan(school_clear)
    check("学校方发的 #clear 不当作指令", bool(plan) and plan.get("action") == "ai", str(plan))

    student_clear = M.normalize_message(
        {"id": "sc2", "content": "#clear", "senderType": "student",
         "createTime": int(time.time() * 1000)}, 0)
    st_plan = bot._build_plan(student_clear)
    check("班牌学生端发的 #clear 正确识别为清空指令",
          bool(st_plan) and st_plan.get("action") == "clear", str(st_plan))

    n_before = len(srv.notes)
    srv.add("#clear", sender="parent")
    bot.poll_once()
    check("#clear 清空上下文", bot.history == [], str(bot.history))
    check("#clear 回一条确认", len(srv.notes) == n_before + 2, f"{n_before}->{len(srv.notes)}")
    if len(srv.notes) > n_before + 1:
        check("确认语内容", srv.notes[-1]["content"] == "已清空对话上下文。",
              srv.notes[-1]["content"])
    check("确认语不写进上下文", bot.history == [])

    # 班牌端发送 #clear 端到端验证
    bot._append_context("班牌问题", "班牌回答")
    srv.add("#clear", sender="student")
    bot.poll_once()
    check("班牌端发 #clear 也能清空上下文", bot.history == [], str(bot.history))

    bot._append_context("再来一次", "好的收到")
    bot2 = M.SeewoBot(cfg, base, logger)
    check("上下文落盘并在新实例加载", len(bot2.history) == 2, str(bot2.history))

    cfg["context_turns"] = 2
    bot2.cfg["context_turns"] = 2
    base_turns = len(bot2.history) // 2
    for i in range(4):
        bot2._append_context(f"q{i}", f"a{i}")
    check("上下文不再按轮数截断", len(bot2.history) == (base_turns + 4) * 2,
          str(len(bot2.history)))
    check("历史顺序正确（最早的在最前）", bot2.history[0]["content"] == "再来一次",
          bot2.history[0]["content"])

    # 超过阈值 → 压成摘要，只留最近几轮
    bot2.cfg["context_compress_after_turns"] = 3
    bot2.cfg["context_compress_keep_turns"] = 2
    bot2._summarize_turns = lambda old: "测试摘要：之前聊过 q0-q3"
    for i in range(4):
        bot2._append_context(f"z{i}", f"b{i}")
    check("超过阈值触发压缩", bot2.summary.startswith("测试摘要"), bot2.summary)
    check("压缩后只保留最近 2 轮", len(bot2.history) == 4, str(len(bot2.history)))
    check("压缩后首条是保留段的第一条", bot2.history[0]["content"] == "z2",
          bot2.history[0]["content"])

    captured = {}

    class FakeResp:
        status_code = 200
        text = ""

        def json(self):
            return {"choices": [{"message": {"content": "好的"}}], "usage": {}}

    def fake_post(url, json=None, headers=None, timeout=None, verify=None):
        captured["payload"] = json
        return FakeResp()

    bot2.ai_session.post = fake_post
    bot2.ask_ai("新问题")
    msgs = captured.get("payload", {}).get("messages") or []
    check("请求里带上了 system + 上下文 + 当前问题",
          len(msgs) == 1 + len(bot2.history) + 1, str(len(msgs)))
    check("默认猫娘模式下包含 system 消息与时间注入",
          msgs[0]["role"] == "system" and "Nano" in msgs[0]["content"] and "当前系统时间" in msgs[0]["content"],
          str(msgs[0]["role"]))
    check("摘要写进了 system 消息", "测试摘要" in msgs[0]["content"], str(msgs[0]["content"][-60:]))
    check("历史顺序正确", len(msgs) > 1 and msgs[1]["content"] == "z2", str(msgs[1:2]))
    check("默认思考参数为 medium",
          captured.get("payload", {}).get("thinking") == {"type": "enabled"}
          and captured.get("payload", {}).get("reasoning_effort") == "medium",
          str(captured.get("payload", {}).get("reasoning_effort")))
    check("默认不传 max_tokens（不设上限）",
          "max_tokens" not in captured.get("payload", {}),
          str(captured.get("payload", {}).get("max_tokens")))

    check("CLI 清空返回清理条数", bot2.clear_context() == 4)
    check("清空会连摘要一起清掉", bot2.summary == "", bot2.summary)
    check("清空后 context 文件删除", not bot2.context_path.exists())
    close_logs()

print("== 12. 提示词模式（默认猫娘 / 切换普通模式 / 时间注入）+ 智能截断 ==")
with tempfile.TemporaryDirectory() as td:
    base = Path(td)
    cfg = M.load_config(base)
    check("默认 persona_mode 为 catgirl", cfg["persona_mode"] == "catgirl", repr(cfg["persona_mode"]))
    check("默认模板为透传", cfg["user_prompt_template"] == "{content}",
          repr(cfg["user_prompt_template"]))
    cfg["deepseek_api_key"] = "sk-test"
    logger = M.setup_logging(base, cfg)
    bot = M.SeewoBot(cfg, base, logger)

    captured = {}

    class FakeResp:
        status_code = 200
        text = ""

        def json(self):
            return {"choices": [{"message": {"content": "好的"}}], "usage": {}}

    def fake_post(url, json=None, headers=None, timeout=None, verify=None):
        captured["payload"] = json
        return FakeResp()

    bot.ai_session.post = fake_post
    bot.ask_ai("明天要带美术工具吗")
    msgs = captured["payload"]["messages"]
    check("默认猫娘模式发送 system 消息", msgs[0]["role"] == "system" and "Setsuna" in msgs[0]["content"])
    check("正文原样透传", msgs[-1]["content"] == "明天要带美术工具吗", msgs[-1]["content"])

    # 切到普通模式且关闭时间注入时，完全不发 system 消息
    bot.cfg["persona_mode"] = "normal"
    bot.cfg["inject_time"] = False
    bot.cfg["agent_shell_enabled"] = False      # 关掉工具，避免安全规则混进 system 消息
    bot.cfg["agent_file_enabled"] = False
    bot.ask_ai("纯透传测试")
    msgs_plain = captured["payload"]["messages"]
    check("普通模式+关时间注入时不发 system 消息",
          len(msgs_plain) == 1 and msgs_plain[0]["role"] == "user", str(msgs_plain))

    # 显式配了 system_prompt 后优先使用
    bot.cfg["system_prompt"] = "你是家长"
    bot.ask_ai("测试")
    msgs2 = captured["payload"]["messages"]
    check("配了 system_prompt 就优先带上",
          msgs2[0] == {"role": "system", "content": "你是家长"}, str(msgs2[0]))

    long_text = "好的老师，我先了解一下情况，孩子今天回来说作业不多，我看看是不是他记错了，明天我再跟您确认一下，谢谢。"
    cut = M.clean_reply(long_text, 40)
    check("超长按句读截断且不留半句", len(cut) <= 40 and cut[-1] in "。！？…", f"{len(cut)}: {cut}")
    check("短文本不被截断", M.clean_reply("收到，谢谢老师。", 80) == "收到，谢谢老师。")
    check("max_chars=0 不截断", len(M.clean_reply(long_text, 0)) == len(long_text))
    close_logs()

print("== 13. 一轮收到多条新留言 ==")
with tempfile.TemporaryDirectory() as td:
    base = Path(td)
    cfg = M.load_config(base)
    cfg["deepseek_api_key"] = "sk-test"
    cfg["max_message_age_seconds"] = 0
    logger = M.setup_logging(base, cfg)
    bot = M.SeewoBot(cfg, base, logger)
    srv = FakeServer()
    bot._request = srv.request
    bot.ask_ai = lambda q: f"回复:{q[:12]}"

    srv.add("基线消息", sender="student")
    bot.poll_once()
    n0 = len(srv.notes)

    srv.add("第一条", sender="student")
    srv.add("第二条", sender="student")
    srv.add("第三条", sender="student")
    bot.poll_once()
    check("连发三条全部回复", len(srv.notes) == n0 + 6, f"{n0}->{len(srv.notes)}")
    check("按时间顺序回复", srv.notes[-3]["content"].startswith("回复:第一条"), srv.notes[-3]["content"])
    check("最后一条也回了", srv.notes[-1]["content"].startswith("回复:第三条"), srv.notes[-1]["content"])
    check("游标停在最后一条回复", bot.state["last_id"] == srv.notes[-1]["uid"], bot.state["last_id"])

    bot.cfg["max_replies_per_poll"] = 2
    a = srv.add("A", sender="student")
    srv.add("B", sender="student")
    srv.add("C", sender="student")
    n1 = len(srv.notes)
    bot.poll_once()
    check("单轮上限生效（只回最近 2 条）", len(srv.notes) == n1 + 2, f"{n1}->{len(srv.notes)}")
    check("跳过的那条不回复但记游标", a["uid"] in (bot.state.get("seen_ids") or []))
    close_logs()

print("== 14. 多账号 profile 隔离 ==")
for bad in ("../x", "a/b", "a\\b", "c:test"):
    rejected = False
    try:
        M.profile_slug(bad)
    except ValueError:
        rejected = True
    check(f"拒绝非法 profile 名 {bad!r}", rejected)
check("profile 名小写规范化", M.profile_slug("TongXue") == "tongxue", M.profile_slug("TongXue"))
check("中文 profile 名可用", M.profile_slug("同学") == "同学", M.profile_slug("同学"))

blank = M.blank_config()
check("空白 profile 不带别人的 cookie/uid",
      blank["cookie"] == "" and blank["parent_uid"] == "" and blank["child_uid"] == "",
      str(blank["cookie"]))

with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    original_exe_dir = M.exe_dir
    M.exe_dir = lambda: root          # type: ignore[assignment]
    try:
        d1 = M.app_dir("alice")
        d2 = M.app_dir("bob")
        check("两个 profile 各自独立目录",
              d1 != d2 and d1.parent.name == "profiles" and d2.parent.name == "profiles",
              f"{d1} | {d2}")
        c1 = M.load_config(d1, blank=True)
        c2 = M.load_config(d2, blank=True)
        check("新 profile 生成的是空白配置", c1["cookie"] == "" and c2["cookie"] == "", repr(c1["cookie"]))
        c1["cookie"] = "x-auth-token=<抓包复制这一段>"
        c1["parent_uid"] = "p-alice"
        M.save_json(d1 / "config.json", c1)
        check("写 alice 不影响 bob", M.load_config(d2)["cookie"] == "",
              M.load_config(d2)["cookie"])
        (d1 / "state.json").write_text('{"last_id": "a1"}', encoding="utf-8")
        check("state 也隔离", not (d2 / "state.json").exists())
        (d1 / "context.json").write_text('{"history": []}', encoding="utf-8")
        check("context 也隔离", not (d2 / "context.json").exists())
        check("profile 目录名 = 规范化后的名字", d1.name == "alice", d1.name)
    finally:
        M.exe_dir = original_exe_dir     # type: ignore[assignment]

check("不同 profile 的互斥体名不同", M.mutex_name("alice") != M.mutex_name("bob"))
check("worker / watchdog 互斥体也不同",
      M.mutex_name("alice", "worker") != M.mutex_name("alice", "watchdog"))
check("worker 启动命令带 profile",
      "--profile" in M._worker_command("alice") and "alice" in M._worker_command("alice"),
      str(M._worker_command("alice")))
check("默认 profile 命令不带 --profile", "--profile" not in M._worker_command(""),
      str(M._worker_command("")))

print("== 15. #指令切换人设 + 分段输出 + 联网搜索工具循环 ==")
with tempfile.TemporaryDirectory() as td:
    base = Path(td)
    cfg = M.load_config(base)
    cfg["deepseek_api_key"] = "sk-test"
    cfg["max_message_age_seconds"] = 0
    cfg["segment_delay_seconds"] = [0, 0]
    logger = M.setup_logging(base, cfg)
    bot = M.SeewoBot(cfg, base, logger)
    srv = FakeServer()
    bot._request = srv.request

    # 15.1 基线初始化
    srv.add("基线", sender="student")
    bot.poll_once()

    # 15.2 班牌发送 #普通 切换人设并清空上下文
    bot._append_context("历史问题", "历史回答")
    check("切换前有上下文", len(bot.history) == 2)
    srv.add("#普通", sender="student")
    bot.poll_once()
    check("#普通 切换 persona_mode=normal", bot.cfg["persona_mode"] == "normal", bot.cfg["persona_mode"])
    check("#普通 持久化写入 config.json", M.load_config(base)["persona_mode"] == "normal")
    check("#普通 同时清空上下文", len(bot.history) == 0)

    # 15.3 班牌发送 #猫娘 切回猫娘人设
    srv.add("#猫娘", sender="student")
    bot.poll_once()
    check("#猫娘 切换 persona_mode=catgirl", bot.cfg["persona_mode"] == "catgirl", bot.cfg["persona_mode"])

    # 15.4 家长发送 #切换 来回切换
    srv.add("#切换", sender="parent")
    bot.poll_once()
    check("#切换 从 catgirl 切到 normal", bot.cfg["persona_mode"] == "normal", bot.cfg["persona_mode"])

    # 15.5 分段输出测试（单条严格 <= 200 字符）
    long_reply = "第一段内容，这里用来测试分段发送功能。" * 25  # 475 字符
    segs = M.split_reply_segments(long_reply, 190)
    check("长回复自动拆分为 3 段", len(segs) == 3, f"len={len(segs)}")
    check("每段均带序号前缀且严格 <= 200 字符",
          all(len(s) <= 200 and s.startswith(f"({i+1}/{len(segs)}) ") for i, s in enumerate(segs)),
          str([len(s) for s in segs]))

    bot.ask_ai = lambda q: long_reply
    n_before = len(srv.notes)
    srv.add("请写一篇长文章", sender="student")
    bot.poll_once()
    check("长回复分段发送成功（新增 1 条提问 + 3 条分段回复）",
          len(srv.notes) == n_before + 1 + 3, f"{n_before}->{len(srv.notes)}")
    check("分段回复全部记入 self_sent 指纹防自触发",
          all(bot._is_self_sent(n["content"]) for n in srv.notes[-3:]))
    # 紧接着再轮询一轮，确保不会把刚才发出的 3 段当成新消息触发自问自答
    n_after_seg = len(srv.notes)
    bot.poll_once()
    check("分段发送后下一轮轮询不触发自回复", len(srv.notes) == n_after_seg)

    # 15.6 联网搜索 function call 多轮循环测试
    bot2 = M.SeewoBot(cfg, base, logger)
    call_seq = []

    class FakeToolResp:
        def __init__(self, data):
            self.status_code = 200
            self.text = ""
            self._data = data

        def json(self):
            return self._data

    def fake_search_post(url, json=None, headers=None, timeout=None, verify=None):
        call_seq.append((url, json))
        if url.endswith("/v1/tools/search"):
            return FakeToolResp({
                "results": [
                    {"title": "今日科技新闻", "url": "https://example.com/news", "snippet": "DeepSeek 发布最新搜索工具接口"}
                ]
            })
        # /chat/completions
        msgs = json.get("messages", [])
        if any(m.get("role") == "tool" for m in msgs):
            return FakeToolResp({
                "choices": [{"message": {"content": "根据联网搜索，今日科技新闻是 DeepSeek 发布了搜索工具接口。"}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 20},
            })
        return FakeToolResp({
            "choices": [{
                "message": {
                    "role": "assistant",
                    "content": "",
                    "reasoning_content": "先搜一下今天的新闻",
                    "tool_calls": [{
                        "id": "call_001",
                        "type": "function",
                        "function": {
                            "name": "web_search",
                            "arguments": '{"query": "今日科技新闻"}',
                        },
                    }],
                }
            }],
            "usage": {"prompt_tokens": 30, "completion_tokens": 15},
        })

    bot2.ai_session.post = fake_search_post
    ans = bot2.ask_ai("今天有什么科技新闻？")
    check("联网搜索触发 3 次 HTTP 调用（首轮->search->次轮）", len(call_seq) == 3, str(len(call_seq)))
    check("联网搜索最终返回整合后的回答", "DeepSeek" in ans, ans)
    close_logs()

print("== 16. 分时段轮询（06:30-22:30 6s / 22:30-06:30 300s）+ 新消息后 2 分钟加速至 3s ==")
from datetime import datetime as _dt

check("HH:MM 解析 06:30 -> 390", M.parse_hhmm("06:30") == 390)
check("HH:MM 解析 22:30 -> 1350", M.parse_hhmm("22:30") == 1350)
check("HH:MM 解析 24:00 -> 1440", M.parse_hhmm("24:00") == 1440)
check("非法时间返回 None", M.parse_hhmm("25:10") is None and M.parse_hhmm("abc") is None)

sched_cfg = dict(M.DEFAULT_CONFIG)
# 日间测试：06:30, 12:00, 22:29
for hh, mm in ((6, 30), (12, 0), (22, 29)):
    iv, lbl, is_b = M.resolve_poll_interval(sched_cfg, now_dt=_dt(2026, 11, 7, hh, mm, 0))
    check(f"日间 {hh:02d}:{mm:02d} 匹配 6s", iv == 6 and not is_b and "日间活跃" in lbl, f"{iv}s {lbl}")

# 夜间跨午夜测试：22:30, 23:59, 00:05, 06:29
for hh, mm in ((22, 30), (23, 59), (0, 5), (6, 29)):
    iv, lbl, is_b = M.resolve_poll_interval(sched_cfg, now_dt=_dt(2026, 11, 7, hh, mm, 0))
    check(f"夜间 {hh:02d}:{mm:02d} 匹配 300s", iv == 300 and not is_b and "夜间低频" in lbl, f"{iv}s {lbl}")

# 热聊加速测试：日间收到消息后 120s 内 -> 3s；超过 120s -> 恢复 6s
iv_b1, lbl_b1, is_b1 = M.resolve_poll_interval(
    sched_cfg, now_dt=_dt(2026, 11, 7, 10, 0, 0), last_active_ts=1000.0, now_ts=1050.0
)
check("日间收到新消息后 50s 内加速至 3s", iv_b1 == 3 and is_b1 and "热聊加速" in lbl_b1, f"{iv_b1}s {lbl_b1}")
iv_b2, lbl_b2, is_b2 = M.resolve_poll_interval(
    sched_cfg, now_dt=_dt(2026, 11, 7, 10, 0, 0), last_active_ts=1000.0, now_ts=1125.0
)
check("日间超过 120s 后恢复 6s", iv_b2 == 6 and not is_b2, f"{iv_b2}s {lbl_b2}")

# 热聊加速测试：夜间（原本 300s）收到消息后 120s 内同样加速至 3s；超过 120s 恢复 300s
iv_n1, lbl_n1, is_n1 = M.resolve_poll_interval(
    sched_cfg, now_dt=_dt(2026, 11, 7, 23, 30, 0), last_active_ts=2000.0, now_ts=2090.0
)
check("夜间收到新消息后 90s 内同样提速至 3s", iv_n1 == 3 and is_n1, f"{iv_n1}s {lbl_n1}")
iv_n2, lbl_n2, is_n2 = M.resolve_poll_interval(
    sched_cfg, now_dt=_dt(2026, 11, 7, 23, 30, 0), last_active_ts=2000.0, now_ts=2130.0
)
check("夜间超过 120s 后恢复 300s", iv_n2 == 300 and not is_n2, f"{iv_n2}s {lbl_n2}")

# 字符串简写格式与暂停时段测试
short_sched = M.normalize_poll_schedule("白天@07:00-21:00=6, 深夜@21:00-07:00=0")
check("简写字符串解析支持标签与暂停(0s)",
      len(short_sched) == 2 and short_sched[0]["interval"] == 6 and short_sched[1]["interval"] == 0,
      str(short_sched))

# 端到端验证：家长普通消息不触发热聊加速，学生/学校/自测消息触发 120s 热聊加速
with tempfile.TemporaryDirectory() as td:
    base = Path(td)
    cfg = M.load_config(base)
    cfg["deepseek_api_key"] = "sk-test"
    cfg["max_message_age_seconds"] = 0
    logger = M.setup_logging(base, cfg)
    bot = M.SeewoBot(cfg, base, logger)
    srv = FakeServer()
    bot._request = srv.request
    bot.ask_ai = lambda q: f"回复：{q}"

    srv.add("基线", sender="teacher")
    bot.poll_once()
    check("建基线不触发热聊加速", bot._last_active_msg_ts == 0.0)

    srv.add("家长普通发言不触发回复", sender="parent")
    bot.poll_once()
    check("家长普通消息不触发热聊加速", bot._last_active_msg_ts == 0.0)

    srv.add("放学几点接我？", sender="student")
    bot.poll_once()
    check("学生新留言触发热聊加速时间戳", bot._last_active_msg_ts > 0.0)
    cur_iv, cur_lbl, is_burst = bot.current_poll_plan()
    check("触发后当前生效轮询间隔为 3s 热聊加速", cur_iv == 3 and is_burst, f"{cur_iv}s {cur_lbl}")
    close_logs()

print()

print("== 冒烟：放歌候选过滤 / 排序 ==")
_songs = [
    {"bvid": "A", "title": "7小时合集", "seconds": 25142, "author": "合集君"},
    {"bvid": "B", "title": "青花瓷", "seconds": 240, "author": "VV音乐局"},
    {"bvid": "C", "title": "稻香", "seconds": 224, "author": "音乐私藏馆"},
    {"bvid": "D", "title": "太短", "seconds": 3, "author": "谁"},
]
kept = M.filter_song_candidates(_songs, 360)
check("过滤超长与过短", [c["bvid"] for c in kept] == ["B", "C"], [c["bvid"] for c in kept])
check("不限时长时全保留", len(M.filter_song_candidates(_songs, 0)) == 4)
ordered = M.filter_song_candidates(_songs, 360, ["音乐私藏馆", "VV音乐局"])
check("优先 UP 主排最前", [c["bvid"] for c in ordered] == ["C", "B"], [c["bvid"] for c in ordered])
check("全部超长时返回空", M.filter_song_candidates(
    [{"bvid": "X", "seconds": 9999, "author": "a"}], 360) == [])
check("解析多个 UP 主", M.parse_author_list("A/B、C") == ["A", "B", "C"])
check("时长字符串解析", (M._parse_mmss("4:00"), M._parse_mmss("1:02:03")) == (240, 3723))

print("== 冒烟：发图批量审查选择（不联网）==")
with tempfile.TemporaryDirectory() as td:
    base2 = Path(td)
    cfg2 = M.load_config(base2)
    cfg2["parent_uid"] = PARENT
    cfg2["child_uid"] = CHILD
    logger2 = M.setup_logging(base2, cfg2)
    bot2 = M.SeewoBot(cfg2, base2, logger2)
    bot2.cfg["image_search_enabled"] = True
    bot2.cfg["image_min_score"] = 65

    fake = [{"url": "https://x/1.jpg", "thumb": ""},
            {"url": "https://x/2.jpg", "thumb": ""}]
    _orig_search = M.search_image_candidates
    M.search_image_candidates = lambda *a, **k: fake
    try:
        def _fake_download(url, thumb=""):
            # 第二张图给个不同的内容，方便审查函数区分
            tail = b"SECOND" if "2.jpg" in url else b"FIRST"
            return (b"\x89PNG" + tail + b"0" * 400, "image/png", "")

        bot2.download_image = _fake_download
        bot2.review_image = lambda data, ctype, q: (
            (True, 90, "相关") if b"SECOND" in data else (False, 40, "不相关"))
        sent = []
        bot2.send_image_note = lambda url, caption="", data=None, ctype="": (
            sent.append(url) or "ok")
        st, url = bot2.pick_and_send_image("柯基")
        check("跳过低分选高分", st == "ok" and sent and sent[0] == "https://x/2.jpg",
              f"{st} {sent}")
        check("只发一次", len(sent) == 1, len(sent))
    finally:
        M.search_image_candidates = _orig_search
    close_logs()



print("== 冒烟：agent 工具（提醒/待办/命令/文件）==")
with tempfile.TemporaryDirectory() as td:
    base3 = Path(td)
    cfg3 = M.load_config(base3)
    logger3 = M.setup_logging(base3, cfg3)
    bot3 = M.SeewoBot(cfg3, base3, logger3)
    fired = []
    bot3.send_note = lambda text: (fired.append(text) or "ok")

    def _tool(name, args=None):
        tc = {"function": {"name": name,
                           "arguments": json.dumps(args or {}, ensure_ascii=False)}}
        return json.loads(bot3._execute_tool_call(
            tc, "测试", "https://api.deepseek.com", "sk-x"))

    rc = _tool("run_command", {"command": "echo agent-ok"})
    check("命令能跑", rc.get("code") == 0 and "agent-ok" in (rc.get("stdout") or ""), rc)
    fp = base3 / "smoke.txt"
    check("文件能写", _tool("write_file", {"path": str(fp), "content": "hi"}).get("ok"))
    check("文件能读", _tool("read_file", {"path": str(fp)}).get("content") == "hi")
    check("文件能删", _tool("delete_file", {"path": str(fp)}).get("ok"))

    check("审计日志已写", (base3 / "agent.log").exists())
    close_logs()


print("== 冒烟：GUI 操控 ==")
with tempfile.TemporaryDirectory() as td:
    base4 = Path(td)
    cfg4 = M.load_config(base4)
    cfg4["agent_gui_enabled"] = True
    logger4 = M.setup_logging(base4, cfg4)
    bot4 = M.SeewoBot(cfg4, base4, logger4)
    shot = bot4.capture_screen()
    check("截屏能拿到文件", bool(shot.get("ok")) and Path(shot.get("path", "")).exists(), shot)
    check("截屏有尺寸信息", bool(shot.get("size")))
    check("点击返回 ok", bot4.click_at(10, 10, "left").get("ok"))
    check("关闭后受开关控制", (cfg4.__setitem__("agent_gui_enabled", False),
                              bot4.click_at(10, 10).get("ok") == False)[1])
    close_logs()

print("== 冒烟：动图分段计划 ==")
check("默认只发 1 段", M.plan_gif_segments(10, 3, 1) == [(10, 3)])
check("3 段依次接上", M.plan_gif_segments(5, 3, 3) == [(5, 3), (8, 3), (11, 3)])
check("段数被上限截住", len(M.plan_gif_segments(0, 3, 99, max_segments=3)) == 3)
check("超过片尾的段被砍掉",
      M.plan_gif_segments(0, 5, 3, duration=10) == [(0, 5), (5, 5)])
check("起点已在片尾外仍给一段（别返回空）",
      M.plan_gif_segments(100, 3, 2, duration=50) == [(100, 3)])
check("负数/0 段数当 1 段", M.plan_gif_segments(0, 3, 0) == [(0, 3)])
check("段时长至少 1 秒", M.plan_gif_segments(0, 0, 1) == [(0, 1)])
_import = __import__("inspect")
check("send_gif 接受 segments 参数",
      "segments" in _import.signature(M.SeewoBot.send_gif).parameters)
check("send_gif 接受 whole 参数",
      "whole" in _import.signature(M.SeewoBot.send_gif).parameters)
check("配置里有 gif_max_segments", "gif_max_segments" in M.DEFAULT_CONFIG)
check("最长能切 60 秒", M.DEFAULT_CONFIG.get("gif_max_seconds") == 60)
check("整段发送最多 8 条", M.DEFAULT_CONFIG.get("gif_max_segments") == 8)

_b3 = M.gif_budget_bytes(3, 3 * 1024 * 1024, 350 * 1024, 24 * 1024 * 1024)
_b10 = M.gif_budget_bytes(10, 3 * 1024 * 1024, 350 * 1024, 24 * 1024 * 1024)
_b60 = M.gif_budget_bytes(60, 3 * 1024 * 1024, 350 * 1024, 24 * 1024 * 1024)
check("3 秒仍是 3MB 预算", _b3 == 3 * 1024 * 1024, _b3)
check("10 秒放宽到 3.5MB", _b10 == 10 * 350 * 1024, _b10)
check("60 秒给到 21MB", _b60 == 60 * 350 * 1024, _b60)
check("超长也不破硬顶",
      M.gif_budget_bytes(600, 3 * 1024 * 1024, 350 * 1024, 24 * 1024 * 1024)
      == 24 * 1024 * 1024)
check("硬顶比基础值小时不返 0",
      M.gif_budget_bytes(60, 5 * 1024 * 1024, 0, 1024) == 5 * 1024 * 1024)

print("== 冒烟：镜像测速排序 ==")
check("空列表不炸", M.rank_stream_urls([]) == [])
check("单地址直接返回（不测速）", M.rank_stream_urls(["a"]) == ["a"])
_speeds = {"slow": 30.0, "fast": 500.0, "dead": 0.0}
_orig_probe = M._probe_stream_speed
M._probe_stream_speed = lambda u, want=0, timeout=0: _speeds.get(u, 0.0)
try:
    check("快的排前面、测不出的垫底",
          M.rank_stream_urls(["slow", "dead", "fast"]) == ["fast", "slow", "dead"])
finally:
    M._probe_stream_speed = _orig_probe
check("动图取流前会排序", "rank_stream_urls" in __import__("inspect").getsource(
    M.SeewoBot.make_gif))

print("== 冒烟：B站 函数完整性 ==")
_need = ("bili_search_video", "bili_video_urls", "bili_audio_urls", "bili_download_audio",
         "extract_bvid", "extract_page", "build_cover_grid", "_bili_session",
         "bili_cookie", "set_bili_cookie")
_missing = [n for n in _need if not hasattr(M, n)]
check("B站 函数齐全", not _missing, _missing)


print("== 冒烟：seewo_gif 纯函数 ==")
import seewo_gif as SG

_plan = SG.plan_variants(480, 12, 4)
check("档位首项就是请求值", _plan[0] == (480, 12, 4), _plan)
check("档位逐档变小", all(_plan[i][0] >= _plan[i+1][0] for i in range(len(_plan)-1)), _plan)
check("档位不低于下限", all(w >= 240 and f >= 8 and sec >= 2 for w, f, sec in _plan), _plan)
check("档位去重", len(_plan) == len(set(_plan)), _plan)

_lay = SG.grid_layout(5, cols=3, cell_w=320, cell_h=180)
check("九宫格坐标正确", _lay[0] == (0, 0) and _lay[1] == (320, 0) and _lay[3] == (0, 180), _lay)

_fake = {"data": {"dash": {"video": [
    {"height": 1080, "baseUrl": "u1080", "backupUrl": ["b1080"]},
    {"height": 480, "baseUrl": "u480", "backupUrl": ["b480"]},
    {"height": 360, "baseUrl": "u360", "backupUrl": []},
]}}}
_pick = SG.pick_video_streams(_fake, max_height=480)
check("选流优先 ≤480 且带备用", _pick[:2] == ["u480", "b480"], _pick)
check("没有合适的就退回任意", SG.pick_video_streams(_fake, max_height=200)[0] == "u1080")

_aud = {"data": {"dash": {"audio": [
    {"bandwidth": 65000, "baseUrl": "a64"},
    {"bandwidth": 209000, "baseUrl": "a209", "backupUrl": ["b209"]},
]}}}
_au = SG.pick_audio_streams(_aud)
check("音频按码率从高到低", _au[0] == "a209" and "a64" in _au, _au)

_filt = SG.stack_filter(3, cols=3, cell_w=320, cell_h=180, font="")
check("拼图 filter 含 xstack", "xstack=inputs=3" in _filt and "0_0|320_0|640_0" in _filt)

# 真 ffmpeg：纯色图拼一张
if M.find_ffmpeg():
    import subprocess, tempfile
    with tempfile.TemporaryDirectory() as td:
        imgs = []
        for color in ("red", "green", "blue"):
            fp = Path(td) / f"{color}.png"
            subprocess.run([str(M.find_ffmpeg()), "-y", "-hide_banner", "-loglevel", "error",
                            "-f", "lavfi", "-i", f"color=c={color}:s=160x90:d=1",
                            "-frames:v", "1", str(fp)],
                           creationflags=0x08000000, timeout=30)
            imgs.append(fp.read_bytes())
        out = Path(td) / "grid.jpg"
        ok, err = SG.stack_images(str(M.find_ffmpeg()), imgs, out, cols=3)
        check("真实拼图成功", ok and out.exists() and out.stat().st_size > 1000, err)
else:
    print("  （没有 ffmpeg，跳过拼图实测）")

print("== 冒烟：GIF 预算与分段 ==")
_b = M.gif_budget_bytes(3, 3 * 1024 * 1024, 350 * 1024, 24 * 1024 * 1024)
check("短片走固定上限", _b == 3 * 1024 * 1024, _b)
_b2 = M.gif_budget_bytes(40, 3 * 1024 * 1024, 350 * 1024, 24 * 1024 * 1024)
check("长片按时长放宽", _b2 > 3 * 1024 * 1024, _b2)
check("不超过硬顶", M.gif_budget_bytes(999, 3 * 1024 * 1024, 350 * 1024, 5 * 1024 * 1024) == 5 * 1024 * 1024)

_plan = M.plan_gif_segments(0, 3, 4, max_segments=5)
check("多段按顺序排", _plan == [(0, 3), (3, 3), (6, 3), (9, 3)], _plan)
check("段数受上限约束", len(M.plan_gif_segments(0, 3, 9, max_segments=2)) == 2)
check("起点超过片尾的段被砍",
      M.plan_gif_segments(0, 3, 5, max_segments=5, duration=6) == [(0, 3), (3, 3)],
      M.plan_gif_segments(0, 3, 5, max_segments=5, duration=6))
check("至少返回一段", M.plan_gif_segments(0, 3, 0, max_segments=5) == [(0, 3)])

print("== 冒烟：workspace 清理 ==")
with tempfile.TemporaryDirectory() as td:
    base5 = Path(td)
    cfg5 = M.load_config(base5)
    logger5 = M.setup_logging(base5, cfg5)
    bot5 = M.SeewoBot(cfg5, base5, logger5)
    ws = bot5.gui_workspace()
    for i in range(25):
        f = ws / f"screen_{i:02d}.png"
        f.write_bytes(b"x")
        import os as _os
        _os.utime(f, (1_700_000_000 + i, 1_700_000_000 + i))
    removed = bot5.prune_workspace(keep=20)
    left = len(list(ws.glob("*.png")))
    check("清理到只剩 20 个", removed == 5 and left == 20, f"removed={removed} left={left}")
    check("保留的是最新的", (ws / "screen_24.png").exists() and not (ws / "screen_00.png").exists())
    close_logs()

print("== 冒烟：整段视频分段倍速 ==")
_sp, _cov, _pl, _n = M.fast_gif_plan(30, 11, 8, 10)
check("短片 1 倍速不凑满", _sp == 1.0 and _n == 3, f"{_sp}x {_n}条")

_sp, _cov, _pl, _n = M.fast_gif_plan(88, 11, 8, 10)
check("88 秒刚好 8 条 1 倍速", _sp == 1.0 and _n == 8 and _cov == 88, f"{_sp}x {_n}条")

_sp, _cov, _pl, _n = M.fast_gif_plan(300, 11, 8, 10)
check("5 分钟自动提速到 8 条", _n == 8 and abs(_sp - 3.41) < 0.05, f"{_sp}x {_n}条")
check("5 分钟完整覆盖", _cov == 300, _cov)

_sp, _cov, _pl, _n = M.fast_gif_plan(1800, 11, 8, 10)
check("30 分钟封顶 10 倍速", _sp == 10.0, _sp)
check("30 分钟只覆盖前 880 秒", _cov == 880 and _n == 8, f"{_cov}s {_n}条")

_gap_ok = all(_pl[i][0] + _pl[i][1] == _pl[i + 1][0] for i in range(len(_pl) - 1))
check("分段首尾相接无空隙", _gap_ok, _pl[:3])
check("分段不重叠", len({p[0] for p in _pl}) == len(_pl))

print("== 冒烟：AI 能力档位 ==")
_base = dict(M.DEFAULT_CONFIG)
_off = M.build_tools(dict(_base, agent_mode="off"), True)
check("off 一个工具都不挂", _off == [], len(_off))
_basic = [x["function"]["name"] for x in M.build_tools(dict(_base, agent_mode="basic"), True)]
check("basic 只有聊天相关", set(_basic) == {"web_search", "web_fetch", "send_image",
                                          "play_song", "gif_search", "send_gif"}, _basic)
_full = [x["function"]["name"] for x in M.build_tools(dict(_base, agent_mode="full"), True)]
check("full 含命令与屏幕", "run_command" in _full and "look_screen" in _full, len(_full))
check("乱写的档位按 full 处理",
      len(M.build_tools(dict(_base, agent_mode="乱写"), True)) == len(_full))
check("basic 不含危险工具", not ({"run_command", "write_file", "click"} & set(_basic)), _basic)
_no_ff = [x["function"]["name"] for x in M.build_tools(dict(_base, agent_mode="full"), False)]
check("没有 ffmpeg 就不挂放歌/动图",
      "play_song" not in _no_ff and "send_gif" not in _no_ff, _no_ff)

print("== 冒烟：wbi 签名与首页推荐映射 ==")
_img = "7cd084941338484aae1ad9425b84077c"
_sub = "4932caff0ff746eab6f01bf08b70ac45"
_mix = M.wbi_mixin_key(_img, _sub)
check("mixin key 长度 32", len(_mix) == 32, len(_mix))
check("key 不完整时返回空", M.wbi_mixin_key("abc", "def") == "")
_signed = M.wbi_sign({"z": "1", "a": 2, "bad": "x!'()*y"}, _mix, ts=1700000000)
check("签名带 wts 与 w_rid", _signed.get("wts") == "1700000000"
      and len(_signed.get("w_rid") or "") == 32, _signed)
check("过滤非法字符", "bad" in _signed and _signed["bad"] == "xy", _signed.get("bad"))
_signed2 = M.wbi_sign({"z": "1", "a": 2, "bad": "x!'()*y"}, _mix, ts=1700000000)
check("签名可复现", _signed == _signed2)

_raw = [
    {"bvid": "BV1xx411c7mD", "title": "<em>标题</em>", "duration": 95,
     "pic": "//i0.hdslb.com/a.jpg", "owner": {"name": "某UP"}},
    {"bvid": "", "title": "无 bvid", "duration": 1},
    {"bvid": "BV1yy411c7mD", "title": "第二条", "duration": 200,
     "pic": "http://i1.hdslb.com/b.jpg", "owner": {"name": "二号"}},
]
_mapped = M.map_feed_items(_raw, limit=5)
check("映射跳过无 bvid", len(_mapped) == 2, len(_mapped))
check("补全封面协议", _mapped[0]["cover"].startswith("https://"), _mapped[0]["cover"])
check("去 HTML 标签", _mapped[0]["title"] == "标题", _mapped[0]["title"])
check("带出 UP 主与时长", _mapped[1]["author"] == "二号" and _mapped[1]["seconds"] == 200)

print(f"结果: {ok_cnt} 通过, {fail_cnt} 失败")
sys.exit(1 if fail_cnt else 0)
