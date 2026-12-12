# -*- coding: utf-8 -*-
"""
B站 视频 → GIF 的纯逻辑与 ffmpeg 调用。

设计原则：
· 能算的（档位、布局、选流）都是纯函数，可以直接测；
· 只有真正跑 ffmpeg 的两个函数带副作用；
· 不 import seewo_autoreply，避免循环依赖，也方便单独测。
"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

CREATE_NO_WINDOW = 0x08000000
MIN_WIDTH = 240
MIN_FPS = 8
MIN_SECONDS = 2


# ---------------------------------------------------------------- 纯计算 --

def plan_variants(width: int, fps: int, seconds: int,
                  max_tries: int = 4) -> List[Tuple[int, int, int]]:
    """
    生成“从清晰到省体积”的参数档位，供体积超限时逐档重试。

    缩小顺序：先降宽度（观感损失最小）→ 再降帧率 → 最后缩短时长。
    返回去重后的 (宽, 帧率, 秒) 列表，第一个就是用户要求的原始档位。
    """
    w = max(MIN_WIDTH, int(width))
    f = max(MIN_FPS, int(fps))
    s = max(MIN_SECONDS, int(seconds))
    out: List[Tuple[int, int, int]] = [(w, f, s)]
    for i in range(1, max(1, max_tries)):
        w = max(MIN_WIDTH, int(w * 0.85))
        if i >= 2:
            f = max(MIN_FPS, f - 2)
        if i >= 3:
            s = max(MIN_SECONDS, min(s, 3))
        cand = (w, f, s)
        if cand not in out:
            out.append(cand)
    return out


def grid_layout(count: int, cols: int = 3,
                cell_w: int = 320, cell_h: int = 180) -> List[Tuple[int, int]]:
    """九宫格里每一格左上角的坐标。"""
    count = max(0, int(count))
    cols = max(1, int(cols))
    return [((i % cols) * cell_w, (i // cols) * cell_h) for i in range(count)]


def stack_filter(count: int, cols: int = 3, cell_w: int = 320, cell_h: int = 180,
                 font: str = "", labels: Optional[Sequence[str]] = None) -> str:
    """
    拼图用的 filter_complex 字符串：每张缩放到 cell、居中补边、画序号，再 xstack 拼起来。
    font 为空就不画序号。
    """
    count = max(0, int(count))
    parts: List[str] = []
    for i in range(count):
        chain = (
            f"[{i}:v]scale={cell_w}:{cell_h}:force_original_aspect_ratio=decrease,"
            f"pad={cell_w}:{cell_h}:(ow-iw)/2:(oh-ih)/2:color=black"
        )
        if font:
            text = str(labels[i]) if labels and i < len(labels) else str(i + 1)
            chain += (
                f",drawtext=fontfile='{font}':text='{text}':x=10:y=8:fontsize=38:"
                f"fontcolor=yellow:borderw=3:bordercolor=black"
            )
        parts.append(chain + f"[v{i}]")
    ins = "".join(f"[v{i}]" for i in range(count))
    layout = "|".join(f"{x}_{y}" for x, y in grid_layout(count, cols, cell_w, cell_h))
    parts.append(f"{ins}xstack=inputs={count}:layout={layout}:fill=black[out]")
    return ";".join(parts)


def pick_video_streams(playurl: Dict[str, Any], max_height: int = 480) -> List[str]:
    """从 playurl 返回里挑一条视频轨（优先 ≤max_height），返回主地址 + 备用地址。"""
    dash = ((playurl or {}).get("data") or {}).get("dash") or {}
    videos = dash.get("video") or []
    if not videos:
        return []
    fit = [v for v in videos if int(v.get("height") or 9999) <= int(max_height)]
    pool = fit or videos
    best = max(pool, key=lambda v: int(v.get("height") or 0))
    return _collect_urls(best)


def pick_audio_streams(playurl: Dict[str, Any]) -> List[str]:
    """所有音频轨的地址（按码率从高到低），供逐个试下载。"""
    dash = ((playurl or {}).get("data") or {}).get("dash") or {}
    audios = sorted(dash.get("audio") or [], key=lambda a: int(a.get("bandwidth") or 0),
                    reverse=True)
    urls: List[str] = []
    for a in audios:
        for u in _collect_urls(a):
            if u not in urls:
                urls.append(u)
    return urls


def _collect_urls(item: Dict[str, Any]) -> List[str]:
    urls: List[str] = []
    for key in ("baseUrl", "base_url"):
        u = item.get(key)
        if u and u not in urls:
            urls.append(u)
    for key in ("backupUrl", "backup_url"):
        for u in (item.get(key) or []):
            if u and u not in urls:
                urls.append(u)
    return urls


def find_font() -> str:
    """找一个能画中文序号等宽字体，找不到返回空串（那就只拼图不画序号）。"""
    for name in ("msyhbd.ttc", "msyh.ttc", "simhei.ttf", "arialbd.ttf"):
        p = Path("C:/Windows/Fonts") / name
        if p.exists():
            return "C:/Windows/Fonts/" + name
    return ""


# ------------------------------------------------------------- ffmpeg 部分 --

def _run(cmd: List[str], timeout: int) -> Tuple[bool, str]:
    try:
        r = subprocess.run(cmd, timeout=timeout,
                           creationflags=CREATE_NO_WINDOW,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    except Exception as e:      # noqa: BLE001
        return False, str(e)
    if r.returncode != 0:
        msg = (r.stderr or b"").decode("utf-8", "replace")[-200:]
        return False, msg or f"exit {r.returncode}"
    return True, ""


def extract_segment(ffmpeg: str, url: str, start: int, seconds: int,
                    out_path: Path, headers: str, timeout: int = 120) -> Tuple[bool, str]:
    """从网络流里只取一小段（-c copy，几乎不耗 CPU）。"""
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
           "-headers", headers, "-ss", str(max(0, start)), "-t", str(max(1, seconds)),
           "-i", url, "-c", "copy", "-an", str(out_path)]
    return _run(cmd, timeout)


def render_gif(ffmpeg: str, segment: Path, width: int, fps: int, seconds: int,
               out_path: Path, timeout: int = 180,
               speed: float = 1.0) -> Tuple[bool, str]:
    """
    两遍调色板把片段转成 GIF（保证颜色，不出现色带）。

    speed > 1 时用 setpts 压缩时间轴（真正的快放，不是跳帧）。
    """
    with tempfile.TemporaryDirectory() as td:
        palette = Path(td) / "palette.png"
        prefix = f"setpts=PTS/{max(1.0, float(speed))}," if float(speed or 1.0) > 1.001 else ""
        vf = f"{prefix}fps={fps},scale={width}:-1:flags=lanczos"
        ok, err = _run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                        "-t", str(seconds), "-i", str(segment),
                        "-vf", vf + ",palettegen=max_colors=160", str(palette)], timeout)
        if not ok or not palette.exists():
            return False, f"调色板失败：{err}"
        return _run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                     "-t", str(seconds), "-i", str(segment), "-i", str(palette),
                     "-lavfi", vf + "[x];[x][1:v]paletteuse", str(out_path)], timeout)


def stack_images(ffmpeg: str, images: List[bytes], out_path: Path,
                 cols: int = 3, cell_w: int = 320, cell_h: int = 180,
                 labels: Optional[Sequence[str]] = None,
                 timeout: int = 120) -> Tuple[bool, str]:
    """把若干张图片横向拼成一张（可选序号）。"""
    if not images:
        return False, "没有图片"
    with tempfile.TemporaryDirectory() as td:
        paths: List[str] = []
        for i, data in enumerate(images):
            fp = Path(td) / f"c{i}.jpg"
            fp.write_bytes(data)
            paths.append(str(fp))
        cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
        for fp in paths:
            cmd += ["-i", fp]
        cmd += ["-filter_complex",
                stack_filter(len(paths), cols, cell_w, cell_h, find_font(), labels),
                "-map", "[out]", "-frames:v", "1", "-q:v", "3", str(out_path)]
        return _run(cmd, timeout)
