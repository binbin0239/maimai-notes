# 麦麦笔记（MaiMai Notes）

给 MaiBot 加一个「把想法落成看得见的东西」的插件。**当前只有画图**；文档能力后续加。

> **English summary** — A MaiBot plugin that lets the bot draw. The language model writes
> SVG, the plugin renders it to PNG and sends it to the chat. Unlike the upstream
> implementation, it ships with explicit font handling (most containers have no system
> fonts, which silently drops all `<text>`) and registers its tool as *deferred* so it
> only occupies prompt tokens when actually searched for. MIT licensed, derived from
> [spica/maibot-easysvg-creator](https://github.com/sp1ca0722/maibot-easysvg-creator).

基于 [spica 的 easysvg-creator](https://github.com/sp1ca0722/maibot-easysvg-creator)（MIT）改写，
主要解决两件事：**字体**和**工具可见性**。

版本变更见 [CHANGELOG.md](CHANGELOG.md)。

## 画图

工具 `draw_svg`：你写 SVG，插件渲染成 PNG 直接发到聊天里。

- 支持中文标注（字体方案见下）
- 宽高比由 SVG 的 `width`/`height` 决定
- 尺寸可选，见下一节

## 画作归档与清理

宿主的 `data/images` **只保留 14 天**（`image_file_retention_days = 14`），而且清理逻辑**不看 `images.is_locked`**。所以插件自己存一份：

```toml
[archive]
enabled = true            # 每次画好都另存一份
dir = "~/maibot/data/maimai-notes/drawings"
cleanup_enabled = false   # 默认关：只增不减
max_days = 30             # 超过多少天删（需开启 cleanup）
max_count = 100           # 最多留多少张，超出删最老（需开启 cleanup）
```

- 文件名 `YYYYMMDD-HHMMSS-<描述摘要>.png`，中文保留
- 清理只处理 `*.png`，同目录其它文件不动
- 归档失败不影响出图，`draw_svg` 返回值里有 `saved_to`

## 群聊默认关闭

```toml
[plugin]
allow_group = false   # 默认关
```

关闭时工具声明 `chat_scope="private"`，**群聊里模型完全看不到这个工具**（不是调用后拒绝，是压根不出现）。

实现要点：宿主的 `chat_scope` 是静态装饰器参数，但插件重载时模块会重新导入，所以改为**导入期读一次 `config.toml`** 再决定。而宿主更新配置时只调 `on_config_update`、不重新导入模块。所以插件在发现生效值与期望值不一致时，**自己调 `ctx.component.reload_plugin()` 重载一次**（延时 1.5s），重载后导入期重新读配置即可切换 —— **保存即生效，不用重启**，实测约 2 秒。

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

## 字体（重要）

多数服务器/容器里没有可用字体，而 SVG 渲染器在 `font-family` 缺失时需要**默认字体族**，
缺了就整段丢字——图形正常、文字全空。

插件会扫描这些目录，把找到的字体**全部**交给渲染器，同时把
`font_family` / `sans_serif_family` / `serif_family` / `monospace_family`
都设成 `[font] family`：

```
[font] extra_dirs 里的
~/maibot/data/fonts
~/.local/share/fonts
~/.fonts
/usr/local/share/fonts
/usr/share/fonts
```

**两个都不能省。** 同一段含中文的 SVG 实测：

| 传参 | 结果 |
|---|---|
| 都不传 | 文字全丢，只剩图形 |
| 只传 `font_files` | 文字仍然丢 |
| 只传 `font_family` | 只有第一段文字出现 |
| `font_files` + 四个 family | 全部正常，`font-family="sans-serif"` 也能渲染 |

推荐放一个 [Noto Sans CJK](https://github.com/notofonts/noto-cjk) 到 `~/maibot/data/fonts/`。

## 工具可见性：按需检索

`draw_svg` 声明为 `visibility="deferred"`，**不常驻工具列表**，需要时由 `tool_search`
按名称/关键词捞出来。这样不画图的轮次不占 prompt token。

`tool_search` 是**名称 + 描述的子串打分**，不是语义检索。所以工具描述里保留了这些中文关键词：

> 画、草图、示意图、流程图、简笔画、图标、插画

**改描述时别删这些词**，删了就搜不到。

## 安装

```bash
# 依赖
pip install "resvg-py>=0.4.0"

# 放进插件目录
cp -r maimai-notes <MaiBot 实例>/plugins/local_maimai-notes

# 字体（没有系统字体时必需）
mkdir -p ~/maibot/data/fonts
# 把 .otf/.ttf/.ttc 丢进去

# 重启或等热加载
```

需要 MaiBot `>= 1.4.0`、SDK `>= 2.19.0`、Python 3.10+（`resvg-py` 提供 abi3 wheel）。

改 `plugin.py` 会触发热重载；改 `_manifest.json` 不会——需要重启。

## 配置项一览

配置页各字段都有中文名称与说明（`json_schema_extra` 的 `label` / `hint`）。

| 分节 | 字段 |
|---|---|
| 插件信息 | 启用插件 / 配置版本（只读）/ 允许在群聊里画图 |
| 渲染 | 默认长边像素 / 最小长边像素 / 最大长边像素 / 填充背景色 / 背景色 |
| 画作归档 | 保存画作 / 归档目录 / 自动清理旧画 / 保留天数 / 最多保留张数 |
| 字体 | 额外字体目录 / 默认字体族 |

## 配置

```toml
[plugin]
enabled = true
config_version = "0.2.0"

[render]
default_pixel = 1280
min_pixel = 320
max_pixel = 2560
background_enabled = true
background_color = "#ffffff"

[font]
extra_dirs = []
family = "Noto Sans CJK SC"
```

## 后续

计划加文档能力：把内容存成 Markdown 落在 `data/notes/`，提供「列 / 读 / 追加」工具，同样走 deferred。

## 许可

MIT。原始实现版权归 [spica](https://github.com/sp1ca0722)，本仓库是其派生作品，保留原许可与署名。
