# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

datas = [('/Users/rileyegan/src/GitHub/gagoo/VERSION', '.'), ('/Users/rileyegan/src/GitHub/gagoo/CHANGELOG.md', '.'), ('/Users/rileyegan/src/GitHub/gagoo/rules', 'rules'), ('/Users/rileyegan/src/GitHub/gagoo/skills', 'skills'), ('/Users/rileyegan/src/GitHub/gagoo/teams', 'teams'), ('/Users/rileyegan/src/GitHub/gagoo/web', 'web')]
binaries = []
hiddenimports = []
tmp_ret = collect_all('PySide6')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['/Users/rileyegan/src/GitHub/gagoo/gagoo.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Gagoo',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Gagoo',
)
app = BUNDLE(
    coll,
    name='Gagoo.app',
    icon=None,
    bundle_identifier='com.gagoo.desktop',
)
