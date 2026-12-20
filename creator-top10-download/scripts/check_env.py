#!/usr/bin/env python3
"""检查（并可选安装）yt-dlp / ffmpeg 环境。

用法:
  check_env.py               # 输出 JSON: {yt_dlp, ffmpeg, missing}
  check_env.py --install     # 安装缺失的工具（仅在用户批准后执行）
"""
import argparse
import json
import platform
import shutil
import subprocess
import sys


def probe(cmd, args):
    path = shutil.which(cmd)
    if not path:
        return {"ok": False, "path": None, "version": None}
    try:
        r = subprocess.run([path, *args], capture_output=True, text=True, timeout=20)
        text = (r.stdout or r.stderr or "").strip().splitlines()
        return {"ok": r.returncode == 0, "path": path, "version": (text[0] if text else "").strip()}
    except Exception as e:
        return {"ok": False, "path": path, "version": None, "error": str(e)}


def check():
    yt = probe("yt-dlp", ["--version"])
    ff = probe("ffmpeg", ["-version"])
    missing = []
    if not yt["ok"]:
        missing.append("yt-dlp")
    if not ff["ok"]:
        missing.append("ffmpeg")
    return {"yt_dlp": yt, "ffmpeg": ff, "missing": missing, "platform": platform.system()}


def install_plan():
    """返回要执行的安装命令列表（按平台）。"""
    sysname = platform.system()
    cmds = []
    if sysname == "Darwin":
        if shutil.which("brew"):
            cmds.append(["brew", "install", "yt-dlp", "ffmpeg"])
        else:
            cmds.append([sys.executable, "-m", "pip", "install", "--user", "-U", "yt-dlp"])
            cmds.append(["echo", "ffmpeg 需要手动安装: https://ffmpeg.org/download.html"])
    elif sysname == "Linux":
        if shutil.which("apt-get"):
            cmds.append(["sudo", "apt-get", "update"])
            cmds.append(["sudo", "apt-get", "install", "-y", "yt-dlp", "ffmpeg"])
        elif shutil.which("dnf"):
            cmds.append(["sudo", "dnf", "install", "-y", "yt-dlp", "ffmpeg"])
        elif shutil.which("pacman"):
            cmds.append(["sudo", "pacman", "-S", "--noconfirm", "yt-dlp", "ffmpeg"])
        else:
            cmds.append([sys.executable, "-m", "pip", "install", "--user", "-U", "yt-dlp"])
    else:  # Windows
        if shutil.which("winget"):
            cmds.append(["winget", "install", "-e", "--id", "yt-dlp.yt-dlp"])
            cmds.append(["winget", "install", "-e", "--id", "Gyan.FFmpeg"])
        else:
            cmds.append([sys.executable, "-m", "pip", "install", "--user", "-U", "yt-dlp"])
    return cmds


def install():
    results = []
    for cmd in install_plan():
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            results.append({"cmd": " ".join(cmd), "returncode": r.returncode,
                            "tail": (r.stdout or r.stderr or "").strip().splitlines()[-3:]})
        except Exception as e:
            results.append({"cmd": " ".join(cmd), "error": str(e)})
            break
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--install", action="store_true", help="安装缺失的工具")
    args = ap.parse_args()

    if args.install:
        before = check()
        if not before["missing"]:
            print(json.dumps({"installed": False, "reason": "环境已齐全", **before}, ensure_ascii=False))
            return 0
        log = install()
        after = check()
        print(json.dumps({"installed": not after["missing"], "attempts": log, **after}, ensure_ascii=False))
        return 0 if not after["missing"] else 1

    state = check()
    print(json.dumps(state, ensure_ascii=False))
    return 0 if not state["missing"] else 1


if __name__ == "__main__":
    sys.exit(main())
