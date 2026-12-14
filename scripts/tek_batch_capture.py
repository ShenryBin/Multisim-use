#!/usr/bin/env python3
"""Windows 侧单进程热切换 Multisim 14 GUI 批量截图引擎（显示器分辨率 & HiDPI 自适应终版）。

核心防坑特性：
1. 原生 Win32 MDIClient 画布句柄精确定界：自动排除顶部多行工具栏、左侧设计工具箱、底部电子表格视图与右侧仪器栏，
   兼容外接 4K 显示器与考场 MacBook 内屏任意长宽比及 100%~250% DPI 缩放。
2. 闭环自适应整页缩放 (Ctrl + Num-)：在小屏幕（如考场笔记本内屏）上若检测到电路贴近或超出画布可视区，
   自动缩小视图直至四边完整留白，彻底杜绝底部的 DCD_HEX 数码管或右侧的 XSC1 示波器被裁切。
3. DPI 自适应工具栏簇定位 + 示波器窗口居中防出界：所有像素阈值按窗口实时 DPI 比例缩放；
   Tektronix 弹窗自动移至屏幕可视区中央（避开顶部工具栏且不超出小屏幕右/下边界）。
4. 二维开关聚类 & 二维多数码管笔段识别：同时支持 1~4 开关单列、5~8+ 开关双列鼠标点击拨动，
   以及单片/双片级联计数器 DCD_HEX 自动剔除 0（双数码管优先定格在十位与个位均非 0 的进位工作态）。
"""
from collections import deque
import ctypes
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import win32con
import win32gui
from PIL import ImageGrab

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import build
import fast_batch
import ms14
import msedit

ctypes.windll.user32.SetProcessDPIAware()
user32 = ctypes.windll.user32
cw = ctypes.windll.kernel32.GetConsoleWindow()
if cw:
    win32gui.ShowWindow(cw, 0)

MS_EXE = r"C:\Program Files (x86)\National Instruments\Circuit Design Suite 14.3\multisim.exe"


def click(x, y, wait=0.22, dbl=False):
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.06)
    for _ in range(2 if dbl else 1):
        user32.mouse_event(2, 0, 0, 0, 0)
        time.sleep(0.04)
        user32.mouse_event(4, 0, 0, 0, 0)
        time.sleep(0.06)
    time.sleep(wait)


def ctrl_numpad_minus(wait=0.32):
    """发送 Ctrl + Num- (VK_CONTROL + VK_SUBTRACT) 缩小一级画布，100% 免疫中文输入法且运行/编辑态通用。"""
    sc_ctrl = user32.MapVirtualKeyW(0x11, 0)
    sc_sub = user32.MapVirtualKeyW(0x6D, 0)
    user32.keybd_event(0x11, sc_ctrl, 0, 0)
    time.sleep(0.04)
    user32.keybd_event(0x6D, sc_sub, 0, 0)
    time.sleep(0.04)
    user32.keybd_event(0x6D, sc_sub, 2, 0)
    time.sleep(0.04)
    user32.keybd_event(0x11, sc_ctrl, 2, 0)
    time.sleep(wait)


def turn_knob_ccw_deg(cx, cy, total_deg=165, n=10, radius=28):
    user32.SetCursorPos(int(cx), int(cy - radius))
    time.sleep(0.06)
    user32.mouse_event(2, 0, 0, 0, 0)
    time.sleep(0.05)
    for k in range(1, n + 1):
        ang = -math.pi / 2 - math.radians(total_deg * k / n)
        x = cx + radius * math.cos(ang)
        y = cy + radius * math.sin(ang)
        user32.SetCursorPos(int(x), int(y))
        time.sleep(0.05)
    user32.mouse_event(4, 0, 0, 0, 0)
    time.sleep(0.2)


def find_wins():
    res = []
    def cb(h, _):
        if win32gui.IsWindowVisible(h):
            t = win32gui.GetWindowText(h)
            if t:
                res.append((h, t, win32gui.GetWindowRect(h)))
    win32gui.EnumWindows(cb, None)
    return res


def get_ms_window_context():
    """返回 (ms_hwnd, ms_rect, mdi_inner_rect, dpi_scale)。"""
    ms_list = [w for w in find_wins() if "Multisim -" in w[1]]
    if not ms_list:
        sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        dpi = user32.GetDpiForSystem() if hasattr(user32, "GetDpiForSystem") else 96
        sc = max(1.0, (dpi or 96) / 96.0)
        return None, (0, 0, sw, sh), (int(sw * 0.12), int(sh * 0.15), int(sw * 0.90), int(sh * 0.85)), sc

    ms_hwnd, _, ms_rect = ms_list[0]
    dpi = user32.GetDpiForWindow(ms_hwnd) if hasattr(user32, "GetDpiForWindow") else 96
    sc = max(1.0, (dpi or 96) / 96.0)

    mdi_rects = []
    def ccb(ch, _):
        if win32gui.IsWindowVisible(ch) and win32gui.GetClassName(ch) == "MDIClient":
            mdi_rects.append(win32gui.GetWindowRect(ch))
    win32gui.EnumChildWindows(ms_hwnd, ccb, None)

    if mdi_rects:
        mx0, my0, mx1, my1 = mdi_rects[0]
    else:
        mx0 = ms_rect[0] + int(ms_rect[2] * 0.12)
        my0 = ms_rect[1] + int(130 * sc)
        mx1 = ms_rect[2] - int(30 * sc)
        my1 = ms_rect[3] - int(120 * sc)

    # 留出滚动条安全内边距，只取纯白画布内部
    sb = int(19 * sc)
    pad_in = int(4 * sc)
    inner = (mx0 + pad_in, my0 + pad_in, max(mx0 + 100, mx1 - sb), max(my0 + 100, my1 - sb))
    return ms_hwnd, ms_rect, inner, sc


