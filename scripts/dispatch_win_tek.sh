#!/usr/bin/env bash
# Mac 侧一键调度 Windows 11 单进程热切换 GUI 批量截图引擎（Tektronix 示波器 + DCD_HEX 实时亮灯画布）。
# 用法: dispatch_win_tek.sh <Mac端tek_manifest.json>

set -euo pipefail

if [[ $# -lt 1 || ! -f "$1" ]]; then
  echo "用法: $0 <Mac端tek_manifest.json>" >&2
  exit 2
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MAC_MANIFEST="$1"

: "${MULTISIM_HOST:?请设置 Windows SSH 别名 MULTISIM_HOST}"
WIN_HOST="$MULTISIM_HOST"
[[ "$WIN_HOST" =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.@-]*$ ]] || exit 2
export WIN_HOST

SHARED_M="$HOME/Documents/.win_tek_manifest_$$.json"
trap 'rm -f "$SHARED_M"' EXIT

python3 - "$MAC_MANIFEST" "$SHARED_M" << 'PYEOF'
import json, os, sys

def to_unc(p):
    p = os.path.abspath(p)
    if not p.startswith(os.path.expanduser("~/")):
        raise ValueError(f"路径必须在 $HOME/ 下: {p}")
    return "\\\\Mac\\Home\\" + p[len(os.path.expanduser("~/")):].replace("/", "\\")

m = json.load(open(sys.argv[1], encoding="utf-8"))
win_jobs = []
for j in m["jobs"]:
    if not os.path.isfile(j["ms14"]) or j.get("type","tek") not in ("tek","live_canvas"):
        raise ValueError("请检查 ms14 路径和任务类型")
    wj = dict(j)
    wj["ms14"] = to_unc(j["ms14"])
    wj["out_png"] = to_unc(j["out_png"])
    os.makedirs(os.path.dirname(os.path.abspath(j["out_png"])), exist_ok=True)
    win_jobs.append(wj)

json.dump({
    "result_file": r"C:\Multisim-use\windows\codex_tek_result.json",
    "jobs": win_jobs,
}, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=2)
PYEOF

UNC_M="\\\\Mac\\Home\\Documents\\.win_tek_manifest_$$.json"

scp -q -o BatchMode=yes "${SCRIPT_DIR}/tek_batch_capture.py" "${WIN_HOST}:C:/Multisim-use/windows/codex_tek_capture.py"

scp -q -o BatchMode=yes "${SCRIPT_DIR}/run_codex_tek.ps1" "${WIN_HOST}:C:/Multisim-use/windows/run_codex_tek.ps1"

# 启动 GUI 前先退出常驻无头 COM 守护进程，防止单实例 multisim.exe 把窗口消息发给后台无头进程
ssh -o BatchMode=yes "$WIN_HOST" "C:\\Multisim-use\\windows\\.venv\\Scripts\\python.exe C:\\Multisim-use\\windows\\fast_batch.py --quit" >/dev/null

# 调用远端固定脚本文件，彻底避免 Windows OpenSSH pwsh 展开双引号内 $ 变量
ssh -o BatchMode=yes "$WIN_HOST" "powershell -NoProfile -ExecutionPolicy Bypass -File C:\\Multisim-use\\windows\\run_codex_tek.ps1 \"${UNC_M}\"" | python3 -c '
import json,sys
r=json.load(sys.stdin)
print(json.dumps(r,ensure_ascii=False,indent=2))
sys.exit(0 if r.get("ok") and r.get("jobs") and all(j.get("ok") for j in r["jobs"]) else 1)
'
