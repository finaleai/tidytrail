"""TidyTrail for Windows. Launch without arguments to open the desktop app."""

import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import tidytrail as core
from extract_ui import ExtractPanel


INK, MUTED, TEAL, PAPER = "#182f40", "#526879", "#00675d", "#f4f7f9"
FONT = "Microsoft YaHei UI"


def reason(error):
    if isinstance(error, FileNotFoundError):
        return "文件已移走"
    if isinstance(error, PermissionError):
        return "权限不足或文件被占用"
    return {
        "destination occupied": "目标已存在",
        "file changed or replaced": "文件已变化",
        "unsafe category folder": "分类目录不可用",
    }.get(str(error), str(error))


class Desktop:
    def __init__(self, window):
        self.window = window
        self.folder = self.journal = self.last_journal = None
        self.ready = {}
        window.configure(bg=PAPER, padx=24, pady=20)
        window.columnconfigure(0, weight=1)
        window.rowconfigure(3, weight=1)

        def label(parent, text, size=10, color=INK, bold=False):
            return tk.Label(parent, text=text, bg=PAPER, fg=color, anchor="w",
                            font=(FONT, size, "bold" if bold else "normal"))

        def button(parent, text, command, primary=False):
            return tk.Button(parent, text=text, command=command, relief="flat",
                             font=(FONT, 10, "bold"), cursor="hand2", padx=14, pady=7,
                             fg="white" if primary else INK, bg=TEAL if primary else "#e0e9ef",
                             activebackground="#b4e1dc", disabledforeground="#98baba")

        bar = tk.Frame(window, bg=PAPER)
        bar.grid(row=0, column=0, sticky="ew")
        label(bar, "原地整理", 17, TEAL, True).pack(side="left")
        button(bar, "选择文件夹", self.choose, True).pack(side="right")
        button(bar, "打开撤销记录", self.open_journal).pack(side="right", padx=10)
        self.location = label(window, "此模式会移动第一层的所有已知类型文件。只想复制部分类型，请切换到「提取文件」。", color=MUTED)
        self.location.configure(wraplength=680, justify="left")
        self.location.grid(row=1, column=0, sticky="ew", pady=(10, 18))
        self.summary = label(window, "移动预览", 12, bold=True)
        self.summary.grid(row=2, column=0, sticky="ew", pady=(0, 8))

        panel = ttk.Frame(window)
        panel.grid(row=3, column=0, sticky="nsew")
        panel.rowconfigure(0, weight=1)
        panel.columnconfigure(0, weight=1)
        style = ttk.Style(window)
        style.configure("Treeview", font=(FONT, 10), rowheight=32, foreground=INK)
        style.configure("Treeview.Heading", font=(FONT, 10, "bold"))
        self.table = ttk.Treeview(panel, columns=("from", "to", "status"), show="headings", height=10)
        for column, title, width in zip(self.table["columns"], ("原位置", "目标位置", "状态"), (245, 290, 170)):
            self.table.heading(column, text=title, anchor="w")
            self.table.column(column, width=width, minwidth=90)
        for tag, color in (("skip", "#94511c"), ("ok", TEAL), ("fail", "#a33333")):
            self.table.tag_configure(tag, foreground=color)
        scroll = ttk.Scrollbar(panel, command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        self.table.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")

        footer = tk.Frame(window, bg=PAPER)
        footer.grid(row=4, column=0, sticky="ew", pady=(16, 0))
        self.apply = button(footer, "开始整理", self.confirm, True)
        self.apply.pack(side="right")
        self.apply.configure(state="disabled")
        self.quick_undo = button(footer, "撤销上次整理…", self.undo_last)
        self.note = label(footer, "同名文件会跳过，撤销记录保存在原目录。", color=MUTED)
        self.note.pack(side="left")

    def choose(self):
        path = filedialog.askdirectory(parent=self.window, title="选择要整理的文件夹", mustexist=True)
        if path:
            self.preview(Path(path))

    def open_journal(self):
        path = filedialog.askopenfilename(parent=self.window, title="选择整理时生成的记录",
                                          filetypes=[("TidyTrail", ".tidytrail-*.json")])
        if path:
            self.preview(Path(path).parent, Path(path).name)

    def undo_last(self):
        self.preview(self.last_journal.parent, self.last_journal.name)

    def preview(self, folder, journal=None):
        self.ready.clear()
        self.table.delete(*self.table.get_children())
        self.apply.configure(state="disabled", text="确认撤销" if journal else "开始整理")
        self.location.configure(text=str(folder))
        self.note.configure(text="确认后只移动清单中待处理的文件。")
        self.summary.configure(text="正在读取…")
        try:
            self.folder = core.validate_folder(folder)
            self.journal = journal
            moves = core.read_journal(self.folder, journal) if journal else list(core.discover(self.folder))
        except (OSError, ValueError) as error:
            self.summary.configure(text="无法生成预览，请重新选择")
            messagebox.showerror("无法读取", f"请选择有效的文件夹或本工具生成的记录。\n{error}")
            return
        for move in moves:
            start, end = move.name, str(Path(move.group) / move.name)
            if journal:
                start, end = end, start
            try:
                core.check(self.folder, move, journal)
            except (ValueError, OSError) as error:
                self.table.insert("", "end", values=(start, end, "跳过 · " + reason(error)), tags=("skip",))
            else:
                row = self.table.insert("", "end", values=(start, end, "待处理"))
                self.ready[row] = move
        count = len(self.ready)
        mode = "撤销" if journal else "整理"
        self.summary.configure(text=f"{mode}预览    待移动 {count} 项    跳过 {len(moves) - count} 项")
        if count:
            self.apply.configure(state="normal")
        else:
            self.note.configure(text="没有可移动的文件。请选择其他目录或记录。")

    def confirm(self):
        mode = "撤销" if self.journal else "整理"
        if self.ready and messagebox.askyesno(f"确认{mode}", f"将在以下目录移动 {len(self.ready)} 个文件。\n"
                                             f"{self.folder}\n\n继续{mode}吗？", default="no"):
            self.commit()

    def commit(self):
        if not self.ready:
            return
        self.apply.configure(state="disabled")
        if not self.journal:
            try:
                self.last_journal = core.write_journal(self.folder, self.ready.values())
            except OSError as error:
                messagebox.showerror("无法写入撤销记录", f"未移动文件。\n{error}")
                self.apply.configure(state="normal")
                return
            self.quick_undo.pack(side="right", padx=10)
        done = 0
        results = core.execute(self.folder, self.ready.values(), self.journal)
        for row, (_, error) in zip(self.ready, results):
            self.table.set(row, "status", "失败 · " + reason(error) if error else "已移动")
            self.table.item(row, tags=("fail" if error else "ok",))
            done += int(error is None)
        failed = len(self.ready) - done
        self.ready.clear()
        self.summary.configure(text=f"已移动 {done} 项    失败 {failed} 项")
        self.note.configure(text="记录已保留，可再次打开。" if self.journal else "撤销记录已保存到原目录。")
        if self.journal and self.folder / self.journal == self.last_journal and not failed:
            self.quick_undo.pack_forget()


def smoke_test(app):
    """Exercise the packaged Tk app using only disposable sample files."""
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as temp:
        folder = Path(temp)
        sample = folder / "测试 照片.JPG"
        sample.write_bytes(b"example")
        app.preview(folder)
        app.window.update_idletasks()
        assert len(app.ready) == 1 and sample.exists()
        late = folder / "late.txt"
        late.touch()
        app.commit()
        assert late.exists() and (folder / "Images" / sample.name).exists() and not sample.exists()
        app.undo_last()
        app.commit()
        assert sample.read_bytes() == b"example"


def build_ui(root):
    root.title("TidyTrail 1.1 · 文件提取与整理")
    root.minsize(880, 560)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=(FONT, 10), background=PAPER, foreground=INK)
    style.configure("TNotebook", borderwidth=0)
    style.configure("TNotebook.Tab", padding=(24, 10), font=(FONT, 11, "bold"))
    style.map("TNotebook.Tab", background=[("selected", TEAL)], foreground=[("selected", "white")])
    style.configure("TButton", padding=(10, 6), background="#e0e9ef", borderwidth=0)
    style.configure("Primary.TButton", background=TEAL, foreground="white", font=(FONT, 10, "bold"))
    style.map("Primary.TButton", background=[("disabled", "#dce5ea"), ("active", "#00554e")],
              foreground=[("disabled", "#5a717e")])
    style.configure("Title.TLabel", font=(FONT, 17, "bold"), foreground=TEAL)
    style.configure("Summary.TLabel", font=(FONT, 11, "bold"))
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Treeview", fieldbackground="white", background="white")
    style.configure("Treeview.Heading", padding=(6, 6), background="#e0e9ef")
    tabs = ttk.Notebook(root)
    tabs.pack(fill="both", expand=True)
    first = ttk.Frame(tabs, padding=(22, 14))
    second = tk.Frame(tabs)
    tabs.add(first, text="提取文件 · 复制")
    tabs.add(second, text="原地整理 · 移动与撤销")
    organizer = Desktop(second)
    extractor = ExtractPanel(first)
    root.protocol("WM_DELETE_WINDOW", extractor.close)
    return extractor, organizer


if __name__ == "__main__":
    root = tk.Tk()
    testing = sys.argv[1:] == ["--self-test"]
    if testing:
        root.withdraw()
    extractor, organizer = build_ui(root)
    if testing:
        from extract_ui import smoke_extraction
        smoke_test(organizer)
        smoke_extraction(extractor)
        extractor.close()
    else:
        root.mainloop()
