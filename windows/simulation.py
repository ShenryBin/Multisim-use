# Modified 2026-12-14 for Multisim use. See README.md for upstream.
"""Native voltage probe preparation and measured-result image export."""
import copy
import json
import math
import os
import re
from pathlib import Path
import subprocess
import tempfile
import uuid
import xml.etree.ElementTree as ET

import ms14
import msedit
import route
import netcheck

HERE = Path(__file__).resolve().parent


def prepare(c):
    probes = list(c.root.iter('CIITProbeExtComponent'))
    points = {(round(float(p.get('Transformer-M20'))), round(float(p.get('Transformer-M21')))) for p in probes}
    template = ET.parse(HERE / 'probe_template.xml').getroot()
    bottom = 300
    for name, comp in c.components().items():
        if not name.startswith('S') and name not in ('VCC', 'GND', '0'):
            graphic = c.graphic_of(comp)
            _, rect = route.symbol_geometry(graphic)
            bottom = max(bottom, route.extent(rect, route.label_boxes(graphic))[3])
    next_id = max([int(p.get('UniqueID', '0')) for p in probes] + [0]) + 1
    for name, comp in c.components().items():
        # Library probes have a single visible input; XCP current clamps do not.
        if not any('PROBE_DIG' in v for e in comp.iter() for v in e.attrib.values()):
            continue
        pins, _ = route.symbol_geometry(c.graphic_of(comp))
        if len(pins) != 1:
            raise ValueError('Cannot locate probe input: ' + name)
        _, _, x, y = pins[0]
        if (x, y) in points:
            continue
        logical, graphic = copy.deepcopy(template[0]), copy.deepcopy(template[1])
        cid, gid = str(c.new_id()), str(c.new_id())
        logical.set('CiID', cid)
        logical[0].set('SymCompID', gid)
        logical[0].set('Circuit', c.elements.find("Item[@Class='CiCircuit']").get('CiID'))
        logical[0].set('InstanceID', '{' + str(uuid.uuid4()).upper() + '}')
        logical[0].set('LocalName', '&ASCMeasure_' + name)
        graphic.set('ID', gid)
        g = graphic[0]
        g.set('CiProbeExtComp', cid)
        g.set('UniqueID', str(next_id))
        g.set('FileDataPackageID', '&ASCX_' + format(int(gid), 'x'))
        g.set('Transformer-M20', str(x)); g.set('Transformer-M21', str(y))
        # Keep result boxes below the component bank and its output wiring.
        bx = max(30, min(820, x - 45))
        by = bottom + 27 + ((next_id - 1) % 2) * 90
        if by + 90 > 690:
            by = bottom + 27
            if by + 90 > 690:
                raise ValueError("没有足够空间显示探针结果框，请先调整电路布局")
        for pg in probes:
            px = float(pg.get("Transformer-M20")) + float(pg.get("InfoBoxOffsetX")) + 13
            py = float(pg.get("Transformer-M21")) - float(pg.get("InfoBoxOffsetY")) - 66
            if abs(py - by) < 80 and abs(px - bx) < 135:
                bx = min(820, max(30, px + 135))
        g.set('InfoBoxOffsetX', str(bx - x - 13)); g.set('InfoBoxOffsetY', str(y - by - 66))
        for e in g.iter('Element'):
            if e.get('Key') == '&ASCNI_EWB_COMPHANDLE_EXT': e[0].set('Data', gid)
        saved = copy.deepcopy(template[2])
        saved.set('CompLongName', g.get('FileDataPackageID'))
        for e in saved.iter('Element'):
            if e.get('Key') == '&ASCNI_EWB_COMPHANDLE_EXT': e[0].set('Data', gid)
        instruments = c.root.find('.//CIITHierDoc/InstrumentsData')
        if instruments is None:
            instruments = ET.SubElement(c.root.find('.//CIITHierDoc'), 'InstrumentsData')
        instruments.append(saved)
        c.elements.append(logical); c.graphics.append(graphic)
        c._ref(gid, 'CIITProbeExtComponent')
        lst = c.ccircuit.find('ProbeExts')
        if lst is None: lst = ET.SubElement(c.ccircuit, 'ProbeExts')
        ET.SubElement(lst, 'Item', CiID=cid)
        probes.append(g); points.add((x, y)); next_id += 1
    for e in c.root.iter('TotalProbeTriggers'): e.set('NextProbeID', str(next_id))
    for p in probes:
        p.set('ShowInfo', '1'); p.set('InfoBoxText', '&ASCpending')
    for e in c.root.iter('Element'):
        if e.get('Key') == '&ASCNI_EWB_DISPLAYDATA_EXT': e[0].set('Data', '&ASCpending')
    return probes


