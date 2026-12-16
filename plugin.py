"""麦麦笔记 —— 让麦麦把自己的想法落成看得见的东西。

当前能力：画图（SVG → PNG 直接发到聊天）。
后续规划：文档（把整理好的内容存成可回看的笔记）。

设计要点：
1. **字体必须显式传**。不少机器/容器里没有可用字体（`fc-list` 为空、
   `/usr/share/fonts` 不存在），而 resvg 在 SVG 未写 `font-family`
   时需要一个默认字体族，缺了就整段丢字（形状正常、文字全没）。
   所以这里扫描字体目录，把 `font_files` 和四个 `*_family` 一起传下去。
2. **工具走按需检索**（不设 `core_tool`）。画图不是每轮都用，常驻会白占 prompt token；
   deferred 之后由 `tool_search` 按名称加载进来。
   **描述要短**：宿主每轮把每个 deferred 工具的**完整描述**拼进 `<system-reminder>`
   （`build_deferred_tools_reminder()`），长描述就是每轮固定开销。
   所以也不必往描述里塞关键词——她每轮都看得见整段，`tool_search` 只是按名称/子串把工具加载成可调用。
"""

import base64
import glob
import os
import re
from typing import Any

from maibot_sdk import Field, HookHandler, MaiBotPlugin, PluginConfigBase, Tool
from maibot_sdk.types import ToolParameterInfo, ToolParamType

DEFAULT_FONT_DIRS = (
    "~/maibot/data/fonts",
    "~/.local/share/fonts",
    "~/.fonts",
    "/usr/local/share/fonts",
    "/usr/share/fonts",
)

# 插件自带的字体目录（随插件一起安装，离线可用）。
# 优先级低于用户自己的字体（extra_dirs、data/fonts），高于系统字体。
BUNDLED_FONT_DIRNAME = "fonts"

_FONT_CACHE: dict[tuple[str, ...], list[str]] = {}


def _bundled_font_dir() -> str:
    """插件自带字体目录的绝对路径。"""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), BUNDLED_FONT_DIRNAME)


def _resolve_chat_scope() -> str:
    """按插件目录 config.toml 的 `[plugin] allow_group` 决定工具可见范围。

    宿主的 `chat_scope` 是**静态**的（定义在装饰器上），但插件重载时模块会被重新导入，
    所以这里在导入期读一次配置：允许群聊 → `all`，否则 → `private`（群聊里模型看不到本工具）。

    Args:
        无。

    Returns:
        "all" 或 "private"。读不到配置时按更安全的 "private"。
    """
    try:
        import tomllib

        cfg_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "config.toml"
        )
        with open(cfg_path, "rb") as fh:
            data = tomllib.load(fh)
        allow = bool((data.get("plugin") or {}).get("allow_group", False))
    except Exception:
        allow = False
    return "all" if allow else "private"


def _resolve_render_defaults() -> tuple[int, int, int]:
    """导入期读一次 `[render]` 的像素配置。

    工具参数的说明文字是静态的，写死数字会和用户改过的配置对不上。
    这里读实际值，再由 `on_config_update` 在配置变化时触发重载来保持同步。

    Args:
        无。

    Returns:
        (default_pixel, min_pixel, max_pixel)，读不到时用内置默认值。
    """
    default, lo, hi = 1280, 320, 2560
    try:
        import tomllib

        cfg_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "config.toml"
        )
        with open(cfg_path, "rb") as fh:
            data = tomllib.load(fh)
        render = data.get("render") or {}
        default = int(render.get("default_pixel", default) or default)
        lo = int(render.get("min_pixel", lo) or lo)
        hi = int(render.get("max_pixel", hi) or hi)
    except Exception:
        pass
    if lo > hi:
        lo, hi = hi, lo
    return default, lo, hi


_CHAT_SCOPE = _resolve_chat_scope()

# 导入期读到的像素配置，用于生成参数说明；配置变了由 on_config_update 触发重载来刷新。
_BAKED_RENDER = _resolve_render_defaults()
_DEFAULT_PIXEL, _MIN_PIXEL, _MAX_PIXEL = _BAKED_RENDER

_SIZE_DESC = (
    "目标长边像素（可选）。不传用默认 %d；内容多、字多、要看细节时调大（上限 %d），"
    "小图标或轻量示意可以调小（下限 %d）。超出范围会被夹到边界值。"
    % (_DEFAULT_PIXEL, _MAX_PIXEL, _MIN_PIXEL)
)

_PLUGIN_ID = "github.binbin0239.maimai-notes"
_SELF_RELOAD_SCHEDULED = False

# 本轮发图记录：会话 ID -> 发图时刻（monotonic）。
# 已发出的图不会进入回复模型的"待回答"视野，它会以为用户又提了一次要求，
# 于是说出「又画？刚给过」这类与事实相反的话。用下面的 Hook 在回复前补一句因果说明。
_RECENT_DRAWS: dict[str, float] = {}
_RECENT_DRAW_TTL_SEC = 180.0

# 会话 -> (群号, 缓存时刻)，用于判断某个会话是不是白名单内的群。
_SESSION_GROUP_CACHE: dict[str, tuple[str, float]] = {}
_SESSION_GROUP_TTL_SEC = 300.0

# 受群聊白名单约束的工具。将来加文档类工具时，把名字加进这里即可沿用同一套白名单。
_GROUP_GATED_TOOLS = frozenset({"draw_svg"})

# 插件自带字体提供的族名。配置里填了别的名字又没有额外字体时，文字会渲染不出来。
BUNDLED_FAMILIES = frozenset({"Noto Sans SC", "Noto Serif SC", "Noto Sans Mono CJK SC"})

# 本插件写出来的归档文件名：`YYYYMMDD-HHMMSS-描述.png`（同秒重名会带 -2、-3 后缀）。
# 清理时只认这个形状，免得用户把归档目录指到别处、别的 PNG 被一起删掉。
_ARCHIVE_FILENAME_RE = re.compile(r"^\d{8}-\d{6}-.+\.png$", re.IGNORECASE)


