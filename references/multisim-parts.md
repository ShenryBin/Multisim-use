# Multisim 14 常用 74LS 器件库、原生示波器与数码管速查表

> 以下为 Multisim 14.3 参考名称。以当前模型的引脚和导出网表为准。
> **两条铁律**：
> 1. **不要在 `nets` 里写 `U1.VCC` / `U1.GND`**（74LS 隐藏电源脚由 Multisim 按网络名自动连接）。
> 2. **严禁在 `parts` 中传非空 `"section"`（如 `"section": "B"` 会触发 Multisim COM 原生崩溃）**！多单元芯片（如用 74LS86 的四个异或门或 74LS139 的两个译码单元）直接在 `parts` 中写多个条目（`U1, U2, U3...`），每个条目统一使用第 1 单元引脚名（`1A, 1B, 1Y` 或 `1A, 1B, ~1G, 1Y0..1Y3`），`build.py` 会自动处理 `U1A, U2A` 标签防撞号。

## 1. 门电路与触发器（`role: "gate"` 或 `"chip"`）

| 器件 | 库三元组 (`lib`) | 实测可用引脚 |
| :--- | :--- | :--- |
| **74LS00D** (2输入与非门) | `["TTL", "74LS", "74LS00D"]` | `1A, 1B, 1Y` |
| **74LS02D** (2输入或非门) | `["TTL", "74LS", "74LS02D"]` | `1A, 1B, 1Y` |
| **74LS04D** (非门) | `["TTL", "74LS", "74LS04D"]` | `1A, 1Y` |
| **74LS08D** (2输入与门) | `["TTL", "74LS", "74LS08D"]` | `1A, 1B, 1Y` |
| **74LS10D** (3输入与非门，改进制高频) | `["TTL", "74LS", "74LS10D"]` | `1A, 1B, 1C, 1Y` |
| **74LS11D** (3输入与门) | `["TTL", "74LS", "74LS11D"]` | `1A, 1B, 1C, 1Y` |
| **74LS20D** (4输入与非门) | `["TTL", "74LS", "74LS20D"]` | `1A, 1B, 1C, 1D, 1Y` |
| **74LS21D** (4输入与门) | `["TTL", "74LS", "74LS21D"]` | `1A, 1B, 1C, 1D, 1Y` |
| **74LS27D** (3输入或非门) | `["TTL", "74LS", "74LS27D"]` | `1A, 1B, 1C, 1Y` |
| **74LS30D** (8输入与非门，注意无 `1` 前缀) | `["TTL", "74LS", "74LS30D"]` | `A, B, C, D, E, F, G, H, Y` |
| **74LS32D** (2输入或门) | `["TTL", "74LS", "74LS32D"]` | `1A, 1B, 1Y` |
| **74LS86D** (2输入异或门) | `["TTL", "74LS", "74LS86D"]` | `1A, 1B, 1Y` |
| **74LS74D** (上升沿 D 触发器) | `["TTL", "74LS", "74LS74D"]` | `1D, 1Q, ~1Q, ~1CLR, 1CLK, ~1PR` |
| **74LS112D** (下降沿 JK 触发器) | `["TTL", "74LS", "74LS112D"]` | `1J, 1K, 1CLK, ~1PR, ~1CLR, 1Q, ~1Q` |

## 2. 中规模组合与时序芯片（`role: "chip"`，D / N 后缀均可用）

| 器件 | 库三元组 (`lib`) | 实测可用引脚 |
| :--- | :--- | :--- |
| **74LS138N** / `D` (3-8译码器) | `["TTL", "74LS", "74LS138N"]` | `A, B, C, G1, ~G2A, ~G2B, Y0..Y7` |
| **74LS139D** / `N` (2-4译码器单单元) | `["TTL", "74LS", "74LS139D"]` | `1A, 1B, ~1G, 1Y0..1Y3` |
| **74LS148N** / `D` (8-3优先编码器，无 `~`) | `["TTL", "74LS", "74LS148N"]` | `D0..D7, EI, A0..A2, GS, EO` |
| **74LS151N** / `D` (8选1数据选择器) | `["TTL", "74LS", "74LS151N"]` | `A, B, C, ~G, D0..D7, Y, ~W` |
| **74LS153N** / `D` (双4选1数据选择器) | `["TTL", "74LS", "74LS153N"]` | `A, B, ~1G, 1C0..1C3, 1Y, ~2G, 2C0..2C3, 2Y` |
| **74LS160D** / `N` (十进制计数器，异步清零) | `["TTL", "74LS", "74LS160D"]` | `A, B, C, D, ENP, ENT, ~LOAD, ~CLR, CLK, QA..QD, RCO` |
| **74LS161N** / `D` (十六进制计数器，异步清零) | `["TTL", "74LS", "74LS161N"]` | `A, B, C, D, ENP, ENT, ~LOAD, ~CLR, CLK, QA..QD, RCO` |
| **74LS162D** / `N` (十进制计数器，**同步清零**) | `["TTL", "74LS", "74LS162D"]` | `A, B, C, D, ENP, ENT, ~LOAD, ~CLR, CLK, QA..QD, RCO` |
| **74LS163D** (十六进制同步清零，注意 `^` 前缀) | `["TTL", "74LS", "74LS163D"]` | `A, B, C, D, ENP, ENT, ^LOAD, ^CLR, CLK, QA..QD, RCO` |
| **74LS194N** / `D` (4位双向移位寄存器) | `["TTL", "74LS", "74LS194N"]` | `A, B, C, D, SL, SR, S0, S1, ~CLR, CLK, QA..QD` |
| **74LS283N** / `D` (4位超前进位加法器) | `["TTL", "74LS", "74LS283N"]` | `A1..A4, B1..B4, C0, SUM_1..SUM_4, C4` |

