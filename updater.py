# -*- coding: utf-8 -*-
"""อัปเดตโปรแกรมเองจาก GitHub Releases"""
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import urllib.error
import urllib.request

from version import VERSION

try:  # build.py สร้างไฟล์นี้ให้ตอนทำตัวติดตั้ง
    from build_info import API, DOWNLOAD, REPO
except ImportError:
    REPO, API, DOWNLOAD = "", "https://api.github.com", "https://github.com"

ASSET = "Automousekey-Setup.exe"
FOLDER = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Automousekey", "update")
ATTEMPTS = os.path.join(os.path.dirname(FOLDER), "update.json")


class UpdateError(Exception):
    pass


def enabled():
    return bool(REPO) and getattr(sys, "frozen", False)


def parse(v):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(v).strip())
    return tuple(int(x) for x in m.groups()) if m else None


def _open(url, timeout):
    ctx = ssl.create_default_context()
    try:
        import certifi
        ctx.load_verify_locations(certifi.where())
    except ImportError:
        pass
    req = urllib.request.Request(url, headers={"User-Agent": "Automousekey/" + VERSION})
    return urllib.request.urlopen(req, timeout=timeout, context=ctx if url.startswith("https:") else None)


def check():
    """คืนค่า {version, url, sha256, size} ถ้ามีรุ่นใหม่กว่า หรือ None"""
    try:
        with _open(f"{API}/repos/{REPO}/releases/latest", 15) as r:
            rel = json.loads(r.read(2_000_000))
    except urllib.error.HTTPError as e:
        if e.code == 404:  # ยังไม่มี release หรือ repository เป็นแบบ private
            return None
        raise UpdateError(f"GitHub ตอบกลับผิดพลาด ({e.code})")
    new = parse(rel.get("tag_name", ""))
    if not new or new <= parse(VERSION):
        return None
    for a in rel.get("assets", []):
        if a.get("name") == ASSET:
            url, digest = a.get("browser_download_url", ""), a.get("digest") or ""
            if not url.lower().startswith(f"{DOWNLOAD}/{REPO}/releases/download/".lower()):
                raise UpdateError("ที่อยู่ไฟล์อัปเดตไม่ถูกต้อง")
            if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
                raise UpdateError("ไฟล์อัปเดตไม่มีรหัสตรวจสอบ")
            return {"version": ".".join(map(str, new)), "url": url, "sha256": digest[7:], "size": int(a["size"])}
    return None  # กำลังสร้าง release ยังไม่มีไฟล์ติดตั้ง


def download(info):
    """ดาวน์โหลดและตรวจว่าไฟล์ตรงกับที่ GitHub ประกาศ คืนค่าที่อยู่ไฟล์"""
    shutil.rmtree(FOLDER, ignore_errors=True)
    os.makedirs(FOLDER, exist_ok=True)
    path = os.path.join(FOLDER, f"Setup-{info['version']}.exe")
    h, got = hashlib.sha256(), 0
    with _open(info["url"], 60) as r, open(path + ".part", "wb") as f:
        while chunk := r.read(262144):
            got += len(chunk)
            if got > info["size"]:
                break
            h.update(chunk)
            f.write(chunk)
    if got != info["size"] or h.hexdigest() != info["sha256"]:
        os.remove(path + ".part")
        raise UpdateError("ไฟล์อัปเดตไม่สมบูรณ์")
    os.replace(path + ".part", path)
    return path


def _attempts():
    try:
        with open(ATTEMPTS, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def gave_up(version):
    """ติดตั้งรุ่นนี้ไม่สำเร็จ 2 ครั้งแล้ว: หยุดลองเอง กันโปรแกรมเปิดปิดวนไม่จบ"""
    return _attempts().get(version, 0) >= 2


def install(path, version, relaunch):
    n = _attempts().get(version, 0) + 1
    with open(ATTEMPTS, "w", encoding="utf-8") as f:
        json.dump({version: n}, f)
    # cwd ต้องไม่ใช่โฟลเดอร์โปรแกรม ไม่เช่นนั้น Windows จะล็อกโฟลเดอร์ไว้
    subprocess.Popen([path, "/S"] + (["/RELAUNCH"] if relaunch else []), cwd=os.path.dirname(path),
                     close_fds=True, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
