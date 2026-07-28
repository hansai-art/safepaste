# PyInstaller spec：Windows 打包用（在 GitHub Actions 的 windows-latest 上跑）。
#
# 為什麼需要這個檔：Windows 使用者多半不會裝 Python 工具鏈，
# 「先裝 uv 再 uv tool install」對企業窗口是一道過不去的門檻。
#
# 兩個容易踩的點都寫死在這裡，不要改掉：
# 1. server/app.py 與 api/settings.py 用 Path(__file__).parent 定位 static/ 與 i18n/，
#    凍結後 __file__ 會指向 _MEIPASS，所以 datas 的目的地必須保持 safepaste/ 這層。
# 2. uvicorn 用字串載入 app（factory=True），靜態分析看不到，
#    protocols / loops 那些子模組要整包收進來，否則啟動時才會炸。

import os

from PyInstaller.utils.hooks import collect_all, collect_submodules

# SPECPATH 由 PyInstaller 注入。spec 裡的相對路徑是相對於「執行時的 CWD」而不是這個檔，
# 用它才不會因為在哪個目錄下指令而壞掉。
SRC = os.path.join(os.path.dirname(SPECPATH), "src")  # noqa: F821

datas = [
    (os.path.join(SRC, "safepaste", "static"), "safepaste/static"),
    (os.path.join(SRC, "safepaste", "i18n"), "safepaste/i18n"),
]
binaries = []
hiddenimports = collect_submodules("uvicorn") + [
    "safepaste.server.app",
]

for package in ("onnxruntime", "pypdfium2", "pdfminer", "tokenizers"):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

a = Analysis(
    [os.path.join(SRC, "safepaste", "__main__.py")],
    pathex=[SRC],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # CKIP 是 GPL-3.0 的選配元件，永遠不進打包檔，使用者要用得自己安裝。
    # 這不只是體積問題：把 GPL 元件包進 MIT 專案的發佈檔會污染授權。
    excludes=["torch", "transformers", "ckip_transformers"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="safepaste",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    # 保留主控台：工具會印出本機網址，出問題時 issue 也要請使用者附主控台輸出。
    console=True,
    disable_windowed_traceback=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="safepaste",
)
