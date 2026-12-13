# TidyTrail  ·  可撤销的文件整理工具

[![Tests](https://github.com/finaleai/tidytrail/actions/workflows/tests.yml/badge.svg)](https://github.com/finaleai/tidytrail/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/Python-3.12%2B-306998)

把下载目录里的照片、文档、压缩包等按类型归档。先看移动清单，加上 `--apply` 才会改动文件。全程在本地运行，只用 Python 标准库。

**TidyTrail** sorts a single folder by extension. Preview by default, skip name conflicts, and undo a batch with its local journal.

```text
PREVIEW SORT
  backup.tar.gz -> Archives/backup.tar.gz
  notes.pdf -> Documents/notes.pdf
  SKIP 'report.csv': destination occupied
  海边.JPG -> Images/海边.JPG
3 planned, 1 skipped
```

## Windows 免安装版

**[下载 TidyTrail for Windows x64](https://github.com/finaleai/tidytrail/releases/latest/download/TidyTrail-Windows-x64.exe)** · [查看所有版本和校验文件](https://github.com/finaleai/tidytrail/releases)

双击 `TidyTrail-Windows-x64.exe`，无需安装 Python。点击「选择文件夹」预览清单，核对后点击「开始整理」并确认。窗口只处理预览中列出的待处理文件。若要恢复，点击「撤销上次整理…」并确认。重新打开程序后，可以通过「打开撤销记录」选择原目录中的 `.tidytrail-*.json`。

程序未做代码签名。可用 PowerShell 运行 `Get-FileHash .\TidyTrail-Windows-x64.exe -Algorithm SHA256`，与发布页的 `SHA256SUMS.txt` 比对。

## 命令行版试用

安装 Python 3.12 或更高版本。下载 [tidytrail.py](https://github.com/finaleai/tidytrail/raw/main/tidytrail.py)，在脚本所在目录打开 PowerShell。建议先用下面的空白样例体验完整流程。

```powershell
# 创建独立的演示目录和三个空文件
$demo = New-Item -ItemType Directory -Path ("demo-" + [guid]::NewGuid())
New-Item -ItemType File -Path "$demo/海边.JPG", "$demo/notes.pdf", "$demo/backup.tar.gz"

# 预览，再执行
python tidytrail.py "$demo"
python tidytrail.py "$demo" --apply

# 用本次记录预览撤销，再恢复原位置
$journal = (Get-ChildItem -LiteralPath $demo -Filter ".tidytrail-*.json" -Force).Name
python tidytrail.py "$demo" --undo $journal
python tidytrail.py "$demo" --undo $journal --apply
```

预览下载目录可以用 `python tidytrail.py "$HOME/Downloads"`。执行时会重新扫描，请先暂停下载或同步，确认文件夹没有其他程序在改动。

在 macOS 或 Linux 上可用 `python3 tidytrail.py ~/Downloads`。撤销时把执行输出中 `Undo journal` 后面的文件名传给 `--undo`，目录参数保持不变。

## 归档规则

| 子目录 | 常见扩展名 |
| --- | --- |
| Images | jpg、png、webp、heic、svg |
| Documents | pdf、docx、pptx、txt、md |
| Data | csv、xlsx、json、parquet |
| Audio | mp3、wav、flac |
| Videos | mp4、mov、mkv |
| Archives | zip、gz、7z、rar |

完整列表在 [GROUPS](tidytrail.py) 中。只看最后一个扩展名，忽略大小写。仅处理第一层普通文件，跳过隐藏项、符号链接、Windows 重解析点、未知扩展名、以 `~$` 开头或含有冒号、反斜杠的文件名。请选专用的下载或收件目录，避免在代码仓库、系统目录或应用数据目录执行。

## 撤销与限制

- **不会覆盖同名目标。** 整理和撤销时都会跳过冲突项。预检跳过的文件计入 `skipped`，执行中失败会返回非零退出码。
- **每次执行单独记账。** 有可移动文件时，先在原目录写入 `.tidytrail-*.json`。若中途失败，可用同一份记录撤销已完成的移动。撤销后会保留记录和空目录。多批操作建议按时间倒序撤销。
- **撤销依据文件元数据。** 设备、文件编号、大小或修改时间变化时会跳过该文件。元数据检查无法识别所有内容变化。记录包含文件名，不含文件内容，请保留备份并只使用自己生成的记录。
- **适用于本地文件系统。** Windows 使用重命名。其他平台先创建硬链接，再移除旧路径，需要同一文件系统且支持硬链接。若后一步失败，可能留下指向同一内容的两个路径。

## 从一个小改动开始

试着让工具把 `.log` 文件归到 `Logs`。先在 [测试文件](test_tidytrail.py) 的 `TidyTrailTests` 类里添加下面的方法。

```python
    def test_log_files(self):
        self.put("server.LOG")
        self.apply()
        self.assertTrue((self.root / "Logs/server.LOG").is_file())
```

运行 `python -m unittest -v`，观察新测试为什么失败。然后在 `tidytrail.py` 的 `GROUPS` 字典中添加一行 `"Logs": "log",`，再次运行测试。所有测试都在临时目录操作。