def discover_fonts(extra_dirs: list[str] | None = None) -> list[str]:
    """扫描字体目录，返回字体文件绝对路径列表（按目录组合缓存）。

    顺序即优先级：用户显式目录 -> 用户 data/fonts -> 插件自带 -> 其余用户目录 -> 系统目录。

    Args:
        extra_dirs: 额外目录，优先级最高。

    Returns:
        字体文件路径列表；没有任何字体时返回空列表。
    """
    user_dirs = [os.path.expanduser(d) for d in (extra_dirs or [])]
    defaults = [os.path.expanduser(d) for d in DEFAULT_FONT_DIRS]
    # 用户目录在前，插件自带字体插在用户目录之后、系统目录之前
    head, tail = defaults[:1], defaults[1:]
    bundled = [_bundled_font_dir()]
    dirs = list(dict.fromkeys([d for d in (user_dirs + head + bundled + tail) if d]))
    key = tuple(dirs)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]

    found: list[str] = []
    for root in dirs:
        if not os.path.isdir(root):
            continue
        for pattern in ("*.ttf", "*.otf", "*.ttc"):
            found.extend(glob.glob(os.path.join(root, "**", pattern), recursive=True))
    _FONT_CACHE[key] = sorted(set(found))
    return _FONT_CACHE[key]


def setting(label: str, **kwargs: Any) -> Any:
    """定义带中文标签的配置字段。

    配置页显示的标题取自 `json_schema_extra["label"]`（不填就显示原始字段名），
    说明文字取自 `json_schema_extra["hint"]`。这里把 `description` 同时写进 hint，
    这样文档和配置页只需要维护一份文案。

    Args:
        label: 配置页显示的中文名称。
        **kwargs: 透传给 pydantic Field 的参数。

    Returns:
        pydantic FieldInfo。
    """
    extra = dict(kwargs.pop("json_schema_extra", {}) or {})
    return Field(
        json_schema_extra={
            "label": label,
            "hint": kwargs.get("description", ""),
            **extra,
        },
        **kwargs,
    )


class PluginSectionConfig(PluginConfigBase):
    """插件开关与群聊可见性。"""

    __ui_label__ = "插件信息"
    __ui_icon__ = "package"
    __ui_order__ = 0

    enabled: bool = setting(
        "启用插件",
        default=True,
        description="关闭后麦麦没有画图能力，工具也不会出现在她的工具列表里。",
    )
    config_version: str = setting(
        "配置版本",
        default="0.7.2",
        description="配置结构变更时更新。当前安装的插件版本见页面顶部。",
        json_schema_extra={"disabled": True},
    )
    allow_group: bool = setting(
        "允许在群聊里画图",
        default=False,
        description=(
            "总开关。关闭时只有私聊能用，群聊里模型完全看不到这个工具。"
            "打开后再由下面的白名单决定具体哪些群能用。保存后插件会自动重载一次，约 2 秒生效。"
        ),
    )
    group_whitelist: list[str] = setting(
        "群聊白名单",
        default_factory=list,
        description=(
            "填群号，一个一行。留空表示打开开关后所有群都能用；填了就只在列出的群里可用。"
            "需要先打开上面的总开关，否则本项不生效。"
        ),
    )


class RenderSectionConfig(PluginConfigBase):
    """决定画出来的图有多大、用什么底色。"""

    __ui_label__ = "渲染"
    __ui_icon__ = "image"
    __ui_order__ = 1

    default_pixel: int = setting(
        "默认长边像素",
        default=1280,
        ge=320,
        le=4096,
        description="麦麦没指定大小时用这个。宽高比由她写的 SVG 决定，长边缩放到此值。",
    )
    min_pixel: int = setting(
        "最小长边像素",
        default=320,
        ge=64,
        le=2048,
        description="她指定得更小会被抬到这个值，避免图糊到看不清。",
    )
    max_pixel: int = setting(
        "最大长边像素",
        default=2560,
        ge=320,
        le=4096,
        description="她指定得更大会被压到这个值，防渲染过慢、图片过大。",
    )
    background_enabled: bool = setting(
        "填充背景色",
        default=True,
        description="关闭时透明背景，适合图标；开着更好读。",
    )
    background_color: str = setting(
        "背景色",
        default="#ffffff",
        description="颜色名或十六进制，例如 #ffffff、#f7f7f7。",
        json_schema_extra={"placeholder": "#ffffff"},
    )


class ArchiveSectionConfig(PluginConfigBase):
    """把画好的图另存一份，不受宿主 14 天清理影响。"""

    # 宿主的 data/images 只保留 14 天（image_file_retention_days），
    # 且清理逻辑不看 images.is_locked；想让她记得画过什么就得自己存。

    __ui_label__ = "画作归档"
    __ui_icon__ = "folder"
    __ui_order__ = 2

    enabled: bool = setting(
        "保存画作",
        default=True,
        description="每次画好都另存一份。关闭后只发图不留档。",
    )
    dir: str = setting(
        "归档目录",
        default="",
        description=(
            "留空 = 宿主分配给本插件的数据目录下的 drawings（推荐，跨平台、跟着实例走）。"
            "想放到别处再填路径，支持 ~。"
        ),
        json_schema_extra={"placeholder": "（留空）宿主数据目录/drawings"},
    )
    cleanup_enabled: bool = setting(
        "自动清理旧画",
        default=True,
        description=(
            "默认开启，按下面两条规则清理旧图，避免归档无限增长。"
            "想全部留着就关掉它，关闭时只增不减。"
        ),
    )
    max_days: int = setting(
        "保留天数",
        default=30,
        ge=1,
        le=3650,
        description="超过这么多天的旧图会被删（需开启「自动清理旧画」）。",
    )
    max_count: int = setting(
        "最多保留张数",
        default=100,
        ge=1,
        le=10000,
        description="超出时从最老的开始删（需开启「自动清理旧画」）。",
    )


