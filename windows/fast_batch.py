"""常驻热态单会话 Multisim 14 批量构建/校验/仿真/出图引擎 (支持 XSC1 示波器、双时钟改频、多单元防撞号、本地 %TEMP% 高速暂存)。

用法:
  预热常驻 COM 守护进程:  python fast_batch.py --warmup
  关闭常驻 COM 守护进程:  python fast_batch.py --quit
  执行批量任务清单:       python fast_batch.py <manifest_win.json>
"""
import copy
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build
import figure
import ms14
import msedit
import route
import simulation

PS32 = r"C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe"
DAEMON_HOST = "127.0.0.1"
DAEMON_PORT = 18741
DAEMON_SCRIPT = os.path.join(HERE, "com_daemon.ps1")


def _parse_freq_hz(freq_str):
    """把 '500k', '2M', '50', '1.5k' 转为标准浮点数值字符串，供 CiaParamList/doubles 使用。"""
    s = str(freq_str).strip()
    m = re.fullmatch(r"([0-9.]+)\s*([kKmMgG]?)(?:[hH][zZ])?", s)
    if not m:
        return s, s
    val = float(m.group(1))
    unit = m.group(2)
    mult = {"k": 1e3, "K": 1e3, "m": 1e6, "M": 1e6, "g": 1e9, "G": 1e9}.get(unit, 1.0)
    hz = val * mult
    hz_str = str(int(hz)) if hz == int(hz) else str(hz)
    # 规范化 SPICE 参数后缀 (k / M / 空)
    norm_unit = "k" if unit in ("k", "K") else ("M" if unit in ("m", "M") else ("G" if unit in ("g", "G") else ""))
    num_clean = m.group(1)
    return hz_str, num_clean + norm_unit


class ComDaemonClient:
    """连接常驻热态 com_daemon.ps1；若未启动则自动后台拉起并保持常驻（21s 冷启动仅发生一次）。"""
    def __init__(self, auto_spawn=True):
        self.sock = None
        self.rfile = None
        self.wfile = None
        self.connect_s = 0.0
        self.spawned = False
        t0 = time.time()
        if not self._try_connect():
            if not auto_spawn:
                raise RuntimeError("com_daemon 未运行")
            self._spawn_daemon()
            self.spawned = True
            deadline = time.time() + 45.0
            while time.time() < deadline:
                if self._try_connect():
                    break
                time.sleep(0.35)
            else:
                raise RuntimeError("启动 com_daemon 超时 (45s)")
        ping = self.call({"cmd": "ping"})
        self.connect_s = round(time.time() - t0, 3)
        self.daemon_pid = ping.get("pid")

    def _try_connect(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(2.0)
        try:
            s.connect((DAEMON_HOST, DAEMON_PORT))
            s.settimeout(180.0)
            self.sock = s
            self.rfile = s.makefile("r", encoding="utf-8", newline="\n")
            self.wfile = s.makefile("w", encoding="utf-8", newline="\n")
            return True
        except Exception:
            try:
                s.close()
            except Exception:
                pass
            return False

    def _spawn_daemon(self):
        launcher = os.path.join(HERE, "start_com_daemon.ps1")
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", launcher],
            capture_output=True, text=True, check=True,
        )

    def call(self, payload):
        self.wfile.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self.wfile.flush()
        while True:
            line = self.rfile.readline()
            if not line:
                raise RuntimeError(f"com_daemon 连接中断 (可能传入了非法器件型号): {payload.get('cmd')}")
            s = line.strip()
            if s.startswith("{"):
                res = json.loads(s)
                break
        if not res.get("ok"):
            raise RuntimeError(f"COM {payload.get('cmd')} 失败: {res.get('error')}")
        return res

    def close(self):
        for f in (self.wfile, self.rfile, self.sock):
            if f is not None:
                try:
                    f.close()
                except Exception:
                    pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def parse_netlist_text(text):
    nets = {}
    dashes = 0
    for line in text.splitlines():
        if line.startswith("---"):
            dashes += 1
            continue
        f = line.split()
        if dashes < 2 or len(f) < 4 or line[0].isspace():
            continue
        comp = "0" if f[-2].startswith("_uc") else re.sub(r"^(U\d+)[A-Z]$", r"\1", f[-2])
        nets.setdefault(f[0], set()).add(comp + "." + f[-1])
    return nets


