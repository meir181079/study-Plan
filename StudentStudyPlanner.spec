# -*- mode: python -*-
# Build:  pyinstaller StudentStudyPlanner.spec
# Output: dist/StudentStudyPlanner/StudentStudyPlanner.exe  (config/, logs/, backups/ are created next to the exe)
block_cipher = None

a = Analysis(
    ["main.py"],
    pathex=["."],
    datas=[("config/settings.json", "config"), ("assets", "assets")],
    hiddenimports=["matplotlib.backends.backend_qtagg", "bidi"],
    excludes=["tkinter"],
    cipher=block_cipher,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="StudentStudyPlanner", console=False)
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, name="StudentStudyPlanner")
