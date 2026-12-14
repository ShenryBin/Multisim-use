---
name: multisim-use
description: >-
  数电实验助手。用于数字逻辑电路设计、TDS-7 逐根接线卡、Multisim 14.3 建图仿真、示波器截图与 Word 实验报告。Use for digital logic labs, Multisim schematics and TDS-7 wiring.
---

# Multisim use

只执行用户要求的环节。脚本路径相对于本技能目录。仅需要接线指导或报告时无需启动虚拟机。

## 阶段 0：仿真预检

先按 [README](README.md) 核对 Windows 环境并提醒用户保存并关闭其他电路。确认已设置 MULTISIM_HOST，虚拟机已运行且用户已登录。GUI 截图会控制虚拟机鼠标键盘，运行前提醒用户暂时不要操作虚拟机。需要仿真时运行 `scripts/dispatch_win_multisim.sh --warmup`，结束后用 `--quit` 释放会话。

1. **桌面解锁预检（仅当本次含示波器或 `DCD_HEX` 数码管实时亮灯截图时）**：用 `query user` / `Get-Process LogonUI` 检查 Windows 11 是否已进入桌面；若锁屏，**第一时间提醒用户解锁桌面**，同时绝不空等——立刻生成 TDS-7 接线卡与 COM 底图。
2. **两阶段进程无冲突切换**：阶段 2A 先用常驻无头 COM（`dispatch_win_multisim.sh --batch`）一次性生成全部 `.ms14` 与静态/探针仿真图；若还需截取数码管亮灯画布或 Tektronix 示波器，再调 `dispatch_win_tek.sh`（内部会自动优雅退出无头 COM 守护进程后单进程热切 GUI `multisim.exe`，绝不撞车、绝不反复 `taskkill`）。

## 阶段 1：审题与电路设计
1. **读取模板**：若输入是 `.doc`，保留原件，另存为 `.docx` 到 `~/Documents/数字逻辑电路/实验X/`，提取所有实验项目、指定芯片型号、数据表结构。
2. **确定唯一电路规格**：
   - 核对每颗 74LS 芯片真实引脚（实物引脚及 **TDS-7 七段数码管 `LED1~LED6` 的 `D/C/B/A` 插孔、`74LS10`、`74LS162` 改 N 进制与双片级联铁律**见 [tds7-board.md](./references/tds7-board.md)；Multisim 14 常用器件三元组、多单元芯片写法及原生 `XSC1` 示波器写法直接查 [multisim-parts.md](./references/multisim-parts.md)，按当前模型核验）。
   - 分配 **TDS-7 实验台** 资源：`LED1~LED2` 七段数码管、`K11~K0` 开关、`L11~L0` 指示灯、`+5V/GND`、单脉冲 `┌┐`/`└┘`、固定频率源 `1HZ`/`500K`。

## 阶段 2：先弹接线卡让用户开插 ↔ 紧接着自动跑完全套仿真
核心节奏：**先第一时间生成独立交互式 HTML 接线卡并根据当前工作区规则打开，让用户立刻开始在 TDS-7 实验台上插线做实测**，同时紧接着在终端执行 Multisim 批处理与 GUI 截图流水线，不让用户干等仿真跑完才看到接线卡。

1. **线 B（最高优先级 · 第一时间落盘并用浏览器打开）：TDS-7 交互式接线卡 HTML**
   - 直接生成**完全自包含**的单文件 HTML（内置语义化 CSS 变量适配明暗主题，零外网 CDN 强依赖，离线考场秒开；所有 `localStorage` 读写包在 `try / catch` 中），写入 `~/Documents/数字逻辑电路/实验X/tds7_wiring_card.html`。
   - 默认给第一次接线的人使用。按 [tds7-board.md](./references/tds7-board.md) 第 3 节生成逐根引导卡。主画面直接显示“74LS86 第 3 脚 → 74LS283 第 6 脚”“K3 开关 → 74LS283 第 12 脚”。不用查表、记代号、换算二进制。让用户只需接线、对照实物勾选、拍照、发记录。收到照片与记录后由助手装配报告。
   - 用可用的浏览器检查各选项卡，优先提供接线卡路径。

