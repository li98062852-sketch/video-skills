# A · 黑底大字快剪型（a-black-boldcut）

> 初始定义 2026-12-11（原风格库只存名字，本文件为首次锁定；如与你的预期不符，直接修订本文件即可）

## 定位

- 画面特征：纯黑底 + 超大字白文案 + 单一高饱和强调色，快节奏硬切，字即画面。
- 适合选题：观点输出、节奏感强的清单式内容、短视频向快科普。

## 色板 TOKENS

```json
{
  "page": "#000000",
  "surface": "#111111",
  "field": "#1a1a1a",
  "text": "#ffffff",
  "muted": "#888888",
  "accent": "#FF3B30",
  "border": "#333333"
}
```

语义：page=纯黑底，surface=微亮卡/条块，field=高亮条底，text=白字，muted=次级灰，accent=强调红（唯一强调色），border=描边。

## 字体

```ts
export const SERIF = '"Noto Serif SC", "Songti SC", serif'
export const SANS = '"Noto Sans SC", "PingFang SC", "Microsoft YaHei", sans-serif'
export const MONO = '"JetBrains Mono", monospace'
```

全程 SANS 加粗（大字快剪不用衬线做标题），数字可用 MONO 制造节奏对比。

## 材质与纹理

- 无纹理、无渐变底：黑底必须干净，靠字号与切镜制造张力。
- 强调色只做：关键词染红、下划线、闪烁标记。不做大面积色块（红底白字条块除外，单镜 ≤ 1 处）。

## 排版与卡型规格

- 大字卡 **16–20% 画高**（全库最大），一行 ≤ 8 字，超长拆镜。
- 切镜频率全库最高：平均单镜 ≤ 3 秒，关键词镜头可 0.5–1 秒快闪。
- 字幕带与主文案合一，不另设底部字幕带。

## theme.ts 生成片段

```ts
export const THEME_NAME = 'a-black-boldcut'
export const PAPER = '#000000'
export const SURFACE = '#111111'
export const FIELD = '#1a1a1a'
export const INK = '#ffffff'
export const DUST = '#888888'
export const STAMP = '#FF3B30'
export const BORDER = '#333333'
```
