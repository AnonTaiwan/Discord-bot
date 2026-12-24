import asyncio
from datetime import datetime, timedelta

import discord
from discord.ext import commands, tasks

from internal import utils
from internal.guild_config import (
    config_store,
    from_guild_local,
    is_developer,
    is_guild_admin,
    is_in_bot_playground_async,
    is_unlimited_async,
    require_module,
    to_guild_local,
    utc_now_naive,
)
from internal.module_schemas import VoiceConfig
from internal.rate_limit import SlidingWindowRateLimiter
from model import voice

MAX_KICK_RESERVATIONS_PER_USER = 5
MAX_EMBED_FIELDS = 25


class Voice(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.logger = utils.get_logger(__name__)
        self.logger.info("cog/voice.py: 日誌系統初始化完成")
        self.rate_limiter = SlidingWindowRateLimiter(limit=5, window_seconds=60)
        if self.bot.is_ready() and not self.check_kick_reservation.is_running():
            self.check_kick_reservation.start()

    def cog_unload(self):
        self.check_kick_reservation.cancel()

    voice_kick_command_group = discord.SlashCommandGroup(name="voice-kick", description="語音頻道踢出預約相關指令")

    async def __is_valid_request(self, ctx: discord.ApplicationContext) -> bool:
        if ctx.guild is None:
            return False
        if is_developer(ctx.author) or is_guild_admin(ctx.author):
            return True

        cfg: VoiceConfig = await asyncio.to_thread(config_store.get_module_config, ctx.guild.id, "voice")  # type: ignore[assignment]
        if cfg.restrict_to_playground and cfg.allowed_channel_ids:
            return await is_in_bot_playground_async(ctx.channel) or ctx.channel.id in cfg.allowed_channel_ids
        if cfg.restrict_to_playground:
            return await is_in_bot_playground_async(ctx.channel)
        if cfg.allowed_channel_ids:
            return ctx.channel.id in cfg.allowed_channel_ids
        return True

    async def __kick_from_voice_channel(self, guild: discord.Guild, user_id: int) -> None:
        user = guild.get_member(user_id)
        if user is None:
            try:
                user = await guild.fetch_member(user_id)
            except discord.NotFound:
                user = None

        if not user:
            self.logger.warning(f"無法在伺服器 {guild.id} 找到使用者 ID {user_id}，無法將其踢出語音頻道")
            return

        if user.voice and user.voice.channel:
            voice_channel = user.voice.channel
            await user.move_to(None)
            self.logger.info(f"已將使用者 {user.name} 從伺服器 {guild.id} 的語音頻道 {voice_channel} 中踢出")
            return

        self.logger.info(f"使用者 {user.name} 不在伺服器 {guild.id} 的任何語音頻道中，無需踢出")

    @commands.Cog.listener()
    async def on_ready(self):
        if not self.check_kick_reservation.is_running():
            self.check_kick_reservation.start()

    @tasks.loop(minutes=1)
    async def check_kick_reservation(self):
        if not self.bot.is_ready():
            return
        now = utc_now_naive()
        due = await asyncio.to_thread(voice.get_due_kick_reservations, now)
        for r in due:
            if r.id is None:
                continue
            try:
                if not await asyncio.to_thread(config_store.is_module_enabled, r.guild_id, "voice"):
                    await asyncio.to_thread(voice.claim_kick_reservation_by_id, r.id)
                    continue

                guild = self.bot.get_guild(r.guild_id)
                if guild is None or getattr(guild, "unavailable", False):
                    self.logger.warning(f"無法找到伺服器 ID {r.guild_id}，略過語音踢出預約 ID {r.id}")
                    continue

                claimed = await asyncio.to_thread(voice.claim_kick_reservation_by_id, r.id)
                if claimed is None:
                    continue

                await self.__kick_from_voice_channel(guild, claimed.user_id)
            except Exception:
                self.logger.exception(f"Failed to kick user {r.user_id} from voice channel in guild {r.guild_id}")

    @voice_kick_command_group.command(name="reserve", description="新增語音頻道踢出預約（minutes 或 until 只能擇一）")
    @require_module("voice")
    async def add_reservation(
        self,
        ctx: discord.ApplicationContext,
        minutes: discord.Option(int, "多少分鐘後踢出（< 1440）", min_value=1, max_value=1440, required=False),  # type: ignore
        until: discord.Option(str, "指定時間踢出，格式為 HH:MM（24 小時制）", required=False),  # type: ignore
    ):
        if not await self.__is_valid_request(ctx):
            await ctx.respond("❌ 你沒有權限在此頻道使用此指令。", ephemeral=True)
            self.logger.warning(f"❌ {ctx.author.name} 嘗試使用指令，但沒有權限")
            return

        if not await is_unlimited_async(ctx.author, ctx.channel):
            allowed, retry_after = self.rate_limiter.allow((ctx.guild.id, ctx.author.id, "voice:reserve"))
            if not allowed:
                await ctx.respond(f"❌ 操作過於頻繁，請在 {retry_after:.0f} 秒後再試。", ephemeral=True)
                return

        if (not minutes and not until) or (minutes and until):
            await ctx.respond("❌ 請提供其中一個參數：minutes 或 until。", ephemeral=True)
            return

        core_cfg = await asyncio.to_thread(config_store.get_core_config, ctx.guild.id)
        now_utc = utc_now_naive()

        if minutes:
            if minutes <= 0 or minutes > 1440:
                await ctx.respond("❌ 分鐘數必須在 1 到 1440 之間。", ephemeral=True)
                return
            reservation_utc = now_utc + timedelta(minutes=minutes)
            reservation_local = to_guild_local(reservation_utc, core_cfg.timezone)
        else:
            try:
                now_local = to_guild_local(now_utc, core_cfg.timezone)
                parsed_time = datetime.strptime(until, "%H:%M")
                reservation_local = now_local.replace(
                    hour=parsed_time.hour,
                    minute=parsed_time.minute,
                    second=0,
                    microsecond=0,
                )
                if reservation_local <= now_local:
                    reservation_local += timedelta(days=1)
                if reservation_local > now_local + timedelta(days=1):
                    await ctx.respond("❌ 指定的時間不能超過 24 小時。", ephemeral=True)
                    return
                reservation_utc = from_guild_local(reservation_local, core_cfg.timezone)
            except ValueError:
                await ctx.respond("❌ 時間格式錯誤，請使用 HH:MM 格式（24 小時制）。", ephemeral=True)
                return

        try:
            await asyncio.to_thread(
                voice.add_kick_reservation,
                ctx.guild.id,
                ctx.author.id,
                reservation_utc,
                max_per_user=MAX_KICK_RESERVATIONS_PER_USER,
            )
        except voice.KickReservationLimitError as exc:
            await ctx.respond(f"❌ {exc}", ephemeral=True)
            return

        try:
            await ctx.respond(f"✅ 已預約在 <t:{int(reservation_local.timestamp())}> 將你從語音頻道中踢出", ephemeral=True)
        except Exception as e:
            self.logger.error(f"Error in kick-from-voice-reservation command: {e}")

    @voice_kick_command_group.command(name="list", description="列出我的語音頻道踢出預約")
    @require_module("voice")
    async def list_reservation(self, ctx: discord.ApplicationContext):
        if not await self.__is_valid_request(ctx):
            await ctx.respond("❌ 你沒有權限在此頻道使用此指令", ephemeral=True)
            self.logger.warning(f"❌ {ctx.author.name} 嘗試使用指令，但沒有權限")
            return

        core_cfg = await asyncio.to_thread(config_store.get_core_config, ctx.guild.id)
        reservations = await asyncio.to_thread(voice.list_kick_reservations_by_user, ctx.guild.id, ctx.author.id)

        try:
            embed = discord.Embed(title="我的語音頻道踢出預約列表", color=discord.Color.blue())
            if not reservations:
                embed.description = "目前沒有任何預約"
                await ctx.respond(embed=embed, ephemeral=True)
                return
            display_items = reservations[: MAX_EMBED_FIELDS - 1] if len(reservations) > MAX_EMBED_FIELDS else reservations
            for reservation in display_items:
                local_dt = to_guild_local(reservation.reservation_time, core_cfg.timezone)
                embed.add_field(name="時間", value=f"<t:{int(local_dt.timestamp())}>", inline=False)
            if len(reservations) > MAX_EMBED_FIELDS:
                embed.add_field(
                    name="其餘預約",
                    value=f"另有 {len(reservations) - len(display_items)} 筆預約未顯示。",
                    inline=False,
                )

            await ctx.respond(embed=embed, ephemeral=True)
        except Exception as e:
            if not ctx.response.is_done():
                await ctx.respond("❌ 發生錯誤", ephemeral=True)
            self.logger.error(f"Error in list-kick-from-voice-reservation command: {e}")

    @voice_kick_command_group.command(name="remove-all", description="移除所有我的語音頻道踢出預約")
    @require_module("voice")
    async def remove_reservation(self, ctx: discord.ApplicationContext):
        if not await self.__is_valid_request(ctx):
            await ctx.respond("❌ 你沒有權限在此頻道使用此指令", ephemeral=True)
            self.logger.warning(f"❌ {ctx.author.name} 嘗試使用指令，但沒有權限")
            return

        removed_count = await asyncio.to_thread(voice.remove_kick_reservation_by_user, ctx.guild.id, ctx.author.id)
        if removed_count == 0:
            await ctx.respond("❌ 你沒有任何預約可以移除", ephemeral=True)
            return

        try:
            await ctx.respond(f"✅ 已移除 {removed_count} 筆預約", ephemeral=True)
        except Exception as e:
            self.logger.error(f"Error in remove-kick-from-voice-reservation command: {e}")


def setup(bot: commands.Bot):
    bot.add_cog(Voice(bot))
