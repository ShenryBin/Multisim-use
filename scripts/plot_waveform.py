#!/usr/bin/env python3
"""从 Multisim 瞬态采样 JSON 绘制双通道示波器风格波形 PNG。"""
import argparse
import json
import os
from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = [
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
]


def get_font(size):
    fp = next((p for p in FONT_CANDIDATES if os.path.exists(p)), None)
    return ImageFont.truetype(fp, size) if fp else ImageFont.load_default()


def plot_waveform(json_path, out_png, title, edge="none", ch1_key=None, ch2_key=None, ch1_label=None, ch2_label=None):
    with open(json_path, encoding="utf-8-sig") as f:
        d = json.load(f)
    keys = list(d.keys())
    if len(keys) < 2:
        raise ValueError(f"至少需要 2 个探针通道，当前只有: {keys}")
    k1 = ch1_key or keys[0]
    k2 = ch2_key or keys[1]

    t_sec = d[k1]["times"]
    t_us = [x * 1e6 for x in t_sec]
    v1 = d[k1]["values"]
    v2 = d[k2]["values"]

    l1 = ch1_label or f"CH1: {k1.replace('V(Measure_', '').rstrip(')')}"
    l2 = ch2_label or f"CH2: {k2.replace('V(Measure_', '').rstrip(')')}"

    W, H = 1600, 880
    img = Image.new("RGB", (W, H), "white")
    draw = ImageDraw.Draw(img)

    f_title = get_font(34)
    f_lbl = get_font(26)
    f_tick = get_font(22)
    f_note = get_font(23)

    draw.text((W // 2, 24), title, fill="#111827", font=f_title, anchor="mt")

    left, right = 130, 1520
    pw = right - left
    t_min, t_max = t_us[0], t_us[-1]
    span = max(t_max - t_min, 1e-9)

    def tx(val):
        return left + (val - t_min) / span * pw

    edges = []
    if edge in ("rising", "falling"):
        for i in range(1, len(v1)):
            if edge == "rising" and v1[i - 1] < 2.5 and v1[i] >= 2.5:
                edges.append(t_us[i])
            elif edge == "falling" and v1[i - 1] >= 2.5 and v1[i] < 2.5:
                edges.append(t_us[i])

    panels = [
        (l1, v1, "#1D4ED8", 95, 405),
        (l2, v2, "#DC2626", 465, 775),
    ]
    tick_step = max(1, int(round(span / 10)))

    for p_label, vals, color, top, bottom in panels:
        ph = bottom - top
        draw.rectangle([left, top, right, bottom], fill="#FAFAFC", outline="#9CA3AF", width=2)

        def vy(v):
            return bottom - (v - (-0.8)) / (6.2 - (-0.8)) * ph

        for v_tick in (0, 2.5, 5):
            yy = vy(v_tick)
            for x in range(left, right, 16):
                draw.line([(x, yy), (min(x + 8, right), yy)], fill="#D1D5DB", width=1)
        for v_tick, txt in ((5, "5V"), (0, "0V")):
            draw.text((left - 14, vy(v_tick)), txt, fill="#374151", font=f_tick, anchor="rm")

        us = 0
        while us <= int(round(t_max)) + 1:
            if t_min <= us <= t_max:
                xx = tx(us)
                for y in range(top, bottom, 14):
                    draw.line([(xx, y), (xx, min(y + 7, bottom))], fill="#D1D5DB", width=1)
                if bottom > 700:
                    draw.text((xx, bottom + 14), f"{us}", fill="#374151", font=f_tick, anchor="mt")
            us += tick_step

        for te in edges:
            xx = tx(te)
            for y in range(top, bottom, 12):
                draw.line([(xx, y), (xx, min(y + 6, bottom))], fill="#16A34A", width=3)

        pts = []
        for i in range(len(t_us)):
            x1 = tx(t_us[i])
            y1 = vy(vals[i])
            pts.append((x1, y1))
            if i + 1 < len(t_us):
                pts.append((tx(t_us[i + 1]), y1))
        draw.line(pts, fill=color, width=5)

        draw.rectangle([right - 430, top + 12, right - 14, top + 54], fill="white", outline="#D1D5DB", width=1)
        draw.line([(right - 415, top + 33), (right - 380, top + 33)], fill=color, width=5)
        draw.text((right - 368, top + 33), p_label, fill=color, font=f_lbl, anchor="lm")

    draw.text(((left + right) // 2, 825), "时间 t (μs)", fill="#111827", font=f_lbl, anchor="mt")

    if edges:
        te0 = tx(edges[0])
        lbl = "上升沿触发翻转 (CLK↑)" if edge == "rising" else "下降沿触发翻转 (CLK↓)"
        box_x1 = min(te0 + 18, right - 340)
        draw.rectangle([box_x1, 478, box_x1 + 312, 520], fill="#ECFDF5", outline="#16A34A", width=2)
        draw.text((box_x1 + 156, 499), lbl, fill="#15803D", font=f_note, anchor="mm")

    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    img.save(out_png)
    return out_png


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--edge", choices=["rising", "falling", "none"], default="none")
    ap.add_argument("--ch1-key")
    ap.add_argument("--ch2-key")
    ap.add_argument("--ch1-label")
    ap.add_argument("--ch2-label")
    args = ap.parse_args()
    out = plot_waveform(args.json, args.out, args.title, args.edge, args.ch1_key, args.ch2_key, args.ch1_label, args.ch2_label)
    print(out)


if __name__ == "__main__":
    main()
