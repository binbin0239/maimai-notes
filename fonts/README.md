# 自带字体

这些字体随插件一起分发，目标是**开箱就能渲染中文**（不少机器/容器没有任何系统字体）。

| 文件 | 字体族 | 大小 | 覆盖范围 |
|---|---|---|---|
| `NotoSansSC-Regular.ttf` | Noto Sans SC | 7.4 MB | CJK 基本区（U+4E00–U+9FFF）全量 + 符号区，23,011 字形 |
| `NotoSansSC-Bold.ttf` | Noto Sans SC | 2.4 MB | GB2312 + 符号区 |
| `NotoSerifSC-Regular.ttf` | Noto Serif SC | 3.3 MB | GB2312 + 符号区 |
| `NotoSansMonoCJKsc-Regular.otf` | Noto Sans Mono CJK SC | 2.9 MB | GB2312 + 符号区（**中文也是等宽**） |
| `NotoSansSymbols2-Subset.ttf` | Noto Sans Symbols 2 | 150 KB | **兜底符号**：勾叉、勾选框、三角、几何等 CJK 字体缺的字形 |

合计约 16.2 MB。

> `NotoSansSymbols2-Subset.ttf` 是 2026-12-07 加的。起因：她画「已筛掉 3 条…」时用了 `✗`，
> 而 Noto Sans CJK 里**没有勾叉族**（`✔ ✗ ✘ ✖ ✕ ☑ ☒` 全是缺字），渲染成 `.notdef` 方框。
> resvg 会**逐字回退**到 `font_files` 里别的字体，所以加这一个文件就够，不用合并进 SC。
> 它是兜底：SC 里有的字（`✓` `→` `×`）仍然走 SC，字形不变。

**符号区包含**（这几段是 2026-12-06 补的，之前漏了会渲染成豆腐块）：

| 区段 | 内容 |
|---|---|
| U+2190–21FF | 箭头 `→ ← ↑ ↓` |
| U+2200–22FF | 数学 `≤ ≥ ≠ ± × ÷` |
| U+2460–24FF / U+2776–2793 | 带圈数字字母 `① ② ③` |
| U+2500–257F | 制表符 `│ ─ ┌ ┐ └ ┘ ├ ┤` |
| U+25A0–25FF | 几何 `● ○ ■ □ ▲ △ ◆ ◇` |
| U+2600–26FF | 杂项符号 `★ ☆ ♥ ♠ ♣ ⚠` |
| U+2700–27BF | 装饰符 `✓` 等 |
| U+FE10–FE1F / U+FE30–FE4F | 竖排标点、CJK 兼容形式 |

**彩色 emoji 不在里面**（`✅ 🎉 😀` 这些在 Noto Sans CJK 源字体里就没有），
要 emoji 得另配 Noto Emoji，本插件没带 —— 工具描述里已经提示模型改用 `✓ ★ →`。

**仍会缺字的**（实测 2026-12-07）：

| 字符 | 说明 |
|---|---|
| `❌` `❎` `✅` 等彩色 emoji | emoji 区，单色字体里没有；符号字体也没带 |
| `⟶` U+27F6 | Noto Sans Symbols 2 源文件里就没有这个码点 |

其余常用符号都覆盖：`✓ ✔ ✗ ✘ ✖ ✕ ☑ ☒ ▸ ▹ ● ○ ■ □ ▲ ▼ ◀ ▶ → ← ↑ ↓ ↔ ⇒ ⇐ ★ ☆ ♥ ⚠ ① ② ③ ≤ ≥ ≠ ∞ √ Σ Δ`

## 怎么来的

三套 Noto 源文件都来自 Google 的 [noto-cjk](https://github.com/notofonts/noto-cjk)。
用 `fonttools` 做了两步处理：

1. **实例化**（仅可变字体）：`varLib.instancer` 固定到某个字重（Sans 400 / 700，Serif 400）
2. **子集化**：`subset` 只保留上表列出的字符集

效果：

| 字体 | 源 | 成品 |
|---|---|---|
| Noto Sans SC | 17 MB（VF） | 7.2 MB / 2.4 MB |
| Noto Serif SC | 24 MB（VF） | 3.3 MB |
| Noto Sans Mono CJK SC | 15.6 MB（OTF） | 2.8 MB |

去掉 Variable 数据 + 裁掉用不到的字符，把 41+ MB 压到 15 MB 出头。

## 为什么等宽选 Noto Sans Mono CJK

之前用过 DejaVu Sans Mono（0.3 MB），但它**没有中文字形**：
`font-family="monospace"` 里的中文会回退到 Noto Sans SC，
和旁边等宽的拉丁字母字重不一致，代码块看起来一半粗一半细。
换成 Noto Sans Mono CJK SC 后中英统一等宽。

## 许可证

| 字体 | 许可证 | 文件 |
|---|---|---|
| Noto Sans SC | SIL Open Font License 1.1 | `LICENSE-NotoSansSC.txt` |
| Noto Serif SC | SIL Open Font License 1.1 | `LICENSE-NotoSerifSC.txt` |
| Noto Sans Mono CJK SC | SIL Open Font License 1.1 | `LICENSE-NotoSansMonoCJKsc.txt` |
| Noto Sans Symbols 2 | SIL Open Font License 1.1 | `LICENSE-NotoSansSymbols2.txt` |

OFL 要求随字体附带许可证文本，所以放在同目录。

## 想换字体

不用改代码：把 `.ttf` / `.otf` / `.ttc` 放进 `~/maibot/data/fonts/`，
或在插件配置页「字体」分节填「额外字体目录」。**用户字体优先于这里自带的字体。**

如果放的是别的字体，记得把「默认字体族（无衬线）」「衬线字体族」「等宽字体族」三项的族名
改成新字体的族名，否则渲染器按族名找不到，文字会消失。
