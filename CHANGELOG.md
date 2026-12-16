# 更新记录

## 0.6.4 — 2026-12-17

> 注：本版曾因版本号误判，短时间内被误发为 0.7.0 → 0.7.1 → 0.7.2。已撤回那三个 Release/tag，
> 全部内容合并为 **0.6.4**（0.6.3 的补丁修复版），代码与最终版一致。

### 启动时核对白名单群号，对不上活跃群聊的给 warning

白名单是**纯字符串精确比较**，填错群号不会有任何报错——那个群永远不匹配、不能画图；
更糟的是如果误填成另一个真实群号，会放行错群。所以启动自检（`_check_group_capability`
成功后）新增 `_check_whitelist_entries()`：

- 用 `get_group_streams()` 返回的活跃群聊对照 `group_whitelist`，把**对不上任何活跃群聊的
  群号**打一条 warning，并列出当前活跃群聊的「群号（群名）」方便核对；
- 白名单为空时不检查；
- 如果当前一个活跃群聊都没有（`get_group_streams()` 返回空列表，重启后群可能还没加载），
  单独打「当前活跃群聊会话 0 个」的 warning，不把它算成"填错"；
- 只在启动（on_load）时检查一次，不影响画图/白名单判断本身。

### 补上 fail-closed 漏掉的一种「失败返回」

最初把「`get_group_streams` 抛异常」认成了查询失败（`_session_group_id()` → `None`）。
但宿主 `_cap_chat_get_group_streams()` **内部出错时是返回 `{"success": False, "error": ...}`
而不是抛异常**（`capabilities/data.py:306-313`）；SDK 归一化时因为 dict 里没有 `streams`，
会原样返回这个 dict。原来的 `_streams_of()` 把它当作「群聊会话 0 个」→ 解析成功但没匹配到 →
误判私聊 → 又放行了。

修复：`_streams_of()` 现在对 `success is False` 抛 `RuntimeError`、对非 list/dict 抛
`TypeError`；`_session_group_id()` 的 try/except 接住 → `resolved` 不置位 → 返回 `None`；
启动自检也会落到 warning 分支（不再打印"群号解析可用 0 个"）。

验证：mock 让 `get_group_streams()` 返回 `{"success": False, "error": "模拟内部失败"}`：
- `_session_group_id()` → `None`，缓存为空；
- 白名单非空时 hook 过滤受控工具；`draw_svg` 返回 error、不发送。

### 群白名单查询失败改为 fail-closed（补 0.6.3 的审核风险）

0.6.3 发布版的审核意见（市场 #2050）指出：`_session_group_id()` 调用了
`chat.get_group_streams`，但 **0.6.3 的 manifest 没声明这个能力**；一旦宿主按声明校验，
权限异常会被吞掉、返回空群号，而两个调用点都把空群号当「不是群聊」放行 →
白名单失效。**审核说得对。** 能力声明和返回值形状的修复是在 0.6.3 tag 之后才提交的
（`b45f9beb` 等，当时未发新版本），所以 0.6.3 tag 里确实还有这个 bug；**本版 0.6.4 的 manifest
已包含 `chat.get_group_streams`**。

同时把真正的异常路径也收紧，不再 fail-open：

- `_session_group_id()` 现在区分三种结果：**群号** / **空字符串（确认是私聊）** /
  **`None`（查询失败，无法判断）**。失败不写缓存。
- 白名单非空时，`None` 按「白名单未命中」处理：
  - `hide_gated_tools_in_unlisted_group` 本轮直接摘掉受控工具（不再放行）；
  - `draw_svg` 的兜底检查更严：只要 `_session_group_id()` 返回 `None`（查询失败），
    **无论白名单是否为空**都返回 error：「暂时确认不了这个会话能不能画图（群白名单查不到会话信息）」，不发送。
- 空白名单（所有群可用）与 `allow_group=false`（群聊关闭）的正常路径逻辑不变。
- 私聊查询成功时返回空串，照常放行。

> 影响：宿主会话查询暂时失败时，`draw_svg` 一律暂不画（包括私聊、空白名单）；
> 白名单非空时钩子也会摘掉工具。查询失败不写缓存，恢复后下一轮自动正常。

### 补一个符号兜底字体：勾叉族不再渲染成方框

2026-12-07 她画「原型灵感清单」，底部写的是：

> ✓ 可落地：一页、四条、能直接开工
> **✗** 已筛掉：3 条重复的「多做内容」

第一行正常，第二行开头渲染成了**方框带叉**——那是 `.notdef`（缺字占位）。

