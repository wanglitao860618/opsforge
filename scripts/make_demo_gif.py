#!/usr/bin/env python3
"""生成 README 首屏演示动图 assets/demo.gif（Pillow 绘制，可重复生成）。

画面取材自 docs/examples/inspect_report.example.json 的真实自洽样例：
    `ops inspect --json`（web01 / db01 两台主机）→ 健康分 100 递减到 45 → 等级「异常」→ 6 项异常。

用法（开发机需装 pillow，仅脚本依赖，不进运行时依赖）：
    .venv/Scripts/python.exe scripts/make_demo_gif.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "docs" / "examples" / "inspect_report.example.json"
OUT = ROOT / "assets" / "demo.gif"

W, H = 1000, 560
BG = (11, 18, 32)          # #0b1220
WIN = (15, 23, 42)         # #0f172a
CARD = (17, 28, 51)        # #111c33
BORDER = (30, 41, 59)      # #1e293b
TEXT = (226, 232, 240)     # #e2e8f0
SOFT = (203, 213, 225)     # #cbd5e1
MUTED = (148, 163, 184)    # #94a3b8
GREEN = (74, 222, 128)     # #4ade80
AMBER = (251, 191, 36)     # #fbbf24
RED = (248, 113, 113)      # #f87171
PRIMARY = (129, 140, 248)  # #818cf8

FONT_DIR = Path("C:/Windows/Fonts")
MONO = FONT_DIR / "consola.ttf"
MONO_B = FONT_DIR / "consolab.ttf"
CJK = FONT_DIR / "msyh.ttc"
CJK_B = FONT_DIR / "msyhbd.ttc"

CMD = "python -m opsforge.cli.ops inspect --json"
FPS_MS = 90
TOTAL_FRAMES = 68
TYPE_START, TYPE_END = 3, 16      # 命令行打字
ROW_FRAMES = (17, 19, 21, 23)     # 终端输出逐行出现
RING_START, RING_END = 27, 43     # 评分环从 100 收敛到样例分数
FINDINGS_AT = (45, 48, 51, 54)    # 右栏异常项逐条出现
FINAL_AT = 45                     # 终端结论行


def _font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), size)


def _mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(a[0] + (b[0] - a[0]) * t),
        int(a[1] + (b[1] - a[1]) * t),
        int(a[2] + (b[2] - a[2]) * t),
    )


def score_color(score: float) -> tuple[int, int, int]:
    """与前端 levelClass/ringColors 一致：≥90 绿、70-89 黄、<70 红，区间内平滑过渡。"""
    if score >= 90:
        return _mix(AMBER, GREEN, (score - 90) / 10)
    if score >= 70:
        return _mix(RED, AMBER, (score - 70) / 20)
    return RED


def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def load_sample() -> dict:
    payload = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    env = payload["inspect_envelope"]
    report = payload["health_report"]
    hosts = []
    for item in env["data"]:
        sec = item.get("sections", {})
        disk = _max_disk_pct(sec.get("disk", ""))
        mem = _mem_pct(sec)
        load = (sec.get("load", "").split() or ["-"])[0]
        hosts.append(
            {
                "host": item.get("host", "host"),
                "target": item.get("target", ""),
                "disk": disk,
                "mem": mem,
                "load": load,
                "ok": bool(item.get("ok", True)),
            }
        )
    findings = report.get("findings", [])
    for host in hosts:
        host["count"] = sum(1 for f in findings if f.get("host") == host["host"])
    return {"hosts": hosts, "findings": findings, "report": report, "wrap": env["data"]}


def _max_disk_pct(table: str) -> int:
    best = 0
    for line in table.splitlines():
        for token in line.split():
            if token.endswith("%") and token[:-1].isdigit():
                best = max(best, int(token[:-1]))
    return best


def _mem_pct(sections: dict) -> int:
    """从 free -m 的 Mem 行粗算使用率（与样例 self-consistent 数值一致）。"""
    for line in str(sections.get("mem", "")).splitlines():
        parts = line.split()
        if parts and parts[0].startswith("Mem"):
            # 兼容 "Mem: 16384 12288 ..." 与 "Mem: 16G 12G ..."
            nums = [_to_mb(p) for p in parts[1:]]
            if len(nums) >= 2 and nums[0]:
                return round(nums[1] / nums[0] * 100)
    return 0


def _to_mb(token: str) -> float:
    token = token.strip()
    unit = token[-1:].upper()
    if unit in "KMGT":
        num = token[:-1]
        factor = {"K": 1 / 1024, "M": 1.0, "G": 1024.0, "T": 1024.0 * 1024.0}[unit]
    else:
        num, factor = token, 1.0
    try:
        return float(num) * factor
    except ValueError:
        return 0.0


class Renderer:
    def __init__(self, sample: dict) -> None:
        self.sample = sample
        self.report = sample["report"]
        self.target = float(self.report.get("score", 0))
        self.f_mono = _font(MONO, 16)
        self.f_mono_b = _font(MONO_B, 16)
        self.f_mono_lg = _font(MONO_B, 46)
        self.f_title = _font(CJK_B, 15)
        self.f_cjk = _font(CJK, 14)
        self.f_cjk_sm = _font(CJK, 12)
        self.f_cjk_b = _font(CJK_B, 14)
        self.f_label = _font(MONO_B, 11)

    # ---------- 基础 ----------
    def _base(self) -> Image.Image:
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((14, 14, W - 14, H - 14), radius=16, fill=WIN, outline=BORDER, width=1)
        for idx, color in enumerate((RED, AMBER, GREEN)):
            d.ellipse((40 + idx * 22 - 6, 38 - 6, 40 + idx * 22 + 6, 38 + 6), fill=color)
        d.text((122, 29), "opsforge — 本地运维工作站", font=self.f_title, fill=SOFT)
        d.text((W - 250, 32), "python 3.9+ · MIT · local-first", font=_font(MONO, 12), fill=MUTED)
        d.line((14, 58, W - 14, 58), fill=BORDER, width=1)
        # 右侧评分卡
        d.rounded_rectangle((632, 72, W - 26, H - 26), radius=14, fill=CARD, outline=BORDER, width=1)
        return img

    def _cursor(self, d: ImageDraw.ImageDraw, x: int, y: int, frame: int, visible: bool = True) -> None:
        if visible and (frame // 3) % 2 == 0:
            d.rectangle((x, y + 2, x + 9, y + 19), fill=PRIMARY)

    # ---------- 左：终端 ----------
    def _terminal(self, img: Image.Image, frame: int) -> None:
        d = ImageDraw.Draw(img)
        x, y = 40, 78
        prompt_w = d.textlength("$ ", font=self.f_mono_b)
        d.text((x, y), "$", font=self.f_mono_b, fill=GREEN)
        # 命令行打字
        if frame < TYPE_START:
            typed = ""
        else:
            span = TYPE_END - TYPE_START
            ratio = min(1.0, (frame - TYPE_START + 1) / max(1, span))
            typed = CMD[: max(0, math.ceil(len(CMD) * ratio))]
        d.text((x + prompt_w, y), typed, font=self.f_mono, fill=TEXT)
        typing_now = TYPE_START <= frame <= TYPE_END
        if frame <= TYPE_END or frame > FINAL_AT:
            cx = int(x + prompt_w + d.textlength(typed, font=self.f_mono)) + 2
            self._cursor(d, cx, y, frame, visible=typing_now or frame > FINAL_AT)
        if frame < TYPE_END:
            return

        hosts = self.sample["hosts"]
        rows = []
        for h in hosts:
            dot = GREEN if h["count"] == 0 else AMBER
            rows.append(
                f"{h['host']:<7} {h['target']:<12} disk {h['disk']:>2}%  mem {h['mem']:>2}%  "
                f"load {h['load']:<4}  "
            )
            rows[-1] = (rows[-1], dot, f"{h['count']} 项异常" if h["count"] else "正常")
        rows.append(("→ 已采集 2 台主机，生成健康报告 …", MUTED, ""))

        ly = y + 34
        for i, (text, color, tail) in enumerate(rows):
            if frame < ROW_FRAMES[i]:
                continue
            is_last = i == len(rows) - 1
            if is_last:
                d.text((x, ly), text, font=self.f_cjk, fill=MUTED)
            else:
                d.ellipse((x, ly + 6, x + 8, ly + 14), fill=color)
                d.text((x + 18, ly), text, font=self.f_mono, fill=TEXT)
                if tail:
                    d.text((x + 18 + d.textlength(text, font=self.f_mono) + 6, ly), tail,
                           font=self.f_cjk, fill=color)
            ly += 28

        # 结论块
        if frame >= FINAL_AT:
            box_y = ly + 16
            d.rounded_rectangle((x - 6, box_y, 612, box_y + 112), radius=10,
                                fill=(15, 23, 42), outline=BORDER, width=1)
            findings = self.sample["findings"]
            lines = [
                ('{"schema":"opsforge/1","command":"ops.inspect","ok":true}', MUTED, self.f_mono),
                (f"score = {int(self._score_at(frame))} / 100   level = {self.report.get('level', '')}", TEXT,
                 self.f_cjk_b),
                (f"hosts = {len(hosts)}   findings = {len(findings)}   → 报告已生成", SOFT, self.f_cjk),
            ]
            ty = box_y + 14
            for text, color, font in lines:
                d.text((x + 10, ty), text, font=font, fill=color)
                ty += 30

    # ---------- 右：评分卡 ----------
    def _score_at(self, frame: int) -> float:
        if frame < RING_START:
            return 100.0
        if frame >= RING_END:
            return self.target
        t = ease((frame - RING_START) / max(1, RING_END - RING_START))
        return 100.0 - (100.0 - self.target) * t

    def _panel(self, img: Image.Image, frame: int) -> None:
        d = ImageDraw.Draw(img)
        d.text((656, 88), "HEALTH SCORE", font=self.f_label, fill=MUTED)
        cx, cy, r = 800, 196, 64
        score = self._score_at(frame)
        color = score_color(score)
        bbox = (cx - r, cy - r, cx + r, cy + r)
        d.ellipse(bbox, outline=BORDER, width=13)
        if score > 0:
            d.arc(bbox, start=-90, end=-90 + 360 * score / 100.0, fill=color, width=13)
        shown = int(round(score))
        tw = d.textlength(str(shown), font=self.f_mono_lg)
        d.text((cx - tw / 2, cy - 33), str(shown), font=self.f_mono_lg, fill=TEXT)
        cap = "/ 100"
        cw = d.textlength(cap, font=_font(MONO, 12))
        d.text((cx - cw / 2, cy + 22), cap, font=_font(MONO, 12), fill=MUTED)

        # 等级徽章（收敛后亮起）
        level = self.report.get("level", "")
        if frame >= RING_END - 2:
            lw = 78
            lx, ly = cx - lw // 2, cy + r + 22
            d.rounded_rectangle((lx, ly, lx + lw, ly + 28), radius=14, fill=(127, 29, 29),
                                outline=color, width=1)
            t = str(level)
            tw = d.textlength(t, font=self.f_cjk_b)
            d.text((cx - tw / 2, ly + 5), t, font=self.f_cjk_b, fill=(254, 226, 226))
            hosts_n = self.report.get("host_count", 0)
            fd_n = self.report.get("finding_count", 0)
            sub = f"{hosts_n} 台主机 · {fd_n} 项异常"
            sw = d.textlength(sub, font=self.f_cjk_sm)
            d.text((cx - sw / 2, ly + 38), sub, font=self.f_cjk_sm, fill=MUTED)

        # 异常项列表（取自样例 findings，保持与 reports 一致的口径）
        findings = self.sample["findings"]
        shown_rows = [
            ("高危", "web01 · 磁盘使用率 90%", RED),
            ("关注", "web01 · 内存使用率 75%", AMBER),
            ("关注", "web01 · 容器 web-nginx Exited", AMBER),
        ]
        ry = 356
        for i, (badge, text, color) in enumerate(shown_rows):
            if frame < FINDINGS_AT[i]:
                ry += 30
                continue
            d.rounded_rectangle((652, ry, 652 + 34, ry + 18), radius=5, fill=_mix(BORDER, color, 0.28))
            bw = d.textlength(badge, font=_font(CJK_B, 11))
            d.text((652 + (34 - bw) / 2, ry + 2), badge, font=_font(CJK_B, 11), fill=color)
            d.text((694, ry), text, font=self.f_cjk, fill=SOFT if badge == "关注" else (254, 202, 202))
            ry += 30
        if frame >= FINDINGS_AT[3]:
            more = f"… 另有 {len(findings) - 3} 项（共 {len(findings)} 项）"
            d.text((652, ry + 2), more, font=self.f_cjk_sm, fill=MUTED)

    def frame(self, idx: int) -> Image.Image:
        img = self._base()
        self._terminal(img, idx)
        self._panel(img, idx)
        return img


def main() -> int:
    sample = load_sample()
    renderer = Renderer(sample)
    frames = [renderer.frame(i) for i in range(TOTAL_FRAMES)]
    durations = [FPS_MS] * TOTAL_FRAMES
    durations[-1] = 2200  # 结尾停留 2.2s 再循环
    OUT.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        OUT,
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        optimize=False,
        disposal=2,
    )
    size_kb = OUT.stat().st_size / 1024
    print(f"[ok] {OUT.relative_to(ROOT)}  {W}x{H}  {len(frames)} 帧  约 {size_kb:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