class FontSectionConfig(PluginConfigBase):
    """渲染文字用的字体。插件自带四款，开箱可用中文。"""

    # 不少机器没有系统字体（fc-list 为空、/usr/share/fonts 不存在），
    # 渲染器解析不到默认字体族就只画图形、不画文字。
    # 插件自带 fonts/ 目录（随插件安装），也会扫描下面的用户目录，显式传给渲染器。

    __ui_label__ = "字体"
    __ui_icon__ = "text"
    __ui_order__ = 3

    extra_dirs: list[str] = setting(
        "额外字体目录",
        default_factory=list,
        description=(
            "优先级最高。插件已自带 Noto Sans SC（常规+粗体）、Noto Serif SC、Noto Sans Mono CJK SC，"
            "一般不用填；想换字体再往这里或 ~/maibot/data/fonts 放文件。"
        ),
    )
    family: str = setting(
        "默认字体族（无衬线）",
        default="Noto Sans SC",
        description="SVG 没写 font-family 时用它兜底，font-family=\"sans-serif\" 也映射到它。",
        json_schema_extra={"placeholder": "Noto Sans SC"},
    )
    serif_family: str = setting(
        "衬线字体族",
        default="Noto Serif SC",
        description="SVG 里写 font-family=\"serif\" 时用这个，适合书卷气、正式场合的图。",
        json_schema_extra={"placeholder": "Noto Serif SC"},
    )
    monospace_family: str = setting(
        "等宽字体族",
        default="Noto Sans Mono CJK SC",
        description="SVG 里写 font-family=\"monospace\" 时用这个，适合代码、数字对齐。",
        json_schema_extra={"placeholder": "Noto Sans Mono CJK SC"},
    )


class MaiMaiNotesConfig(PluginConfigBase):
    """麦麦笔记配置。"""

    plugin: PluginSectionConfig = Field(default_factory=PluginSectionConfig)
    render: RenderSectionConfig = Field(default_factory=RenderSectionConfig)
    archive: ArchiveSectionConfig = Field(default_factory=ArchiveSectionConfig)
    font: FontSectionConfig = Field(default_factory=FontSectionConfig)