def measured_text(sample):
    values = sample['values']
    times = sample['times']
    if len(values) < 2 or len(values) != len(times) or not all(math.isfinite(float(v)) for v in values + times):
        raise ValueError('Invalid or missing probe samples')
    return '&ASC V: %.3g V\r\n V(p-p): %.3g V\r\n V(rms): %.3g V\r\n V(dc): %.3g V\r\n t: %.3g s\r\n' % (
        values[-1], max(values)-min(values), math.sqrt(sum(v*v for v in values)/len(values)),
        sum(values)/len(values), times[-1])


def export(source, output, mode, duration=0.001):
    if mode not in ('original', 'simulated'):
        raise ValueError('请先询问用户：导出原电路图，还是运行后的电路图？')
    if isinstance(duration, bool) or not math.isfinite(duration) or not 0 < duration <= 10:
        raise ValueError('duration 必须在 0～10 秒之间（不含 0）')
    output = Path(output).resolve()
    if output.suffix.lower() != '.png': output = Path(str(output) + '.png')
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(source).resolve()
        c = msedit.Circuit(ms14.decode(source.read_bytes()))
        result_path = output.with_suffix('.results.json')
        design_path = output.with_suffix('.ms14')
        if mode == 'simulated':
            if design_path == source: raise ValueError('输出副本不能覆盖输入电路，请换一个输出名称')
            if design_path.exists() or result_path.exists(): raise FileExistsError('结果副本已存在，请换一个输出名称')
            probes = prepare(c)
            stage = Path(tmp, 'input.ms14'); data = Path(tmp, 'data.json')
            stage.write_bytes(ms14.encode(c.tobytes()))
            res = subprocess.run([netcheck.PS32, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                str(HERE/'simulation.ps1'), str(stage), str(data), str(duration)], capture_output=True, timeout=300)
            if res.returncode or not data.exists(): raise RuntimeError('仿真采样失败：' + res.stderr.decode('utf-8', 'replace')[-2000:])
            samples = json.loads(data.read_text(encoding='utf-8-sig'))
            for p in probes:
                it = c.elements.find("Item[@CiID='%s']" % p.get('CiProbeExtComp'))
                raw = it[0].get('LocalName')
                name = raw[4:] if raw.startswith('&ASC') else re.sub(r'_uc([1-9])([0-9a-fA-F]+)', lambda m: ''.join(chr(int(m[2][j:j+4], 16)) for j in range(0, int(m[1])*4, 4)) + m[2][int(m[1])*4:], raw[4:])
                key = 'V(' + name + ')'
                if key not in samples: raise ValueError('缺少实际探针结果：' + key)
                text = measured_text(samples[key]); p.set('InfoBoxText', text)
                for node in c.root.iter('CSourceSymbolCollectNode'):
                    if node.get('CompLongName') == p.get('FileDataPackageID'):
                        for e in node.iter('Element'):
                            if e.get('Key') == '&ASCNI_EWB_DISPLAYDATA_EXT': e[0].set('Data', text)
        else:
            # A saved file may contain old readings; original mode hides them.
            for p in c.root.iter('CIITProbeExtComponent'): p.set('ShowInfo', '0')
        stage = Path(tmp, 'display.ms14'); stage.write_bytes(ms14.encode(c.tobytes()))
        png = Path(tmp, 'page.png')
        netcheck.run_report(str(stage), 'image', str(png.with_suffix('')))
        if not png.exists(): raise RuntimeError('Multisim 没有导出图片')
        output.write_bytes(png.read_bytes())
        if mode == 'simulated':
            design_path.write_bytes(stage.read_bytes())
            result_path.write_text(json.dumps(samples, ensure_ascii=False, indent=2), encoding='utf-8')
            return {'image':str(output), 'circuit':str(design_path), 'samples':str(result_path), 'mode':mode}
        return {'image':str(output), 'mode':mode}
