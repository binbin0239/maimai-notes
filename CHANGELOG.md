# 更新记录

## 未发布（随下一个版本）

### 工具描述里的数值改为跟随配置

`size` 参数的说明原来写死「如 1600~2048」，但 `max_pixel` 是可调的，改过配置就成了错的信息。

现在改成**导入期读 `config.toml` 的实际值**生成：

```
目标长边像素（可选）。不传用默认 1280；内容多、字多、要看细节时调大（上限 2560），
小图标或轻量示意可以调小（下限 320）。超出范围会被夹到边界值。
```

`on_config_update` 发现像素配置变了会**自动重载插件**刷新说明（和 `chat_scope` 同一套机制）。
实测把 `max_pixel` 改 3072：日志「像素 (1280, 320, 2560)→(1280, 320, 3072)，正在自动重载插件…」，
重载后说明变成「上限 3072」；改回 2560 又变回来。

### 符号说明与参数文案

- 工具描述补一句：「符号用 ✓ ★ → ● ⚠ 这类（能渲染）；✅ 🎉 😀 这类彩色 emoji 渲染不出来，别用。」
- `description` 参数说明补充它**会用作归档文件名**
- 组合后总长 403 字符（原来 354）

### 归档清理改为默认开启

`[archive] cleanup_enabled` 默认值 `false` → **`true`**。

理由：默认关着时归档只增不减，普通用户不会主动去管，一年下来白白占几十 MB。
默认开启后按 `max_days = 30` / `max_count = 100` 自动收敛，想全留的再手动关。

> 只影响**新建**的配置；已有 `config.toml` 里的值保持不变。

### 字体族名写错时给出警告

字体族名和实际字体对不上时，渲染器**不会报错**，只是画不出文字（图形正常、文字全空）。
用户对着空白图很难知道是配置错了。现在插件在 `on_load` 和配置更新时检查一次：
如果配置的族名不在自带字体里、且没有额外的用户字体，就打 warning 并列出可用族名。

有用户自带字体时跳过判断（族名无法预判，避免误报）。

## 0.6.3 — 2026-12-06

### 工具描述写清边界，避免和 AI 绘图插件抢活

上架后可能和 AI 绘图插件（Gemini 绘图、AI 绘图等）一起装。为避免模型选错工具，
把「不画什么」明确写进工具描述：

> 用 SVG 画「说明性」的图：流程图、结构图、关系图、对比图、时间线、简单示意图、柱状/饼图。
> **不负责插画、人物画像、二次元/写实配图、照片风格图 —— 那类需求要用 AI 绘图插件，**
> 本工具只会画规整的几何图形。

`brief_description` 也改成「画示意图：……不画插画。」

代价：描述从 205 字符涨到 **354 字符**（deferred 目录每轮多约 150 字符）。
权衡后认为值得 —— 选错工具会让用户等几十秒、花一笔生图费，还拿到完全不想要的图。

manifest 的 `description`（市场列表展示用）同步加上「不画插画或写实配图」。

## 0.6.2 — 2026-12-06

### 随插件自带字体，开箱能画中文

插件目录新增 `fonts/`，四款字体随插件安装，**不再需要手动往机器里放字体**：

| 文件 | 字体族 | 大小 | 覆盖 |
|---|---|---|---|
| `NotoSansSC-Regular.ttf` | Noto Sans SC | 7.16 MB | CJK 基本区全量（21,844 字形） |
| `NotoSansSC-Bold.ttf` | Noto Sans SC（粗体） | 2.35 MB | GB2312 |
| `NotoSerifSC-Regular.ttf` | Noto Serif SC | 3.28 MB | GB2312 |
| `NotoSansMonoCJKsc-Regular.otf` | Noto Sans Mono CJK SC | 2.82 MB | GB2312 + 制表符，**中文等宽** |

三套 Noto 都是从**源字体**实例化到固定字重 + 子集化的结果（`fonttools`），
41+ MB 的源文件压到 15.6 MB。许可证随字体放在 `fonts/LICENSE-*.txt`（SIL OFL 1.1）。

> 等宽最初用的是 DejaVu Sans Mono（0.3 MB），但它没有中文字形，
> `monospace` 里的中文会回退到黑体、字重和拉丁字母不一致。改用 Noto Sans Mono CJK SC。

### 三种字体风格可选

字体族配置拆成三项，SVG 里直接用通用族名就能换风格：

