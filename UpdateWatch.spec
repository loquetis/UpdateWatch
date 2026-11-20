# PyInstaller spec: one-file, windowed UpdateWatch.exe with the web UI bundled.
# Build:  pyinstaller --noconfirm --clean UpdateWatch.spec
a = Analysis(
    ['launcher.py'],
    pathex=['.'],
    datas=[('web', 'web')],
    hiddenimports=['server', 'winget', 'storage', 'appserver', 'runner', 'updater'],
    excludes=['tkinter', 'unittest', 'pydoc', 'test', 'numpy'],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name='UpdateWatch',
    console=False,
    icon='updatewatch.ico',
    upx=False,
    version='version_info.txt',
)
