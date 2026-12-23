# -*- coding: utf-8 -*-
"""สร้างโปรแกรมและตัวติดตั้ง:  python build.py --repo ชื่อบัญชี/ชื่อrepository"""
import argparse
import os
import re
import shutil
import subprocess
import sys

from version import VERSION

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
ap = argparse.ArgumentParser()
ap.add_argument("--repo", default="", help="เช่น myname/Automousekey (ว่าง = ไม่อัปเดตเอง)")
ap.add_argument("--api", default="https://api.github.com", help=argparse.SUPPRESS)
ap.add_argument("--download", default="https://github.com", help=argparse.SUPPRESS)
ap.add_argument("--only", choices=["app", "installer"])
a = ap.parse_args()
if not re.fullmatch(r"\d+\.\d+\.\d+", VERSION):
    sys.exit("VERSION in version.py must look like 1.0.0")
if a.repo and not re.fullmatch(r"[\w.-]+/[\w.-]+", a.repo):
    sys.exit("--repo must look like owner/name")

if a.only != "installer":
    from make_icon import make
    make()
    with open("build_info.py", "w", encoding="utf-8") as f:
        f.write(f"REPO = {a.repo!r}\nAPI = {a.api!r}\nDOWNLOAD = {a.download!r}\n")
    n = ", ".join(VERSION.split("."))
    with open("version_info.txt", "w", encoding="utf-8") as f:
        f.write(f"""VSVersionInfo(ffi=FixedFileInfo(filevers=({n}, 0), prodvers=({n}, 0)), kids=[
StringFileInfo([StringTable('040904B0', [StringStruct('FileDescription', 'Automousekey'),
StringStruct('ProductName', 'Automousekey'), StringStruct('FileVersion', '{VERSION}'),
StringStruct('ProductVersion', '{VERSION}')])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])
""")
    for d in ("build", "dist"):
        shutil.rmtree(d, ignore_errors=True)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed", "--noupx",
                    "--name", "Automousekey", "--icon", "assets/icon.ico", "--version-file", "version_info.txt",
                    "--add-data", f"assets/icon.ico{os.pathsep}assets", "--hidden-import", "pystray._win32",
                    "--hidden-import", "pynput.keyboard._win32", "--hidden-import", "pynput.mouse._win32",
                    "automousekey.py"], check=True)

if a.only != "app":
    if not os.path.exists("dist/Automousekey/Automousekey.exe"):
        sys.exit("dist/Automousekey/Automousekey.exe not found")
    nsis = shutil.which("makensis") or next(
        (p for p in (r"C:\Program Files (x86)\NSIS\makensis.exe", r"C:\Program Files\NSIS\makensis.exe")
         if os.path.exists(p)), None)
    if not nsis:
        sys.exit("NSIS not found. Install it from https://nsis.sourceforge.io or run: choco install nsis")
    subprocess.run([nsis, "-V2", "-INPUTCHARSET", "UTF8", f"-DVERSION={VERSION}", "installer.nsi"], check=True)
    print("OK: dist/Automousekey-Setup.exe")