def check_nets(netlist_text, spec_nets):
    nets = parse_netlist_text(netlist_text)
    if not nets:
        return {"ok": False, "error": "空网表"}

    def strip_got(s):
        return frozenset(p for p in s if not re.match(r"(U\d+\.(VCC|GND)|XSC\d+\..+)$", p))

    def strip_want(s):
        kept = frozenset(p for p in s if not re.match(r"(U\d+\.(VCC|GND)|XSC\d+\..+)$", p))
        return kept

    got = {strip_got(s) for s in nets.values()} - {frozenset(), frozenset({"GND.GND"})}
    want = {strip_want(v) for v in spec_nets.values()} - {frozenset(), frozenset({"GND.GND"})}
    if got == want:
        return {"ok": True, "netlist_nets": len(got), "spec_nets": len(want), "missing": [], "extra": []}

    def norm_u(fset):
        return frozenset(re.sub(r"^U\d+\.", "U*.", p) for p in fset)

    if {norm_u(s) for s in got} == {norm_u(s) for s in want}:
        return {
            "ok": True, "renamed_ok": True, "netlist_nets": len(got), "spec_nets": len(want),
            "missing": [sorted(s) for s in want - got], "extra": [sorted(s) for s in got - want],
        }
    return {
        "ok": False, "netlist_nets": len(got), "spec_nets": len(want),
        "missing": [sorted(s) for s in want - got], "extra": [sorted(s) for s in got - want],
    }


def set_clock_freq(c, freq_str):
    """同时支持 DIGITAL_CLOCK 和 CLOCK_VOLTAGE 两种脉冲源改频与图面文字同步。"""
    hz_str, spice_freq = _parse_freq_hz(freq_str)
    label_hz = spice_freq + "Hz"
    for name, comp in c.components().items():
        xml_s = ET.tostring(comp[0], encoding="unicode")
        is_dclk = "DIGITAL_CLOCK" in xml_s
        is_vclk = "CLOCK_VOLTAGE" in xml_s
        if not (is_dclk or is_vclk):
            continue
        pl = comp[0].find(".//CiaParamList")
        if pl is not None:
            dbls = pl.find("doubles")
            prms = pl.find("parameters")
            if dbls is not None and len(dbls) > 1:
                dbls[1].set("Value", hz_str)
            if prms is not None and len(prms) > 1:
                prms[1].set("Value", "&ASC" + spice_freq)
        gfx = c.graphic_of(comp)
        if gfx is not None:
            for e in gfx.iter("CIITSymTextCompValue"):
                out = e.get("Output", "")
                if is_vclk and "\n" in out:
                    lines = out.split("\n", 1)
                    e.set("Output", "&ASC" + label_hz + " \n" + lines[1])
                elif out:
                    e.set("Output", "&ASC" + label_hz + " ")


