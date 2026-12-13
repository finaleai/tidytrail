"""Desktop controls for previewing, copying and watching selected file types."""
import os
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import extract


class ExtractPanel:
    def __init__(self, frame):
        self.frame = frame
        self.source = self.output = self.plan = self.job = self.timer = None
        self.cache = {}
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.watching = False
        self.copied = 0
        self.locked = []
        self.errors = []
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(5, weight=1)

        header = ttk.Frame(frame)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        ttk.Label(header, text="提取文件", style="Title.TLabel").pack(side="left")
        ttk.Label(header, text="按类型集中复制，原文件留在原处", style="Muted.TLabel").pack(
            side="left", padx=15, pady=(5, 0))
        self.open_button = ttk.Button(header, text="打开输出位置", command=self.reveal, state="disabled")
        self.open_button.pack(side="right")
        if not hasattr(os, "startfile"):
            self.open_button.pack_forget()

        paths = ttk.Frame(frame)
        paths.grid(row=1, column=0, sticky="ew")
        paths.columnconfigure(1, weight=1)
        self.source_text = tk.StringVar(value="选择存放原文件的文件夹")
        self.output_text = tk.StringVar(value=f"默认放在来源下的「{extract.DEFAULT_OUTPUT}」文件夹")
        for i, (title, var, cmd) in enumerate([("来源", self.source_text, self.choose_source),
                                               ("输出", self.output_text, self.choose_output)]):
            ttk.Label(paths, text=title).grid(row=i, column=0, padx=(0, 12))
            ttk.Entry(paths, textvariable=var, state="readonly").grid(row=i, column=1, sticky="ew", ipady=5)
            btn = ttk.Button(paths, text="选择文件夹…" if not i else "更改位置…", command=cmd)
            btn.grid(row=i, column=2, padx=(10, 0), pady=3, sticky="ew")
            self.locked.append(btn)

        choices = ttk.Frame(frame)
        choices.grid(row=2, column=0, sticky="ew", pady=(15, 8))
        ttk.Label(choices, text="类型").pack(side="left", padx=(0, 14))
        self.types = {}
        for key, (label, _) in extract.TYPES.items():
            flag = self.types[key] = tk.BooleanVar(value=key in ("PDF", "Images"))
            btn = ttk.Checkbutton(choices, text=label, variable=flag, command=self.changed)
            btn.pack(side="left", padx=(0, 14))
            self.locked.append(btn)
        self.recursive = tk.BooleanVar(value=True)
        recursive = ttk.Checkbutton(choices, text="包含子文件夹", variable=self.recursive, command=self.changed)
        recursive.pack(side="right")
        self.locked.append(recursive)

        extra = ttk.Frame(frame)
        extra.grid(row=3, column=0, sticky="ew", pady=(2, 12))
        ttk.Label(extra, text="其他扩展名").pack(side="left")
        self.extra = tk.StringVar()
        custom = ttk.Entry(extra, textvariable=self.extra, width=22)
        custom.pack(side="left", padx=10, ipady=3)
        self.extra.trace_add("write", lambda *_: self.changed())
        self.locked.append(custom)
        ttk.Label(extra, text="可选，多个用逗号分隔，例如 psd, dwg", style="Muted.TLabel").pack(side="left")
        self.refresh = ttk.Button(extra, text="刷新预览", command=self.preview)
        self.refresh.pack(side="right")
        self.locked.append(self.refresh)

        bar = ttk.Frame(frame)
        bar.grid(row=4, column=0, sticky="ew", pady=(0, 7))
        self.status = tk.StringVar(value="选择来源后自动预览")
        ttk.Label(bar, textvariable=self.status, style="Summary.TLabel").pack(side="left")
        self.problem = ttk.Button(bar, text="查看异常", command=self.show_errors)
        panel = ttk.Frame(frame)
        panel.grid(row=5, column=0, sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(0, weight=1)
        self.table = ttk.Treeview(panel, columns=("from", "to", "state"), show="headings", height=7)
        for key, heading, width in zip(self.table["columns"],
                                       ("来源相对路径", "输出相对路径", "状态"), (330, 300, 130)):
            self.table.heading(key, text=heading, anchor="w")
            self.table.column(key, width=width, minwidth=110)
        self.table.tag_configure("skip", foreground="#697b89")
        self.table.tag_configure("ok", foreground="#00675d")
        self.table.tag_configure("fail", foreground="#b23831")
        scroll = ttk.Scrollbar(panel, command=self.table.yview)
        side = ttk.Scrollbar(panel, orient="horizontal", command=self.table.xview)
        self.table.configure(yscrollcommand=scroll.set, xscrollcommand=side.set)
        self.table.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        side.grid(row=1, column=0, sticky="ew")

        footer = ttk.Frame(frame)
        footer.grid(row=6, column=0, sticky="ew", pady=(13, 0))
        self.copy = ttk.Button(footer, text="提取一次", style="Primary.TButton", command=self.confirm)
        self.copy.pack(side="right")
        self.watch = ttk.Button(footer, text="持续提取…", command=self.toggle)
        self.watch.pack(side="right", padx=10)
        self.tip = tk.StringVar(value="同名不同内容自动编号，已有相同副本会跳过。")
        ttk.Label(footer, textvariable=self.tip, wraplength=475, style="Muted.TLabel").pack(side="left")
        self.controls()

    def reveal(self):
        if self.output and self.output.is_dir():
            os.startfile(self.output)

    def choose_source(self):
        path = filedialog.askdirectory(parent=self.frame, title="从哪个文件夹提取？", mustexist=True)
        if path:
            self.set_paths(Path(path))

    def choose_output(self):
        if not self.source:
            self.choose_source()
            if self.timer is not None:
                self.frame.after_cancel(self.timer)
                self.timer = None
        if self.source:
            path = filedialog.askdirectory(parent=self.frame, title="选择输出文件夹", mustexist=True)
            if path:
                self.set_paths(self.source, Path(path))
            elif not self.plan:
                self.preview()

    def set_paths(self, source, output=None):
        if self.timer is not None:
            self.frame.after_cancel(self.timer)
            self.timer = None
        self.source = source
        self.output = output or source / extract.DEFAULT_OUTPUT
        self.source_text.set(str(source))
        self.output_text.set(str(self.output))
        self.cache.clear()
        self.changed()

    def schedule(self, delay, fn):
        if self.timer is not None:
            self.frame.after_cancel(self.timer)
        self.timer = self.frame.after(delay, fn)

    def changed(self):
        self.plan = None
        self.table.delete(*self.table.get_children())
        self.errors = []
        self.controls()
        if self.source:
            self.status.set("准备预览…")
            self.schedule(400, self.preview)

    def controls(self):
        busy = self.job is not None
        self.frame.master.tab(1, state="disabled" if busy or self.watching else "normal")
        for widget in self.locked:
            widget.state(["disabled" if busy or self.watching else "!disabled"])
        ready = self.plan is not None and not busy
        self.copy.state(["!disabled" if ready and self.plan.pending and not self.watching else "disabled"])
        self.watch.state(["!disabled" if ready or self.watching else "disabled"])
        self.watch.configure(text="停止持续提取" if self.watching else "持续提取…")
        self.open_button.state(["!disabled" if self.output and self.output.is_dir() else "disabled"])
        if self.errors:
            self.problem.pack(side="right")
        else:
            self.problem.pack_forget()

    def show_errors(self):
        text = "\n".join(str(e) for e in self.errors[:8])
        messagebox.showwarning("异常明细（最多显示 8 项）", text, parent=self.frame)

    def submit(self, fn, callback, *args):
        self.job = self.worker.submit(fn, *args)
        self.controls()

        def poll():
            if not self.job.done():
                self.frame.after(80, poll)
                return
            task, self.job = self.job, None
            try:
                callback(task.result())
            except Exception as exc:
                self.plan = None
                self.watching = False
                self.errors = [exc]
                self.status.set("无法完成操作，请检查目录和筛选条件。")
                self.tip.set(str(exc)[:110])
            self.controls()
        self.frame.after(50, poll)

    def preview(self):
        if self.timer is not None:
            self.frame.after_cancel(self.timer)
            self.timer = None
        if self.job:
            return
        if not self.source:
            self.choose_source()
            return
        try:
            types = extract.filters([k for k, v in self.types.items() if v.get()], self.extra.get())
        except ValueError as exc:
            self.status.set(str(exc))
            self.plan = None
            self.controls()
            return
        self.status.set("扫描中，正在核对已有副本…")
        self.submit(extract.scan, self.scanned, self.source, self.output, types,
                    self.recursive.get(), self.cache)

    def scanned(self, plan):
        previous, self.plan = self.plan, plan
        self.errors = list(plan.errors)
        self.table.delete(*self.table.get_children())
        self.rows = {}
        # Bound Tk rendering cost while still reporting the full plan.
        for item in plan.entries[:2000]:
            row = self.table.insert("", "end", values=(
                item.source.relative_to(plan.root), item.target.relative_to(plan.output),
                "已提取" if item.exists else "待复制"), tags=("skip" if item.exists else "ok",))
            self.rows[item] = row
        count = len(plan.pending)
        self.status.set(f"待复制 {count}    已提取 {len(plan.entries) - count}    异常 {len(self.errors)}"
                        + ("    仅展示前 2000 项" if len(plan.entries) > 2000 else ""))
        self.tip.set("输出按类型分目录。原文件不移动，同名不同内容自动编号。")
        if self.watching:
            stable = extract.stable_entries(previous, plan)
            if stable:
                self.start_copy(stable)
            else:
                self.next_round()

    def confirm(self):
        if not self.plan or self.job or self.watching:
            return
        pending = self.plan.pending
        if pending and messagebox.askyesno("确认提取", f"将复制全部 {len(pending)} 个待处理文件到：\n"
                                           f"{self.output}\n\n原文件保持不变，是否继续？", parent=self.frame):
            self.start_copy(pending)

    def start_copy(self, entries):
        self.status.set(f"正在复制 {len(entries)} 个文件…")
        self.submit(extract.transfer, self.finished, self.plan, entries, self.cache)

    def finished(self, results):
        failed = 0
        for item, error in results:
            if error:
                failed += 1
                self.errors.append(error)
            if item in self.rows:
                row = self.rows[item]
                self.table.set(row, "state", "失败" if error else "已复制")
                self.table.item(row, tags=("fail" if error else "ok",))
        done = len(results) - failed
        self.copied += done
        self.status.set(f"本次已复制 {done}    失败 {failed}    异常共 {len(self.errors)} 项")
        if self.watching:
            self.next_round()
        else:
            self.plan = None
            self.tip.set("原文件已保留。点击「刷新预览」可再次扫描。")

    def next_round(self):
        self.tip.set(f"持续提取中 · 累计复制 {self.copied} 项 · 15 秒后重新检查，关闭窗口即停止。")
        self.schedule(15000, self.preview)

    def toggle(self):
        if self.watching:
            self.watching = False
            if self.timer is not None:
                self.frame.after_cancel(self.timer)
                self.timer = None
            self.tip.set("持续提取已停止。已开始的复制会正常完成。")
            self.controls()
            if not self.job:
                self.preview()
        elif self.plan and messagebox.askyesno(
                "开启持续提取", f"每 15 秒扫描一次，自动复制当前和新增的匹配文件。\n"
                f"来源：{self.source}\n输出：{self.output}\n\n"
                "连续两次扫描未变化的文件才会复制。关闭窗口后停止。\n是否开启？",
                parent=self.frame, default="no"):
            self.watching = True
            self.copied = 0
            self.controls()
            self.next_round()

    def close(self):
        if self.job is not None:
            self.tip.set("当前任务完成后将关闭窗口。")
            self.watching = False
            self.frame.after(150, self.close)
            return
        if self.timer is not None:
            self.frame.after_cancel(self.timer)
        self.worker.shutdown(wait=False)
        self.frame.winfo_toplevel().destroy()


def smoke_extraction(panel):
    from tempfile import TemporaryDirectory
    from time import monotonic, sleep

    def wait():
        deadline = monotonic() + 10
        while panel.job:
            panel.frame.update()
            sleep(0.01)
            if monotonic() > deadline:
                raise TimeoutError("UI worker")

    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        sub = root / "项目一"
        sub.mkdir()
        sample = sub / "论文.PDF"
        sample.write_bytes(b"paper")
        (root / "图片.png").write_bytes(b"image")
        (root / "skip.docx").touch()
        panel.set_paths(root)
        panel.preview()
        wait()
        assert len(panel.plan.pending) == 2 and not panel.output.exists()
        assert panel.copy.instate(["!disabled"]) and panel.watch.instate(["!disabled"])
        panel.start_copy(panel.plan.pending)
        wait()
        assert sample.read_bytes() == (panel.output / "PDF" / sample.name).read_bytes()
        assert (panel.output / "Images" / "图片.png").read_bytes() == b"image"
        assert not (panel.output / "Documents").exists()
        panel.preview()
        wait()
        assert not panel.plan.pending and len(panel.plan.entries) == 2
        panel.watching = True
        (sub / "new.pdf").write_bytes(b"second")
        for expected in (False, True):
            panel.preview()
            wait()
            assert (panel.output / "PDF" / "new.pdf").exists() == expected
        panel.toggle()
        wait()
        assert not panel.watching and not panel.plan.pending
