#!/usr/bin/env python3
"""把一次任务失败/中断的复盘追加到 references/lessons-learned.md（append-only）。

用法:
  record_lesson.py --category bilibili --symptom "空间接口返回 -352 风控校验失败" \
    --cause "请求未携带 buvid3 设备 Cookie" \
    --fix "先请求 /x/frontend/finger/spi 取 b_3/b_4，带 Cookie 重试" --status solved
"""
import argparse
import datetime
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LESSONS_FILE = ROOT / "references" / "lessons-learned.md"

HEADER = (
    "# 经验库（Lessons Learned）\n\n"
    "> 执行本 Skill 时遇到的异常与有效解法，append-only。"
    "格式：现象 → 根因 → 解决 → 状态（solved/open）。\n"
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--category", required=True,
                    choices=["bilibili", "douyin", "env", "download", "other"])
    ap.add_argument("--symptom", required=True, help="现象，一句话")
    ap.add_argument("--cause", default="", help="根因（不确定可留空或写疑似）")
    ap.add_argument("--fix", default="", help="实际生效的解决方法")
    ap.add_argument("--status", default="solved", choices=["solved", "open"])
    args = ap.parse_args()

    LESSONS_FILE.parent.mkdir(parents=True, exist_ok=True)
    text = LESSONS_FILE.read_text(encoding="utf-8") if LESSONS_FILE.exists() else HEADER

    symptom = args.symptom.strip()
    if symptom and symptom in text:
        print(f"已存在相同现象的记录，跳过：{symptom}")
        return 0

    today = datetime.date.today().isoformat()
    entry = (
        f"\n## {today} · {args.category} · {symptom}\n"
        f"- 现象: {symptom}\n"
        f"- 根因: {args.cause.strip() or '（待确认）'}\n"
        f"- 解决: {args.fix.strip() or '（待补充）'}\n"
        f"- 状态: {args.status}\n"
    )
    LESSONS_FILE.write_text(text.rstrip() + "\n" + entry, encoding="utf-8")
    print(f"已追加到 {LESSONS_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