def add_probes_for_sim(c, allow_overflow=False):
    if not allow_overflow:
        try:
            return simulation.prepare(c)
        except ValueError:
            # 当高列多门电路底部贴近图框下沿 (bottom > 573) 时，自动回退到探针上方/侧方紧凑放置结果框
            pass
    template = ET.parse(os.path.join(HERE, "probe_template.xml")).getroot()
    next_id = max([int(p.get("UniqueID", 0)) for p in c.root.iter("CIITProbeExtComponent")] + [0]) + 1
    probes = []
    for name, comp in c.components().items():
        if not any("PROBE_DIG" in v for e in comp.iter() for v in e.attrib.values()):
            continue
        pins, _ = route.symbol_geometry(c.graphic_of(comp))
        _, _, x, y = pins[0]
        logical, graphic = copy.deepcopy(template[0]), copy.deepcopy(template[1])
        cid, gid = str(c.new_id()), str(c.new_id())
        logical.set("CiID", cid)
        logical[0].set("SymCompID", gid)
        logical[0].set("Circuit", c.elements.find("Item[@Class='CiCircuit']").get("CiID"))
        logical[0].set("InstanceID", "{" + str(uuid.uuid4()).upper() + "}")
        logical[0].set("LocalName", "&ASCMeasure_" + name)
        graphic.set("ID", gid)
        g = graphic[0]
        g.set("CiProbeExtComp", cid)
        g.set("UniqueID", str(next_id))
        g.set("FileDataPackageID", "&ASCX_" + format(int(gid), "x"))
        g.set("Transformer-M20", str(x))
        g.set("Transformer-M21", str(y))
        bx = 30 + ((next_id - 1) % 6) * 140
        by = 100 + (((next_id - 1) // 6) % 2) * 88 if y > 220 else min(600, y + 36)
        g.set("InfoBoxOffsetX", str(bx - x - 13))
        g.set("InfoBoxOffsetY", str(y - by - 66))
        for e in g.iter("Element"):
            if e.get("Key") == "&ASCNI_EWB_COMPHANDLE_EXT":
                e[0].set("Data", gid)
        saved = copy.deepcopy(template[2])
        saved.set("CompLongName", g.get("FileDataPackageID"))
        for e in saved.iter("Element"):
            if e.get("Key") == "&ASCNI_EWB_COMPHANDLE_EXT":
                e[0].set("Data", gid)
        instruments = c.root.find(".//CIITHierDoc/InstrumentsData")
        if instruments is None:
            instruments = ET.SubElement(c.root.find(".//CIITHierDoc"), "InstrumentsData")
        instruments.append(saved)
        c.elements.append(logical)
        c.graphics.append(graphic)
        c._ref(gid, "CIITProbeExtComponent")
        lst = c.ccircuit.find("ProbeExts")
        if lst is None:
            lst = ET.SubElement(c.ccircuit, "ProbeExts")
        ET.SubElement(lst, "Item", CiID=cid)
        probes.append(g)
        next_id += 1
    for e in c.root.iter("TotalProbeTriggers"):
        e.set("NextProbeID", str(next_id))
    return probes


def build_in_worker(worker, spec_path, local_ms14, clock_freq=None, work_dir=None):
    spec = json.load(open(spec_path, encoding="utf-8"))
    parts = spec["parts"]
    has_xsc1 = bool(spec.get("xsc1")) or any(
        p.get("role") == "scope" or p.get("name") == "XSC1" for p in parts
    )
    if has_xsc1 and not any(p.get("name") == "XSC1" for p in parts):
        parts = list(parts) + [{"name": "XSC1", "role": "scope"}]
        spec = dict(spec, parts=parts)

    base_file = "base_with_xsc1.ms14" if has_xsc1 else "base_clean.ms14"
    c = msedit.Circuit(ms14.decode(open(os.path.join(HERE, base_file), "rb").read()))
    for n in [n for n in c.components() if n.startswith("U")]:
        c.delete(n)

    rep_parts = [p for p in parts if not (p.get("role") == "scope" or p.get("name") == "XSC1")]
    for i in range(len(rep_parts)):
        c.clone("S1", "P%d" % (i + 1))
        c.rotate180("P%d" % (i + 1))
        c.graphic_of(c.components()["P%d" % (i + 1)])[0].attrib["OrientationFlip"] = "0"

    for extra_sw in ("S2", "S3"):
        if extra_sw in c.components():
            c.delete(extra_sw)

    switches = ["S%d" % (i + 1) for i in range(spec["switches"])]
    if not switches:
        c.delete("S1")
    else:
        for i, n in enumerate(switches[1:], start=1):
            c.clone("S1", n)
            build.set_key(c, n, "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[i])
        build.set_key(c, "S1", "A")

    if rep_parts:
        stage1 = os.path.join(work_dir, "s1.ms14")
        stage2 = os.path.join(work_dir, "s2.ms14")
        open(stage1, "wb").write(ms14.encode(c.tobytes()))
        table = [
            {"placeholder": f"P{i+1}", "section": "",
             "group": p["lib"][0], "family": p["lib"][1], "part": p["lib"][2]}
            for i, p in enumerate(rep_parts)
        ]
        rep = worker.call({"cmd": "replace", "input": stage1, "output": stage2, "table": table})
        mapping = rep["mapping"]
        c = msedit.Circuit(ms14.decode(open(stage2, "rb").read()))

        # 两阶段防撞号重命名: old -> TMPR_i -> target (兼容 SaveAs 自动归一化 LocalName 的情况)
        kept = {"VCC", "GND", "XSC1"} | set(switches)
        ordered_new = [k for k in c.components().keys() if k not in kept]
        tmp_names = []
        for i, p in enumerate(rep_parts):
            cur = mapping[f"P{i+1}"]
            if cur not in c.components():
                cur = ordered_new[i]
            tn = f"TMPREF{i+1}"
            build.rename(c, cur, tn)
            tmp_names.append((tn, p["name"]))
        for tn, target_name in tmp_names:
            build.rename(c, tn, target_name)

    for i, name in enumerate(switches):
        build.set_key(c, name, "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[i])
    build.sync_refdes(c)
    build.arrange(c, spec)
    if clock_freq:
        set_clock_freq(c, clock_freq)

    open(local_ms14, "wb").write(ms14.encode(c.tobytes()))
    return spec, c


def _xsc1_norm_pos(c):
    """返回 XSC1 在整张 A 纸及元件包围盒中的归一化中心位置，供 GUI 自动定位双击。"""
    if "XSC1" not in c.components():
        return None
    _, r = build.geometry_of(c, "XSC1")
    cx, cy = (r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0
    exts = [build.display_extent(c, n) for n in c.components()]
    bx0, by0 = min(e[0] for e in exts), min(e[1] for e in exts)
    bx1, by1 = max(e[2] for e in exts), max(e[3] for e in exts)
    return {
        "sheet_nx": round(cx / 960.0, 4),
        "sheet_ny": round(cy / 720.0, 4),
        "bbox_nx": round((cx - bx0) / max(1.0, bx1 - bx0), 4),
        "bbox_ny": round((cy - by0) / max(1.0, by1 - by0), 4),
        "rect": [round(v, 1) for v in r],
    }


def run_job(worker, job):
    t0 = time.time()
    spec_path = job["spec"]
    out_prefix = job["output_prefix"]
    mode = job.get("mode", "simulated")
    clock_freq = job.get("clock_freq")
    duration = float(job.get("duration", 0.001))
    samples_cnt = int(job.get("samples", 100))
    also_original = bool(job.get("also_original", False))

    os.makedirs(os.path.dirname(os.path.abspath(out_prefix)), exist_ok=True)
    ms14_dest = out_prefix + ".ms14"

    with tempfile.TemporaryDirectory(prefix="ms14_fast_") as work_dir:
        local_ms14 = os.path.join(work_dir, "circuit.ms14")
        spec, c_built = build_in_worker(worker, spec_path, local_ms14, clock_freq=clock_freq, work_dir=work_dir)
        xsc1_pos = _xsc1_norm_pos(c_built)

        want_netlist = bool(spec.get("nets"))
        want_orig = (mode == "original" or also_original)
        local_orig_base = os.path.join(work_dir, "orig_img") if want_orig else ""

        if want_orig:
            c_orig = msedit.Circuit(ms14.decode(open(local_ms14, "rb").read()))
            has_probe_ext = False
            for p in c_orig.root.iter("CIITProbeExtComponent"):
                p.set("ShowInfo", "0")
                has_probe_ext = True
            inspect_in = os.path.join(work_dir, "orig_clean.ms14") if has_probe_ext else local_ms14
            if has_probe_ext:
                open(inspect_in, "wb").write(ms14.encode(c_orig.tobytes()))
        else:
            inspect_in = local_ms14

        conn = {"ok": True}
        if want_netlist or want_orig:
            ins = worker.call({
                "cmd": "inspect",
                "ms14": inspect_in,
                "want_netlist": want_netlist,
                "output_base": local_orig_base,
            })
            if want_netlist:
                conn = check_nets(ins["netlist"], spec["nets"])
                if not conn.get("ok"):
                    shutil.copy2(local_ms14, ms14_dest)
                    return {"ok": False, "stage": "check_connectivity", "connectivity": conn, "elapsed_s": round(time.time() - t0, 2)}

        shutil.copy2(local_ms14, ms14_dest)
        outputs = {"circuit": ms14_dest}
        if xsc1_pos:
            outputs["xsc1_pos"] = xsc1_pos

        if want_orig:
            local_orig_png = local_orig_base + ".png"
            figure.crop(local_orig_png, local_orig_png)
            orig_dest = out_prefix + "_original.png"
            shutil.copy2(local_orig_png, orig_dest)
            outputs["original_image"] = orig_dest

        if mode in ("simulated", "waveform"):
            c = msedit.Circuit(ms14.decode(open(local_ms14, "rb").read()))
            probes = add_probes_for_sim(c, allow_overflow=(mode == "waveform"))
            sim_in = os.path.join(work_dir, "sim_in.ms14")
            open(sim_in, "wb").write(ms14.encode(c.tobytes()))
            sim_res = worker.call({"cmd": "simulate", "ms14": sim_in, "duration": duration, "samples": samples_cnt})
            samples = sim_res["results"]
            res_json = out_prefix + "_simulated.results.json"
            Path(res_json).write_text(json.dumps(samples, ensure_ascii=False, indent=2), encoding="utf-8")
            outputs["samples"] = res_json

            if mode == "simulated":
                for p in probes:
                    it = c.elements.find("Item[@CiID='%s']" % p.get("CiProbeExtComp"))
                    raw = it[0].get("LocalName")
                    name = raw[4:] if raw.startswith("&ASC") else re.sub(
                        r"_uc([1-9])([0-9a-fA-F]+)",
                        lambda m: "".join(chr(int(m[2][j:j+4], 16)) for j in range(0, int(m[1])*4, 4)) + m[2][int(m[1])*4:],
                        raw[4:]
                    )
                    key = "V(" + name + ")"
                    if key not in samples:
                        raise ValueError("缺少实际探针结果：" + key)
                    text = simulation.measured_text(samples[key])
                    p.set("InfoBoxText", text)
                    for node in c.root.iter("CSourceSymbolCollectNode"):
                        if node.get("CompLongName") == p.get("FileDataPackageID"):
                            for e in node.iter("Element"):
                                if e.get("Key") == "&ASCNI_EWB_DISPLAYDATA_EXT":
                                    e[0].set("Data", text)
                local_sim_ms14 = os.path.join(work_dir, "sim_out.ms14")
                local_sim_base = os.path.join(work_dir, "sim_out_img")
                open(local_sim_ms14, "wb").write(ms14.encode(c.tobytes()))
                worker.call({"cmd": "image", "ms14": local_sim_ms14, "output_base": local_sim_base})
                local_sim_png = local_sim_base + ".png"
                figure.crop(local_sim_png, local_sim_png)

                sim_ms14_dest = out_prefix + "_simulated.ms14"
                sim_png_dest = out_prefix + "_simulated.png"
                shutil.copy2(local_sim_ms14, sim_ms14_dest)
                shutil.copy2(local_sim_png, sim_png_dest)
                outputs["simulated_ms14"] = sim_ms14_dest
                outputs["simulated_image"] = sim_png_dest

    return {"ok": True, "connectivity": conn, "outputs": outputs, "elapsed_s": round(time.time() - t0, 2)}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) >= 2 and sys.argv[1] == "--warmup":
        with ComDaemonClient(auto_spawn=True) as w:
            print(json.dumps({"ok": True, "mode": "warmup", "connect_s": w.connect_s, "spawned": w.spawned, "pid": w.daemon_pid}))
        return
    if len(sys.argv) >= 2 and sys.argv[1] == "--quit":
        try:
            with ComDaemonClient(auto_spawn=False) as w:
                w.call({"cmd": "quit"})
            print(json.dumps({"ok": True, "mode": "quit", "stopped": True}))
        except Exception:
            print(json.dumps({"ok": True, "mode": "quit", "stopped": False}))
        return

    manifest_path = sys.argv[1]
    manifest = json.load(open(manifest_path, encoding="utf-8"))
    t_all = time.time()
    results = []
    with ComDaemonClient(auto_spawn=True) as worker:
        connect_s = worker.connect_s
        for job in manifest["jobs"]:
            t_j = time.time()
            try:
                results.append(run_job(worker, job))
            except Exception as exc:
                results.append({"ok": False, "spec": job.get("spec"), "error": str(exc), "elapsed_s": round(time.time() - t_j, 2)})
    print(json.dumps({
        "ok": all(r.get("ok") for r in results),
        "connect_s": connect_s,
        "total_s": round(time.time() - t_all, 2),
        "jobs": results,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
