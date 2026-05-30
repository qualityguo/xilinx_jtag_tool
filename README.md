# JTAG Tool

通过 JTAG 连接 Xilinx Zynq / ZynqMP 开发板，提供 UART 终端调试和 TraceX 导出功能的图形化工具集。

## 文件说明

| 文件 | 功能 |
|------|------|
| `jtag_gui.py` | 主程序。基于 ttkbootstrap 的 GUI，可连接开发板各核心的 JTAG UART 终端，支持日志保存、TraceX 数据导出、二进制查看等功能 |
| `jtag_terminal.tcl` | XSCT 脚本。通过 JTAG 启动指定核心的 UART 终端，支持单核和多核模式 |
| `jtag_tracex_export.tcl` | XSCT 脚本。从目标核心读取内存中的符号数据，导出为 `.trx` 二进制文件供 TraceX 分析 |
| `jtag_config.json` | 配置文件。存储 xsct 路径、TraceX 路径、主题等设置 |
| `requirements.txt` | Python 依赖（ttkbootstrap） |

## 目录

- `logs/` — 终端日志输出
- `trx/` — 导出的 TraceX 二进制文件

## 使用

1. 安装依赖：

```bash
pip install -r requirements.txt
```

2. 启动 GUI：

```bash
python jtag_gui.py
```

3. 首次使用在 **Settings** 中配置 Vitis `xsct.bat` 路径。

## 支持平台

- **Zynq-7000** — 双核 Cortex-A9（Core 0-1）
- **Zynq UltraScale+** — 四核 Cortex-A53（Core 0-3）
