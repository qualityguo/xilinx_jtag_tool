"""JTAG Terminal GUI - tkinter wrapper for JTAG UART debugging."""

import json
import os
import queue
import re
import socket
import subprocess
import threading
from datetime import datetime

import tkinter as tk
from tkinter import filedialog, messagebox
import ttkbootstrap as ttk


# ── Constants ──

PLATFORM_CONFIG = {
    "zynq": {
        "cores": 2,
        "filters": ['{name =~ "*A9*#0"}', '{name =~ "*A9*#1"}'],
    },
    "zynqmp": {
        "cores": 4,
        "filters": [
            '{name =~ "*A53*#0"}', '{name =~ "*A53*#1"}',
            '{name =~ "*A53*#2"}', '{name =~ "*A53*#3"}',
        ],
    },
}

CORE_COLORS = ["#4A90D9", "#5CB85C", "#F0AD4E", "#9B59B6"]
MAX_TERMINAL_LINES = 5000

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "jtag_config.json")
TCL_PATH = os.path.join(BASE_DIR, "jtag_terminal.tcl")
TRACEX_TCL_PATH = os.path.join(BASE_DIR, "jtag_tracex_export.tcl")

THEMES = [
    "darkly", "superhero", "solar", "cyborg", "vapor",
    "cosmo", "flatly", "journal", "litera", "minty",
    "lumen", "sandstone", "united", "yeti", "pulse",
    "simplex", "cerculean",
]

DEFAULT_CONFIG = {
    "xsct_path": r"D:\Xilinx2021\Vitis\2021.1\bin\xsct.bat",
    "show_timestamp": True,
    "log_dir": "logs",
    "export_dir": "trx",
    "theme": "darkly",
    "tracex_path": "",
    "bin_tool_path": "",
    "encoding": "utf-8",
}

ENCODINGS = ["utf-8", "gbk", "gb2312", "gb18030", "big5", "shift_jis", "euc-kr"]


# ── Helpers ──

def strip_ansi(text):
    """Remove ANSI escape sequences from PTY output."""
    return re.sub(r'\x1b\[[0-9;]*[a-zA-Z]', '', text)


def resolve_dir(config_value):
    """Resolve a directory path from config (relative to BASE_DIR if not absolute)."""
    if os.path.isabs(config_value):
        return config_value
    return os.path.join(BASE_DIR, config_value)


# ── Config ──

def load_config():
    """Load config from JSON file, falling back to defaults."""
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f)
                return {**DEFAULT_CONFIG, **saved}
        except (json.JSONDecodeError, OSError):
            pass
    return dict(DEFAULT_CONFIG)


def save_config(config):
    """Save config to JSON file."""
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)


# ── Settings Dialog ──