排查过程：

1. 把 12 个候选字符用同一套字体渲染出来对比，发现 `✓`(U+2713) 和 `×`(U+00D7) 正常，
   `✔ ✗ ✘ ✖ ✕ ☑ ☒ ❌ ❎ 🗙` **全部渲染成同一个方框** → 确认是字体缺字，不是她画错。
2. 根因：Noto Sans CJK **没有勾叉族**。而 `✓` 有——所以模型按语义配"打勾/打叉"时，
   打勾能画、打叉必然失败。工具描述里只列了"可用 `✓ ★ → ●`"，没提这个坑。

修法：从 **Noto Sans Symbols 2**（OFL）子集出一个 150 KiB 的兜底字体
`NotoSansSymbols2-Subset.ttf`，放进 `fonts/`。已验证 **resvg 会逐字回退**到 `font_files` 里
其它字体，所以 CJK 字体不用重做、代码不用改，SC 里已有的字形也不受影响。

覆盖实测（逐字渲染取哈希，和 `.notdef` 指纹比对）：

| 结果 | 字符 |
|---|---|
| ✅ 正常 | `✓ ✔ ✗ ✘ ✖ ✕ × ☑ ☒ ▸ ▹ ◀ ▶ → ← ↔ ⇒ ● ○ ◆ ◇ ■ □ ▲ ▼ ★ ☆ ※ ① ⚠ √ ≥ ≤ ≠ ∞` |
| ❌ 仍缺字 | `❌ ❎`（彩色 emoji 区，单色字体无解）、`⟶` U+27F6（符号字体源里没有） |

部署：字体放进插件 `fonts/`，`touch plugin.py` 触发热重载即可（`_FONT_CACHE` 是模块级，
重载后重新扫目录），**不用重启 MaiBot**。日志确认「可用字体 4 个 → 5 个」。

> 遗留：`discover_fonts` 的缓存按目录列表做 key，往已有目录里加字体不会自动失效，
> 必须重载插件。以后可以把目录 mtime 也算进 key。

### 修四个 bug：清理误删、尺寸失效、同秒覆盖、字体诊断

都是 2026-12-07 复查代码时**复现出来**的，不是推测。

**1. 清理会删掉归档目录里别人的图（破坏性）**

`_cleanup_archive` 只按 `*.png` 匹配，而 `dir` 是用户可配的。实测把目录指向一个有
`群相册备份.png` 的文件夹、`max_count=2`：那张用户自己的图因为最老被删掉了。
说明里写着"只处理本插件写入的 png"，代码里没有这个约束。

现在只认 `^\d{8}-\d{6}-.+\.png$`（本插件 `_save_drawing` 的命名），其它文件一律不碰。

**2. 单引号 / 无引号写 SVG 时 `size` 完全失效**

`_apply_max_pixel` 原来只解析双引号属性（`"([^"]*)"`），遇到 `<svg width='800'>` 或
`width=800` 就整个跳过、原样返回——`size` 和 `default_pixel` 被静默忽略，图按她写的尺寸出。

现在 `_attr_span` 同时认三种写法；属性匹配加了负向后顾 `(?<![\w-])`，
避免把 `stroke-width` 当成 `width`。

**3. 百分比宽高会把图拉变形**

`to_number` 用 `([\d.]+)` 取值，`width="100%"` 被读成 `100`：
400×300 的 viewBox 会被算成 1280×1280，宽高比直接错。

现在 `_length_value` 认得单位：`%`、`em`、`rem`、`vw` 这类相对单位返回 `None`，
改用 viewBox 的比例来算。实测 `width="100%" height="100%" viewBox="0 0 400 300"`
→ `width="1280" height="960"`。

顺手把 `<svg ... />` 自闭合根标签也处理对了（斜杠保留在最后）。

**4. 归档同秒覆盖**

文件名精度只到秒，同一秒画两张会互相覆盖。现在撞名时加 `-2`、`-3` 后缀
（后缀仍符合清理用的命名规则）。

**其它两个小修**

- 一个字体都没有时，警告原来会说"字体族对不上自带字体"（误导），
  现在改成"没有找到任何字体文件，文字会整段丢失"。
- `draw_svg` 成功返回里不再带 `svg_code`（每画一次往上下文塞 2~4KB，没有用处）。

### 跨平台：归档目录不再写死 `~/maibot`

上架要照顾 Windows 用户，复查了路径与文件名：