| SVG 写法 | 用到的字体 |
|---|---|
| 不写 / `font-family="sans-serif"` | Noto Sans SC（黑体） |
| `font-family="serif"` | Noto Serif SC（宋体） |
| `font-family="monospace"` | Noto Sans Mono CJK SC（中文等宽） |
| `font-weight="bold"` | Noto Sans SC Bold |

字体查找优先级：`extra_dirs` → `~/maibot/data/fonts` → **插件自带 `fonts/`** → 系统字体目录。
用户自己放的字体优先于自带字体。

### 升级注意

`[font] family` 的默认值从 `Noto Sans CJK SC` 改成 **`Noto Sans SC`**（自带字体的族名）。
老配置若仍指向 `Noto Sans CJK SC`，需要改过来，否则默认字体找不到、文字会消失。

## 0.6.1 — 2026-12-06

### 群聊白名单

新增 `[plugin] group_whitelist`（默认空数组）。语义分两层：

| 配置 | 效果 |
|---|---|
| `allow_group = false` | **总开关关**：群聊里完全看不到这个工具 |
| `allow_group = true` + `group_whitelist = []` | 所有群都能用 |
| `allow_group = true` + 白名单非空 | **只有白名单里的群能用** |

实现方式：
- `chat_scope` 仍由 `allow_group` 决定（`all` / `private`）
- 白名单靠 `maisaka.planner.before_request` 钩子：不在白名单的群，本轮直接把画图工具
  从 `tool_definitions` 里摘掉，模型根本看不到
- 兜底：工具万一已经通过 `tool_search` 留在上下文里，`draw_svg` 里再拦一次并返回错误
- 会话→群号解析走 `ctx.chat.get_group_streams()`，结果缓存 5 分钟

`_GROUP_GATED_TOOLS` 集合目前只有 `draw_svg`；将来加文档类工具时把名字加进去，
就自动沿用同一套群聊白名单。

### 修复：发图后说「又画？」

`draw_svg` 成功发图后记一个 `会话 -> 时刻` 标记，在 `maisaka.replyer.before_request`
钩子里往 `extra_prompt` 追加「本轮已发图，那张图就是对这句话的回答，不要说『又画』」
（标记用完即清，180 秒 TTL）。

宿主的 Replyer 是独立一次模型调用，历史里已有刚发的图、用户消息又被标成「现在引起你注意」，
模型会读成「图是之前给的 → 他现在又要一张」。参考 `ilworkcn_maiweave` 的做法
（它在 `planner.after_response` 里更激进：发图后直接删掉 `reply` 调用）。

## 0.6.0（市场提交版） — 2026-12-06

### 插件 ID 改为市场规范格式

- `id`：`local.maimai-notes` → **`github.binbin0239.maimai-notes`**
  （插件中心要求 `github.username.plugin-name` 形式，避免与其他人的 `local.*` 撞车）
- 配置补 `i18n.supported_locales: ["zh-CN"]`（manifest v2 必需字段的完整形式）
- 好友机部署目录同步改名为 `github_binbin0239_maimai-notes`，配置一并迁移，重载后正常
- `plugin.py` 里自热重载用的 `_PLUGIN_ID` 常量同步更新

### 已发布 Release

`v0.6.0`：<https://github.com/binbin0239/maimai-notes/releases/tag/v0.6.0>
（插件中心要求提交前至少有一个已发布 Release）

## 0.6.0 — 2026-12-06

### 配置页中文化

之前配置页的字段标题显示的是**原始字段名**（`allow_group`、`max_pixel`…），也没有帮助文字。

原因：WebUI 的标题取自 `json_schema_extra["label"]`，说明取自 `json_schema_extra["hint"]`；
只写 pydantic 的 `description` 不会显示出来（它只作为 `description` 字段传给前端）。

现在按 `setting(label, **kwargs)` 辅助函数统一声明，`description` 自动同步为 `hint`：

| 分节 | 字段标签 |
|---|---|
| 插件信息 | 启用插件 / 配置版本 / 允许在群聊里画图 |
| 渲染 | 默认长边像素 / 最小长边像素 / 最大长边像素 / 填充背景色 / 背景色 |
| 画作归档 | 保存画作 / 归档目录 / 自动清理旧画 / 保留天数 / 最多保留张数 |
| 字体 | 额外字体目录 / 默认字体族 |

其它改动：
- 分节标题与说明改为一句中文（`__ui_label__` + 类 docstring）
- 数值字段补了 `ge` / `le` 约束，配置页会显示取值范围
- `配置版本` 设为 `disabled`，只读
- 几个字段补了 `placeholder`（如 `#ffffff`、归档路径）

## 0.5.0 — 2026-12-06