def close_multisim_popups():
    for _ in range(4):
        closed = False
        for h, t, (x0, y0, x1, y1) in find_wins():
            if win32gui.GetClassName(h) == "#32770" and "Tektronix" not in t:
                if t == "Multisim":
                    # 对“是否保存/是否关闭向导”弹窗：优先点右侧按钮取消或否
                    click(x1 - int((x1 - x0) * 0.16), y1 - int((y1 - y0) * 0.18), 0.35)
                else:
                    win32gui.PostMessage(h, win32con.WM_CLOSE, 0, 0)
                    time.sleep(0.35)
                closed = True
        if not closed:
            break


def _peak_cluster_center(pts, cell=24, radius=28, min_pts=18):
    """在候选像素点集中找最密集的单图标簇中心，杜绝多个同色工具栏图标取平均点歪。"""
    if len(pts) < min_pts:
        return None
    bins = {}
    for x, y in pts:
        k = (x // cell, y // cell)
        bins[k] = bins.get(k, 0) + 1
    (bx, by), _ = max(bins.items(), key=lambda kv: kv[1])
    cx0, cy0 = bx * cell + cell // 2, by * cell + cell // 2
    near = [(x, y) for x, y in pts if abs(x - cx0) <= radius and abs(y - cy0) <= radius]
    if len(near) < min_pts:
        return None
    return (sum(x for x, _ in near) // len(near), sum(y for _, y in near) // len(near))


def _toolbar_band():
    """精确返回顶部工具栏所在的屏幕矩形 (tx0, ty0, tx1, ty1) 与 dpi_scale，与画布 100% 物理隔离。"""
    _, ms_rect, inner, sc = get_ms_window_context()
    tx0 = max(0, ms_rect[0] + int((ms_rect[2] - ms_rect[0]) * 0.20))
    tx1 = max(tx0 + 100, ms_rect[0] + int((ms_rect[2] - ms_rect[0]) * 0.72))
    ty0 = max(0, ms_rect[1] + int(26 * sc))
    ty1 = max(ty0 + int(40 * sc), inner[1] - int(4 * sc))
    return (tx0, ty0, tx1, ty1), sc


def locate_green_play():
    (tx0, ty0, tx1, ty1), sc = _toolbar_band()
    im = ImageGrab.grab().convert("RGB")
    w, h = im.size
    pts = []
    for y in range(max(0, ty0), min(h, ty1)):
        for x in range(max(0, tx0), min(w, tx1)):
            r, g, b = im.getpixel((x, y))
            if g > 120 and r < 60 and b < 60:
                pts.append((x, y))
    c = _peak_cluster_center(
        pts,
        cell=max(10, int(12 * sc)),
        radius=max(12, int(15 * sc)),
        min_pts=max(5, int(4.5 * sc * sc)),
    )
    return c if c else ((tx0 + tx1) // 2, (ty0 + ty1) // 2)


def locate_red_stop(near_py=None, min_x=None):
    (tx0, ty0, tx1, ty1), sc = _toolbar_band()
    im = ImageGrab.grab().convert("RGB")
    w, h = im.size
    band_h = int(16 * sc)
    y0 = max(0, (near_py - band_h) if near_py else ty0)
    y1 = min(h, (near_py + band_h) if near_py else ty1)
    x0 = max(0, min_x if min_x is not None else tx0)
    x1 = min(w, (min_x + int(150 * sc)) if min_x is not None else tx1)
    pts = []
    for y in range(y0, y1):
        for x in range(x0, x1):
            r, g, b = im.getpixel((x, y))
            if r > 150 and g < 55 and b < 55:
                pts.append((x, y))
    return _peak_cluster_center(
        pts,
        cell=max(10, int(12 * sc)),
        radius=max(12, int(15 * sc)),
        min_pts=max(6, int(5.5 * sc * sc)),
    )


def stop_any_running_sim():
    close_multisim_popups()
    for _ in range(3):
        stop_xy = locate_red_stop()
        if not stop_xy:
            break
        click(stop_xy[0], stop_xy[1], 0.45)
        close_multisim_popups()


def start_sim_and_locate_buttons():
    stop_any_running_sim()
    _, sc = _toolbar_band()
    play_xy = locate_green_play()
    click(play_xy[0], play_xy[1], 0.5)
    close_multisim_popups()
    stop_xy = locate_red_stop(near_py=play_xy[1], min_x=play_xy[0] + int(10 * sc))
    if not stop_xy:
        click(play_xy[0], play_xy[1], 0.55)
        stop_xy = locate_red_stop(near_py=play_xy[1], min_x=play_xy[0] + int(10 * sc))
    if not stop_xy:
        stop_xy = (play_xy[0] + int(66 * sc), play_xy[1])
    pause_xy = ((play_xy[0] + stop_xy[0]) // 2, play_xy[1])
    return play_xy, pause_xy, stop_xy


def detect_canvas_circuit_bbox(screen_im, inner_rect=None, zscale=None):
    """在 MDIClient 纯画布区域内做两阶段无边框紧致包围盒，所有外扩边距随 DPI 与缩放比例自适应。"""
    if inner_rect is None or zscale is None:
        _, _, inner_rect, zscale = get_ms_window_context()
    w, h = screen_im.size
    cx0 = max(0, min(w - 1, inner_rect[0]))
    cy0 = max(0, min(h - 1, inner_rect[1]))
    cx1 = max(cx0 + 10, min(w, inner_rect[2]))
    cy1 = max(cy0 + 10, min(h, inner_rect[3]))

    px = screen_im.load()
    step = 2 if zscale < 1.5 else 3
    cxs, cys = [], []
    for y in range(cy0, cy1, step):
        for x in range(cx0, cx1, step):
            r, g, b = px[x, y][:3]
            if max(r, g, b) - min(r, g, b) > 55:
                cxs.append(x)
                cys.append(y)
    if not cxs:
        return (cx0 + 20, cy0 + 20, cx1 - 20, cy1 - 20)

    rx0 = max(cx0, min(cxs) - int(68 * zscale))
    ry0 = max(cy0, min(cys) - int(68 * zscale))
    rx1 = min(cx1, max(cxs) + int(105 * zscale))
    ry1 = min(cy1, max(cys) + int(50 * zscale))

    xs, ys = list(cxs), list(cys)
    for y in range(ry0, ry1, 2):
        for x in range(rx0, rx1, 2):
            r, g, b = px[x, y][:3]
            if r < 90 and g < 90 and b < 90:
                xs.append(x)
                ys.append(y)
    return (min(xs), min(ys), max(xs), max(ys))


def ensure_circuit_fits_mdi():
    """闭环自适应缩放：在小屏幕（如考场笔记本内屏）上若电路贴近 MDIClient 边缘被裁切，自动发 Ctrl+Num- 缩小直至完整留白。"""
    _, _, inner, sc = get_ms_window_context()
    zscale = sc
    # 先点击画布左上空白边角赋予 MDI 子视图焦点（不选中任何元件）
    click(inner[0] + int(14 * sc), inner[1] + int(14 * sc), 0.15)
    margin = max(16, int(22 * sc))
    for _ in range(4):
        im = ImageGrab.grab().convert("RGB")
        bx0, by0, bx1, by1 = detect_canvas_circuit_bbox(im, inner, zscale)
        fits_l = (bx0 - inner[0]) >= margin
        fits_t = (by0 - inner[1]) >= margin
        fits_r = (inner[2] - bx1) >= margin
        fits_b = (inner[3] - by1) >= margin
        if fits_l and fits_t and fits_r and fits_b:
            break
        ctrl_numpad_minus(0.32)
        zscale *= 0.8
    return inner, zscale


def locate_xsc1_screen_xy(screen_im, inner_rect, zscale):
    """在 MDIClient 画布内直接扫描 XSC1 独有的鼠尾草绿面板色 RGB(192, 220, 192)，像素级零误差定位。"""
    w, h = screen_im.size
    cx0, cy0 = max(0, inner_rect[0]), max(0, inner_rect[1])
    cx1, cy1 = min(w, inner_rect[2]), min(h, inner_rect[3])
    px = screen_im.load()
    xs, ys = [], []
    for y in range(cy0, cy1, 2):
        for x in range(cx0, cx1, 2):
            r, g, b = px[x, y][:3]
            if 174 <= r <= 208 and 204 <= g <= 236 and 174 <= b <= 208 and (g - r) >= 16 and (g - b) >= 16:
                xs.append(x)
                ys.append(y)
    min_hits = max(8, int(7 * zscale * zscale))
    if len(xs) >= min_hits:
        xs.sort()
        ys.sort()
        return (xs[len(xs) // 2], ys[len(ys) // 2])
    return None


def count_lit_red_pixels(screen_im, bbox, inner_rect=None):
    sx0, sy0, sx1, sy1 = bbox
    lx0 = max(inner_rect[0] if inner_rect else 0, sx0 - 16)
    ly0 = max(inner_rect[1] if inner_rect else 0, sy0 - 16)
    lx1 = min(inner_rect[2] if inner_rect else screen_im.size[0], sx1 + 16)
    ly1 = min(inner_rect[3] if inner_rect else screen_im.size[1], sy1 + 16)
    sub = screen_im.crop((lx0, ly0, lx1, ly1))
    w, h = sub.size
    px = sub.load()
    cnt = 0
    for y in range(0, h, 2):
        for x in range(0, w, 2):
            r, g, b = px[x, y][:3]
            if r > 185 and g < 45 and b < 45:
                cnt += 1
    return cnt


SEG_DIGIT_MAP = {
    (1, 1, 1, 1, 1, 1, 0): "0",
    (0, 1, 1, 0, 0, 0, 0): "1",
    (1, 1, 0, 1, 1, 0, 1): "2",
    (1, 1, 1, 1, 0, 0, 1): "3",
    (0, 1, 1, 0, 0, 1, 1): "4",
    (1, 0, 1, 1, 0, 1, 1): "5",
    (1, 0, 1, 1, 1, 1, 1): "6",
    (0, 0, 1, 1, 1, 1, 1): "6",
    (1, 1, 1, 0, 0, 0, 0): "7",
    (1, 1, 1, 0, 0, 1, 0): "7",
    (1, 1, 1, 1, 1, 1, 1): "8",
    (1, 1, 1, 1, 0, 1, 1): "9",
    (1, 1, 1, 0, 0, 1, 1): "9",
}


def decode_dcd_hex_digits(screen_im, bbox, zscale=1.5):
    """二维连通块检测画布内所有 DCD_HEX 黑色七段数码管（兼容单片、双片水平并排或上下排列，兼容任意缩放比例）。"""
    sx0, sy0, sx1, sy1 = bbox
    sub = screen_im.crop((max(0, sx0 - 16), max(0, sy0 - 16), min(screen_im.size[0], sx1 + 16), min(screen_im.size[1], sy1 + 16)))
    w, h = sub.size
    px = sub.load()

    cell = max(3, int(4 * zscale))
    gw, gh = w // cell, h // cell
    if gw < 4 or gh < 4:
        return []

    dark_grid = [[False] * gw for _ in range(gh)]
    for gy in range(gh):
        yy = gy * cell + cell // 2
        for gx in range(gw):
            xx = gx * cell + cell // 2
            r, g, b = px[xx, yy][:3]
            if r < 28 and g < 28 and b < 28:
                dark_grid[gy][gx] = True

    visited = [[False] * gw for _ in range(gh)]
    boxes = []
    min_bw = max(20, int(24 * zscale))
    min_bh = max(24, int(28 * zscale))

    for gy in range(gh):
        for gx in range(gw):
            if not dark_grid[gy][gx] or visited[gy][gx]:
                continue
            q = deque([(gx, gy)])
            visited[gy][gx] = True
            xs_c, ys_c = [], []
            while q:
                cx, cy = q.popleft()
                xs_c.append(cx)
                ys_c.append(cy)
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < gw and 0 <= ny < gh and dark_grid[ny][nx] and not visited[ny][nx]:
                        visited[ny][nx] = True
                        q.append((nx, ny))
            if len(xs_c) < 12:
                continue
            bx0 = max(0, min(xs_c) * cell)
            bx1 = min(w - 1, (max(xs_c) + 1) * cell)
            by0 = max(0, min(ys_c) * cell)
            by1 = min(h - 1, (max(ys_c) + 1) * cell)
            bw, bh = bx1 - bx0, by1 - by0
            if bw >= min_bw and bh >= min_bh and 0.72 <= (bh / max(1, bw)) <= 1.65:
                boxes.append((bx0, by0, bx1, by1))

    # 按从左到右排序（若水平接近则按从上到下）
    boxes.sort(key=lambda b: (b[0] // max(15, int(20 * zscale)), b[1]))

    digits = []
    for bx0, by0, bx1, by1 in boxes:
        bw, bh = bx1 - bx0, by1 - by0
        def seg_on(rx0, ry0, rx1, ry1):
            for yy in range(int(by0 + ry0 * bh), max(int(by0 + ry0 * bh) + 1, int(by0 + ry1 * bh))):
                for xx in range(int(bx0 + rx0 * bw), max(int(bx0 + rx0 * bw) + 1, int(bx0 + rx1 * bw))):
                    r, g, b = px[xx, yy][:3]
                    if r > 175 and g < 50 and b < 50:
                        return 1
            return 0

        segs = (
            seg_on(0.38, 0.05, 0.62, 0.21),  # a
            seg_on(0.70, 0.22, 0.94, 0.42),  # b
            seg_on(0.70, 0.58, 0.94, 0.78),  # c
            seg_on(0.38, 0.79, 0.62, 0.95),  # d
            seg_on(0.06, 0.58, 0.30, 0.78),  # e
            seg_on(0.06, 0.22, 0.30, 0.42),  # f
            seg_on(0.38, 0.42, 0.62, 0.58),  # g
        )
        if segs == (0, 0, 0, 0, 0, 0, 0):
            digits.append("")
        else:
            digits.append(SEG_DIGIT_MAP.get(segs, "?"))
    return digits


def click_switches_on_canvas(local_cir_path, screen_im, inner_rect, switch_indices):
    """直接读取 .ms14 中蓝色元件精确几何坐标并与屏幕实测蓝色像素包围盒做仿射对齐，亚像素级点击任意 S1..S16 拨杆中心（兼容单列/双列紧排与任意缩放/DPI）。"""
    if not switch_indices:
        return
    c = msedit.Circuit(ms14.decode(open(local_cir_path, "rb").read()))
    comps = c.components()
    blue_extents = []
    for name in comps:
        if name.startswith("S") or name.startswith("U"):
            # 排除黑色 DCD_HEX 数码管，仅保留蓝色开关与 74LS 芯片/门
            it = comps[name]
            if any("DCD_HEX" in v for e in it.iter() for v in e.attrib.values()):
                continue
            blue_extents.append(build.display_extent(c, name))
    if not blue_extents:
        return
    ms_x0 = min(e[0] for e in blue_extents)
    ms_y0 = min(e[1] for e in blue_extents)
    ms_x1 = max(e[2] for e in blue_extents)
    ms_y1 = max(e[3] for e in blue_extents)
    if (ms_x1 - ms_x0) < 10 or (ms_y1 - ms_y0) < 10:
        return

    w, h = screen_im.size
    cx0, cy0 = max(0, inner_rect[0]), max(0, inner_rect[1])
    cx1, cy1 = min(w, inner_rect[2]), min(h, inner_rect[3])
    px = screen_im.load()
    bxs, bys = [], []
    for y in range(cy0, cy1, 2):
        for x in range(cx0, cx1, 2):
            r, g, b = px[x, y][:3]
            if b > 175 and r < 55 and g < 55:
                bxs.append(x)
                bys.append(y)
    if not bxs:
        return
    scr_x0, scr_x1 = min(bxs), max(bxs)
    scr_y0, scr_y1 = min(bys), max(bys)

    for idx in switch_indices:
        sname = f"S{idx + 1}"
        if sname not in comps:
            continue
        pins, _ = build.geometry_of(c, sname)
        if not all(k in pins for k in ("1", "2", "3")):
            continue
        # 取触点 1(下左)、2(右动端)、3(上左) 构成的拨杆中心，100% 命中开关交互热区
        mx = (pins["1"][2] + pins["2"][2] + pins["3"][2]) / 3.0
        my = (pins["1"][3] + pins["2"][3] + pins["3"][3]) / 3.0
        sx = scr_x0 + (mx - ms_x0) / (ms_x1 - ms_x0) * (scr_x1 - scr_x0)
        sy = scr_y0 + (my - ms_y0) / (ms_y1 - ms_y0) * (scr_y1 - scr_y0)
        click(int(round(sx)), int(round(sy)), 0.24)


def trace_coverage(img, channels):
    """TDS 2024 的绘图区。每个指定通道都须覆盖从左到右的 10 个区间。"""
    w, h = img.size
    colors = [(255,255,0),(0,255,255),(255,0,255),(0,255,0)][:channels]
    hits = [0]*channels
    ink = [0]*channels
    for k in range(10):
        left = int(w*(0.064+k*0.0282))
        right = int(w*(0.064+(k+1)*0.0282))
        strip = img.crop((left,int(h*0.275),right,int(h*0.76))).convert("RGB")
        palette = strip.getcolors(strip.width*strip.height)
        for i,target in enumerate(colors):
            count = sum(n for n,rgb in palette if max(abs(a-b) for a,b in zip(rgb,target))<65)
            if count:
                ink[i] += count
                hits[i] += 1
    # 最后一格刚开始刷新时也会有颜色，再查绘图区右端最后约 2%。
    edge = img.crop((int(w*0.349),int(h*0.275),int(w*0.355),int(h*0.76))).convert("RGB")
    palette = edge.getcolors(edge.width*edge.height)
    for i,target in enumerate(colors):
        if hits[i]==10 and not any(max(abs(a-b) for a,b in zip(rgb,target))<65 for _,rgb in palette):
            hits[i]=9
    return hits, ink


def screen_is_on(x0, y0, x1, y1):
    im = ImageGrab.grab().crop((x0, y0, x1, y1))
    w, h = im.size
    r, g, b = im.getpixel((int(w * 0.14), int(h * 0.41)))[:3]
    return (r + g + b) > 60


def set_clock_in_ms14(ms14_path, clock_freq=None):
    if not clock_freq:
        return
    c = msedit.Circuit(ms14.decode(open(ms14_path, "rb").read()))
    fast_batch.set_clock_freq(c, str(clock_freq))
    with open(ms14_path, "wb") as f:
        f.write(ms14.encode(c.tobytes()))


def open_circuit_hot(cir_path, local_copy_dir, clock_freq=None, keep_window_size=False):
    already_open = any("Multisim -" in t for _, t, _ in find_wins())
    if already_open:
        stop_any_running_sim()
    stem = os.path.splitext(os.path.basename(cir_path))[0]
    unique_local = os.path.join(local_copy_dir, f"{stem}_{int(time.time()*1000)%100000}.ms14")
    shutil.copy2(cir_path, unique_local)
    if clock_freq:
        set_clock_in_ms14(unique_local, clock_freq=clock_freq)
    base = os.path.splitext(os.path.basename(unique_local))[0]

    subprocess.Popen([MS_EXE, unique_local])
    timeout_steps = 24 if already_open else 70
    for _ in range(timeout_steps):
        time.sleep(0.5)
        wins = find_wins()
        if any(base in t for _, t, _ in wins):
            break
    time.sleep(0.9 if already_open else 2.8)
    close_multisim_popups()
    ms = [w for w in find_wins() if "Multisim -" in w[1]]
    if ms and not keep_window_size:
        win32gui.ShowWindow(ms[0][0], win32con.SW_MAXIMIZE)
        time.sleep(0.3)
    return unique_local


def run_live_canvas_job(job, local_dir):
    """实时运行仿真并截取点亮的电路画布（分辨率/DPI 无关，支持多列开关拨动与单片/双片级联数码管非零定格）。"""
    t0 = time.time()
    cir = job["ms14"]
    out_png = job["out_png"]
    wait_s = float(job.get("wait_s", 2.8))
    toggle_keys = [str(k).upper() for k in (job.get("toggle_keys") or [])]
    sw_indices = list(job.get("switch_indices") or [])
    for k in toggle_keys:
        if len(k) == 1 and "A" <= k <= "Z":
            idx = ord(k) - ord("A")
            if idx not in sw_indices:
                sw_indices.append(idx)
    target_digits = [str(d) for d in (job.get("target_digits") or [])]
    avoid_zero = bool(job.get("avoid_zero", True))
    keep_win = bool(job.get("keep_window_size", False))

    # 先检测是否含 DCD_HEX，若未显式传 clock_freq 则对计数器自动加速交互显示至 25Hz（双片级联可设 60Hz）
    clk_override = job.get("clock_freq")
    local_cir = open_circuit_hot(cir, local_dir, clock_freq=clk_override, keep_window_size=keep_win)

    for _, t, (tx0, ty0, tx1, ty1) in find_wins():
        if "Tektronix" in t:
            click(tx1 - 24, ty0 + 20, 0.25)

    # 闭环自适应整页缩放，确保在考场笔记本小屏幕上绝不裁边
    inner_rect, zscale = ensure_circuit_fits_mdi()

    pre_im = ImageGrab.grab().convert("RGB")
    bbox = detect_canvas_circuit_bbox(pre_im, inner_rect, zscale)
    base_red = count_lit_red_pixels(pre_im, bbox, inner_rect)
    init_dcd = decode_dcd_hex_digits(pre_im, bbox, zscale)
    num_dcd = len(init_dcd)
    # 由电路元件确定应识别的位数。漏掉一位时不能按单管验收。
    model = msedit.Circuit(ms14.decode(open(local_cir,"rb").read()))
    display_count = sum(any("DCD_HEX" in v for e in it.iter() for v in e.attrib.values())
                        for it in model.components().values())
    expected = int(job.get("display_count", display_count or num_dcd))
    if expected and num_dcd != expected:
        raise RuntimeError(f"应有 {expected} 位数码管，只定位到 {num_dcd} 位")
    has_dcd = num_dcd > 0
    previous_digits = None

    play_xy, pause_xy, stop_xy = start_sim_and_locate_buttons()
    if sw_indices:
        click_switches_on_canvas(local_cir, pre_im, inner_rect, sw_indices)
        time.sleep(0.38)
    elif not has_dcd:
        time.sleep(0.35)

    best_im = None
    best_red = -1
    best_digits = []
    best_tier = -1
    # tier 分级：
    # 4 = 精确命中 target_digits
    # 3 = 双/多数码管全部位均非 0（如 "15", "23"，直接证明十位进位级联成功！）
    # 2 = 含 2..9 的非零工作数字
    # 1 = 含 1 的非零数字
    # 0 = 全 0 兜底
    poll_dt = 0.05 if has_dcd else 0.15
    deadline = time.time() + wait_s

    while time.time() < deadline:
        im = ImageGrab.grab().convert("RGB")
        red_cnt = count_lit_red_pixels(im, bbox, inner_rect)
        if has_dcd:
            digits = decode_dcd_hex_digits(im, bbox, zscale)
            joined = "".join(digits)
            valid = (len(digits) == num_dcd) and all(d in "0123456789ABCDEF" for d in digits)
            # 两只数码管换位时可能分帧更新，至少连续两次读数一致再验收。
            stable = valid and joined == previous_digits
            previous_digits = joined if valid else None
            if stable:
                is_all_zero = all(d == "0" for d in digits)
                all_nonzero = all(d != "0" for d in digits)
                if target_digits and (joined in target_digits or (num_dcd == 1 and digits[0] in target_digits)):
                    best_im, best_red, best_digits, best_tier = im, red_cnt, digits, 4
                    break
                if avoid_zero and is_all_zero:
                    tier = 0
                elif num_dcd >= 2 and all_nonzero:
                    tier = 3
                elif any(d in "23456789ABCDEF" for d in digits):
                    tier = 2
                else:
                    tier = 1
                if tier > best_tier or (tier == best_tier and red_cnt >= best_red):
                    best_im, best_red, best_digits, best_tier = im, red_cnt, digits, tier
                # 双片级联一旦抓到两位全非0（如 12、15）且未强指定 target_digits，直接锁定收图
                if num_dcd >= 2 and tier >= 3 and not target_digits:
                    break
            elif best_im is None and red_cnt > best_red:
                best_im, best_red, best_digits = im, red_cnt, digits
        else:
            if red_cnt >= best_red:
                best_im = im
                best_red = red_cnt
        time.sleep(poll_dt)

    click(pause_xy[0], pause_xy[1], 0.25)
    if best_im is None or (not has_dcd):
        im_paused = ImageGrab.grab().convert("RGB")
        red_paused = count_lit_red_pixels(im_paused, bbox, inner_rect)
        if best_im is None or red_paused >= best_red:
            best_im = im_paused
            best_red = red_paused

    sx0, sy0, sx1, sy1 = detect_canvas_circuit_bbox(best_im, inner_rect, zscale)
    pad = max(16, int(22 * zscale))
    cx0 = max(inner_rect[0], sx0 - pad)
    cy0 = max(inner_rect[1], sy0 - pad)
    cx1 = min(inner_rect[2], sx1 + pad)
    cy1 = min(inner_rect[3], sy1 + pad)
    cropped = best_im.crop((cx0, cy0, cx1, cy1))
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    accepted = True
    if has_dcd:
        if target_digits:
            accepted = best_tier == 4
        elif avoid_zero:
            accepted = best_tier >= (3 if num_dcd > 1 else 1)
        else:
            accepted = best_tier >= 0
    elif job.get("require_lit"):
        accepted = best_red > base_red
    if accepted:
        cropped.save(out_png)

    click(stop_xy[0], stop_xy[1], 0.35)
    stop_any_running_sim()
    return {
        "ok": accepted,
        "type": "live_canvas",
        "error": None if accepted else "未取得符合条件的稳定读数，未写入截图",
        "base_red_px": base_red,
        "lit_red_px": best_red,
        "digits": best_digits,
        "zscale": round(zscale, 2),
        "out_png": out_png,
        "elapsed_s": round(time.time() - t0, 2),
    }


def run_tek_job(job, local_dir):
    """截取 Tektronix TDS 2024 虚拟示波器真实面板波形（自动缩放定位 XSC1 + 弹窗居中防小屏幕出界）。"""
    t0 = time.time()
    cir = job["ms14"]
    out_png = job["out_png"]
    channels = int(job.get("channels", 2))
    deg = int(job.get("sec_div_ccw_deg", 165))
    keep_win = bool(job.get("keep_window_size", False))

    open_circuit_hot(cir, local_dir, keep_window_size=keep_win)

    for _, t, (tx0, ty0, tx1, ty1) in find_wins():
        if "Tektronix" in t:
            click(tx1 - 24, ty0 + 20, 0.25)

    # 先闭环缩放确保右侧 XSC1 在小屏幕上也 100% 落在画布可视区内
    inner_rect, zscale = ensure_circuit_fits_mdi()
    screen_im = ImageGrab.grab().convert("RGB")
    fallback_xy = (inner_rect[0] + int((inner_rect[2] - inner_rect[0]) * 0.82), (inner_rect[1] + inner_rect[3]) // 2)
    est_xy = job.get("xsc1_xy") or locate_xsc1_screen_xy(screen_im, inner_rect, zscale) or fallback_xy
    xsc_x, xsc_y = int(est_xy[0]), int(est_xy[1])

    step_d = max(16, int(22 * zscale))
    click(xsc_x, xsc_y, 0.75, dbl=True)
    tek_wins = [w for w in find_wins() if "Tektronix" in w[1]]
    if not tek_wins:
        for dx, dy in [(0, -step_d), (0, step_d), (-step_d, 0), (step_d, 0), (0, -2 * step_d), (0, 2 * step_d)]:
            click(xsc_x + dx, xsc_y + dy, 0.55, dbl=True)
            tek_wins = [w for w in find_wins() if "Tektronix" in w[1]]
            if tek_wins:
                break
    if not tek_wins:
        raise RuntimeError(f"未找到 Tektronix 面板窗口 (尝试中心={est_xy}): {cir}")

    tek_hwnd, _, (x0, y0, x1, y1) = tek_wins[0]
    w_tek, h_tek = x1 - x0, y1 - y0

    # 将 Tektronix 窗口移至屏幕可视区中央且低于顶部工具栏，彻底杜绝在小屏幕上右侧旋钮超出屏幕或遮挡运行按钮
    sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    safe_x = max(8, min(sw - w_tek - 8, (sw - w_tek) // 2))
    safe_y = max(inner_rect[1] + 8, min(sh - h_tek - 36, (sh - h_tek) // 2 + 24))
    win32gui.MoveWindow(tek_hwnd, safe_x, safe_y, w_tek, h_tek, True)
    time.sleep(0.25)
    x0, y0, x1, y1 = win32gui.GetWindowRect(tek_hwnd)
    w_tek, h_tek = x1 - x0, y1 - y0

    rx = lambda px: x0 + int(w_tek * px / 1536.0)
    ry = lambda py: y0 + int(h_tek * py / 729.0)
    knob_r = max(13, int(w_tek * 28 / 1536.0))

    play_xy, _, stop_xy = start_sim_and_locate_buttons()
    # 重新置顶 Tektronix 面板（点工具栏运行可能把主窗口提到前面遮住示波器）
    user32.SetForegroundWindow(tek_hwnd)
    time.sleep(0.2)
    for _ in range(2):
        if screen_is_on(x0, y0, x1, y1):
            break
        click(x0 + int(w_tek * 0.15), y0 + int(h_tek * 0.03), 0.2)
        click(rx(74), ry(672), 0.8)
        if screen_is_on(x0, y0, x1, y1):
            break
        click(play_xy[0], play_xy[1], 0.8)
        user32.SetForegroundWindow(tek_hwnd)
        time.sleep(0.2)

    if channels >= 2:
        click(rx(1017), ry(428), 0.35)
    if channels >= 3:
        click(rx(1162), ry(428), 0.35)
    if channels >= 4:
        click(rx(1306), ry(428), 0.35)

    click(rx(1344), ry(104), 1.6)  # AUTOSET
    turn_knob_ccw_deg(rx(1456), ry(532), total_deg=deg, n=10, radius=knob_r)

    # 复用画布开关定位，运行中拉低公共清零端，再观察同一台仪器。
    if job.get("switch_indices"):
        win32gui.MoveWindow(tek_hwnd, sw - 50, safe_y, w_tek, h_tek, True)
        time.sleep(0.45)
        click_switches_on_canvas(cir, screen_im, inner_rect, job["switch_indices"])
        win32gui.MoveWindow(tek_hwnd, safe_x, safe_y, w_tek, h_tek, True)
        user32.SetForegroundWindow(tek_hwnd)
        time.sleep(2)
    # 每隔三像素取点会随方波相位漏掉整行。比较各通道全部着色像素。
    best_cnt = 0
    stable_hits = 0
    previous = None
    t_poll = time.time()
    complete = False
    history = []
    for _ in range(45):
        time.sleep(0.32)
        im = ImageGrab.grab().crop((x0, y0, x1, y1))
        coverage, ink = trace_coverage(im, channels)
        history.append([coverage, ink])
        full = min(coverage) == 10
        # 面板会重新扫描，保留前一次完整扫描来比较，跳过中间的半屏帧。
        if not full:
            continue
        if previous and all(abs(a-b) <= 0.15*max(a,b) for a,b in zip(ink,previous)):
            stable_hits += 1
        else:
            stable_hits = 0
            best_cnt = 0
        previous = ink
        if sum(ink) >= best_cnt:
            best_img, best_cnt = im, sum(ink)
        if stable_hits and time.time()-t_poll >= 3.5:
            complete = True
            break

    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    if complete:
        best_img.save(out_png)

    click(stop_xy[0], stop_xy[1], 0.35)
    stop_any_running_sim()
    click(x1 - int(w_tek * 24 / 1536.0), y0 + int(h_tek * 20 / 729.0), 0.25)
    return {
        "ok": complete,
        "type": "tek",
        "trace_px": best_cnt,
        "coverage": coverage,
        "recent_frames": history[-4:],
        "xsc1_xy": [xsc_x, xsc_y],
        "out_png": out_png,
        "elapsed_s": round(time.time() - t0, 2),
    }


def main():
    manifest_path = sys.argv[1]
    m = json.load(open(manifest_path, encoding="utf-8"))
    res_file = m.get("result_file", os.path.join(HERE, "tek_batch_result.json"))
    out = {"ok": True, "jobs": []}
    t_all = time.time()
    try:
        # 可选压力测试参数：window_size=[w, h] 模拟考场小笔记本内屏窗口尺寸
        win_sz = m.get("window_size")
        if win_sz and len(win_sz) == 2:
            ms = [w for w in find_wins() if "Multisim -" in w[1]]
            if ms:
                win32gui.ShowWindow(ms[0][0], win32con.SW_RESTORE)
                time.sleep(0.2)
                win32gui.MoveWindow(ms[0][0], 60, 40, int(win_sz[0]), int(win_sz[1]), True)
                time.sleep(0.3)

        with tempfile.TemporaryDirectory(prefix="ms14_gui_") as local_dir:
            for job in m["jobs"]:
                if win_sz and "keep_window_size" not in job:
                    job = dict(job, keep_window_size=True)
                jtype = job.get("type", "tek")
                if jtype == "live_canvas":
                    jr = run_live_canvas_job(job, local_dir)
                else:
                    jr = run_tek_job(job, local_dir)
                out["jobs"].append(jr)
                if not jr["ok"]:
                    out["ok"] = False
    except Exception:
        out["ok"] = False
        out["error"] = traceback.format_exc()
    out["total_s"] = round(time.time() - t_all, 2)
    with open(res_file + ".tmp", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    os.replace(res_file + ".tmp", res_file)


if __name__ == "__main__":
    main()