class MaiMaiNotesPlugin(MaiBotPlugin):
    """麦麦笔记：把想法画出来。"""

    config_model = MaiMaiNotesConfig

    async def on_load(self) -> None:
        """插件加载时执行。"""
        fonts = discover_fonts(self._extra_font_dirs())
        self.ctx.logger.info(
            "麦麦笔记已加载（可用字体 %d 个，chat_scope=%s）" % (len(fonts), _CHAT_SCOPE)
        )
        self._check_font_families(fonts)
        self._check_config_readable()
        await self._check_group_capability()

    def _check_config_readable(self) -> None:
        """确认导入期能读到 config.toml。

        `_CHAT_SCOPE` 和 `_SIZE_DESC` 都是导入期从 `config.toml` 算出来的；读失败会静默退回
        内置默认值（private、1280/320/2560），界面上看不出区别，但群里可能突然不能用、
        描述里的尺寸数字也和实际配置对不上。这里补一条提示，免得又变成"查不到线索"。
        """
        try:
            import tomllib

            cfg_path = os.path.join(
                os.path.dirname(os.path.abspath(__file__)), "config.toml"
            )
            with open(cfg_path, "rb") as fh:
                tomllib.load(fh)
        except Exception as exc:  # noqa: BLE001
            try:
                self.ctx.logger.warning(
                    "导入期读不到 config.toml（%s）：chat_scope 与尺寸说明已退回内置默认值，"
                    "可能与实际配置不一致；保存一次插件配置会自动重载修正。" % exc
                )
            except Exception:
                pass

    async def _check_group_capability(self) -> None:
        """启动时确认能否读到群聊会话。

        群白名单要靠 `chat.get_group_streams` 把会话映射成群号；这个能力没在 manifest 里声明时，
        宿主会直接拒绝，而调用处把失败吞成了"不是群聊"，白名单会**静默失效**。
        2026-12-07 就因为这个栽过一次，所以这里启动时验一次、把结论写进日志。
        """
        try:
            import asyncio

            # 有超时上限：这只是自检，不该让插件加载卡在 RPC 上（默认超时 30 秒）
            result = await asyncio.wait_for(self.ctx.chat.get_group_streams(), timeout=5)
            streams = self._streams_of(result)
            self.ctx.logger.info(
                "群号解析可用（群聊会话 %d 个），群白名单可以生效" % len(streams)
            )
            self._check_whitelist_entries(streams)
        except Exception as exc:  # noqa: BLE001
            self.ctx.logger.warning(
                "读不到群聊会话（%s）：群白名单无法确认，已配置白名单时画图会一律被拦下"
                "（fail-closed），直到宿主恢复；检查 manifest 的 capabilities 里有没有 "
                "chat.get_group_streams。" % exc
            )

    def _check_whitelist_entries(self, streams: list[dict[str, Any]]) -> None:
        """启动时核对白名单里的群号能不能对上当前活跃的群聊。

        白名单是纯字符串精确匹配（只去首尾空白），填错一个数字不会报错，
        只会让那个群永远开不了画图；更糟的是恰好撞上另一个真实群号，放行错群。
        这里把对不上的群号写进 warning，并列出当前活跃群聊（群号 + 群名）方便对照。
        """
        whitelist = self._group_whitelist()
        if not whitelist:
            return
        known: dict[str, str] = {}
        for item in streams:
            gid = str(item.get("group_id") or "")
            if gid:
                known[gid] = str(item.get("group_name") or "")
        unmatched = sorted(gid for gid in whitelist if gid not in known)
        if not unmatched:
            return
        if not known:
            self.ctx.logger.warning(
                "群白名单里的 %d 个群号暂时对不上任何活跃群聊（当前活跃群聊会话 0 个，"
                "可能还没加载）：%s；稍后可在群聊里确认群号是否填错。"
                % (len(unmatched), "、".join(unmatched))
            )
            return
        active = "、".join(
            f"{gid}（{name}）" if name else gid for gid, name in sorted(known.items())
        )
        self.ctx.logger.warning(
            "群白名单里有 %d 个群号对不上当前活跃的群聊会话：%s；当前活跃群聊：%s。"
            "请核对是否填错群号（填错的群不会被允许画图）。"
            % (len(unmatched), "、".join(unmatched), active)
        )

    def _check_font_families(self, fonts: list[str]) -> None:
        """检查配置的字体族能不能对上，对不上给个明确 warning。

        字体族名写错时渲染器不会报错，只是**画不出文字**（图形正常、文字全空）。
        这里在启动时提醒一次，免得用户对着空白图不知道哪里错了。

        Args:
            fonts: `discover_fonts()` 扫到的字体文件列表。
        """
        try:
            if not fonts:
                self.ctx.logger.warning(
                    "没有找到任何字体文件，图上的文字会整段丢失（图形仍能画）；"
                    "检查插件目录下的 fonts/ 是否完整，或往额外字体目录放字体。"
                )
                return

            extra_fonts = [
                f for f in fonts if os.path.dirname(f) != _bundled_font_dir()
            ]
            if extra_fonts:
                # 有用户自己的字体，族名无法预判，不做判断
                return

            font_cfg = getattr(self.config, "font", None)
            configured = {
                "family": self._font_family(),
                "serif_family": str(getattr(font_cfg, "serif_family", "") or ""),
                "monospace_family": str(
                    getattr(font_cfg, "monospace_family", "") or ""
                ),
            }
            unknown = {
                k: v for k, v in configured.items() if v and v not in BUNDLED_FAMILIES
            }
            if unknown:
                self.ctx.logger.warning(
                    "字体族对不上自带字体，文字可能渲染不出来：%s；"
                    "自带字体族只有 %s。改配置里的字体族，或把对应字体文件放进额外字体目录。"
                    % (
                        "、".join("%s=%s" % (k, v) for k, v in unknown.items()),
                        "、".join(sorted(BUNDLED_FAMILIES)),
                    )
                )
        except Exception as exc:  # noqa: BLE001
            # 自检本身出问题不该影响出图，但也不能一声不响
            try:
                self.ctx.logger.warning("字体族自检失败：%s" % exc)
            except Exception:
                pass

    async def on_unload(self) -> None:
        """插件卸载时执行。"""
        try:
            self.ctx.logger.info("麦麦笔记已卸载")
        except Exception:
            pass

    async def _self_reload_for_config(self) -> None:
        """配置改了以后自动重载自己，让导入期算出来的东西（chat_scope、参数说明）同步。

        `chat_scope` 和工具参数说明都是静态的，而宿主更新配置时只调 `on_config_update`、
        不重新导入模块，所以这里主动请求重载一次。延时是为了让本次配置更新的 RPC 先正常返回。
        """
        global _SELF_RELOAD_SCHEDULED
        if _SELF_RELOAD_SCHEDULED:
            return
        _SELF_RELOAD_SCHEDULED = True
        try:
            import asyncio

            await asyncio.sleep(1.5)
            ok = await self.ctx.component.reload_plugin(_PLUGIN_ID)
            success = bool(ok.get("success")) if isinstance(ok, dict) else bool(ok)
            if success:
                self.ctx.logger.info("配置变化，插件已自动重载")
            else:
                self.ctx.logger.warning(
                    "配置变化后自动重载未成功（%s），请手动重启 MaiBot" % ok
                )
        except Exception as exc:  # noqa: BLE001
            try:
                self.ctx.logger.warning(
                    "配置变化后自动重载失败：%s；请手动重启 MaiBot" % exc
                )
            except Exception:
                pass
        finally:
            _SELF_RELOAD_SCHEDULED = False

    async def on_config_update(
        self, scope: str, config_data: dict[str, Any], version: str
    ) -> None:
        """配置热重载时执行。

        字体目录/字体族改了要清缓存，否则会一直用旧结果。
        """
        del config_data
        _FONT_CACHE.clear()
        try:
            self.ctx.logger.info(
                "麦麦笔记配置已更新 (scope=%s, version=%s)" % (scope, version)
            )
            self._check_font_families(discover_fonts(self._extra_font_dirs()))
            # chat_scope 和工具参数说明都是导入期算出来的，靠自动重载一次来同步
            want = "all" if bool(getattr(self.config.plugin, "allow_group", False)) else "private"
            render = getattr(self.config, "render", None)
            now_render = (
                int(getattr(render, "default_pixel", _DEFAULT_PIXEL) or _DEFAULT_PIXEL),
                int(getattr(render, "min_pixel", _MIN_PIXEL) or _MIN_PIXEL),
                int(getattr(render, "max_pixel", _MAX_PIXEL) or _MAX_PIXEL),
            )
            reasons = []
            if want != _CHAT_SCOPE:
                reasons.append("chat_scope %s→%s" % (_CHAT_SCOPE, want))
            if now_render != _BAKED_RENDER:
                reasons.append(
                    "像素 %s→%s" % (tuple(_BAKED_RENDER), tuple(now_render))
                )
            if reasons:
                self.ctx.logger.info(
                    "%s，正在自动重载插件…" % "；".join(reasons)
                )
                import asyncio

                asyncio.create_task(self._self_reload_for_config())
        except Exception as exc:  # noqa: BLE001
            # 这里吞异常会让"配置改了没生效"变得毫无线索（前面那句"配置已更新"已经打出去了）
            try:
                self.ctx.logger.warning("配置更新处理失败：%s" % exc)
            except Exception:
                pass

    # ---------- Hook：修正回复层的时序误判 ----------

    @HookHandler(
        "maisaka.replyer.before_request",
        name="draw_reply_hint",
        description="本轮刚发过图时，提醒回复模型那张图就是对这句话的回答，别再说「又画」「刚给过」",
        timeout_ms=3000,
    )
    async def draw_reply_hint(
        self, session_id: str = "", extra_prompt: str = "", **kwargs: Any
    ) -> dict[str, Any]:
        """给回复层补一句因果说明。

        宿主的回复生成是独立一次模型调用：历史里已经有她刚发的图，而用户那句话又被标成
        「现在引起你的注意」，于是模型容易读成「图是之前给的 → 他现在又要一张」，
        说出「又画？刚那张不是刚给你了」这种和事实相反的话。

        Args:
            session_id: 当前会话 ID。
            extra_prompt: 宿主已拼好的额外回复要求。

        Returns:
            HookResult 字典；没发过图时直接放行。
        """
        if not session_id:
            return {"action": "continue"}
        sent_at = _RECENT_DRAWS.pop(str(session_id), None)
        if sent_at is None:
            return {"action": "continue"}

        import time as _time

        if _time.monotonic() - sent_at > _RECENT_DRAW_TTL_SEC:
            return {"action": "continue"}

        note = (
            "【本轮已发图】你刚用 draw_svg 把图画好并直接发出去了，"
            "聊天记录末尾那张图就是对这句话的回答，请求已经完成。\n"
            "现在只写一句极简确认（例如「画好了」），也可以不说话；"
            "不要把它当成对方又要一张，不要说「又画」「刚不是给过」这类话。"
        )
        merged = ("%s\n%s" % (extra_prompt, note)) if str(extra_prompt or "").strip() else note
        try:
            self.ctx.logger.info("回复层已注入「本轮已发图」提示")
        except Exception:
            pass
        return {
            "action": "continue",
            "modified_kwargs": {**kwargs, "session_id": session_id, "extra_prompt": merged},
        }

    # ---------- 群聊白名单 ----------

    def _group_whitelist(self) -> set[str]:
        cfg = getattr(self.config, "plugin", None)
        raw = getattr(cfg, "group_whitelist", None) or []
        return {str(x).strip() for x in raw if str(x).strip()}

    def _allow_group(self) -> bool:
        cfg = getattr(self.config, "plugin", None)
        return bool(getattr(cfg, "allow_group", False))

    @staticmethod
    def _streams_of(result: Any) -> list[dict[str, Any]]:
        """把 `chat.get_*_streams` 的返回值统一成列表。

        SDK 会按 `_CAPABILITY_RESULT_KEYS`（`"chat.get_group_streams": "streams"`）
        把 `{"success": True, "streams": [...]}` **解包成裸列表**，不再返回字典。
        两种形状都认，免得换 SDK 版本又炸一次。
        """
        if isinstance(result, dict):
            # 宿主实现内部出错时是**返回** {"success": False, "error": ...}
            # （不是抛异常）；SDK 归一化后会原样变成 dict。
            # 这同样是"查询失败"，不能当空列表 → 私聊 → 放行。
            if result.get("success") is False:
                raise RuntimeError(
                    str(result.get("error") or "chat.get_group_streams 返回失败")
                )
            streams = result.get("streams")
            return streams if isinstance(streams, list) else []
        if isinstance(result, list):
            return result
        raise TypeError(
            "chat.get_group_streams 返回了意外类型: %s" % type(result).__name__
        )

    async def _session_group_id(self, session_id: str) -> str | None:
        """查会话所属群号。

        Args:
            session_id: 会话 ID（与 stream_id 相同）。

        Returns:
            群号；**空字符串**表示确认不是群聊（私聊）；
            **None** 表示查询失败、无法判断——调用方不能把它当私聊放行，
            要按「白名单未命中」处理（fail-closed）。
        """
        key = str(session_id or "")
        if not key:
            return None

        import time as _time

        cached = _SESSION_GROUP_CACHE.get(key)
        if cached is not None and _time.monotonic() - cached[1] < _SESSION_GROUP_TTL_SEC:
            return cached[0]

        group_id = ""
        resolved = False
        try:
            result = await self.ctx.chat.get_group_streams()
            streams = self._streams_of(result)
            resolved = True
            for item in streams:
                if str(item.get("stream_id") or "") == key:
                    group_id = str(item.get("group_id") or "")
                    break
        except Exception:
            group_id = ""

        # 只有"真的查成功了"才缓存：
        # - 查成功但没匹配到，多半是私聊，缓存空串能省掉后续每次画的 RPC；
        # - 查失败**不缓存**，否则一次异常会让白名单状态错整整 5 分钟。
        # 时间戳在查询**返回之后**取，缓存期才是完整的 TTL。
        if resolved:
            _SESSION_GROUP_CACHE[key] = (group_id, _time.monotonic())
            return group_id
        return None

    # ---------- Hook：群聊白名单 ----------

    @HookHandler(
        "maisaka.planner.before_request",
        name="hide_gated_tools_in_unlisted_group",
        description="白名单外的群聊里，把画图工具从本轮工具表里摘掉",
        timeout_ms=4000,
    )
    async def hide_gated_tools_in_unlisted_group(
        self, session_id: str = "", tool_definitions: list | None = None, **kwargs: Any
    ) -> dict[str, Any]:
        """按白名单过滤本轮工具表。

        只有「总开关打开 + 白名单非空 + 当前是群聊 + 群号不在白名单」时才摘除，
        其它情况一律放行（私聊、白名单为空、总开关关闭都不动）。

        **查询失败（`_session_group_id()` 返回 None）时按受限处理（fail-closed）**：
        白名单已配置却确认不了会话类型，不能当私聊放行，本轮摘掉受控工具。

        Args:
            session_id: 当前会话 ID。
            tool_definitions: 本轮准备发给 planner 的工具定义列表。

        Returns:
            HookResult 字典。
        """
        if not isinstance(tool_definitions, list) or not session_id:
            return {"action": "continue"}
        if not self._allow_group():
            return {"action": "continue"}
        whitelist = self._group_whitelist()
        if not whitelist:
            return {"action": "continue"}

        group_id = await self._session_group_id(session_id)
        # 空串 = 确认是私聊：白名单只管群聊，放行。
        # 群号且在白名单内：放行。
        # 其它（群号不在白名单 / None 查询失败）：fail-closed，摘掉受控工具。
        if group_id == "" or (group_id is not None and group_id in whitelist):
            return {"action": "continue"}

        kept = [
            item
            for item in tool_definitions
            if (item.get("function") or {}).get("name") not in _GROUP_GATED_TOOLS
        ]
        if len(kept) == len(tool_definitions):
            return {"action": "continue"}

        try:
            if group_id is None:
                self.ctx.logger.warning(
                    "查不到会话所属群号，白名单无法确认：本轮按受限处理，不提供画图工具"
                )
            else:
                self.ctx.logger.info(
                    "群 %s 不在白名单内，本轮不提供画图工具" % group_id
                )
        except Exception:
            pass
        return {
            "action": "continue",
            "modified_kwargs": {
                **kwargs,
                "session_id": session_id,
                "tool_definitions": kept,
            },
        }

    # ---------- 内部工具 ----------

    def _extra_font_dirs(self) -> list[str]:
        """额外字体目录：用户配置的在前，宿主数据目录下的 fonts/ 在后。

        自带字体已经够用，这条只是让"把字体丢进插件数据目录"也能生效，
        不依赖实例装在 `~/maibot` 这个假设。
        """
        font_cfg = getattr(self.config, "font", None)
        dirs = [str(d) for d in (getattr(font_cfg, "extra_dirs", None) or []) if str(d).strip()]
        try:
            dirs.append(os.path.join(str(self.ctx.paths.data_dir), "fonts"))
        except Exception:
            pass
        return dirs

    def _font_family(self) -> str:
        font_cfg = getattr(self.config, "font", None)
        return str(getattr(font_cfg, "family", "") or "Noto Sans SC")

    def _font_kwargs(self) -> dict[str, Any]:
        """渲染器的字体参数。

        三族分开映射，SVG 里写 `font-family="serif"` / `"monospace"` 就能换风格。
        没有字体文件时返回空字典（此时文字会被丢弃，但形状仍正常）。
        """
        files = discover_fonts(self._extra_font_dirs())
        if not files:
            return {}

        font_cfg = getattr(self.config, "font", None)
        default_family = self._font_family()
        serif = str(getattr(font_cfg, "serif_family", "") or "Noto Serif SC")
        mono = str(getattr(font_cfg, "monospace_family", "") or "Noto Sans Mono CJK SC")
        return {
            "font_files": files,
            "font_family": default_family,
            "sans_serif_family": default_family,
            "serif_family": serif,
            "monospace_family": mono,
        }

    def _resolve_pixel(self, size: int | None) -> int:
        """决定这次渲染的长边像素。

        优先级：模型显式指定 > 配置默认值；并夹在 [min_pixel, max_pixel] 之间。

        Args:
            size: 模型在工具参数里给的目标长边，None/0/负数表示没指定。

        Returns:
            实际使用的长边像素。
        """
        render = getattr(self.config, "render", None)
        default = int(getattr(render, "default_pixel", 1280) or 1280)
        lo = int(getattr(render, "min_pixel", 320) or 320)
        hi = int(getattr(render, "max_pixel", 2048) or 2048)
        if lo > hi:
            lo, hi = hi, lo

        target = default
        try:
            if size is not None and int(size) > 0:
                target = int(size)
        except (TypeError, ValueError):
            target = default

        return max(lo, min(hi, target))

    # ---------- 归档 ----------

    def _archive_cfg(self) -> Any:
        return getattr(self.config, "archive", None)

    def _archive_dir(self) -> str:
        """归档目录：留空时用宿主分配的数据目录，避免写死实例位置。

        以前默认写死 `~/maibot/data/...`，等于假设实例就装在 `~/maibot`；
        Windows 用户装在别的盘时，归档会落到用户主目录下一个找不到的地方。
        """
        cfg = self._archive_cfg()
        raw = str(getattr(cfg, "dir", "") or "").strip()
        if raw:
            return os.path.expanduser(raw)
        try:
            return os.path.join(str(self.ctx.paths.data_dir), "drawings")
        except Exception:
            # 拿不到宿主路径时退回旧位置，至少不会崩
            return os.path.expanduser("~/maibot/data/maimai-notes/drawings")

    @staticmethod
    def _slugify(text: str, limit: int = 24) -> str:
        """把描述压成适合做文件名的短串。

        除了 Windows 上非法的 `\\ / : * ? " < > |`，还清掉控制字符（0x00–0x1F、0x7F）——
        它们在 Windows 文件名里同样非法，模型偶尔会带出这类不可见字符。
        """
        cleaned = re.sub(r'[\x00-\x1f\x7f\s/\\:*?"<>|]+', "_", (text or "").strip())
        cleaned = cleaned.strip("._")
        return cleaned[:limit] if cleaned else "drawing"

    def _save_drawing(self, png_data: bytes, description: str) -> str | None:
        """把画好的图另存一份到归档目录。

        Args:
            png_data: PNG 字节。
            description: 模型给的描述，用来做文件名后缀。

        Returns:
            保存后的绝对路径；未启用或失败时返回 None（失败不影响出图）。
        """
        cfg = self._archive_cfg()
        if cfg is None or not bool(getattr(cfg, "enabled", True)):
            return None

        try:
            import datetime

            directory = self._archive_dir()
            os.makedirs(directory, exist_ok=True)
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            base = "%s-%s" % (stamp, self._slugify(description))
            path = os.path.join(directory, base + ".png")
            # 同一秒画两张会撞名，加序号避开（序号后缀仍符合清理用的文件名规则）
            index = 2
            while os.path.exists(path) and index <= 99:
                path = os.path.join(directory, "%s-%d.png" % (base, index))
                index += 1
            with open(path, "wb") as fh:
                fh.write(png_data)
            return path
        except Exception as exc:  # noqa: BLE001
            try:
                self.ctx.logger.warning("画作归档失败: %s" % exc)
            except Exception:
                pass
            return None

    def _cleanup_archive(self) -> dict[str, Any]:
        """按配置清理旧画作（默认关闭）。

        两条规则先到先算：超过 `max_days` 的删掉；剩下的若还多于 `max_count`，
        再从最老的开始删。只处理本插件写入的 `*.png`。

        Returns:
            {"removed": n, "kept": n, "skipped": reason}
        """
        cfg = self._archive_cfg()
        if cfg is None or not bool(getattr(cfg, "enabled", True)):
            return {"removed": 0, "kept": 0, "skipped": "archive disabled"}
        if not bool(getattr(cfg, "cleanup_enabled", False)):
            return {"removed": 0, "kept": 0, "skipped": "cleanup disabled"}

        try:
            import datetime

            directory = self._archive_dir()
            if not os.path.isdir(directory):
                return {"removed": 0, "kept": 0, "skipped": "no dir"}

            entries: list[tuple[float, str]] = []
            for name in os.listdir(directory):
                # 只认本插件写出来的文件名，别人的 PNG 一律不碰
                if not _ARCHIVE_FILENAME_RE.match(name):
                    continue
                full = os.path.join(directory, name)
                if os.path.isfile(full):
                    entries.append((os.path.getmtime(full), full))
            entries.sort()  # 最老在前

            max_days = max(1, int(getattr(cfg, "max_days", 30) or 30))
            max_count = max(1, int(getattr(cfg, "max_count", 100) or 100))
            cutoff = (datetime.datetime.now() - datetime.timedelta(days=max_days)).timestamp()

            removed = 0
            survivors: list[tuple[float, str]] = []
            for mtime, full in entries:
                if mtime < cutoff:
                    try:
                        os.remove(full)
                        removed += 1
                    except OSError:
                        survivors.append((mtime, full))
                else:
                    survivors.append((mtime, full))

            # 数量超限：从最老的开始删
            overflow = len(survivors) - max_count
            if overflow > 0:
                remaining: list[tuple[float, str]] = []
                for index, item in enumerate(survivors):
                    if index < overflow:
                        try:
                            os.remove(item[1])
                            removed += 1
                            continue
                        except OSError:
                            # 删不掉就留在幸存者里，否则 kept 会少报（和按天数删那段保持一致）
                            pass
                    remaining.append(item)
                survivors = remaining

            return {"removed": removed, "kept": len(survivors)}
        except Exception as exc:  # noqa: BLE001
            try:
                self.ctx.logger.warning("画作清理失败: %s" % exc)
            except Exception:
                pass
            return {"removed": 0, "kept": 0, "skipped": "error: %s" % exc}

    _LENGTH_RE = re.compile(r"^\s*([\d.]+)\s*([a-zA-Z%]*)\s*$")
    _RELATIVE_UNITS = frozenset({"%", "em", "ex", "rem", "vw", "vh", "vmin", "vmax"})

    @staticmethod
    def _attr_span(attrs_text: str, name: str):
        """在 SVG 根标签的属性串里定位一个属性。

        同时认双引号、单引号、无引号三种写法；`stroke-width` 这类带前缀的属性不会被误认成
        `width`（前面加负向后顾断言排除 `-` 和字母数字）。

        Args:
            attrs_text: `<svg ...>` 里 `svg` 之后、`>` 之前的那段。
            name: 属性名（大小写不敏感）。

        Returns:
            (start, end, value, quote)；找不到返回 None。
        """
        pattern = re.compile(
            r"(?i)(?<![\w-])"
            + re.escape(name)
            + r"\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s\"'>]+))"
        )
        match = pattern.search(attrs_text)
        if match is None:
            return None
        value = next((g for g in match.groups() if g is not None), "")
        if match.group(1) is not None:
            quote = '"'
        elif match.group(2) is not None:
            quote = "'"
        else:
            quote = ""
        return match.start(), match.end(), value, quote

    @classmethod
    def _length_value(cls, raw: str) -> float | None:
        """把 width/height 解析成绝对像素。

        百分比、em 这类相对单位无法在不知道画布时换算，返回 None 交给 viewBox 兜底——
        否则 `width="100%"` 会被当成 100 参与计算，把图拉变形。

        Args:
            raw: 属性原始值，例如 "800"、"800px"、"100%"。

        Returns:
            绝对像素值；相对单位或解析失败返回 None。
        """
        match = cls._LENGTH_RE.match(raw or "")
        if match is None:
            return None
        if (match.group(2) or "").lower() in cls._RELATIVE_UNITS:
            return None
        try:
            return float(match.group(1))
        except ValueError:
            return None

    @classmethod
    def _svg_has_size(cls, svg_code: str) -> bool:
        """SVG 里有没有任何能定尺寸的信息（width / height / viewBox）。

        三个都没有时 resvg 会按默认 100×100 渲染，`size` 参数不起作用——
        图会莫名其妙地很小，所以调用方要据此给一句提示。
        """
        tag_match = re.search(r"<svg\b([^>]*)>", svg_code, flags=re.IGNORECASE)
        if tag_match is None:
            return False
        attrs_text = tag_match.group(1)
        return any(
            cls._attr_span(attrs_text, name) is not None
            for name in ("width", "height", "viewBox")
        )

    @classmethod
    def _apply_max_pixel(cls, svg_code: str, max_pixel: int) -> str:
        """把 SVG 输出尺寸等比缩放到长边等于 max_pixel。

        只改 `width` / `height` / `viewBox`，其余属性原样保留（含单引号、无引号写法）；
        宽高缺失或写成相对单位时，退回 viewBox 的比例。

        Args:
            svg_code: 原始 SVG。
            max_pixel: 目标长边像素。

        Returns:
            改写后的 SVG；无法判断尺寸时原样返回。
        """
        max_pixel = max(1, int(max_pixel))

        tag_match = re.search(r"<svg\b([^>]*)>", svg_code, flags=re.IGNORECASE)
        if tag_match is None:
            return svg_code
        attrs_text = tag_match.group(1)

        width_attr = cls._attr_span(attrs_text, "width")
        height_attr = cls._attr_span(attrs_text, "height")
        viewbox_attr = cls._attr_span(attrs_text, "viewBox")

        base_width = cls._length_value(width_attr[2]) if width_attr else None
        base_height = cls._length_value(height_attr[2]) if height_attr else None

        viewbox_width: float | None = None
        viewbox_height: float | None = None
        if viewbox_attr is not None:
            parts = str(viewbox_attr[2]).split()
            if len(parts) == 4:
                try:
                    viewbox_width = float(parts[2])
                    viewbox_height = float(parts[3])
                except ValueError:
                    pass

        has_wh = (
            base_width is not None
            and base_height is not None
            and base_width > 0
            and base_height > 0
        )
        if not has_wh:
            # 宽高缺失或是相对单位：用 viewBox 的比例补，两个属性都要重写
            if (
                viewbox_width is not None
                and viewbox_height is not None
                and viewbox_width > 0
                and viewbox_height > 0
            ):
                base_width, base_height = viewbox_width, viewbox_height
            else:
                return svg_code

        scale = max_pixel / max(base_width, base_height)
        if scale <= 0:
            return svg_code

        def format_number(value: float) -> str:
            numeric = float(value)
            return (
                str(int(round(numeric)))
                if numeric.is_integer()
                else f"{numeric:.2f}".rstrip("0").rstrip(".")
            )

        appends: list[tuple[str, str]] = []
        if viewbox_attr is None:
            appends.append(
                (
                    "viewBox",
                    "0 0 %s %s"
                    % (format_number(base_width), format_number(base_height)),
                )
            )

        new_attrs = attrs_text
        for name, value in (
            ("width", format_number(base_width * scale)),
            ("height", format_number(base_height * scale)),
        ):
            span = cls._attr_span(new_attrs, name)
            if span is None:
                appends.append((name, value))
            else:
                new_attrs = new_attrs[: span[0]] + f'{name}="{value}"' + new_attrs[span[1] :]

        if appends:
            body = new_attrs.rstrip()
            tail = ""
            if body.endswith("/"):  # <svg .../> 的自闭合斜杠要留在最后
                body = body[:-1].rstrip()
                tail = " /"
            new_attrs = body + "".join(f' {n}="{v}"' for n, v in appends) + tail

        return (
            svg_code[: tag_match.start()]
            + "<svg"
            + new_attrs
            + ">"
            + svg_code[tag_match.end() :]
        )

    @staticmethod
    def _optimize_svg(svg_code: str) -> str:
        """去掉多余缩进与空行，减小体积。"""
        return "\n".join(line.strip() for line in svg_code.split("\n") if line.strip())

    def _svg_to_png_bytes(self, svg_code: str) -> bytes:
        """SVG 转 PNG 字节。

        Raises:
            ImportError: 未安装 resvg-py。
        """
        try:
            import resvg_py
        except ImportError as exc:
            raise ImportError(
                "缺少依赖 resvg-py，请执行：pip install resvg-py"
            ) from exc

        background: str | None = None
        render = getattr(self.config, "render", None)
        if render is not None and getattr(render, "background_enabled", True):
            background = getattr(render, "background_color", "#ffffff") or None

        return resvg_py.svg_to_bytes(
            svg_string=svg_code,
            background=background,
            **self._font_kwargs(),
        )

    # ---------- 工具 ----------

    @Tool(
        "draw_svg",
        brief_description="画图：把想法画成简笔画、示意图或流程图，直接发到聊天里。",
        detailed_description=(
            "适合草图、示意图、流程图、对比图、关系图、简笔画这类「用图说清楚更省事」的场合。\n"
            "你自己写 SVG 代码（必须含 <svg> 根标签和 width/height），"
            "本工具渲染成 PNG 直接发到聊天，支持中文。\n"
            "符号用 ✓ ★ → ●，彩色 emoji 渲染不出来别用；字体写 serif 是宋体、monospace 是中文等宽。\n"
            f"可传 size 指定长边像素（默认 {_DEFAULT_PIXEL}；内容多、字多就调大）。"
            "不要把 SVG 源码贴给对方，也不要输出「/svg xxx」这类命令文本。"
        ),
        parameters=[
            ToolParameterInfo(
                name="svg_code",
                param_type=ToolParamType.STRING,
                description="完整的 SVG/XML 代码，必须含 <svg> 根标签并设置 width/height。",
                required=True,
            ),
            ToolParameterInfo(
                name="description",
                param_type=ToolParamType.STRING,
                description="这张图画的是什么，一句话即可（可选，会用作归档文件名）。",
                required=False,
            ),
            ToolParameterInfo(
                name="size",
                param_type=ToolParamType.INTEGER,
                description=_SIZE_DESC,
                required=False,
            ),
        ],
        visibility="deferred",
        chat_scope=_CHAT_SCOPE,
    )
    async def draw_svg(
        self,
        svg_code: str,
        description: str = "",
        size: int | None = None,
        stream_id: str = "",
        **kwargs: Any,
    ) -> dict[str, Any]:
        """画一张图并发送。"""
        del kwargs

        try:
            # 兜底：工具可能已通过 tool_search 留在上下文里，群聊权限在这里再拦一次
            if stream_id:
                gid = await self._session_group_id(str(stream_id))
                reason = ""
                if gid is None:
                    # 查询失败：无法判断是私聊还是群聊。
                    # 不能当私聊放行（fail-closed）：先不画，等宿主恢复。
                    reason = "暂时确认不了这个会话能不能画图（群白名单查不到会话信息）"
                elif gid:
                    wl = self._group_whitelist()
                    if not self._allow_group():
                        reason = "群聊默认不可用"
                    elif wl and gid not in wl:
                        reason = "这个群不在画图白名单里"
                if reason:
                    try:
                        if gid is None:
                            self.ctx.logger.warning("群白名单查询失败，暂不画图：%s" % reason)
                        else:
                            self.ctx.logger.info("群 %s 不可画图：%s" % (gid, reason))
                    except Exception:
                        pass
                    return {"content": "%s，这次不画。" % reason, "status": "error"}

            pixel = self._resolve_pixel(size)

            optimized = self._optimize_svg(svg_code)
            has_size = self._svg_has_size(optimized)
            optimized = self._apply_max_pixel(optimized, pixel)

            png_data = self._svg_to_png_bytes(optimized)
            image_b64 = base64.b64encode(png_data).decode("utf-8")

            # 先归档（宿主的 data/images 只留 14 天），再按需清理旧图
            saved_to = self._save_drawing(png_data, description)
            cleanup = self._cleanup_archive()
            if cleanup.get("removed"):
                try:
                    self.ctx.logger.info(
                        "画作清理：删除 %s 张，保留 %s 张"
                        % (cleanup["removed"], cleanup.get("kept"))
                    )
                except Exception:
                    pass

            if stream_id:
                await self.ctx.send.image(image_b64, stream_id)
                import time as _time

                _RECENT_DRAWS[str(stream_id)] = _time.monotonic()
                # 没写尺寸时 resvg 按默认 100×100 渲染，size 参数等于白给；说一句免得她不知道为什么图小
                size_note = (
                    ""
                    if has_size
                    else "⚠️ 这张 SVG 没写 width/height/viewBox，只能按默认 100×100 渲染，"
                    "size 没生效。下次记得在 <svg> 上带尺寸。\n"
                )
                return {
                    "content": size_note
                    + (
                        "✅ 已画好并直接发到聊天里（长边 %dpx）。\n"
                        "这张图就是**对方这次要求的回答**：顺序是「对方提出要图 → 你现在发出了这张图」，"
                        "请求已经完成，不用再做任何事。\n"
                        "【重要】\n"
                        "1. 不要再调用本工具、不要重复发图、不要贴 SVG 源码。\n"
                        "2. 回复只需一句极简确认（例如「画好了」），也可以干脆不说话。\n"
                        "3. 聊天记录末尾那张图就是刚刚这张。不要把它理解成"
                        "「对方又要求再画一张」或「这是之前给的旧图」；"
                        "不要说「又画」「刚不是给过」这类话。\n"
                        "4. 说「画」不要说「生成」。"
                    )
                    % pixel,
                    "status": "success",
                    "pixel": pixel,
                    "saved_to": saved_to,
                    "image_sent": True,
                }

            return {
                "content": (
                    "✅ 图已渲染完成（长边 %dpx），但没有 stream_id，未发送；"
                    "图片数据在 image_base64 里。\n描述: %s"
                    % (pixel, description or "无")
                ),
                "status": "success",
                "pixel": pixel,
                "saved_to": saved_to,
                "svg_code": optimized,
                "image_base64": image_b64,
                "image_sent": False,
            }

        except ImportError as exc:
            return {"content": str(exc), "status": "error"}
        except Exception as exc:  # noqa: BLE001
            try:
                self.ctx.logger.error("画图失败: %s" % exc)
            except Exception:
                pass
            return {"content": "❌ 画图失败: %s" % exc, "status": "error"}


def create_plugin() -> MaiMaiNotesPlugin:
    """创建插件实例。"""
    return MaiMaiNotesPlugin()