- **归档目录原来默认 `~/maibot/data/maimai-notes/drawings`**，等于假设实例就装在 `~/maibot`。
  Windows 用户装在 `D:\MaiBot` 时，归档会落到 `C:\Users\<名字>\maibot\...` 这种找不到的地方。
  改成 **`dir` 默认留空 = 宿主按插件分配的 `ctx.paths.data_dir/drawings`**，跟着实例走；
  填了路径才用填的（支持 `~`）。拿不到宿主路径时退回旧位置，不崩。
  → 已有配置里写着老路径的不受影响，归档位置保持不变。
- **`_extra_font_dirs()` 补上宿主数据目录下的 `fonts/`**，同样不依赖实例位置。
- **`_slugify()` 现在清掉控制字符（0x00–0x1F、0x7F）**，它们在 Windows 文件名里非法；
  连同原有的 `\ / : * ? " < > |` 一起替换成 `_`。
  （`CON`/`PRN` 这类 Windows 保留名不用管：文件名是 `YYYYMMDD-HHMMSS-CON.png`，
  去掉扩展名后的整名不是保留名。）

### 没写尺寸的 SVG 现在会给提示

`<svg>` 上既没有 `width`/`height` 也没有 `viewBox` 时，resvg 按默认 **100×100** 渲染，
`size` 参数等于白给——图会莫名其妙很小，而她不知道为什么。

新增 `_svg_has_size()`，这种情况在工具返回里加一句：
「⚠️ 这张 SVG 没写 width/height/viewBox，只能按默认 100×100 渲染，size 没生效。」

> 顺带确认的边界行为（都不崩，由 `draw_svg` 的 except 接住并回给模型）：
> 空 SVG、没有 `<svg>`、宽高为 0、宽高为负 → resvg 抛 `ValueError`；
> `<svg></svg>`（无任何尺寸）→ 渲染 100×100，现在会附带上面那句提示。

### 补掉四处静默失败（2026-12-07 第三次复查）

这轮不是找功能 bug，是逐个审 26 处 `except`——静默吞异常是前面两个 bug 的藏身处。

1. **`on_config_update` 外层 `except Exception: pass`**：前面已经打印了「配置已更新」，
   之后任何异常都一声不响，看起来像成功。改成 warning，至少能查到线索。
2. **`_cleanup_archive` 按数量删时统计不准**：删失败的文件被切片掉、也不计进 `kept`，
   和按天数删那段（失败会塞回幸存者）逻辑不一致。改为失败保留、如实计数。
   实测只读目录：`{'removed': 0, 'kept': 3}`，与实际剩 3 张一致（改前会报 `kept=1`）。
3. **`_check_font_families` 的 `except Exception: pass`**：诊断逻辑自己坏了没人知道，改成 warning。
4. **新增 `_check_config_readable()`**：`_CHAT_SCOPE` 和 `_SIZE_DESC` 是导入期从
   `config.toml` 算的，读失败会静默退回内置默认值（private、1280/320/2560），
   界面上看不出区别、群里却可能突然不能用。现在启动时提示一次。

> 另两处保留静默兜底不改：`_resolve_chat_scope` / `_resolve_render_defaults` 本身要有默认值，
> 上面第 4 条已经在启动时把「读不到」这件事报出来了。

**顺手加的**：`_check_group_capability()` 的 RPC 加了 5 秒超时。它跑在 `on_load` 里，
原来用的是默认 30 秒超时——宿主要是忙，插件加载会被这个「自检」拖住。

**再顺手**：`_session_group_id()` 的缓存改了两处（2026-12-07 第四次复查）

- 时间戳原来在 RPC **之前**取，缓存期实际是 `TTL - 查询耗时`。改成查询返回后再取，才是完整的 300 秒。
  实测（模拟 150ms 的 RPC）：改前缓存年龄 150ms，改后 0.0ms。
- **查询失败不再写缓存**，成功但没匹配到（多半是私聊）仍然缓存空串。
  以前失败也缓存，一次异常会让白名单失效整整 5 分钟；现在失败下次会重试。
  实测：失败路径两次调用打两次 RPC；私聊路径只打一次。

### 群白名单修好：能力没声明 + 返回形状读错（2026-12-07 二次复查）

**两次原因叠在一起，任何一个都会让白名单静默失效。**

1. **`chat.get_group_streams` 没在 manifest 里声明。**
   宿主只授权 `capabilities` 数组里列出的能力（`_ALWAYS_ALLOWED_CAPABILITIES` 只有
   `api.replace_dynamic`），调用未声明的能力直接返回 `E_CAPABILITY_DENIED`。
   已补进 `_manifest.json` 的 `capabilities`。
   → **这项改动要重启 MaiBot 才生效**（manifest 不参与热重载）。

