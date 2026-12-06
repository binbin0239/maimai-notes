# 麦麦笔记（maimai-notes）

> 机器：**好友机**。插件 id `github.binbin0239.maimai-notes`，部署在 `~/maibot/plugins/github_binbin0239_maimai-notes/`。
> 源码在本目录，改完用 `sftp-put.py` 推过去。
> **GitHub 仓库**：<https://github.com/binbin0239/maimai-notes>（公开，改完记得同步过去）

**让麦麦把自己的想法落成看得见的东西。** 当前只有画图；文档能力后续加。

## 为什么要自己写

原来装的是市场插件 `spica.easysvg-creator`（MIT，作者 spica）。装完发现两个问题：

1. **好友机没有任何系统字体**（`fc-list` 返回 0、`/usr/share/fonts` 不存在、没有免密 sudo），
   而 resvg 在 SVG 未写 `font-family` 时需要默认字体族，缺了就**整段丢字**——图能出来，文字全空。
   原插件没有传字体参数，只能打补丁。
2. **工具是 `core_tool=True`**，每轮都占 prompt token，但画图不是每轮都用。

补丁越打越多，索性在原作者 MIT 代码基础上重写成自己的插件：字体参数内建、工具改按需检索。

## 用来画什么，不画什么

要和 AI 绘图插件共存，边界必须写进工具描述里，否则模型会选错工具。

| 需求 | 用哪个 |
|---|---|
| 流程图、结构图、关系图、对比图、时间线 | ✅ 本插件 |
| 柱状图 / 饼图 / 统计示意 | ✅ 本插件 |
| 插画、人物画像、二次元、写实配图、照片风格 | ❌ 用 AI 绘图插件 |

本插件走 `SVG → 光栅化`，只会画**规整的几何图形 + 文字**：亚秒出图、零模型费用、结果完全可控，
但画不出插画。和 AI 绘图类插件（Gemini 绘图、AI 绘图等）**不是替代关系，可以一起装**。

工具描述里明确写了「不负责插画、人物画像、二次元/写实配图」和「那类需求要用 AI 绘图插件」，
所以模型按需求选工具时能看到分界。**如果实测发现她选错，把具体场景记下来再收紧描述**
（描述每多一个字都是每轮的固定开销，不凭空加）。

## 当前能力

| 工具 | 可见性 | 说明 |
|---|---|---|
| `draw_svg` | **deferred**（按需检索） | 写 SVG → 渲染 PNG → 直接发到聊天 |

`deferred` 的含义：**不出现在默认工具表里**，需要时由 `tool_search` 按名称/关键词捞出来。
所以工具描述里写满了中文关键词（画、草图、示意图、流程图、简笔画、图标、插画），
`tool_search` 是靠**名称+描述的子串匹配**打分的，描述里没有的词就搜不到——
**以后改描述别把这些关键词删了。**

## 画作归档与清理（v0.4.0）

宿主的 `data/images` **只保留 14 天**（`image_file_retention_days = 14`，每 6 小时扫一次），
而且清理逻辑**不看 `images.is_locked`** —— 锁了照样删。所以本插件自己存一份。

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
- 归档失败不影响出图（只记 warning），`draw_svg` 返回值里有 `saved_to`

**想长期留着她的画就把 `cleanup_enabled` 保持 `false`**；开了之后按天数 + 数量双限。

## 群聊默认关闭（v0.3.0）

```toml
[plugin]
allow_group = false   # 默认关
```

关闭时工具声明 `chat_scope="private"` —— **群聊里模型完全看不到这个工具**，
不是"调用了再拒绝"，而是压根不出现在它的工具目录里。

**在插件配置页改完保存即可生效，不用重启**（v0.5.0 起）。

原理：宿主的 `chat_scope` 是**静态装饰器参数**，而更新配置时宿主只调 `on_config_update`、
不重新导入模块。所以插件在 `on_config_update` 里发现生效值与期望值不一致时，
**自己调 `ctx.component.reload_plugin()` 重载一次**（延时 1.5s 让 RPC 先返回）。
重载后模块重新导入，导入期重新读 `config.toml`，`chat_scope` 就换过来了。

实测切换耗时约 2 秒；重载失败会打 warning 提示手动重启。

## 尺寸：默认够大，模型可以自己调（v0.2.0 起）

三档配置：

```toml
[render]
default_pixel = 1280   # 模型没指定时用这个
min_pixel     = 320    # 下限
max_pixel     = 2560   # 上限（v0.3.0 从 2048 提到 2560）
```

工具参数 `size`（可选，整数，目标长边像素）：

| 场景 | 建议 |
|---|---|
| 不传 | 用 `default_pixel`（1280）——日常聊天、简单示意够用 |
| 节点多的流程图、对比表、带标注的示意图、字多的结构图 | **调大** 1600~2560 |
| 图标、小示意、想显得轻巧 | **调小** 480~800 |

**宽高比始终由 SVG 的 `width`/`height` 决定**，`size` 只控制长边像素；
超出上下限会被夹住，不会报错。

实测（SVG 为 300×200，比例 1.5）：

