#!/usr/bin/env python3
"""批量调用 yt-dlp 串行下载一组视频链接。

用法:
  download_list.py --urls-file urls.txt --out-dir "<输出目录>"
  download_list.py --urls-file urls.txt --out-dir "..." --cookies-from-browser chrome
  download_list.py "https://..." "https://..." --out-dir "..."

清单模式（与风格拆解联用，可选）:
  download_list.py --urls-file urls.txt --out-dir "<私有工作目录>/bilibili/<博主>" \\
    --manifest-out "<同上>/样本清单.json" --platform bilibili --creator "<博主>"

urls.txt 每行一个 URL（# 开头为注释行）。清单模式下 urls 须已按热度降序：
B 站按播放量（--metric play，默认），抖音按点赞数（--metric like，默认）。
排名按传入顺序保留；失败也保留原排名与状态。清单只记录平台、博主、口径、
相对清单目录的 samples_dir、成功文件名、净化后的来源链接、排名与受控失败
原因，不写 cookie、浏览器参数或本机路径。清单的 ok 只是下载成功条数，跨片
分母由拆解端按去重/排坏后的入选数计算。独立下载（不传 --manifest-out）的
行为与原来一致；项目联用时清单与样本放当前项目私有工作目录，不写 /tmp 或
共享 ~/Downloads。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from datetime import datetime
from pathlib import Path

MANIFEST_SCHEMA = "creator-samples-v1"
METRIC_LABELS = {"play": "播放量", "like": "点赞数"}
METRIC_PLATFORM = {"bilibili": "play", "douyin": "like"}
def sanitize_url(url):
    """只保留 http(s) 的 host/path 与数字分 P 参数 p。

    去掉 userinfo、fragment 和所有其他查询参数，避免把凭据或分享追踪参数
    写进清单；不使用平台特定的黑名单。
    """
    s = (url or "").strip()
    if not s:
        return ""
    try:
        parts = urllib.parse.urlsplit(s)
    except Exception:
        return ""
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return ""
    host = parts.hostname
    if ":" in host and not host.startswith("["):
        host = "[" + host + "]"
    try:
        port = parts.port
    except ValueError:
        return ""
    netloc = host if port is None else "%s:%d" % (host, port)
    p_values = [v for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
                if k == "p" and v.isdigit()]
    query = urllib.parse.urlencode({"p": p_values[0]}) if p_values else ""
    return urllib.parse.urlunsplit((parts.scheme.lower(), netloc, parts.path, query, ""))


def failure_reason(returncode=None):
    """受控失败原因：不回显平台原始报错、链接、凭据或本机路径。"""
    if returncode is None:
        return "下载进程异常"
    return "下载失败（yt-dlp 退出码 %d）" % returncode


def find_output_path(stdout, out_dir):
    """从 yt-dlp --print after_move:filepath 的输出中取本次真实落盘路径。

    只接受存在且位于 out_dir 内的文件；取不到返回 None（不按标题猜文件名）。
    """
    root = os.path.realpath(out_dir)
    lines = [x.strip() for x in (stdout or "").splitlines() if x.strip()]
    for line in reversed(lines):
        p = os.path.expanduser(line)
        cand = p if os.path.isabs(p) else os.path.join(root, p)
        if not os.path.isfile(cand):
            continue
        real = os.path.realpath(cand)
        try:
            inside = os.path.commonpath([root, real]) == root
        except ValueError:
            inside = False
        if inside:
            return real
    return None


def write_manifest(path, manifest):
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, str(path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("urls", nargs="*")
    ap.add_argument("--urls-file", help="每行一个 URL 的文本文件")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--cookies-from-browser", help="如 chrome / edge / firefox；抖音必须带")
    ap.add_argument("--manifest-out", help="清单模式：样本清单.json 输出路径（建议放在 out-dir 内）")
    ap.add_argument("--platform", choices=["bilibili", "douyin"], help="清单模式必填")
    ap.add_argument("--creator", help="清单模式必填：博主名称")
    ap.add_argument("--metric", choices=["play", "like"], help="排序口径；默认 B 站 play、抖音 like")
    ap.add_argument("--force", action="store_true", help="清单模式：允许覆盖已有样本清单.json")
    args = ap.parse_args()

    urls = list(args.urls)
    if args.urls_file:
        p = Path(args.urls_file).expanduser()
        if not p.exists():
            sys.exit("找不到 URL 文件")
        urls += p.read_text(encoding="utf-8").splitlines()
    urls = [u.strip() for u in urls if u.strip() and not u.strip().startswith("#")]
    urls = list(dict.fromkeys(urls))
    if not urls:
        sys.exit("没有可下载的 URL")

    yt_dlp = shutil.which("yt-dlp")
    if not yt_dlp:
        sys.exit("未找到 yt-dlp，请先运行 check_env.py 并按提示安装")

    out_arg = Path(args.out_dir).expanduser()
    out_abs = os.path.realpath(os.path.abspath(str(out_arg)))
    manifest_mode = bool(args.manifest_out)
    metric = None
    manifest_path = None
    manifest_dir = None
    if manifest_mode:
        if not args.platform or not args.creator:
            sys.exit("清单模式需要 --platform 与 --creator")
        metric = args.metric or METRIC_PLATFORM[args.platform]
        if METRIC_PLATFORM[args.platform] != metric:
            sys.exit("口径与平台不匹配：B 站按播放量（play），抖音按点赞数（like）")
        manifest_path = Path(args.manifest_out).expanduser()
        manifest_dir = os.path.realpath(os.path.dirname(os.path.abspath(str(manifest_path))))
        if os.path.commonpath([manifest_dir, out_abs]) != manifest_dir:
            sys.exit("清单模式要求 --out-dir 位于样本清单所在目录或其子目录")
        if manifest_path.exists() and not args.force:
            sys.exit("样本清单已存在，拒绝覆盖（如需重建请加 --force）")

    Path(out_abs).mkdir(parents=True, exist_ok=True)

    results = []
    for i, url in enumerate(urls, 1):
        print(f"[{i}/{len(urls)}] {sanitize_url(url) or '<无效链接>'}", flush=True)
        cmd = [yt_dlp, "--newline", "--no-playlist",
               "-f", "bestvideo+bestaudio/best",
               "--merge-output-format", "mp4"]
        if manifest_mode:
            # 文件名带 id 防同名碰撞；after_move 才拿到本次最终输出路径。
            cmd += ["-o", str(Path(out_abs) / "%(title)s [%(id)s].%(ext)s"),
                    "--no-simulate", "--print", "after_move:filepath"]
        else:
            cmd += ["-o", str(Path(out_abs) / "%(title)s.%(ext)s")]
        if args.cookies_from_browser:
            cmd += ["--cookies-from-browser", args.cookies_from_browser]
        cmd += ["--", url]

        r = None
        file_rel = None
        reason = ""
        try:
            r = subprocess.run(cmd, capture_output=True, text=True)
            ok = r.returncode == 0
            if not ok:
                reason = failure_reason(r.returncode)
        except Exception:
            ok = False
            reason = failure_reason(None)

        if ok and manifest_mode:
            out_path = find_output_path(r.stdout, out_abs)
            if out_path is None:
                ok = False
                reason = "未获取本次输出路径（不按标题猜文件名）"
            else:
                rel = os.path.relpath(out_path, out_abs)
                parts = Path(rel).parts
                if os.path.isabs(rel) or ".." in parts:
                    ok = False
                    reason = "输出路径不在样本目录内"
                else:
                    file_rel = rel
        print(("  ✓ 完成" if ok else f"  ✗ 失败: {reason}"), flush=True)
        results.append({"url": url, "ok": ok, "reason": reason, "file": file_rel})

    ok_n = sum(1 for x in results if x["ok"])
    summary = {"total": len(results), "ok": ok_n, "failed": len(results) - ok_n,
               "out_dir": os.path.basename(out_abs) or ".",
               "failures": [{"url": sanitize_url(x["url"]), "error": x["reason"]}
                            for x in results if not x["ok"]]}

    if manifest_mode:
        metric_label = METRIC_LABELS[metric]
        videos = []
        for rank, x in enumerate(results, 1):
            item = {"rank": rank, "url": sanitize_url(x["url"]), "status": "ok" if x["ok"] else "failed"}
            if x["ok"]:
                item["file"] = x["file"]
            else:
                item["error"] = x["reason"]
            videos.append(item)
        manifest = {
            "schema": MANIFEST_SCHEMA,
            "created": datetime.now().astimezone().isoformat(timespec="seconds"),
            "platform": args.platform,
            "creator": args.creator,
            "metric": metric,
            "metric_label": metric_label,
            "ranking_note": "rank 按传入 urls 顺序，调用方须已按%s降序排列" % metric_label,
            "samples_dir": os.path.relpath(out_abs, manifest_dir),
            "total": len(videos),
            "ok": ok_n,
            "failed": len(videos) - ok_n,
            "videos": videos,
        }
        write_manifest(manifest_path, manifest)
        summary["manifest"] = manifest_path.name

    print(json.dumps(summary, ensure_ascii=False))
    return 0 if ok_n else 1


if __name__ == "__main__":
    sys.exit(main())