class SettingsDialog(ttk.Toplevel):
    """Dialog for configuring Vitis xsct path and other settings."""

    def __init__(self, parent, config):
        super().__init__(parent)
        self.withdraw()
        self.title("Settings")
        self.resizable(False, False)
        self.config = config
        self.result = False

        self.transient(parent)

        # Center dialog over parent window
        pw = parent.winfo_width()
        ph = parent.winfo_height()
        px = parent.winfo_x()
        py = parent.winfo_y()
        self.geometry(f"+{px + pw // 2 - 200}+{py + ph // 2 - 150}")

        main = ttk.Frame(self, padding=12)
        main.pack(fill=tk.BOTH, expand=True)

        # Settings group
        settings_group = ttk.LabelFrame(main, text="配置")
        settings_group.pack(fill=tk.X, padx=4, pady=4)
        settings_inner = ttk.Frame(settings_group, padding=10)
        settings_inner.pack(fill=tk.BOTH, expand=True)
        settings_inner.columnconfigure(1, weight=1)

        # Row 0: xsct path
        ttk.Label(settings_inner, text="Vitis xsct 路径:").grid(
            row=0, column=0, columnspan=3, sticky=tk.W, pady=(0, 5))
        self.path_var = tk.StringVar(value=config.get("xsct_path", ""))
        self.path_entry = ttk.Entry(
            settings_inner, textvariable=self.path_var, width=50)
        self.path_entry.grid(row=1, column=0, columnspan=2, sticky=tk.EW, padx=(0, 5), pady=(0, 10))
        ttk.Button(settings_inner, text="浏览...", command=lambda: self._browse(
            self.path_var, "选择 xsct.bat", [("Batch files", "*.bat"), ("All files", "*.*")]
        )).grid(row=1, column=2)

        # Row 2: TraceX.exe path
        ttk.Label(settings_inner, text="TraceX.exe 路径:").grid(
            row=2, column=0, columnspan=3, sticky=tk.W, pady=(0, 5))
        self.tracex_path_var = tk.StringVar(value=config.get("tracex_path", ""))
        self.tracex_path_entry = ttk.Entry(
            settings_inner, textvariable=self.tracex_path_var, width=50)
        self.tracex_path_entry.grid(row=3, column=0, columnspan=2, sticky=tk.EW, padx=(0, 5), pady=(0, 10))
        ttk.Button(settings_inner, text="浏览...", command=lambda: self._browse(
            self.tracex_path_var, "选择 TraceX.exe",
            [("Executable files", "*.exe"), ("All files", "*.*")]
        )).grid(row=3, column=2)

        # Row 4-5: BIN tool path
        ttk.Label(settings_inner, text="BIN 工具路径:").grid(
            row=4, column=0, columnspan=3, sticky=tk.W, pady=(0, 5))
        self.bin_tool_var = tk.StringVar(value=config.get("bin_tool_path", ""))
        self.bin_tool_entry = ttk.Entry(
            settings_inner, textvariable=self.bin_tool_var, width=50)
        self.bin_tool_entry.grid(row=5, column=0, columnspan=2, sticky=tk.EW, padx=(0, 5), pady=(0, 10))
        ttk.Button(settings_inner, text="浏览...", command=lambda: self._browse(
            self.bin_tool_var, "选择 BIN 工具",
            [("Executable files", "*.exe"), ("All files", "*.*")]
        )).grid(row=5, column=2)

        # Row 6: log dir
        ttk.Label(settings_inner, text="日志目录:").grid(
            row=6, column=0, columnspan=3, sticky=tk.W, pady=(0, 5))
        self.log_dir_var = tk.StringVar(value=config.get("log_dir", "logs"))
        self.log_dir_entry = ttk.Entry(
            settings_inner, textvariable=self.log_dir_var, width=50)
        self.log_dir_entry.grid(row=7, column=0, columnspan=2, sticky=tk.EW, padx=(0, 5), pady=(0, 10))
        ttk.Button(settings_inner, text="浏览...", command=lambda: self._browse_dir(
            self.log_dir_var, "选择日志目录"
        )).grid(row=7, column=2)

        # Row 8: export dir
        ttk.Label(settings_inner, text="导出目录:").grid(
            row=8, column=0, columnspan=3, sticky=tk.W, pady=(0, 5))
        self.export_dir_var = tk.StringVar(value=config.get("export_dir", "trx"))
        self.export_dir_entry = ttk.Entry(
            settings_inner, textvariable=self.export_dir_var, width=50)
        self.export_dir_entry.grid(row=9, column=0, columnspan=2, sticky=tk.EW, padx=(0, 5), pady=(0, 10))
        ttk.Button(settings_inner, text="浏览...", command=lambda: self._browse_dir(
            self.export_dir_var, "选择导出目录"
        )).grid(row=9, column=2)

        # Row 10: theme
        ttk.Label(settings_inner, text="主题:").grid(
            row=10, column=0, sticky=tk.W, pady=(0, 5))
        self.theme_var = tk.StringVar(value=self.config.get("theme", "darkly"))
        self.theme_cb = ttk.Combobox(
            settings_inner, textvariable=self.theme_var,
            values=THEMES, state="readonly", width=15)
        self.theme_cb.grid(row=11, column=0, columnspan=2, sticky=tk.W, padx=(0, 5))
        self.theme_cb.bind("<<ComboboxSelected>>", self._on_theme_change)

        # Row 12: encoding
        ttk.Label(settings_inner, text="终端编码:").grid(
            row=12, column=0, sticky=tk.W, pady=(10, 5))
        self.encoding_var = tk.StringVar(value=self.config.get("encoding", "utf-8"))
        self.encoding_cb = ttk.Combobox(
            settings_inner, textvariable=self.encoding_var,
            values=ENCODINGS, state="readonly", width=15)
        self.encoding_cb.grid(row=13, column=0, columnspan=2, sticky=tk.W, padx=(0, 5))

        # Buttons
        btn_frame = ttk.Frame(main)
        btn_frame.pack(pady=(10, 0))
        self.save_btn = ttk.Button(btn_frame, text="保存", command=self._save)
        self.save_btn.pack(side=tk.LEFT, padx=5)
        self.cancel_btn = ttk.Button(btn_frame, text="取消", command=self.destroy)
        self.cancel_btn.pack(side=tk.LEFT, padx=5)

        # Tab focus order: path → log dir → export dir → save → cancel
        self.path_entry.focus_set()
        self.deiconify()
        self.grab_set()

    def _on_theme_change(self, event=None):
        theme = self.theme_var.get()
        style = ttk.Style()
        style.theme_use(theme)
        self.config["theme"] = theme

    def _browse(self, var, title, filetypes):
        path = filedialog.askopenfilename(
            title=title, filetypes=filetypes,
            initialdir=os.path.dirname(var.get()),
        )
        if path:
            var.set(path)

    def _browse_dir(self, var, title):
        path = filedialog.askdirectory(
            title=title,
            initialdir=var.get(),
        )
        if path:
            var.set(path)

    def _save(self):
        path = self.path_var.get().strip()
        if not path or not os.path.isfile(path):
            messagebox.showerror("错误", f"文件不存在:\n{path}", parent=self)
            return
        self.config["xsct_path"] = path
        self.config["log_dir"] = self.log_dir_var.get().strip() or "logs"
        self.config["export_dir"] = self.export_dir_var.get().strip() or "trx"
        self.config["theme"] = self.theme_var.get()
        self.config["encoding"] = self.encoding_var.get()
        self.config["tracex_path"] = self.tracex_path_var.get().strip()
        self.config["bin_tool_path"] = self.bin_tool_var.get().strip()
        save_config(self.config)
        self.result = True
        self.destroy()