2. **线 A（紧接执行 · 自动串联建图与 GUI 热截图）：常驻热态 `fast_batch.py` + 统一 GUI 热截图 `dispatch_win_tek.sh`**
   - 直接由 Mac 侧生成 `spec.json` 写入 `~/Documents/数字逻辑电路/实验X/.源文件/<电路名>.json`（不要手写坐标，严禁手写 `wire_*.py` 或 PowerShell COM 脚本！）：
     - **纯组合/探针亮灯电路**：写 `"switches": N`，用 `PROBE_DIG_RED`（`X1..Xn`）；在 `batch.json` 先用 `mode: "original"` 生成纯净 `.ms14`（**不用黄色电压表结果框**），再交给 `dispatch_win_tek.sh` 的 `"type": "live_canvas"` 并传 `"toggle_keys": ["A", ...]` 将开关拨到**非全 0 的工作状态**，截取红灯实心点亮画布！
     - **含 `DCD_HEX` 七段数码管的计数器电路（考试重点）**：`DCD_HEX` 引脚 `1=QA低位 .. 4=QD高位`（两片级联双数码管时引擎自动将两只 `DCD_HEX` 分列排在右侧显示列）；先在 `batch.json` 用 `mode: "original"`, `"clock_freq": "25"`（双片级联建图可用 `"80"`，GUI 另设较慢时钟时注明截图频率）秒出 `.ms14`，再交给 `dispatch_win_tek.sh` 的 `"type": "live_canvas"`（引擎内置七段笔段识别自动剔除 `0`，双数码管要求连续两帧均为相同的全非 `0` 数字）截取**非 0 工作数字**红字点亮画面！
     - **含 Tektronix 示波器（`XSC1`）波形的电路**：直接在 `spec.json` 写 `"xsc1": true` 及 `{"name": "XSC1", "role": "scope"}`，在 `nets` 中连 `XSC1.1..4`（CH1~CH4）与 `XSC1.7`（GND），在 `batch.json` 设 `mode: "original"`, `"clock_freq": "500k"`（`CLOCK_VOLTAGE` 与 `DIGITAL_CLOCK` 均支持自动改频；遇 `~LOAD` 反馈环奇异矩阵则用 `DIGITAL_CLOCK`），生成 `.ms14` 与实验电路原图后交给 `dispatch_win_tek.sh` 的 `"type": "tek"` 自动定位双击 `XSC1` 截取真实 Tektronix 面板（**严禁用 Python `plot_waveform.py` 替代交稿**）。
   - **一键串联执行**：
     ```bash
     ./scripts/dispatch_win_multisim.sh \
       --batch "$HOME/Documents/数字逻辑电路/实验X/.源文件/batch.json" && \
     ./scripts/dispatch_win_tek.sh \
       "$HOME/Documents/数字逻辑电路/实验X/.源文件/gui_batch.json"
     ```

### 核验要求
- 比对实物引脚表、接线卡和 spec 的各网络，另外检查电源、未用输入、开关默认位置与仪器共地。多单元芯片写清仿真位号与实际单片各单元的对应关系。
- 建图和截图均检查退出码、顶层 ok、各 job 的 ok 与网表检查结果。失败后旧输出可能仍在，不作为本次证据。见 multisim-parts.md 的 display_count、require_lit 及 switch_indices。
- 双位计数器默认 GUI 复核可用 clock_freq="12"、wait_s=20、display_count=2。截图工作态只证明当前显示，验证完整循环须额外记录时序。模板或题目要求实测时保留相应空栏。
- Tek 面板按每个已启用通道检查横向覆盖和连续帧，再目视核对通道、读数、时基及频率。若需复测，保留初始产物，使用新的输出前缀。禁止把理论推导或探针默认文字当成测量结果。

## 阶段 3：自动核验截图与报告半成品就绪
1. **必须用看图工具（如 `view_image`）逐张目视检查生成的 `.png`**：确认元件标号无撞号、开关与数码管均处于非 `0` 工作态且红字/红灯清晰、Tektronix 波形满屏稳定、接地/电源完整。若某张图需微调，仅单改该图重跑。
2. 按 [report-rules.md](./references/report-rules.md) 将原理/仿真图（每项只放 1 张清晰图，不拼图）与仿真数据表写入 `实验X-<题目>-<姓名>-<学号>.docx`（实测照片框留空），把接线卡与半成品 `.docx` 路径一并发在聊天里静候用户拍完实测照。

## 阶段 4：实测照片收尾与交付
1. 只读取用户提供或指定的照片。按模板要求保留桌号，摆正后每项插一张。
2. 仅用真实记录填写实测列，未测项留空，结论须区分仿真和实测；用 `soffice --headless --convert-to pdf --outdir /tmp` 转临时 PDF 并转 PNG 核对排版，确保课程目录内**只留最终 `.docx`，不留 PDF**。
3. 明确告知用户：已插入哪些照片、哪些实测状态仍缺记录，并附上最终 `.docx` 路径。
