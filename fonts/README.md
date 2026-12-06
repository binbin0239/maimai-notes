# 自带字体

这些字体随插件一起分发，目标是**开箱就能渲染中文**（不少机器/容器没有任何系统字体）。

| 文件 | 字体族 | 大小 | 覆盖范围 |
|---|---|---|---|
| `NotoSansSC-Regular.ttf` | Noto Sans SC | 7.2 MB | CJK 基本区（U+4E00–U+9FFF）全量 + ASCII + 常用标点，21,844 字形 |
| `NotoSansSC-Bold.ttf` | Noto Sans SC | 2.4 MB | GB2312 + 常用标点 |
| `NotoSerifSC-Regular.ttf` | Noto Serif SC | 3.3 MB | GB2312 + 常用标点 |
| `NotoSansMonoCJKsc-Regular.otf` | Noto Sans Mono CJK SC | 2.8 MB | GB2312 + ASCII + 制表符（**中文也是等宽**） |

合计约 15.6 MB。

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

三者同属 noto-cjk 仓库、同一份 OFL。OFL 要求随字体附带许可证文本，所以放在同目录。

## 想换字体

不用改代码：把 `.ttf` / `.otf` / `.ttc` 放进 `~/maibot/data/fonts/`，
或在插件配置页「字体」分节填「额外字体目录」。**用户字体优先于这里自带的字体。**

如果放的是别的字体，记得把「默认字体族（无衬线）」「衬线字体族」「等宽字体族」三项的族名
改成新字体的族名，否则渲染器按族名找不到，文字会消失。