# ── Subprocess Management ──

class CoreProcess:
    """Manages a subprocess running xsct for one core, reading UART via socket."""

    CREATE_NO_WINDOW = 0x08000000

    def __init__(self, core_id, platform, xsct_path, output_queue, encoding="utf-8"):
        self.core_id = core_id
        self.output_queue = output_queue
        self.encoding = encoding
        self.proc = None
        self._thread = None
        self._socket_thread = None
        self._socket = None
        self._stop = threading.Event()
        self._cmd = [xsct_path, TCL_PATH, platform, str(core_id)]

    def _put(self, text):
        """Thread-safe put that drops messages on queue overflow."""
        try:
            self.output_queue.put_nowait((self.core_id, text))
        except queue.Full:
            pass

    def start(self):
        """Spawn the xsct process and start the reader thread."""
        self.proc = subprocess.Popen(
            self._cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=self.CREATE_NO_WINDOW,
        )
        self._stop.clear()
        self._thread = threading.Thread(target=self._read_loop, daemon=True)
        self._thread.start()

    def _read_loop(self):
        """Read stdout for status messages and detect socket port."""
        try:
            for line in iter(self.proc.stdout.readline, b''):
                if self._stop.is_set():
                    break
                text = line.decode('utf-8', errors='replace').rstrip('\r\n')
                if not text:
                    continue
                match = re.search(r'SOCKET_PORT:(\d+)', text)
                if match:
                    self._connect_socket(int(match.group(1)))
                    continue
                self._put(text)
        except Exception:
            pass
        if not self._stop.is_set():
            self._put("[Connection lost]")

    def _connect_socket(self, port):
        """Connect to jtagterminal socket and start reading UART data."""
        try:
            self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._socket.connect(('127.0.0.1', port))
            self._socket_thread = threading.Thread(
                target=self._socket_read_loop, daemon=True)
            self._socket_thread.start()
            self._put("Terminal connected.")
        except Exception as e:
            self._put(f"[Socket connect failed: {e}]")

    def _socket_read_loop(self):
        """Read UART data from the socket and push to the output queue."""
        try:
            while not self._stop.is_set():
                data = self._socket.recv(4096)
                if not data:
                    break
                text = data.decode(self.encoding, errors='replace')
                for line in text.splitlines():
                    if line.strip():
                        self._put(line)
        except Exception:
            if not self._stop.is_set():
                self._put("[Terminal disconnected]")
        finally:
            try:
                self._socket.close()
            except Exception:
                pass

    def stop(self):
        """Terminate the subprocess tree and close socket."""
        self._stop.set()
        if self._socket:
            try:
                self._socket.close()
            except Exception:
                pass
        if self.proc:
            try:
                subprocess.Popen(
                    ['taskkill', '/F', '/T', '/PID', str(self.proc.pid)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=self.CREATE_NO_WINDOW)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
        self.proc = None


# ── TraceX Export ──

class TraceXExporter:
    """Manages a subprocess running xsct for TraceX data export."""

    CREATE_NO_WINDOW = 0x08000000

    def __init__(self, xsct_path, platform, core_id, array_name, output_path, output_queue):
        self.output_queue = output_queue
        self.proc = None
        self._thread = None
        self._stop = threading.Event()
        self._cmd = [
            xsct_path, TRACEX_TCL_PATH,
            platform, str(core_id), array_name, output_path,
        ]

    def start(self):
        self.proc = subprocess.Popen(
            self._cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=self.CREATE_NO_WINDOW,
        )
        self._stop.clear()
        self._thread = threading.Thread(target=self._read_loop, daemon=True)
        self._thread.start()

    def _read_loop(self):
        try:
            for line in iter(self.proc.stdout.readline, b''):
                if self._stop.is_set():
                    break
                text = line.decode('utf-8', errors='replace').rstrip('\r\n')
                if text:
                    self.output_queue.put_nowait(text)
        except Exception:
            pass
        if not self._stop.is_set():
            self.output_queue.put_nowait("[Process exited]")

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        self._stop.set()
        if self.proc:
            try:
                subprocess.Popen(
                    ['taskkill', '/F', '/T', '/PID', str(self.proc.pid)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=self.CREATE_NO_WINDOW)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
        self.proc = None


# ── Main Application ──

class JTAGTerminalApp:
    """Main GUI application for JTAG terminal."""

    def __init__(self, root):
        self.root = root
        self.root.title("JTAG 工具")
        self.root.geometry("900x650")

        self.config = load_config()
        self.processes = {}       # core_id -> CoreProcess
        self.output_queue = queue.Queue(maxsize=10000)
        self.log_files = {}       # core_id -> file handle
        self.connected = False

        self.tracex_exporter = None
        self.tracex_queue = queue.Queue(maxsize=1000)
        self.tracex_exporting = False

        self._build_ui()
        self._poll_queue()
        self._poll_tracex_queue()

    # ── UI Construction ──

    def _build_ui(self):
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=tk.BOTH, expand=True)

        # JTAG Terminal tab
        self.term_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.term_frame, text="JTAG Terminal")

        # TraceX Export tab
        self.tracex_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.tracex_frame, text="TraceX Export")
        self._build_tracex_tab()

        self._build_toolbar()
        ttk.Separator(self.term_frame).pack(fill=tk.X, padx=5)
        self._build_terminal()
        self._build_statusbar()

    def _build_tracex_tab(self):
        # Row 1: Platform + Core + Array + Export + Settings
        row1 = ttk.Frame(self.tracex_frame)
        row1.pack(fill=tk.X, padx=8, pady=(8, 2))

        ttk.Label(row1, text="平台:").pack(side=tk.LEFT)
        self.tracex_platform_var = tk.StringVar(value="zynq")
        self.tracex_platform_cb = ttk.Combobox(
            row1, textvariable=self.tracex_platform_var,
            values=["zynq", "zynqmp"], state="readonly", width=10)
        self.tracex_platform_cb.pack(side=tk.LEFT, padx=(2, 12))
        self.tracex_platform_cb.bind("<<ComboboxSelected>>", self._on_tracex_platform_change)

        ttk.Label(row1, text="核心:").pack(side=tk.LEFT, padx=(0, 2))
        self.tracex_core_frame = ttk.Frame(row1)
        self.tracex_core_frame.pack(side=tk.LEFT, padx=5)
        self.tracex_core_var = tk.IntVar(value=0)
        self._update_tracex_core_radios()

        ttk.Label(row1, text="数组:").pack(side=tk.LEFT, padx=(10, 2))
        self.array_name_var = tk.StringVar(value="g_trace_buffer")
        self.array_entry = ttk.Entry(row1, textvariable=self.array_name_var, width=25)
        self.array_entry.pack(side=tk.LEFT, padx=(0, 5))

        # Right side: Export + Settings
        ttk.Button(row1, text="⚙", command=self._open_settings,
                   width=3).pack(side=tk.RIGHT, padx=2)
        self.export_btn = ttk.Button(
            row1, text="Export", command=self._start_export, bootstyle="primary")
        self.export_btn.pack(side=tk.RIGHT, padx=5)

        # Row 2: File selector + Refresh + Open TraceX
        row2 = ttk.Frame(self.tracex_frame)
        row2.pack(fill=tk.X, padx=8, pady=2)

        ttk.Label(row2, text="文件:").pack(side=tk.LEFT)
        self.tracex_file_var = tk.StringVar()
        self.tracex_file_cb = ttk.Combobox(
            row2, textvariable=self.tracex_file_var,
            state="readonly", width=40)
        self.tracex_file_cb.pack(side=tk.LEFT, padx=(5, 10))
        ttk.Button(row2, text="Refresh", command=self._refresh_tracex_files
                   ).pack(side=tk.LEFT, padx=2)
        ttk.Button(row2, text="Open BIN", command=self._open_bin,
                   bootstyle="warning").pack(side=tk.LEFT, padx=2)
        ttk.Button(row2, text="Open TraceX", command=self._open_tracex,
                   bootstyle="info").pack(side=tk.LEFT, padx=5)

        self._refresh_tracex_files()

        # Separator between controls and log
        ttk.Separator(self.tracex_frame).pack(fill=tk.X, padx=5, pady=4)

        # Log area
        log_frame = ttk.Frame(self.tracex_frame)
        log_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 5))

        self.tracex_log = tk.Text(
            log_frame, wrap=tk.WORD, state=tk.DISABLED,
            font=("Consolas", 10), bg="#1E1E1E", fg="#D4D4D4")
        scrollbar = ttk.Scrollbar(log_frame, command=self.tracex_log.yview)
        self.tracex_log.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tracex_log.pack(fill=tk.BOTH, expand=True)

        ctx_menu = tk.Menu(self.tracex_log, tearoff=0, font=("Microsoft YaHei UI", 10))
        ctx_menu.add_command(label="清屏 (Clear)", command=self._clear_tracex_log)
        self.tracex_log.bind("<Button-3>", lambda e: ctx_menu.tk_popup(e.x_root, e.y_root))

    def _update_tracex_core_radios(self):
        for w in self.tracex_core_frame.winfo_children():
            w.destroy()
        num_cores = PLATFORM_CONFIG[self.tracex_platform_var.get()]["cores"]
        for i in range(num_cores):
            ttk.Radiobutton(
                self.tracex_core_frame, text=f"Core{i}",
                variable=self.tracex_core_var, value=i
            ).pack(side=tk.LEFT, padx=5)

    def _on_tracex_platform_change(self, event=None):
        self._update_tracex_core_radios()

    def _clear_tracex_log(self):
        self.tracex_log.configure(state=tk.NORMAL)
        self.tracex_log.delete("1.0", tk.END)
        self.tracex_log.configure(state=tk.DISABLED)

    def _append_tracex_log(self, text):
        self.tracex_log.configure(state=tk.NORMAL)
        self.tracex_log.insert(tk.END, text + "\n")
        self.tracex_log.configure(state=tk.DISABLED)
        self.tracex_log.see(tk.END)

    def _start_export(self):
        if self.tracex_exporting:
            return

        xsct_path = self.config.get("xsct_path", "")
        if not os.path.isfile(xsct_path):
            messagebox.showerror(
                "错误",
                f"xsct.bat 未找到:\n{xsct_path}\n\n请在 Settings 中配置路径。")
            return

        array_name = self.array_name_var.get().strip()
        if not array_name:
            messagebox.showwarning("警告", "请输入数组名。")
            return

        platform = self.tracex_platform_var.get()
        core_id = self.tracex_core_var.get()

        export_dir = resolve_dir(self.config.get("export_dir", "trx"))
        os.makedirs(export_dir, exist_ok=True)

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"trace_data_{platform}_{core_id}_{ts}.trx"
        output_path = os.path.join(export_dir, filename).replace("\\", "/")

        self._append_tracex_log(f"正在导出 {array_name} (Core{core_id}, {platform}) ...")
        self._append_tracex_log(f"输出文件: {output_path}")

        self.tracex_exporter = TraceXExporter(
            xsct_path, platform, core_id, array_name,
            output_path, self.tracex_queue)
        try:
            self.tracex_exporter.start()
        except Exception as e:
            self._append_tracex_log(f"启动失败: {e}")
            self.tracex_exporter = None
            return

        self.tracex_exporting = True
        self.export_btn.configure(state=tk.DISABLED)

    def _refresh_tracex_files(self):
        export_dir = resolve_dir(self.config.get("export_dir", "trx"))
        if not os.path.isdir(export_dir):
            self.tracex_file_cb["values"] = []
            self.tracex_file_var.set("")
            return
        files = sorted(
            f for f in os.listdir(export_dir)
            if f.lower().endswith(".trx")
        )
        self.tracex_file_cb["values"] = files
        if files:
            self.tracex_file_cb.current(0)
        else:
            self.tracex_file_var.set("")

    def _open_tracex(self):
        filename = self.tracex_file_var.get()
        if not filename:
            messagebox.showwarning("警告", "请先选择一个文件。")
            return

        tracex_exe = self.config.get("tracex_path", "")
        if not tracex_exe or not os.path.isfile(tracex_exe):
            messagebox.showerror(
                "错误",
                "TraceX.exe 路径未配置或文件不存在。\n\n请在 Settings 中配置路径。")
            return

        export_dir = resolve_dir(self.config.get("export_dir", "trx"))
        file_path = os.path.join(export_dir, filename)

        try:
            subprocess.Popen([tracex_exe, file_path])
            self._append_tracex_log(f"已打开: {filename}")
        except Exception as e:
            messagebox.showerror("错误", f"启动 TraceX 失败:\n{e}")

    def _open_bin(self):
        filename = self.tracex_file_var.get()
        if not filename:
            messagebox.showwarning("警告", "请先选择一个文件。")
            return

        bin_tool = self.config.get("bin_tool_path", "")
        if not bin_tool or not os.path.isfile(bin_tool):
            messagebox.showerror(
                "错误",
                "BIN 工具路径未配置或文件不存在。\n\n请在 Settings 中配置路径。")
            return

        export_dir = resolve_dir(self.config.get("export_dir", "trx"))
        file_path = os.path.join(export_dir, filename)

        try:
            subprocess.Popen([bin_tool, file_path])
            self._append_tracex_log(f"已用 BIN 工具打开: {filename}")
        except Exception as e:
            messagebox.showerror("错误", f"启动 BIN 工具失败:\n{e}")

    def _poll_tracex_queue(self):
        has_output = False
        while True:
            try:
                text = self.tracex_queue.get_nowait()
            except queue.Empty:
                break
            if not has_output:
                self.tracex_log.configure(state=tk.NORMAL)
                has_output = True
            self.tracex_log.insert(tk.END, text + "\n")

        if has_output:
            self.tracex_log.configure(state=tk.DISABLED)
            self.tracex_log.see(tk.END)

        # Check if exporter finished
        if self.tracex_exporting and self.tracex_exporter and not self.tracex_exporter.running:
            self.tracex_exporting = False
            self.export_btn.configure(state=tk.NORMAL)
            self.tracex_exporter = None
            self._refresh_tracex_files()

        self.root.after(100, self._poll_tracex_queue)

    def _build_toolbar(self):
        # Row 1: Platform + Core selection + Options + Connect + Settings
        row1 = ttk.Frame(self.term_frame)
        row1.pack(fill=tk.X, padx=8, pady=(8, 2))

        ttk.Label(row1, text="平台:").pack(side=tk.LEFT)
        self.platform_var = tk.StringVar(value="zynq")
        self.platform_cb = ttk.Combobox(
            row1, textvariable=self.platform_var,
            values=["zynq", "zynqmp"], state="readonly", width=10)
        self.platform_cb.pack(side=tk.LEFT, padx=(2, 12))
        self.platform_cb.bind("<<ComboboxSelected>>", self._on_platform_change)

        ttk.Label(row1, text="核心:").pack(side=tk.LEFT, padx=(0, 2))
        self.connect_checkbox_frame = ttk.Frame(row1)
        self.connect_checkbox_frame.pack(side=tk.LEFT)

        # Right side: Options + Connect + Settings
        ttk.Button(row1, text="⚙", command=self._open_settings,
                   width=3).pack(side=tk.RIGHT, padx=2)

        self.connect_btn = ttk.Button(
            row1, text="▶ Connect", command=self._toggle_connect,
            bootstyle="success", width=14)
        self.connect_btn.pack(side=tk.RIGHT, padx=5)

        self.log_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            row1, text="保存日志", variable=self.log_var,
            command=self._on_log_toggle).pack(side=tk.RIGHT, padx=5)

        self.timestamp_var = tk.BooleanVar(
            value=self.config.get("show_timestamp", True))
        ttk.Checkbutton(
            row1, text="时间戳", variable=self.timestamp_var,
            command=self._on_timestamp_toggle).pack(side=tk.RIGHT, padx=5)

        self._update_core_checkboxes()

    def _update_core_checkboxes(self):
        """Rebuild core checkboxes based on current platform."""
        for w in self.connect_checkbox_frame.winfo_children():
            w.destroy()

        num_cores = PLATFORM_CONFIG[self.platform_var.get()]["cores"]
        self.connect_vars = {}

        for i in range(num_cores):
            cvar = tk.BooleanVar(value=True)
            ttk.Checkbutton(
                self.connect_checkbox_frame, text=f"Core{i}", variable=cvar
            ).pack(side=tk.LEFT, padx=3)
            self.connect_vars[i] = cvar

    def _build_terminal(self):
        frame = ttk.Frame(self.term_frame)
        frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=2)

        self.terminal = tk.Text(
            frame, wrap=tk.WORD, state=tk.DISABLED,
            font=("Consolas", 10), bg="#1E1E1E", fg="#D4D4D4")
        scrollbar = ttk.Scrollbar(frame, command=self.terminal.yview)
        self.terminal.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.terminal.pack(fill=tk.BOTH, expand=True)

        for i, color in enumerate(CORE_COLORS):
            self.terminal.tag_configure(f"core{i}", foreground=color)
        self.terminal.tag_configure("timestamp", foreground="#808080")

        self._ctx_menu = tk.Menu(self.terminal, tearoff=0, font=("Microsoft YaHei UI", 10))
        self._ctx_menu.add_command(label="清屏 (Clear)", command=self._clear_terminal)
        self.terminal.bind("<Button-3>", self._show_context_menu)

    def _build_statusbar(self):
        bar = ttk.Frame(self.term_frame)
        bar.pack(fill=tk.X, padx=8, pady=(2, 5))

        self.status_indicator = tk.Canvas(
            bar, width=12, height=12, highlightthickness=0)
        self.status_indicator.pack(side=tk.LEFT, padx=(0, 6))
        self.status_dot = self.status_indicator.create_oval(
            2, 2, 11, 11, fill="#E74C3C", outline="")

        self.status_var = tk.StringVar(value="未连接")
        ttk.Label(bar, textvariable=self.status_var).pack(side=tk.LEFT)

    # ── Event Handlers ──

    def _on_platform_change(self, event=None):
        if not self.connected:
            self._update_core_checkboxes()

    def _on_log_toggle(self):
        if not self.log_var.get():
            for fh in self.log_files.values():
                fh.close()
            self.log_files.clear()
            return
        if self.connected:
            self._start_logging()

    def _on_timestamp_toggle(self):
        self.config["show_timestamp"] = self.timestamp_var.get()
        save_config(self.config)

    def _show_context_menu(self, event):
        self._ctx_menu.tk_popup(event.x_root, event.y_root)

    def _clear_terminal(self):
        self.terminal.configure(state=tk.NORMAL)
        self.terminal.delete("1.0", tk.END)
        self.terminal.configure(state=tk.DISABLED)

    def _trim_terminal(self):
        """Remove oldest lines if terminal exceeds the limit."""
        line_count = int(self.terminal.index("end").split(".")[0])
        if line_count > MAX_TERMINAL_LINES:
            excess = line_count - MAX_TERMINAL_LINES
            self.terminal.delete("1.0", f"{excess}.0")

    def _start_logging(self):
        """Open log files for all currently connected cores."""
        log_dir = resolve_dir(self.config.get("log_dir", "logs"))
        os.makedirs(log_dir, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        for core_id in self.processes:
            if core_id not in self.log_files:
                path = os.path.join(log_dir, f"core{core_id}_{ts}.log")
                self.log_files[core_id] = open(path, "w", encoding="utf-8")

    def _write_log(self, core_id, line):
        """Write one line to the log file for the given core."""
        if core_id not in self.log_files:
            log_dir = resolve_dir(self.config.get("log_dir", "logs"))
            os.makedirs(log_dir, exist_ok=True)
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            path = os.path.join(log_dir, f"core{core_id}_{ts}.log")
            self.log_files[core_id] = open(path, "w", encoding="utf-8")
        self.log_files[core_id].write(line + "\n")
        self.log_files[core_id].flush()

    def _toggle_connect(self):
        if self.connected:
            self._disconnect()
        else:
            self._connect()

    def _open_settings(self):
        dlg = SettingsDialog(self.root, self.config)
        if dlg.result:
            pass

    def _poll_queue(self):
        """Drain the output queue and update the terminal widget."""
        has_output = False

        while True:
            try:
                core_id, text = self.output_queue.get_nowait()
            except queue.Empty:
                break

            # Filter: skip if this core is unchecked
            show = self.connect_vars.get(core_id)
            if show is not None and not show.get():
                continue

            text = strip_ansi(text)
            if not text.strip():
                continue

            if not has_output:
                self.terminal.configure(state=tk.NORMAL)
                has_output = True

            tag = f"core{core_id}"
            if self.timestamp_var.get():
                ts = datetime.now().strftime("%H:%M:%S.") + f"{datetime.now().microsecond // 1000:03d}"
                self.terminal.insert(tk.END, f"[{ts}] ", "timestamp")
            self.terminal.insert(tk.END, f"[Core{core_id}] ", tag)
            self.terminal.insert(tk.END, text + "\n")

            # Log if enabled (raw output, no prefix)
            if self.log_var.get():
                self._write_log(core_id, text)

        if has_output:
            self._trim_terminal()
            self.terminal.configure(state=tk.DISABLED)
            self.terminal.see(tk.END)

        self._check_processes()
        self.root.after(100, self._poll_queue)

    def _on_close(self):
        if self.connected:
            self._disconnect()
        for fh in self.log_files.values():
            fh.close()
        self.root.destroy()

    def _check_processes(self):
        """Auto-disconnect if all subprocess have exited."""
        if not self.connected or not self.processes:
            return
        for proc in self.processes.values():
            if proc.proc is not None and proc.proc.poll() is None:
                return
        self._disconnect()

    # ── Connect / Disconnect ──

    def _connect(self):
        xsct_path = self.config.get("xsct_path", "")
        if not os.path.isfile(xsct_path):
            messagebox.showerror(
                "错误",
                f"xsct.bat 未找到:\n{xsct_path}\n\n请在 Settings 中配置路径。")
            return

        platform = self.platform_var.get()
        selected = [i for i, v in self.connect_vars.items() if v.get()]
        if not selected:
            messagebox.showwarning("警告", "请至少选择一个核心。")
            return

        started = []
        try:
            for core_id in selected:
                proc = CoreProcess(
                    core_id, platform, xsct_path, self.output_queue,
                    encoding=self.config.get("encoding", "utf-8"))
                proc.start()
                self.processes[core_id] = proc
                started.append(core_id)
        except Exception as e:
            for cid in started:
                self.processes[cid].stop()
                del self.processes[cid]
            messagebox.showerror("错误", f"启动进程失败:\n{e}")
            return

        self.connected = True
        self.connect_btn.configure(text="■ Disconnect", bootstyle="danger")
        self.platform_cb.configure(state=tk.DISABLED)

        core_list = ", ".join(f"Core{i}" for i in selected)
        log_info = " | 日志: logs/" if self.log_var.get() else ""
        self.status_var.set(f"已连接 ({platform}): {core_list}{log_info}")
        self.status_indicator.itemconfig(self.status_dot, fill="#2ECC71")

        if self.log_var.get():
            self._start_logging()

    def _disconnect(self):
        for proc in self.processes.values():
            proc.stop()
        self.processes.clear()

        for fh in self.log_files.values():
            fh.close()
        self.log_files.clear()

        self.connected = False
        self.connect_btn.configure(text="▶ Connect", bootstyle="success")
        self.platform_cb.configure(state="readonly")

        self.status_var.set("未连接")
        self.status_indicator.itemconfig(self.status_dot, fill="#E74C3C")


# ── Entry point ──

if __name__ == "__main__":
    cfg = load_config()
    root = ttk.Window(title="JTAG Tool", themename=cfg.get("theme", "darkly"), size=(900, 650))
    app = JTAGTerminalApp(root)
    root.mainloop()
