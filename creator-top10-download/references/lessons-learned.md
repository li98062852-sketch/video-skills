# 经验库（Lessons Learned）

> 执行本 Skill 时遇到的异常与有效解法，append-only。格式：现象 → 根因 → 解决 → 状态（solved/open）。

## 2026-12-17 · bilibili · 空间接口返回 -352 风控校验失败
- 现象: 空间接口返回 -352 风控校验失败
- 根因: 请求未携带 buvid3 设备 Cookie
- 解决: 请求 /x/frontend/finger/spi 取 b_3/b_4，带 Cookie: buvid3=...; buvid4=... 重试；bili_top10.py 已内置自动获取并重试一次
- 状态: solved
