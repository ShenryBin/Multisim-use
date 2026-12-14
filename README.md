# Multisim use

给 Codex 等支持 `SKILL.md` 的助手使用的数电实验工具。用一份电路规格组织 TDS-7 接线、Multisim 14.3 建图、网表核对、仿真截图和 Word 报告。

**只需要接线卡或报告？** 安装技能后直接描述实验即可。接线卡和报告由助手按文档生成。自动建图和截图需要下方的 Windows 环境。

## 安装技能

在 Mac 终端运行以下命令，然后在新的 Codex 会话中调用 `$multisim-use`。

```bash
git clone https://github.com/ShenryBin/Multisim-use.git ~/.codex/skills/multisim-use
cd ~/.codex/skills/multisim-use
```

可以先试一句话。

> 用 $multisim-use 帮我用 74LS00 做一个两输入与非门。按 TDS-7 生成可逐根勾选的离线接线卡，列出四组预期结果，实测栏留空。暂不启动仿真。

[技能流程](SKILL.md) · [TDS-7 接线](references/tds7-board.md) · [Multisim 器件与截图参数](references/multisim-parts.md) · [报告排版](references/report-rules.md)

## 配置自动仿真

当前脚本面向 macOS + Parallels Windows 11。Mac 需要 Bash、Python 3、SSH 和 SCP。导出额外波形图时，给当前 Python 环境安装 Pillow。

1. 在可信的 Windows 虚拟机里安装并激活 NI Multisim 14.3，确认能手动打开电路。安装 Git 和 Python 3.11 或更新版，启用 OpenSSH Server，并为同一个桌面账户配置密钥登录。该账户需能注册交互式计划任务。
2. 在 Parallels 中启用 Mac 主目录共享，确认 Windows 账户可以读写 `\\Mac\Home\Documents`。共享会让虚拟机访问主目录，请仅在可信环境使用。
3. 在 Windows PowerShell 中执行以下命令。脚本使用固定安装位置，请保留目录名。

```powershell
git clone https://github.com/ShenryBin/Multisim-use.git C:\Multisim-use
Set-Location C:\Multisim-use\windows
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

4. 启动 Windows 并登录桌面，保存并关闭其他 Multisim 工程。回到 Mac 技能目录，将 `win-lab` 换成自己的 SSH 别名。由助手调用时，在助手的运行环境中也要设置该变量。

```bash
export MULTISIM_HOST=win-lab
ssh -o BatchMode=yes "$MULTISIM_HOST" whoami
./scripts/dispatch_win_multisim.sh --warmup
./scripts/dispatch_win_multisim.sh --batch examples/batch.json
./scripts/dispatch_win_multisim.sh --quit
```

[示例](examples/nand.json) 把两个开关接到 74LS00 的输入端，用红色探针观察输出。只有两个输入均为高电平时输出才为低。检查返回的 `ok`、每项的 `connectivity` 和 `out/nand.ms14`。相对路径从执行命令的目录解析，输入和输出都要位于 Mac 主目录下。重复运行请更换输出前缀或备份旧结果。

需要截取亮灯画布时，保持 Windows 桌面解锁，运行以下命令。期间脚本会操作鼠标键盘并关闭 Multisim 弹窗，请勿同时操作虚拟机。

```bash
./scripts/dispatch_win_tek.sh examples/gui.json
```

检查 `out/nand-live.png` 中的实际开关和探针。单张截图只能记录一个状态。理论、仿真、现场实测应分列，缺失读数留空。

## 运行边界

- Mac 端会通过 SCP 读写 Windows 引擎目录中的适配脚本。两端应使用相同版本。默认 Multisim 路径见 [tek_batch_capture.py](scripts/tek_batch_capture.py) 中的 `MS_EXE`。
- Windows 端会注册或更新 `MultisimUseDaemon` 和 `MultisimUseCapture` 计划任务。COM 服务只监听本机 `127.0.0.1:18741`，没有客户端认证。请使用单用户虚拟机，结束后执行 `--quit`。不要并发运行任务，部分独立 PowerShell 工具会强制结束运行期间新启动的 Multisim 进程。
- 发布前检查了 Python 和 Bash 语法、两份模板的编解码、模拟 SSH 环境中的路径与清单转换。公开版尚未在全新 Windows 环境完成端到端仿真与截图测试。

## 许可与来源

本项目按 [GNU GPL v3](LICENSE) 发布。Windows 建图引擎基于 [lycheegrove111-cmd/multisim-ms14-builder](https://github.com/lycheegrove111-cmd/multisim-ms14-builder/tree/3b5feea214c74858b9fe3dd0f7f3ef9ed821fcad)，保留其许可。2026-12-14 整理的版本包含对 build、route、simulation 的修改，加入批处理、常驻 COM 会话、示波器模板和跨系统调度。ms14.py 的压缩码表来自 zlib contrib/blast/blast.c。

本项目与 NI 无隶属关系。Multisim 软件、模型和商标归各自权利人所有，使用者需自行取得软件许可。
