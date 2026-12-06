"""麦麦笔记 —— 让麦麦把自己的想法落成看得见的东西。

当前能力：画图（SVG → PNG 直接发到聊天）。
后续规划：文档（把整理好的内容存成可回看的笔记）。

设计要点：
1. **字体必须显式传**。不少机器/容器里没有可用字体（`fc-list` 为空、
   `/usr/share/fonts` 不存在），而 resvg 在 SVG 未写 `font-family`
   时需要一个默认字体族，缺了就整段丢字（形状正常、文字全没）。
   所以这里扫描字体目录，把 `font_files` 和四个 `*_family` 一起传下去。
2. **工具走按需检索**（不设 `core_tool`）。画图不是每轮都用，常驻会白占 prompt token；
   deferred 之后由 `tool_search` 按名称/关键词捞出来。因此**描述里必须写清中文关键词**
   （画、草图、示意图、流程图、简笔画、图标），否则她搜不到。
"""

import base64
import glob
import os
import re
from typing import Any

from maibot_sdk import Field, MaiBotPlugin, PluginConfigBase, Tool
from maibot_sdk.types import ToolParameterInfo, ToolParamType

DEFAULT_FONT_DIRS = (
    "~/maibot/data/fonts",
    "~/.local/share/fonts",
    "~/.fonts",
    "/usr/local/share/fonts",
    "/usr/share/fonts",
)

_FONT_CACHE: dict[tuple[str, ...], list[str]] = {}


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


_CHAT_SCOPE = _resolve_chat_scope()

_PLUGIN_ID = "local.maimai-notes"
_SELF_RELOAD_SCHEDULED = False


def discover_fonts(extra_dirs: list[str] | None = None) -> list[str]:
    """扫描字体目录，返回字体文件绝对路径列表（按目录组合缓存）。

    Args:
        extra_dirs: 额外目录，排在默认目录之前。

    Returns:
        字体文件路径列表；没有任何字体时返回空列表。
    """
    dirs = [os.path.expanduser(d) for d in (extra_dirs or [])] + [
        os.path.expanduser(d) for d in DEFAULT_FONT_DIRS
    ]
    dirs = list(dict.fromkeys([d for d in dirs if d]))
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


class PluginSectionConfig(PluginConfigBase):
    """插件基础配置。"""

    __ui_label__ = "插件"
    __ui_icon__ = "package"
    __ui_order__ = 0

    enabled: bool = Field(default=True, description="是否启用插件")
    config_version: str = Field(default="0.5.0", description="配置版本")
    allow_group: bool = Field(
        default=False,
        description=(
            "是否允许在群聊里画图。默认关闭时工具对群聊完全不可见（只在私聊可见）。"
            "改动后插件会自动重载；若没生效则重启 MaiBot。"
        ),
    )


class RenderSectionConfig(PluginConfigBase):
    """渲染配置。"""

    __ui_label__ = "渲染"
    __ui_icon__ = "image"
    __ui_order__ = 1

    default_pixel: int = Field(
        default=1280,
        description="默认长边像素。模型没指定大小时用这个值；宽高比由模型决定，长边会精确缩放到此值。",
    )
    min_pixel: int = Field(
        default=320,
        description="允许的最小长边。模型指定更小的会被抬到这个值。",
    )
    max_pixel: int = Field(
        default=2560,
        description="允许的最大长边。模型指定更大的会被压到这个值（防渲染过慢/图片过大）。",
    )
    background_enabled: bool = Field(default=True, description="是否填充默认背景色")
    background_color: str = Field(
        default="#ffffff", description="默认背景色（颜色名或十六进制）"
    )


