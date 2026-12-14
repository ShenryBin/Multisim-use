"""为 Codex 生成独立的 Windows 建图入口，保留共享引擎原件。"""
from pathlib import Path
import sys

root = Path(sys.argv[1])

def replace_once(text, old, new):
    if text.count(old) != 1:
        raise RuntimeError(f"Windows 建图引擎已变更，请重新核对适配位置 {old!r}")
    return text.replace(old, new)

batch = (root/'fast_batch.py').read_text(encoding='utf-8-sig')
layout = (root/'build.py').read_text(encoding='utf-8-sig')
batch = replace_once(batch, '\nimport build\n', '\nimport codex_layout as build\n')
# SaveAs 可能全局重编号。先冻结映射，避免迭代中已改名的元件被再次选中。
start = batch.index('        tmp_names = []',batch.index('        ordered_new ='))
end = batch.index('            tn = f"TMPREF',start)
batch = batch[:start]+'''        original = [mapping[f"P{i+1}"] for i in range(len(rep_parts))]
        if len(ordered_new) != len(original):
            raise ValueError("另存后元件数量不一致，停止改名")
        resolved = original if set(original) == set(ordered_new) else ordered_new
        tmp_names = []
        for i, p in enumerate(rep_parts):
            cur = resolved[i]
'''+batch[end:]
# 网表不一致时不覆盖原文件。
batch = replace_once(batch,'                    shutil.copy2(local_ms14, ms14_dest)\n','')
layout = replace_once(layout,'    chip_vgap = 2 * G','''    # 垂直排列的触发器在上、下方还有异步输入引脚。
    flipflops = [p for p in raw_chips if p.get("lib", [""])[-1].startswith(("74LS74", "74LS112"))]
    chip_vgap = (9 if len(flipflops) >= 2 else 2) * G''')
for name,source in [('codex_layout.py',layout),('codex_fast_batch.py',batch)]:
    compile(source,name,'exec')
    (root/name).write_text(source,encoding='utf-8')