### 改 `allow_group` 会自动热重载，不用手动重启

`chat_scope` 是静态装饰器参数，宿主更新配置时**只调 `on_config_update`、不重新导入模块**，
所以之前改完开关不生效。现在插件在 `on_config_update` 里发现「期望值和生效值不一致」时，
**自己调用 `ctx.component.reload_plugin()` 重载一次**（延时 1.5s，让配置更新 RPC 先返回）。

manifest 新增能力 `component.reload_plugin`。

实测（走配置页的 `PUT /plugins/config/{id}` 接口）：

```
[info] 麦麦笔记配置已更新 (scope=self, version=)
[info] allow_group 需要从 private 变为 all，正在自动重载插件…
[info] 麦麦笔记已卸载
[info] 麦麦笔记已加载（可用字体 1 个，chat_scope=all）      ← 耗时约 2 秒
...
[info] allow_group 需要从 all 变为 private，正在自动重载插件…
[info] 麦麦笔记已加载（可用字体 1 个，chat_scope=private）
```

两个方向都验证过，无需重启 MaiBot。

> 之前那版（0.4.0）的做法是"检测到不一致就打 warning 让你重启"，现在改成自动重载了；
> 重载失败时仍会打 warning 提示手动重启。

## 0.4.0 — 2026-12-06

### 画作归档 + 自动清理

宿主的 `data/images` 只保留 **14 天**（`image_file_retention_days`），
而且清理逻辑**不看 `images.is_locked`** —— 锁了也会删。所以插件自己存一份。

```toml
[archive]
enabled = true            # 每次画好都另存一份
dir = "~/maibot/data/maimai-notes/drawings"
cleanup_enabled = false   # 默认关：只增不减
max_days = 30             # 超过 30 天删（需开启 cleanup）
max_count = 100           # 最多留 100 张，超出删最老（需开启 cleanup）
```

- 文件名：`YYYYMMDD-HHMMSS-<描述摘要>.png`，中文保留
- 清理两条规则先到先算：先按天数删，剩下的若仍多于 `max_count` 再从最老的删
- **只处理 `*.png`**，同目录的其它文件不动
- 归档失败不影响出图（只记 warning）
- `draw_svg` 返回值多了 `saved_to`

实测（造数据跑）：按天数 6→3 张、按数量 10→3 张、`cleanup_enabled=false` 时一张不删、
同目录 `keep.txt` 未被误删。

### chat_scope 的自诊断

`allow_group` 决定 `chat_scope`，但它是**静态装饰器参数**，宿主更新配置时
**只调 `on_config_update`、不重新导入模块**，所以改了不重启不会生效。

现在 `on_load` 会打印生效的 `chat_scope`；`on_config_update` 发现配置与生效值不一致时
输出明确 warning 提示重启。实测：

```
[info]    麦麦笔记已加载（可用字体 1 个，chat_scope=private）
[info]    麦麦笔记配置已更新 (scope=self, version=)
[warning] allow_group 已改为 all，但当前生效的 chat_scope 仍是 private；请重启 MaiBot
```

## 0.3.0 — 2026-12-06

### 群聊默认关闭

新增 `[plugin] allow_group`（默认 `false`）。关闭时工具声明 `chat_scope="private"`，
**群聊里模型完全看不到这个工具**（不是调用后拒绝，是压根不出现）。

实现要点：宿主的 `chat_scope` 是静态装饰器参数，但插件重载时模块会重新导入，
所以改成**导入期读一次 `config.toml`** 再决定 —— 改配置触发重载即可切换。
读不到配置时按更安全的 `private` 处理。

### 上限提到 2560

`[render] max_pixel` 默认 **2048 → 2560**。实测她会为内容密集的图顶到上限，
2048 不够时会被截断细节。

> 升级注意：已有 `config.toml` 里的 `max_pixel = 2048` 不会自动变，
> 想要新默认值需删掉配置让它重建（或手动改）。

## 0.2.1 — 2026-12-06

### 精简工具描述

工具描述从 **998 字符砍到 205 字符**，删掉「怎么写 SVG」的教程、示例代码和冗长使用场景。

原因：MaiBot 把 **deferred 工具目录**（名字 + 完整描述）作为 `<system-reminder>` **每轮**注入 Planner。
描述越长，每轮固定开销越大——实测整个目录 4033 字符，本插件一项占了约 900。
砍完每轮省约 790 字符。

保留的信息：做什么、写 SVG 的硬要求（`<svg>` + `width/height`）、`size` 参数、别贴源码。
SVG 语法模型本来就会，不需要在这里教。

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
