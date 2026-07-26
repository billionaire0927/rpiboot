# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller 스펙: CM 모듈 시스템 업데이터를 단일 exe로 패키징.

특징:
  - onefile: 하나의 exe로 배포 (rpiboot 런타임을 exe 안에 번들)
  - uac_admin=True: 실행 시 관리자 권한 요청(raw 디스크 쓰기에 필수)
  - rpiboot/ 폴더 전체(부트파일, cygwin DLL 등)를 데이터로 포함

빌드:
  cm_updater 폴더에서:
    py -m PyInstaller cm_updater.spec
  결과: dist/CMUpdater.exe
"""
import os

BASE = os.path.abspath(os.getcwd())
rpiboot_src = os.path.join(BASE, "rpiboot")

a = Analysis(
    ["main.py"],
    pathex=[BASE],
    binaries=[],
    # rpiboot 런타임 전체를 번들 내부 'rpiboot/' 아래에 포함
    datas=[(rpiboot_src, "rpiboot")],
    hiddenimports=[
        "wmi",              # disk_imager에서 지연 import
        "win32com",
        "win32com.client",
        "win32timezone",    # pywin32가 종종 필요로 함
        "comtypes",
        "comtypes.server",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="CMUpdater",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,          # GUI 앱: 콘솔 창 없음
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    uac_admin=True,         # 관리자 권한 요청 매니페스트
)
