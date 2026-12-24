import asyncio
import logging
import re
from typing import Optional

import discord
from discord.ext import commands
from discord.ui import View

from internal import utils
from internal.guild_config import config_store
from internal.module_schemas import TraceLinkWarningConfig

FB_SHARE_PATTERN = re.compile(r"https?://(?:www\.|m\.)?(?:facebook|fb)\.com/share/(?:p/)?([A-Za-z0-9]{5,})(?:[/?#]|$)")
IG_SHORTCODE_PATTERN = re.compile(
    r"https?://(?:www\.)?instagram\.com/(?:[^/\s]+/)?(?:p|reel|reels|tv|share)/([A-Za-z0-9_-]{5,})(?:[/?#]|$)"
)
X_STATUS_PATTERN = re.compile(r"https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/[^/\s]+/status/(\d+)(?:[/?#]|$)")
FIX_TWEET_HISTORY_LIMIT = 50


def _build_shortcode_matcher(mode: str, content: str) -> Optional[re.Pattern[str]]:
    if mode == "ig":
        match = IG_SHORTCODE_PATTERN.search(content)
        if match is not None:
            shortcode = match.group(1)
            return re.compile(rf"/(?:p|reel|reels|tv|share)/{re.escape(shortcode)}(?:[/?#\s]|$)")
        x_match = X_STATUS_PATTERN.search(content)
        if x_match is not None:
            status_id = x_match.group(1)
            return re.compile(rf"/status/{re.escape(status_id)}(?:[/?#\s]|$)")
        return None
    if mode == "fb":
        match = FB_SHARE_PATTERN.search(content)
        if match is not None:
            shortcode = match.group(1)
            return re.compile(rf"/share/(?:p/)?{re.escape(shortcode)}(?:[/?#\s]|$)")
        return None
    return None


class TraceLinkWarningView(View):
    def __init__(
        self,
        logger: logging.Logger,
        message: discord.Message,
        *,
        mode: str,
        fix_tweet_bot_id: Optional[int],
    ):
        super().__init__(timeout=300)
        self.logger = logger
        self.message = message
        self.mode = mode
        self.fix_tweet_bot_id = fix_tweet_bot_id
        self._handled = False

    @discord.ui.button(label="刪除訊息", style=discord.ButtonStyle.red)
    async def delete_message_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if interaction.user != self.message.author:
            await interaction.response.send_message("❌ 僅訊息發送者可以刪除該訊息。", ephemeral=True)
            return

        if self._handled:
            if not interaction.response.is_done():
                await interaction.response.send_message("❌ 此警告已處理。", ephemeral=True)
            return

        self._handled = True
        self.disable_all_items()
        self.stop()

        if not interaction.response.is_done():
            await interaction.response.defer()

        try:
            await self.message.delete()
        except (discord.NotFound, discord.Forbidden) as e:
            self.logger.warning(f"無法刪除原始追蹤連結訊息 {self.message.id}：{e}")

        matcher = _build_shortcode_matcher(self.mode, self.message.content)
        if matcher is not None and self.fix_tweet_bot_id is not None:
            async for msg in self.message.channel.history(
                after=self.message.created_at,
                limit=FIX_TWEET_HISTORY_LIMIT,
            ):
                if msg.author.id == self.fix_tweet_bot_id and matcher.search(msg.content):
                    try:
                        await msg.delete()
                    except (discord.NotFound, discord.Forbidden):
                        pass
                    break

        new_embed = discord.Embed(title="✅ 訊息已刪除", color=discord.Color.green())
        new_embed.set_footer(text="此訊息將在 5 秒後自動刪除")

        if interaction.message is not None:
            try:
                await interaction.message.edit(embed=new_embed, view=None)
            except (discord.NotFound, discord.Forbidden):
                return
            await asyncio.sleep(5)
            try:
                await interaction.message.delete()
            except (discord.NotFound, discord.Forbidden):
                pass

    @discord.ui.button(label="忽略警告", style=discord.ButtonStyle.success)
    async def ignore_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if interaction.user != self.message.author:
            await interaction.response.send_message("❌ 僅訊息發送者可以忽略該警告。", ephemeral=True)
            return

        if self._handled:
            if not interaction.response.is_done():
                await interaction.response.send_message("❌ 此警告已處理。", ephemeral=True)
            return

        self._handled = True
        self.disable_all_items()
        self.stop()

        if not interaction.response.is_done():
            await interaction.response.defer()
        if interaction.message is not None:
            try:
                await interaction.message.delete()
            except (discord.NotFound, discord.Forbidden):
                pass


class TraceLinkWarning(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

        self.logger = utils.get_logger("InstagramTraceLinkWarning")
        self.logger.info("cog/trace_link_warning.py: 日誌系統初始化完成")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or message.guild is None:
            return

        content = message.content
        if not content:
            return

        has_ig_trace = "instagram.com" in content and "igsh=" in content
        has_fb_trace = ("facebook.com" in content or "fb.com" in content) and FB_SHARE_PATTERN.search(content) is not None
        if not has_ig_trace and not has_fb_trace:
            return

        guild_id = message.guild.id
        if not await config_store.is_module_enabled_async(guild_id, "trace_link_warning"):
            return

        cfg: TraceLinkWarningConfig = await config_store.get_module_config_async(guild_id, "trace_link_warning")  # type: ignore[assignment]
        if message.channel.id in cfg.ignored_channel_ids:
            return

        if cfg.warn_instagram and has_ig_trace:
            await self.__send_warning(message, mode="ig", fix_tweet_bot_id=cfg.fix_tweet_bot_id)

        if cfg.warn_facebook and has_fb_trace:
            await self.__send_warning(message, mode="fb", fix_tweet_bot_id=cfg.fix_tweet_bot_id)

    async def __send_warning(
        self,
        message: discord.Message,
        *,
        mode: str,
        fix_tweet_bot_id: Optional[int],
    ):
        descriptions = {
            "ig": '此連結帶有追蹤參數 "igsh"，可能會洩漏您的個人帳號資料',
            "fb": (
                "此連結帶有 Facebook 追蹤參數，可能會洩漏您的個人帳號資料\n"
                "請先使用瀏覽器訪問連結後，再複製轉換過的連結\n"
                "轉換後的連結不會是 `https://www.facebook.com/share/p/xxx/` 的格式"
            ),
        }

        embed = discord.Embed(
            title="⚠️ 警告",
            description=descriptions.get(mode, "此連結可能會洩漏您的個人帳號資料"),
            color=discord.Color.orange(),
        )

        view = TraceLinkWarningView(
            self.logger,
            message,
            mode=mode,
            fix_tweet_bot_id=fix_tweet_bot_id,
        )

        await message.channel.send(embed=embed, view=view)


def setup(bot):
    bot.add_cog(TraceLinkWarning(bot))