## 3. 信号源、开关、数码管、探针与原生示波器 `XSC1`

- **拨动开关**：`"switches": N`（必填整数，无开关时写 `"switches": 0`）生成 `S1..SN`，须在 nets 显式连接各端（`.3` 接 `VCC.VCC`，`.1` 接 `GND.GND`，`.2` 为输出）。
- **数字时钟源**（`role: "chip"`）：`["Sources", "DIGITAL_SOURCES", "DIGITAL_CLOCK"]`，引脚 `1`。
- **模拟脉冲源**（`role: "source"` 或 `"chip"`，引擎自动左置防挡路）：`["Sources", "SIGNAL_VOLTAGE_SOURCES", "CLOCK_VOLTAGE"]`，引脚 `1`（输出）、`2`（接 `GND.GND`）。
  - **统一自动改频**：batch manifest 中写 `"clock_freq": "500k"`（或 `"5"`, `"20"`），`fast_batch.py` **同时支持 `DIGITAL_CLOCK` 和 `CLOCK_VOLTAGE`** 自动同步 SPICE 频率与图面文字标注！
- **数字探针**（`role: "probe"`）：`["Indicators", "PROBE", "PROBE_DIG_RED"]`（另有 `PROBE_DIG_GREEN`、`PROBE_DIG_BLUE`、`PROBE_DIG_ORANGE`），引脚 `1`。`name` 必须带数字后缀（如 `X1..X8`）。
- **七段译码数码管**（单只写 `role: "chip"` 或 `"display"`；**双片级联双数码管自动分列排在右侧显示列**）：`["Indicators", "HEX_DISPLAY", "DCD_HEX"]`，引脚 **`1, 2, 3, 4`**。
  - **引脚顺序（切勿接反！）**：**`1` = 低位 `QA/Q0`**、`2` = `QB/Q1`、`3` = `QC/Q2`、**`4` = 高位 `QD/Q3`**。
- **原生 Tektronix 虚拟示波器 `XSC1`（零手写脚本直出！）**：
  - 在 `spec.json` 顶层写 `"xsc1": true`（并在 `parts` 中加 `{"name": "XSC1", "role": "scope"}`），引擎自动加载 `base_with_xsc1.ms14` 并把 `XSC1` 排在最右侧示波器列正交布线！
  - `XSC1` 可用引脚：`XSC1.1` ~ `XSC1.4`（对应 `CH1` ~ `CH4`），**`XSC1.7`（对应 `G` 接地端，接 `GND.GND`）**。
  - SPICE 混合仿真提示：常规电路优先用 `CLOCK_VOLTAGE`（`500kHz`）；若遇同步置数反馈环（如 `74LS20 → 74LS162.~LOAD`）报 `Singular matrix`，直接换 `DIGITAL_CLOCK`（`"clock_freq": "500k"`），重新核对波形及频率。

## 4. Tektronix 示波器 & `DCD_HEX` 数码管实时亮灯单进程热截图（`dispatch_win_tek.sh`）

`dispatch_win_tek.sh` 现已统一支持 **`"type": "live_canvas"`（`PROBE_DIG_RED` 探针实心亮灯 & `DCD_HEX` 数码管非零工作态实时画布截图，不用黄色电压表框）** 与 **`"type": "tek"`（Tektronix 虚拟示波器面板截图）**，在同一个常驻 GUI `multisim.exe` 进程内以本地唯一临时文件名热切换完成全部截图：
- `live_canvas` 支持 `"toggle_keys": ["A", "C"]` 自动把开关拨到非全 0 工作态，且内置七段笔段像素解码默认剔除 `"0"`（`avoid_zero: true`），支持 `"target_digits": ["5", "6"]` 指定目标数字。双管按画面从左到右、同列从上到下读取。用 `display_count: 2` 要求识别两位。读数必须连续两帧相同，目标未命中时返回失败。可降低 GUI 副本时钟并增加 wait_s，图注使用截图的实际频率。
- 红灯必须亮时设 `require_lit: true` 作初筛，仍需检查具体开关和探针。Tek 任务可用 `switch_indices: [0]` 在运行中拨动 S1，索引从 0 开始。低有效清零端需要默认释放时，S1.1 接 VCC、S1.3 接地，明确标出该例外。

```json
{
  "jobs": [
    {
      "type": "live_canvas",
      "ms14": "./数字逻辑电路/实验X/仿真/电路_数码管.ms14",
      "out_png": "./数字逻辑电路/实验X/仿真/电路_数码管_亮灯.png",
      "wait_s": 1.6
    },
    {
      "type": "tek",
      "ms14": "./数字逻辑电路/实验X/仿真/电路_Tek.ms14",
      "out_png": "./数字逻辑电路/实验X/仿真/波形_Tek.png",
      "channels": 4,
      "sec_div_ccw_deg": 165
    }
  ]
}
```
调用命令：
```bash
./.agents/skills/shudian-lab/scripts/dispatch_win_tek.sh "<Mac端gui_manifest.json>"
```
