# 麦麦笔记（MaiMai Notes）

给 MaiBot 加一个「把想法落成看得见的东西」的插件。**当前只有画图**；文档能力后续加。

> **English summary** — A MaiBot plugin that lets the bot draw *diagrams* (flowcharts,
> structure charts, comparison tables) by writing SVG and rendering it to PNG. It bundles
> four CJK fonts (Noto Sans SC / Serif SC / Mono CJK SC) so Chinese text renders out of the
> box even on machines with no system fonts, registers its tool as *deferred* so it only
> costs prompt tokens when searched for, and stays off in group chats by default.
> It does **not** generate illustrations — pair it with an AI image plugin for that.
> MIT licensed, derived from [spica/maibot-easysvg-creator](https://github.com/sp1ca0722/maibot-easysvg-creator).

基于 [spica 的 easysvg-creator](https://github.com/sp1ca0722/maibot-easysvg-creator)（MIT）改写，
主要解决三件事：**字体**、**工具可见性**、**和 AI 绘图插件区分开**。

版本变更见 [CHANGELOG.md](CHANGELOG.md)。

## 用来画什么，不画什么

和 AI 绘图插件（Gemini 绘图、AI 绘图等）**不是替代关系，可以一起装** —— 边界写在了工具描述里。

| 需求 | 用哪个 |
|---|---|
| 流程图、结构图、关系图、对比图、时间线 | ✅ 本插件 |
| 柱状图 / 饼图 / 统计示意 | ✅ 本插件 |
| 插画、人物画像、二次元、写实配图、照片风格 | ❌ 用 AI 绘图插件 |

本插件走 `SVG → 光栅化`，只会画**规整的几何图形 + 文字**：亚秒出图、零模型费用、结果完全可控，
但画不出插画。边界不需要在描述里写"不负责插画"——工具描述里那句
「你自己写 SVG 代码」本身就把范围限定死了，模型一看就懂。

## 画图

工具 `draw_svg`：模型写 SVG，插件渲染成 PNG 直接发到聊天里。

- 支持中文（自带字体，见下）
- 宽高比由 SVG 的 `width`/`height` 决定
- 尺寸可选，见「尺寸」一节
- 三种字体风格可切换，见「字体」一节

## 画作归档与清理

宿主的 `data/images` **只保留 14 天**（`image_file_retention_days = 14`），而且清理逻辑**不看 `images.is_locked`**。所以插件自己存一份：

```toml
[archive]
enabled = true            # 每次画好都另存一份
dir = ""                  # 留空 = 宿主分配给本插件的数据目录下 drawings/（推荐）
cleanup_enabled = true    # 默认开：按下面两条规则收敛
max_days = 30             # 超过多少天删（需开启 cleanup）
max_count = 100           # 最多留多少张，超出删最老（需开启 cleanup）
```

- `dir` 留空时用 `<实例>/data/plugins/<插件ID>/drawings`，跟着实例走、跨平台；
  想放到别处再填路径（支持 `~`）
- 文件名 `YYYYMMDD-HHMMSS-<描述摘要>.png`，中文保留
- 清理只动本插件生成的 `YYYYMMDD-HHMMSS-描述.png`，同目录别人的图片不碰
- 归档失败不影响出图，`draw_svg` 返回值里有 `saved_to`

## 群聊：默认关闭 + 白名单

```toml
[plugin]
allow_group = false     # 总开关，默认关
group_whitelist = []    # 白名单，默认空
```

两层的分工：

| 配置 | 效果 |
|---|---|
| `allow_group = false` | **总开关关**：群聊里模型完全看不到这个工具 |
| `allow_group = true` + 白名单空 | 所有群都能用 |
| `allow_group = true` + 白名单非空 | **只有列表里的群能用** |

白名单不在调用时才拒绝，而是**本轮直接把工具从工具表里摘掉**（`maisaka.planner.before_request` 钩子），
模型根本看不到；工具若已通过 `tool_search` 留在上下文里，`draw_svg` 内部还会再拦一次。

白名单依赖宿主能力 `chat.get_group_streams`（manifest 已声明）。
**如果宿主的会话查询失败**，插件无法判断这是私聊还是群聊，**不会当作私聊放行**：
白名单非空时钩子本轮先摘掉画图工具，`draw_svg` 的兜底检查也会返回
「暂时确认不了这个会话能不能画图」（不发送）——按受限处理（fail-closed）。
查询失败不写缓存，宿主恢复后下一轮自动正常。

**白名单群号填错不会有任何报错**——它只是纯字符串精确比较，填错的结果是这个群永远不匹配、不能画图。
所以启动时会核对一遍：把**对不上当前活跃群聊的群号**打一条 warning，并列出当前活跃群聊的
「群号（群名）」供对照（日志里搜「群白名单」）。注意：`get_group_streams` 只含活跃会话，
重启后群还没加载时可能暂时对不上，日志会注明「当前活跃群聊会话 0 个」。

改这两项保存后会自动重载一次，约 2 秒生效，不用重启。

## 尺寸

```toml
[render]
default_pixel = 1280   # 没指定时用这个（长边像素）
min_pixel     = 320    # 下限
max_pixel     = 2560   # 上限
```

工具参数 `size`（可选，整数）用来指定长边像素。优先级：**显式指定 > 默认值**，
并夹在 `[min_pixel, max_pixel]` 之间——越界不报错，静默夹取。

| 场景 | 建议 |
|---|---|
| 不传 | 用 `default_pixel` |
| 节点多的流程图、对比表、带标注示意图 | 调大 1600~2560 |
| 图标、轻量示意 | 调小 480~800 |

## 字体：随插件自带，开箱可用

多数服务器/容器里**没有任何系统字体**，而 SVG 渲染器在 `font-family` 缺失时需要默认字体族，
缺了就整段丢字——图形正常、文字全空。所以本插件自带了字体：

| 文件 | 字体族 | 大小 | 字形数 |
|---|---|---|---|
| `NotoSansSC-Regular.ttf` | Noto Sans SC | 7.41 MiB | 23,011（含 CJK 基本区全量与常用符号） |
| `NotoSansSC-Bold.ttf` | Noto Sans SC（粗体） | 2.41 MiB | 8,799 |
| `NotoSerifSC-Regular.ttf` | Noto Serif SC | 3.33 MiB | 8,797 |
| `NotoSansMonoCJKsc-Regular.otf` | Noto Sans Mono CJK SC | 2.85 MiB | 14,601，**中文等宽** |
| `NotoSansSymbols2-Subset.ttf` | Noto Sans Symbols 2 | 150 KiB | 638（**兜底符号**：勾叉、勾选框、三角等） |

源字体用 `fonttools` 实例化 + 子集化，41+ MB 压到 **16.2 MiB**。许可证在 `fonts/LICENSE-*.txt`（SIL OFL 1.1）。

**为什么多带一个符号字体**：Noto Sans CJK 里**没有勾叉族**（`✔ ✗ ✘ ✖ ✕ ☑ ☒`），
画"已筛掉"这类内容时模型自然写 `✗`，就会渲染成 `.notdef` 方框。
resvg 会**逐字回退**到 `font_files` 里的其它字体，所以补一个 150 KiB 的符号子集就够，
CJK 字体本身不用重做。SC 里已有的字（`✓ → ×`）仍然走 SC，字形不变。

实测覆盖（2026-12-07）：

| 结果 | 字符 |
|---|---|
| ✅ 正常 | `✓ ✔ ✗ ✘ ✖ ✕ × ☑ ☒ ▸ ▹ ◀ ▶ → ← ↔ ⇒ ● ○ ◆ ◇ ■ □ ▲ ▼ ★ ☆ ※ ① ⚠ √ ≥ ≤ ≠ ∞` |
| ❌ 仍缺字 | `❌ ❎`（彩色 emoji 区）`⟶`（符号字体源文件里没有这个码点） |

**SVG 里三种风格直接用**：

| SVG 写法 | 效果 |
|---|---|
| 不写 / `font-family="sans-serif"` | 黑体 |
| `font-family="serif"` | 宋体 |
| `font-family="monospace"` | 中文等宽 |
| `font-weight="bold"` | 粗体 |

查找优先级（**先找到的优先**）：`[font] extra_dirs` → 插件数据目录下的 `fonts/` →
`~/maibot/data/fonts` → **插件自带 `fonts/`** → `~/.local/share/fonts`、`~/.fonts`、系统字体目录。
用户自己放的字体优先于自带字体。

## 工具可见性：按需检索

`draw_svg` 声明为 `visibility="deferred"`，**不常驻工具列表**，需要时由 `tool_search`
按名称/关键词把它加载成可调用。这样不画图的轮次不占 prompt token。

需要注意：deferred 工具的**完整描述仍然每轮注入** `<system-reminder>` 目录，
所以描述长度就是每轮固定开销——**写短是唯一有效的省 token 手段**。
也正因为描述每轮都在模型眼前，**不需要往描述里堆关键词**，"搜不到"这个担心是不成立的。

## 安装

```bash
# 依赖
pip install "resvg-py>=0.4.0"

# 放进插件目录（目录名随意，以 manifest 的 id 为准）
cp -r maimai-notes <MaiBot 实例>/plugins/github_binbin0239_maimai-notes

# 重启或在插件管理页启用
```

字体已随插件分发，**不需要额外准备**。

需要 MaiBot `>= 1.4.0`、SDK `>= 2.19.0`、**Python 3.12+**——这一条跟着宿主走：
MaiBot 1.4.9 自己就要求 `Requires-Python >=3.12`，本插件也用 `tomllib`（3.11 起进标准库）。
`resvg-py` 提供 abi3 wheel，Windows / macOS / Linux（含 arm64）都装了 GNU 预编译包，不用装 Rust。

改 `plugin.py` 会触发热重载；改 `_manifest.json` 不会——需要重启。

## 配置项一览

配置页各字段都有中文名称与说明（`json_schema_extra` 的 `label` / `hint`）。

| 分节 | 字段 |
|---|---|
| 插件信息 | 启用插件 / 配置版本（只读）/ 允许在群聊里画图 / 群聊白名单 |
| 渲染 | 默认长边像素 / 最小长边像素 / 最大长边像素 / 填充背景色 / 背景色 |
| 画作归档 | 保存画作 / 归档目录 / 自动清理旧画 / 保留天数 / 最多保留张数 |
| 字体 | 额外字体目录 / 默认字体族（无衬线）/ 衬线字体族 / 等宽字体族 |

## 配置

```toml
[plugin]
enabled = true
config_version = "0.7.2"
allow_group = false
group_whitelist = []

[render]
default_pixel = 1280
min_pixel = 320
max_pixel = 2560
background_enabled = true
background_color = "#ffffff"

[archive]
enabled = true
dir = ""
cleanup_enabled = true
max_days = 30
max_count = 100

[font]
extra_dirs = []
family = "Noto Sans SC"
serif_family = "Noto Serif SC"
monospace_family = "Noto Sans Mono CJK SC"
```

## 后续

计划加文档能力：把内容存成 Markdown 落在 `data/notes/`，提供「列 / 读 / 追加」工具，同样走 deferred。
群聊白名单会一并覆盖文档类工具（`_GROUP_GATED_TOOLS` 加个名字即可）。

## 许可

MIT。原始实现版权归 [spica](https://github.com/sp1ca0722)，本仓库是其派生作品，保留原许可与署名。
内置字体各自适用 SIL OFL 1.1，详见 `fonts/LICENSE-*.txt`。
