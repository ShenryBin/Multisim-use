#!/usr/bin/env bash
# 通过 SSH 直连 Windows 11 虚拟机里的常驻热态单会话 COM 引擎 (fast_batch.py + com_daemon.ps1)，
# 支持 --warmup 预热、--quit 释放、单电路模式与 --batch 多电路单会话批量模式，并自动绘制 waveform PNG。
#
# 用法:
#   预热守护进程: dispatch_win_multisim.sh --warmup
#   停止守护进程: dispatch_win_multisim.sh --quit
#   单电路:       dispatch_win_multisim.sh <Mac端spec.json> <Mac端输出前缀(不含扩展名)> [simulated|original|waveform]
#   批量模式:     dispatch_win_multisim.sh --batch <Mac端manifest.json>

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

to_unc() {
  local p="$1"
  local dir base abs
  dir="$(cd "$(dirname "$p")" 2>/dev/null && pwd)" || {
    mkdir -p "$(dirname "$p")"
    dir="$(cd "$(dirname "$p")" && pwd)"
  }
  base="$(basename "$p")"
  abs="${dir}/${base}"
  if [[ "$abs" != $HOME/* ]]; then
    echo "错误: 路径必须位于 $HOME/ 下才能通过 \\\\Mac\\Home 共享访问: $abs" >&2
    exit 2
  fi
  local rel="${abs#$HOME/}"
  echo "\\\\Mac\\Home\\${rel//\//\\}"
}

# 只连接明确指定的 SSH 主机。
: "${MULTISIM_HOST:?请设置 Windows SSH 别名 MULTISIM_HOST}"
WIN_HOST="$MULTISIM_HOST"
[[ "$WIN_HOST" =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.@-]*$ ]] || exit 2
export WIN_HOST

# 支持 --warmup / --quit 快捷控制常驻 COM 守护进程
if [[ "${1:-}" == "--warmup" || "${1:-}" == "--quit" ]]; then
  ssh -o BatchMode=yes "$WIN_HOST" \
    "C:\\Multisim-use\\windows\\.venv\\Scripts\\python.exe C:\\Multisim-use\\windows\\fast_batch.py $1"
  exit 0
fi

# 2. 解析参数并构造标准 Mac 侧 manifest.json
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT
MAC_MANIFEST="${TMP_DIR}/manifest_mac.json"

if [[ "${1:-}" == "--batch" ]]; then
  if [[ $# -lt 2 || ! -f "$2" ]]; then
    echo "用法: $0 --batch <manifest.json>" >&2
    exit 2
  fi
  cp "$2" "$MAC_MANIFEST"
else
  if [[ $# -lt 2 ]]; then
    echo "用法: $0 <Mac端spec.json> <Mac端输出前缀(不含扩展名)> [simulated|original|waveform]" >&2
    exit 2
  fi
  SPEC_PATH="$1"
  OUT_PREFIX="$2"
  MODE="${3:-simulated}"
  if [[ ! -f "$SPEC_PATH" ]]; then
    echo "错误: 找不到 spec 文件: $SPEC_PATH" >&2
    exit 2
  fi
  python3 - "$SPEC_PATH" "$OUT_PREFIX" "$MODE" "$MAC_MANIFEST" << 'PYEOF'
import json, sys
spec, pref, mode, out_p = sys.argv[1:5]
json.dump({"jobs": [{"spec": spec, "output_prefix": pref, "mode": mode}]}, open(out_p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
PYEOF
fi

# 3. 保留旧文件并转换路径为 UNC，写入临时共享目录供 Windows 读取
SHARED_MANIFEST="$HOME/Documents/.win_batch_manifest_$$.json"
trap 'rm -rf "$TMP_DIR" "$SHARED_MANIFEST"' EXIT

python3 - "$MAC_MANIFEST" "$SHARED_MANIFEST" << 'PYEOF'
import json, os, sys

def to_unc(p):
    p = os.path.abspath(p)
    if not p.startswith(os.path.expanduser("~/")):
        raise ValueError(f"路径必须在 $HOME/ 下: {p}")
    rel = p[len(os.path.expanduser("~/")):].replace("/", "\\")
    return "\\\\Mac\\Home\\" + rel

m = json.load(open(sys.argv[1], encoding="utf-8"))
win_jobs = []
for j in m["jobs"]:
    pref = os.path.abspath(j["output_prefix"])
    os.makedirs(os.path.dirname(pref), exist_ok=True)
    if j.get("mode", "simulated") not in {"simulated","original","waveform"}:
        raise ValueError("未知建图模式")
    with open(j["spec"], encoding="utf-8-sig") as f:
        spec = json.load(f)
    if any(p.get("section") for p in spec["parts"]):
        raise ValueError("COM 不支持非空 section，请用独立逻辑单元并注明实物映射")
    wj = dict(j)
    wj["spec"] = to_unc(j["spec"])
    wj["output_prefix"] = to_unc(pref)
    win_jobs.append(wj)

json.dump({"jobs": win_jobs}, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=2)
PYEOF

UNC_MANIFEST="$(to_unc "$SHARED_MANIFEST")"

# 读取当前引擎，适配副本使用独立名称，不改共享源文件。
REMOTE="$WIN_HOST:C:/Multisim-use/windows"
scp -q -o BatchMode=yes "$REMOTE/fast_batch.py" "$REMOTE/build.py" "$TMP_DIR/"
python3 "$SCRIPT_DIR/prepare_builder.py" "$TMP_DIR"
scp -q -o BatchMode=yes "$TMP_DIR/codex_layout.py" "$TMP_DIR/codex_fast_batch.py" "$REMOTE/"
# 4. 一次 SSH + 常驻热态 Multisim COM 完成所有 jobs
BATCH_OUT="${TMP_DIR}/batch_out.json"
ssh -o BatchMode=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=20 "$WIN_HOST" \
  "C:\\Multisim-use\\windows\\.venv\\Scripts\\python.exe C:\\Multisim-use\\windows\\codex_fast_batch.py \"${UNC_MANIFEST}\"" > "$BATCH_OUT"

# 5. 若 manifest 中为 waveform 任务配置了 waveform_png，在 Mac 侧自动绘制波形图
python3 - "$MAC_MANIFEST" "$BATCH_OUT" "${SCRIPT_DIR}/plot_waveform.py" << 'PYEOF'
import json, subprocess, sys

mac_m = json.load(open(sys.argv[1], encoding="utf-8"))
res = json.load(open(sys.argv[2], encoding="utf-8"))
plotter = sys.argv[3]

for job, jres in zip(mac_m["jobs"], res.get("jobs", [])):
    if job.get("mode") == "waveform" and job.get("waveform_png") and jres.get("ok"):
        res_json = job["output_prefix"] + "_simulated.results.json"
        cmd = [
            sys.executable, plotter,
            "--json", res_json,
            "--out", job["waveform_png"],
            "--title", job.get("waveform_title", "仿真波形 (Multisim 14)"),
            "--edge", job.get("waveform_edge", "none"),
        ]
        if job.get("ch1_label"):
            cmd += ["--ch1-label", job["ch1_label"]]
        if job.get("ch2_label"):
            cmd += ["--ch2-label", job["ch2_label"]]
        subprocess.run(cmd, check=True)
        jres.setdefault("outputs", {})["waveform_png"] = job["waveform_png"]

print(json.dumps(res, ensure_ascii=False, indent=2))
if not (res.get("ok") and mac_m["jobs"] and len(res.get("jobs",[])) == len(mac_m["jobs"])
        and all(row.get("ok") and row.get("connectivity",{}).get("ok",True) for row in res["jobs"])):
    sys.exit(1)
PYEOF
