# 更新记录

## 0.2.0 — 2026-12-06

### 尺寸可配

- `[render]` 由单值 `max_pixel` 改成三档：`default_pixel`（默认长边）/ `min_pixel`（下限）/ `max_pixel`（上限）
- 默认长边 **800 → 1280**：800 对流程图、带中文标注的示意图太小，字看不清
- 工具新增可选参数 `size`（目标长边像素）
  - 优先级：模型显式指定 > 默认值
  - 越界**静默夹取**，不报错
  - 宽高比仍由 SVG 的 `width`/`height` 决定
- 工具描述补充「画多大」的使用建议（什么时候调大、什么时候调小）

### 其它

- 返回值与回复文本带上实际渲染像素（`pixel`），方便排查
- 配置版本 `0.1.0` → `0.2.0`

### ⚠️ 升级注意

旧配置里的 `max_pixel = 800` 在新版是**上限**语义，会把所有图压到 800。
升级时**删掉旧 `config.toml`** 让它重建，否则默认尺寸等于没生效。

## 0.1.0 — 2026-12-06

首个版本，从 [spica 的 easysvg-creator](https://github.com/sp1ca0722/maibot-easysvg-creator)（MIT）派生改写。

### 画图

- 工具 `draw_svg`：写 SVG → 渲染 PNG → 直接发到聊天
- 支持中文标注

### 字体处理内建

原版没有向渲染器传字体参数。在没有系统字体的机器上，SVG 未写 `font-family` 时
会解析不到默认字体族，**文字整段丢失**（形状正常、文字全空）。

本版扫描字体目录，把 `font_files` 与 `font_family` / `sans_serif_family` /
`serif_family` / `monospace_family` 一起传给渲染器，并新增 `[font]` 配置段
（`extra_dirs` / `family`）；配置热更新时清字体缓存。

### 工具按需检索

工具声明 `visibility="deferred"`，**不常驻工具列表**，需要时由 `tool_search` 捞出来。
原版是 `core_tool=True`，每轮都占 prompt token。

> `tool_search` 是名称 + 描述的子串打分，所以描述里保留了「画、草图、示意图、流程图、
> 简笔画、图标、插画」这些关键词——改描述别删。