2. **返回值形状读错。** SDK 的 `_CAPABILITY_RESULT_KEYS` 里写着
   `"chat.get_group_streams": "streams"`，会把 `{"success": true, "streams": [...]}`
   **解包成裸列表**返回；而代码按 `result.get("streams")` 读，抛
   `'list' object has no attribute 'get'`，又被 `except` 吞掉 → 群号永远是空串 → 放行。
   新增 `_streams_of()` 同时认 dict 和 list 两种形状。

3. **加启动自检**：`on_load` 里调一次 `get_group_streams`，把结论写进日志——
   `群号解析可用（群聊会话 N 个）` 或 `读不到群聊会话（原因）`。
   这次就是靠它当场发现返回类型不对的；以后这个能力再出问题，开机就能看见。

验证：重启后日志 `群号解析可用（群聊会话 1 个），群白名单可以生效`。

### 已知问题（暂不修）

- **群白名单只能手填群号。** 配置页做不了下拉：运行时控件只有 `qrcode` / `status` / `action`
  三种，没有选择器，`action` 也不带参数；插件也没有写配置的能力（只有 `config.get` 系列）。
  （另外 MaiBot 并没有 AstrBot 的 UMO，等价物是哈希形态的 `session_id` 和可读的 `group_id`，
  白名单用 `group_id` 是对的。）
- **~~白名单查不到群号时放行（fail-open）~~ 已在本版改为 fail-closed**：
  `_session_group_id()` 出错时返回 None，调用点按「白名单未命中」处理（摘工具 / 返回 error）；
  失败不写缓存。详见本版最上面一节。
  能力声明（`chat.get_group_streams`）和返回值形状（`_streams_of()`）也在本版 0.6.4 tag 里。
  空白名单 = 所有群可用是有意设计，保持不变。

### 工具描述回到「大道至简」，并更正一条错误的旧结论

主人回看历史版本，指出描述越改越长是走反了方向。翻宿主日志 `logs/maisaka_prompt/planner/`
把每一版被注入的描述都捞了出来，一共 3 版：

| 版本 | 时间 | 形态 |
|---|---|---|
| 0.1.0 | 12:56 | 998 字符：适合清单 + 什么时候用 + 怎么写 SVG + 示例代码 |
| 0.2.1 | 13:13 | **205 字符，三句话**：适合什么 → 写 SVG 的硬要求 → size 和别贴源码 |
| 收紧版 | 15:06 | 354 字符：加了「不画插画、那类找 AI 绘图插件」的排除条款 |
| 上一版 | 00:36 | 417 字符：为了放宽，又堆成 13 个名词的清单 |

**0.2.1 那版才是对的。** 官方内置工具也是这个路子——
`reply`：「根据当前思考生成并发送可见回复；可以使用参数附加回复内容。」
`query_memory`：「检索长期记忆。涉及回忆、过往经历时可以检索。」
一句说完，不枚举、不排除、不教学。

现在改成：

```
brief：画图：把想法画成简笔画、示意图或流程图，直接发到聊天里。
detailed：
适合草图、示意图、流程图、对比图、关系图、简笔画这类「用图说清楚更省事」的场合。
你自己写 SVG 代码（必须含 <svg> 根标签和 width/height），本工具渲染成 PNG 直接发到聊天，支持中文。
符号用 ✓ ★ → ●，彩色 emoji 渲染不出来别用；字体写 serif 是宋体、monospace 是中文等宽。
可传 size 指定长边像素（默认 1280；内容多、字多就调大）。不要把 SVG 源码贴给对方，也不要输出「/svg xxx」这类命令文本。
```

组合 **417 → 267 字符**，每轮省 150。排除条款整条删掉：边界由「你自己写 SVG 代码」这句话本身表达，
不需要额外写「那类需求去找 AI 绘图插件」。

**更正一条错误的旧结论**（写在 0.1.0 节的注释里，一直当规矩用）：
> 描述里必须写清中文关键词（画、草图、示意图、流程图、简笔画、图标），否则她搜不到。

这是错的。宿主 `build_deferred_tools_reminder()` 每轮把**每个 deferred 工具的完整描述**
拼进 `<system-reminder>`，她本来就看得见；`tool_search` 只负责把工具加载成可调用，
检索规则确实是 name/description 子串打分，但「有没有某个词」不决定她能不能发现工具。
**关键词不是必须，塞词也不解决任何问题，唯一后果是白占每轮预算。**
`plugin.py` 开头的注释已按这个改正。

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