| 传入 | 结果尺寸 | 说明 |
|---|---|---|
| 不传 | 1280×853 | 用默认 |
| `size=1600` | 1600×1067 | 按指定 |
| `size=300` | 320×213 | 抬到下限 |
| `size=4000` | 2560×1707 | 压到上限（v0.3.0 前是 2048） |
| `size=0` | 1280×853 | 视为未指定 |

> 升级注意：v0.1.0 的 `max_pixel` 是「默认长边」，v0.2.0 里 `max_pixel` 变成「上限」。
> 直接从旧配置升上来会让 `max_pixel=800` 变成上限，**必须删掉旧 `config.toml` 让它重建**。

## 字体（最关键的一条）

**插件自带四款字体**（`fonts/` 目录，随插件安装），不需要再手动往机器里放字体：

| 文件 | 字体族 | 大小 | 覆盖 |
|---|---|---|---|
| `NotoSansSC-Regular.ttf` | Noto Sans SC | 7.16 MB | CJK 基本区全量（21,844 字形） |
| `NotoSansSC-Bold.ttf` | Noto Sans SC（粗体） | 2.35 MB | GB2312 |
| `NotoSerifSC-Regular.ttf` | Noto Serif SC | 3.28 MB | GB2312 |
| `NotoSansMonoCJKsc-Regular.otf` | Noto Sans Mono CJK SC | 2.82 MB | GB2312，**中文等宽** |

三套 Noto 用 `fonttools` 实例化 + 子集化（源文件 41+ MB → 15.6 MB）。许可证在 `fonts/LICENSE-*.txt`。

**SVG 里三种风格可直接用**：

| SVG 写法 | 效果 |
|---|---|
| 不写 / `font-family="sans-serif"` | 黑体（Noto Sans SC） |
| `font-family="serif"` | 宋体（Noto Serif SC） |
| `font-family="monospace"` | 中文等宽（Noto Sans Mono CJK SC） |
| `font-weight="bold"` | 粗体（Noto Sans SC Bold） |

插件启动时会扫描这些目录（按顺序，**先找到的优先**）：

```
[font] extra_dirs 里的
~/maibot/data/fonts
插件自带 fonts/          ← 开箱可用
~/.local/share/fonts
~/.fonts
/usr/local/share/fonts
/usr/share/fonts
```

扫描到的字体**全部**传给 `font_files`，三个族名分别映射（默认 / 衬线 / 等宽）。

**族名和字体文件都不能省**，实测（同一段中文 SVG）：

| 传参 | 深色像素 | 结果 |
|---|---|---|
| 都不传 | 0 | 只有形状，文字全丢 |
| 只传 `font_family` | 444 | 第一段文字出现 |
| 只传 `font_files` | 0 | 没用 |
| `font_files` + 四个 family | 2267 | 全部出现，`font-family="sans-serif"` 也正常 |

另外：把字体丢进 `~/.local/share/fonts/` 对 resvg **不生效**（它没扫到），必须显式传路径。

## 部署 / 更新

```bash
# 推代码（三个文件）
python 运维\调试\sftp-put.py friend 运维\插件源码\maimai-notes\plugin.py        "~/maibot/plugins/github_binbin0239_maimai-notes/plugin.py"
python 运维\调试\sftp-put.py friend 运维\插件源码\maimai-notes\_manifest.json   "~/maibot/plugins/github_binbin0239_maimai-notes/_manifest.json"
python 运维\调试\sftp-put.py friend 运维\插件源码\maimai-notes\requirements.txt "~/maibot/plugins/github_binbin0239_maimai-notes/requirements.txt"

# 依赖（只在首次或搬机器时）
~/.local/share/uv/tools/maibot/bin/python -m pip install "resvg-py>=0.4.0"
```

改 `plugin.py` 后 MaiBot 会**自动卸载并重载**（FileWatcher），不用重启服务；
但**改 `_manifest.json` 不会**——失败的注册状态会被缓存，必须 `systemctl --user restart maibot.service`。

## manifest 的两个硬要求（踩过）

```
字段 author.url 校验失败: 不能为空
缺少必需字段: urls
```

`author.url` 和 `urls.repository` **都必填且必须是 http(s) URL**，本地插件也不例外。
当前填的是上游仓库（本插件是它的 MIT 派生），改的时候别填空值。

## 后续：文档功能

计划加的能力（还没做）：

- 把整理好的内容**存成文件**（Markdown），落在 `~/maibot/data/notes/` 之类的目录
- 提供「列笔记 / 读笔记 / 追加」的工具，同样走 deferred
- 解决现在的问题：她在生活模拟里会"画完存进共享文档"，但**根本没有共享文档**，
  于是编出文件名（2026-12-06 那次编的是「独立游戏核心循环_草图v1」）

设计文档功能时注意：**要么真存、要么别说存了**。半吊子的"只存内存不落盘"、
"落盘但用户看不到"都会重演同一个问题。

## 文件

| 文件 | 说明 |
|---|---|
| `plugin.py` | 插件本体（画图 + 字体处理） |
| `_manifest.json` | 清单，含 `resvg-py` 依赖声明 |
| `requirements.txt` | 依赖列表 |
| `README.md` | 本文件 |