class ArchiveSectionConfig(PluginConfigBase):
    """画作归档配置。

    宿主的 `data/images` 只保留 14 天（`image_file_retention_days`），
    且清理不看 `images.is_locked`。想留住她画过的东西，就得自己存一份。
    """

    __ui_label__ = "归档"
    __ui_icon__ = "folder"
    __ui_order__ = 2

    enabled: bool = Field(default=True, description="是否把每次画好的图另存一份")
    dir: str = Field(
        default="~/maibot/data/maimai-notes/drawings",
        description="归档目录。默认在宿主图片缓存之外，不受它的 14 天清理影响",
    )
    cleanup_enabled: bool = Field(
        default=False,
        description="是否自动清理旧图。默认关闭，关闭时归档只增不减",
    )
    max_days: int = Field(
        default=30,
        description="超过这个天数的旧图会被清理（仅在 cleanup_enabled=true 时生效）",
    )
    max_count: int = Field(
        default=100,
        description="最多保留多少张；超出时从最老的开始删（仅在 cleanup_enabled=true 时生效）",
    )


class FontSectionConfig(PluginConfigBase):
    """字体配置。

    机器上有系统字体时可留空；没有系统字体时，把字体文件放进这些目录即可，
    插件会把它们显式交给渲染器（否则文字会整段丢失）。
    """

    __ui_label__ = "字体"
    __ui_icon__ = "text"
    __ui_order__ = 3

    extra_dirs: list[str] = Field(
        default_factory=list,
        description="额外的字体目录，优先级高于内置默认目录（~/maibot/data/fonts 等）",
    )
    family: str = Field(
        default="Noto Sans CJK SC",
        description="默认字体族名。会同时用作 font-family 缺失时的兜底，以及 sans-serif/serif/monospace 的映射",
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

    async def on_unload(self) -> None:
        """插件卸载时执行。"""
        try:
            self.ctx.logger.info("麦麦笔记已卸载")
        except Exception:
            pass

    async def _self_reload_for_scope(self) -> None:
        """改完 allow_group 后自动重载自己，让新的 chat_scope 生效。

        `chat_scope` 是静态装饰器参数，而宿主更新配置时只调 `on_config_update`、不重新导入模块，
        所以这里主动请求重载一次。延时是为了让本次配置更新的 RPC 先正常返回。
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
                self.ctx.logger.info("allow_group 变更，插件已自动重载")
            else:
                self.ctx.logger.warning(
                    "allow_group 变更后自动重载未成功（%s），请手动重启 MaiBot" % ok
                )
        except Exception as exc:  # noqa: BLE001
            try:
                self.ctx.logger.warning(
                    "allow_group 变更后自动重载失败：%s；请手动重启 MaiBot" % exc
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
            # chat_scope 是静态装饰器参数，靠自动重载一次来同步
            want = "all" if bool(getattr(self.config.plugin, "allow_group", False)) else "private"
            if want != _CHAT_SCOPE:
                self.ctx.logger.info(
                    "allow_group 需要从 %s 变为 %s，正在自动重载插件…" % (_CHAT_SCOPE, want)
                )
                import asyncio

                asyncio.create_task(self._self_reload_for_scope())
        except Exception:
            pass

    # ---------- 内部工具 ----------

    def _extra_font_dirs(self) -> list[str]:
        font_cfg = getattr(self.config, "font", None)
        return list(getattr(font_cfg, "extra_dirs", None) or [])

    def _font_family(self) -> str:
        font_cfg = getattr(self.config, "font", None)
        return str(getattr(font_cfg, "family", "") or "Noto Sans CJK SC")

    def _font_kwargs(self) -> dict[str, Any]:
        """渲染器的字体参数。

        没有字体文件时返回空字典（此时文字会被丢弃，但形状仍正常）。
        """
        files = discover_fonts(self._extra_font_dirs())
        if not files:
            return {}
        family = self._font_family()
        return {
            "font_files": files,
            "font_family": family,
            "sans_serif_family": family,
            "serif_family": family,
            "monospace_family": family,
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
        cfg = self._archive_cfg()
        raw = str(getattr(cfg, "dir", "") or "~/maibot/data/maimai-notes/drawings")
        return os.path.expanduser(raw)

    @staticmethod
    def _slugify(text: str, limit: int = 24) -> str:
        """把描述压成适合做文件名的短串。"""
        cleaned = re.sub(r"[\s/\\:*?\"<>|]+", "_", (text or "").strip())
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
            filename = "%s-%s.png" % (stamp, self._slugify(description))
            path = os.path.join(directory, filename)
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
                if not name.lower().endswith(".png"):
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
                for _mtime, full in survivors[:overflow]:
                    try:
                        os.remove(full)
                        removed += 1
                    except OSError:
                        pass
                survivors = survivors[overflow:]

            return {"removed": removed, "kept": len(survivors)}
        except Exception as exc:  # noqa: BLE001
            try:
                self.ctx.logger.warning("画作清理失败: %s" % exc)
            except Exception:
                pass
            return {"removed": 0, "kept": 0, "skipped": "error: %s" % exc}

    @staticmethod
    def _apply_max_pixel(svg_code: str, max_pixel: int) -> str:
        """把 SVG 输出尺寸等比缩放到长边等于 max_pixel。"""
        max_pixel = max(1, int(max_pixel))

        tag_match = re.search(r"<svg\b([^>]*)>", svg_code, flags=re.IGNORECASE)
        if not tag_match:
            return svg_code
        attrs_text = tag_match.group(1)

        attrs: dict[str, str] = {}
        for attr_match in re.finditer(r'([\w:.-]+)\s*=\s*"([^"]*)"', attrs_text):
            attrs[attr_match.group(1)] = attr_match.group(2)

        def to_number(value: str) -> float | None:
            number_match = re.match(r"([\d.]+)", value.strip())
            return float(number_match.group(1)) if number_match else None

        width = to_number(attrs.get("width", ""))
        height = to_number(attrs.get("height", ""))
        viewbox = attrs.get("viewBox") or attrs.get("viewbox")
        viewbox_width: float | None = None
        viewbox_height: float | None = None
        if viewbox:
            parts = str(viewbox).split()
            if len(parts) == 4:
                try:
                    viewbox_width = float(parts[2])
                    viewbox_height = float(parts[3])
                except ValueError:
                    pass

        base_width = width if width is not None else viewbox_width
        base_height = height if height is not None else viewbox_height
        if base_width is None or base_height is None or base_width <= 0 or base_height <= 0:
            return svg_code

        scale = max_pixel / max(base_width, base_height)
        if scale <= 0:
            return svg_code

        def format_number(value: float) -> str:
            return (
                str(int(round(value)))
                if value.is_integer()
                else f"{value:.2f}".rstrip("0").rstrip(".")
            )

        attrs["width"] = format_number(base_width * scale)
        attrs["height"] = format_number(base_height * scale)
        if "viewBox" not in attrs and "viewbox" not in attrs:
            attrs["viewBox"] = f"0 0 {format_number(base_width)} {format_number(base_height)}"

        new_attrs_text = " " + " ".join(f'{key}="{value}"' for key, value in attrs.items())
        return svg_code[: tag_match.start()] + "<svg" + new_attrs_text + ">" + svg_code[tag_match.end():]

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
            "适合草图、示意图、流程图、对比图、关系图这类「用图说清楚更省事」的场合。\n"
            "你自己写 SVG 代码（必须含 <svg> 根标签和 width/height），本工具渲染成 PNG 直接发到聊天，"
            "支持中文标注。\n"
            "可传 size 指定长边像素（默认 1280；内容多、字多就调大）。"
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
                description="这张图画的是什么，一句话即可（可选，用于日志与描述）。",
                required=False,
            ),
            ToolParameterInfo(
                name="size",
                param_type=ToolParamType.INTEGER,
                description=(
                    "目标长边像素（可选）。不传用默认值；内容多、字多、要看细节时调大（如 1600~2048），"
                    "小图标/轻量示意可调小（如 480~800）。超出配置上下限会被夹住。"
                ),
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
            pixel = self._resolve_pixel(size)

            optimized = self._optimize_svg(svg_code)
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
                return {
                    "content": (
                        "✅ 图已画好（长边 %dpx）并直接发出去了。\n"
                        "【重要】图已经发出，不要重复发送、不要再调用本工具、不要贴 SVG 源码。"
                        "回复只写一句极简确认（例如「画好了」），或者干脆不说话。"
                        "说「画」不要说「生成」。"
                    ) % pixel,
                    "status": "success",
                    "pixel": pixel,
                    "saved_to": saved_to,
                    "svg_code": optimized,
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
