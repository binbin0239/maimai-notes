# 自带字体

这些字体随插件一起分发，目标是**开箱就能渲染中文**（不少机器/容器没有任何系统字体）。

| 文件 | 字体族 | 大小 | 覆盖范围 |
|---|---|---|---|
| `NotoSansSC-Regular.ttf` | Noto Sans SC | 7.2 MB | CJK 基本区（U+4E00–U+9FFF）全量 + ASCII + 常用标点，21,844 字形 |
| `NotoSansSC-Bold.ttf` | Noto Sans SC | 2.4 MB | GB2312 + 常用标点 |
| `NotoSerifSC-Regular.ttf` | Noto Serif SC | 3.3 MB | GB2312 + 常用标点 |
| `DejaVuSansMono.ttf` | DejaVu Sans Mono | 0.3 MB | 拉丁 / 数字（无中文，中文会回退到 Noto Sans SC） |

## 怎么来的

两套 Noto 源文件是 Google 的**可变字体**（Noto Sans SC VF / Noto Serif SC VF）。
用 `fonttools` 做了两步处理：

1. `varLib.instancer` 实例化到固定字重（Sans 400 / 700，Serif 400）
2. `subset` 子集化到上表列出的字符集

这样能把 17 MB / 24 MB 的源文件压到 2~7 MB，并且去掉不需要的 Variable 数据。

## 许可证

| 字体 | 许可证 | 文件 |
|---|---|---|
| Noto Sans SC | SIL Open Font License 1.1 | `LICENSE-NotoSansSC.txt` |
| Noto Serif SC | SIL Open Font License 1.1 | `LICENSE-NotoSerifSC.txt` |
| DejaVu Sans Mono | Bitstream Vera + DejaVu（宽松） | `LICENSE-DejaVuSansMono.txt` |

三者都允许随软件一起分发。OFL 要求随字体附带许可证文本，所以放在同目录。

## 想换字体

不用改代码：把 `.ttf` / `.otf` / `.ttc` 放进 `~/maibot/data/fonts/`，
或在插件配置页「字体」分节填「额外字体目录」。**用户字体优先于这里自带的字体。**

如果放的是别的字体，记得把「默认字体族（无衬线）」等三项的族名改成新字体的族名，
否则渲染器按族名找不到，文字会消失。
