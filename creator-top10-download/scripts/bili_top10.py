#!/usr/bin/env python3
"""按博主名称检索 B 站播放量最高的视频。

用法:
  bili_top10.py "罗翔说刑法"                  # 人类可读列表
  bili_top10.py "罗翔说刑法" --json           # JSON: {creator, videos}
  bili_top10.py "罗翔说刑法" --urls-only      # 每行一个视频 URL
  bili_top10.py --list-users "罗翔"           # 只列候选博主
  bili_top10.py --mid 517327498               # 跳过搜索，直接指定 UP 主 mid
"""
import argparse
import hashlib
import json
import re
import sys
import time
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

# B 站 WBI 签名用的 mixinKey 重排表
TAB = [46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43, 5, 49,
       33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13, 37, 48, 7, 16, 24, 55, 40,
       61, 26, 17, 0, 1, 60, 51, 30, 4, 22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11,
       36, 20, 34, 44, 52]


_BUVID = {}


def buvid_cookie(force=False):
    """B 站空间接口需要 buvid3 设备标识，否则会返回 -352 风控。"""
    if _BUVID and not force:
        return _BUVID["cookie"]
    spi = http_json("https://api.bilibili.com/x/frontend/finger/spi")
    data = spi.get("data") or {}
    _BUVID["cookie"] = f"buvid3={data.get('b_3', '')}; buvid4={data.get('b_4', '')}"
    return _BUVID["cookie"]


def http_json(url, referer="https://www.bilibili.com/", cookie=None):
    headers = {"User-Agent": UA, "Referer": referer, "Origin": "https://www.bilibili.com"}
    if cookie:
        headers["Cookie"] = cookie
    req = urllib.request.Request(url, headers=headers)
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # 网络抖动重试
            last = e
            time.sleep(1.5)
    raise RuntimeError(f"请求失败: {last}")


def clean(text):
    return re.sub(r"<[^>]+>", "", text or "").strip()


def search_users(keyword):
    q = urllib.parse.urlencode({"search_type": "bili_user", "keyword": keyword})
    d = http_json("https://api.bilibili.com/x/web-interface/search/type?" + q,
                  referer="https://search.bilibili.com/", cookie=buvid_cookie())
    if d.get("code") != 0:
        raise RuntimeError(f"用户搜索失败: {d.get('message')}")
    users = (d.get("data") or {}).get("result") or []
    out = []
    for u in users:
        out.append({
            "mid": u.get("mid"),
            "name": clean(u.get("uname")),
            "fans": u.get("fans"),
            "sign": clean(u.get("usign")),
        })
    return out


def pick_user(keyword, users):
    """同名优先精确匹配，其次粉丝数最高。"""
    for u in users:
        if u["name"].lower() == keyword.lower():
            return u
    return max(users, key=lambda u: u.get("fans") or 0)


def wbi_mixin():
    nav = http_json("https://api.bilibili.com/x/web-interface/nav", cookie=buvid_cookie())
    wbi = (nav.get("data") or {}).get("wbi_img") or {}
    img_key = wbi.get("img_url", "").rsplit("/", 1)[-1].split(".")[0]
    sub_key = wbi.get("sub_url", "").rsplit("/", 1)[-1].split(".")[0]
    orig = img_key + sub_key
    return "".join(orig[i] for i in TAB)[:32]


def wbi_sign(params, mixin):
    p = dict(params)
    p["wts"] = int(time.time())
    p = {k: "".join(c for c in str(v) if c not in "!'()*") for k, v in p.items()}
    q = urllib.parse.urlencode(sorted(p.items()))
    p["w_rid"] = hashlib.md5((q + mixin).encode()).hexdigest()
    return urllib.parse.urlencode(sorted(p.items()))


def top_videos(mid, limit):
    mixin = wbi_mixin()
    referer = f"https://space.bilibili.com/{mid}/video"
    items, page = [], 1
    while len(items) < limit and page <= 5:
        q = wbi_sign({
            "mid": mid, "pn": page, "ps": 50, "order": "click",
            "platform": "web", "web_location": 1550101,
        }, mixin)
        d = http_json("https://api.bilibili.com/x/space/wbi/arc/search?" + q,
                      referer=referer, cookie=buvid_cookie())
        if d.get("code") == -352:  # 风控：刷新设备标识重试一次
            d = http_json("https://api.bilibili.com/x/space/wbi/arc/search?" + q,
                          referer=referer, cookie=buvid_cookie(force=True))
        if d.get("code") != 0:
            raise RuntimeError(f"获取视频列表失败: {d.get('message')} (code={d.get('code')})")
        vlist = (((d.get("data") or {}).get("list") or {}).get("vlist")) or []
        if not vlist:
            break
        items.extend(vlist)
        page += 1
    items.sort(key=lambda v: v.get("play") or 0, reverse=True)
    return items[:limit]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("keyword", nargs="?", help="博主名称")
    ap.add_argument("--mid", type=int, help="直接指定 UP 主 mid")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--urls-only", action="store_true")
    ap.add_argument("--list-users", action="store_true", help="只列出候选博主")
    args = ap.parse_args()

    if args.list_users:
        if not args.keyword:
            sys.exit("缺少博主名称")
        print(json.dumps(search_users(args.keyword), ensure_ascii=False, indent=2))
        return

    if args.mid:
        creator = {"mid": args.mid, "name": "", "fans": None}
    else:
        if not args.keyword:
            sys.exit("缺少博主名称")
        users = search_users(args.keyword)
        if not users:
            sys.exit(f"没搜到博主: {args.keyword}")
        creator = pick_user(args.keyword, users)

    vids = top_videos(creator["mid"], args.top)
    if vids and not creator["name"]:
        creator["name"] = vids[0].get("author", "")

    videos = [{
        "rank": i + 1,
        "title": clean(v.get("title")),
        "bvid": v.get("bvid"),
        "url": f"https://www.bilibili.com/video/{v.get('bvid')}",
        "play": v.get("play") or 0,
        "duration": v.get("length"),
    } for i, v in enumerate(vids)]

    if args.urls_only:
        print("\n".join(x["url"] for x in videos))
        return
    if args.json:
        print(json.dumps({"creator": creator, "videos": videos}, ensure_ascii=False, indent=2))
        return

    print(f"博主: {creator['name']} (mid={creator['mid']}, 粉丝 {creator.get('fans')})")
    print(f"播放量前 {len(videos)} 条:")
    for x in videos:
        print(f"{x['rank']:>2}. {x['title']}  | 播放 {x['play']:,}  | {x['url']}")


if __name__ == "__main__":
    main()
