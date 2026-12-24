import asyncio
import random
from datetime import date, datetime, timedelta

import discord
from discord.ext import commands, tasks

from internal import utils
from internal.guild_config import (
    config_store,
    is_developer,
    is_guild_admin,
    is_in_bot_playground_async,
    require_module,
    to_guild_local,
    utc_now_naive,
    validate_static_basename,
)
from internal.module_schemas import OMIKUJI_STATIC_DIR, OmikujiConfig
from model import omikuji

# "大吉" Daikichi
# "吉"   Kichi
# "中吉" Chukichi
# "小吉" Shokichi
# "末吉" Suekichi
# "凶"   Kyo
# "大凶" Daikyo
omikuji_results = ["Daikichi", "Kichi", "Chukichi", "Shokichi", "Suekichi", "Kyo", "Daikyo"]


class Omikuji(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._dispatched_slots: dict[int, set[tuple[date, int]]] = {}

        self.logger = utils.get_logger(__name__)
        self.logger.info("cog/omikuji.py: 日誌系統初始化完成")
        if self.bot.is_ready() and not self.daily_message.is_running():
            self.daily_message.start()

    def cog_unload(self):
        self.daily_message.cancel()

    omikuji_command_group = discord.SlashCommandGroup("omikuji", "每日運勢抽籤相關指令")

    omikuji_admin_command_group = discord.SlashCommandGroup("omikuji-admin", "每日運勢抽籤管理員指令")

    def _is_slot_dispatched(self, guild_id: int, local_date: date, local_hour: int) -> bool:
        slots = self._dispatched_slots.setdefault(guild_id, set())
        cutoff = local_date - timedelta(days=1)
        slots.difference_update({slot for slot in slots if slot[0] < cutoff})
        return (local_date, local_hour) in slots

    def _mark_slot_dispatched(self, guild_id: int, local_date: date, local_hour: int) -> None:
        slots = self._dispatched_slots.setdefault(guild_id, set())
        slots.add((local_date, local_hour))

    async def __is_valid_request(self, ctx: discord.ApplicationContext, cfg: OmikujiConfig) -> bool:
        if ctx.guild is None:
            return False
        if is_developer(ctx.author) or is_guild_admin(ctx.author):
            return True

        if cfg.restrict_to_playground and cfg.allowed_channel_ids:
            return await is_in_bot_playground_async(ctx.channel) or ctx.channel.id in cfg.allowed_channel_ids
        if cfg.restrict_to_playground:
            return await is_in_bot_playground_async(ctx.channel)
        if cfg.allowed_channel_ids:
            return ctx.channel.id in cfg.allowed_channel_ids
        return True

    async def __send_no_permission_message(self, ctx: discord.ApplicationContext):
        await ctx.respond("❌ 你沒有權限在此頻道使用此指令。", ephemeral=True)
        self.logger.warning(f"❌ {ctx.author.name} 嘗試使用指令，但沒有權限。")

    async def __fun_event(
        self,
        ctx: discord.ApplicationContext,
        cfg: OmikujiConfig,
        local_now: datetime,
    ) -> bool:
        today = local_now.date()
        for event in cfg.special_events:
            if event.month != local_now.month or event.day != local_now.day:
                continue
            if event.user_ids and ctx.author.id not in event.user_ids:
                continue

            claimed = await asyncio.to_thread(
                omikuji.try_claim_draw,
                ctx.guild.id,
                ctx.author.id,
                today,
                event.forced_result or "Special",
            )
            if not claimed:
                await ctx.respond("你今天已經抽過籤了！請明天再來。")
                return True

            responded = False
            try:
                pic_path = None
                effective_pic = event.pic_filename or (f"{event.forced_result}.jpg" if event.forced_result else None)
                if effective_pic:
                    try:
                        pic_path = validate_static_basename(effective_pic, OMIKUJI_STATIC_DIR)
                    except ValueError as exc:
                        self.logger.warning(f"Blocked unsafe omikuji pic_filename {effective_pic!r}: {exc}")
                        pic_path = None

                if pic_path is not None and pic_path.exists():
                    pic = discord.File(str(pic_path), filename=pic_path.name)
                    await ctx.respond(file=pic, content=event.message)
                else:
                    await ctx.respond(content=event.message)
                responded = True

                if (
                    event.forced_result == "Daikyo"
                    and cfg.daikyo_commend_enabled
                    and await asyncio.to_thread(config_store.is_module_enabled, ctx.guild.id, "commend")
                ):
                    commend_cog = self.bot.get_cog("Commend")
                    if commend_cog is not None:
                        await commend_cog.send_commendation(ctx, ctx.author, "抽到大凶，給予安慰表揚")
                return True
            except Exception as e:
                self.logger.error(f"Error sending special omikuji event: {e}")
                if not responded:
                    try:
                        await asyncio.to_thread(omikuji.reset_user, ctx.guild.id, ctx.author.id, today)
                    except Exception as reset_err:
                        self.logger.error(f"Failed to roll back special omikuji draw: {reset_err}")
                    if not ctx.response.is_done():
                        try:
                            await ctx.respond("抽籤失敗，請稍後再試。", ephemeral=True)
                        except Exception as resp_err:
                            self.logger.error(f"Failed to send special omikuji error response: {resp_err}")
                return True
        return False

    @commands.Cog.listener()
    async def on_ready(self):
        if not self.daily_message.is_running():
            self.daily_message.start()

    @omikuji_command_group.command(name="draw", description="每日運勢抽籤 (此功能由 Kevin 提供)")
    @require_module("omikuji")
    async def draw_omikuji(self, ctx: discord.ApplicationContext):
        try:
            core_cfg = await asyncio.to_thread(config_store.get_core_config, ctx.guild.id)
            cfg: OmikujiConfig = await asyncio.to_thread(config_store.get_module_config, ctx.guild.id, "omikuji")  # type: ignore[assignment]
            if not await self.__is_valid_request(ctx, cfg):
                await self.__send_no_permission_message(ctx)
                return

            local_now = to_guild_local(utc_now_naive(), core_cfg.timezone)
            today = local_now.date()

            if await asyncio.to_thread(omikuji.has_drawn, ctx.guild.id, ctx.author.id, today):
                await ctx.respond("你今天已經抽過籤了！請明天再來。")
                return

            if await self.__fun_event(ctx, cfg, local_now):
                return

            weights = [0.05, 0.1, 0.2, 0.3, 0.2, 0.1, 0.05]
            result = random.choices(omikuji_results, weights=weights)[0]

            if not await asyncio.to_thread(omikuji.try_claim_draw, ctx.guild.id, ctx.author.id, today, result):
                await ctx.respond("你今天已經抽過籤了！請明天再來。")
                return

            responded = False
            try:
                pic_path = validate_static_basename(f"{result}.jpg", OMIKUJI_STATIC_DIR)
                if pic_path.exists():
                    pic = discord.File(str(pic_path), filename=pic_path.name)
                    await ctx.respond(file=pic, content=f"抽到的籤是：{result}")
                else:
                    await ctx.respond(f"抽到的籤是：{result}")
                responded = True
            except Exception:
                if not responded:
                    try:
                        await asyncio.to_thread(omikuji.reset_user, ctx.guild.id, ctx.author.id, today)
                    except Exception as reset_err:
                        self.logger.error(f"Failed to roll back omikuji draw: {reset_err}")
                raise

            if (
                result == "Daikyo"
                and cfg.daikyo_commend_enabled
                and await asyncio.to_thread(config_store.is_module_enabled, ctx.guild.id, "commend")
            ):
                commend_cog = self.bot.get_cog("Commend")
                if commend_cog is not None:
                    await commend_cog.send_commendation(ctx, ctx.author, "抽到大凶，給予安慰表揚")
        except Exception as e:
            self.logger.error(f"Error responding to omikuji command: {e}")
            if not ctx.response.is_done():
                await ctx.respond("抽籤失敗，請稍後再試。")

    @omikuji_command_group.command(name="history", description="查看最近 5 天的抽籤紀錄")
    @require_module("omikuji")
    async def omikuji_history(self, ctx: discord.ApplicationContext):
        try:
            core_cfg = await asyncio.to_thread(config_store.get_core_config, ctx.guild.id)
            cfg: OmikujiConfig = await asyncio.to_thread(config_store.get_module_config, ctx.guild.id, "omikuji")  # type: ignore[assignment]
            if not await self.__is_valid_request(ctx, cfg):
                await self.__send_no_permission_message(ctx)
                return

            today = to_guild_local(utc_now_naive(), core_cfg.timezone).date()
            draws = await asyncio.to_thread(omikuji.recent_draws, ctx.guild.id, ctx.author.id, 5, today)
            if not draws:
                await ctx.respond("最近 5 天內沒有抽籤紀錄。")
                return

            embed = discord.Embed(title="最近 5 天抽籤結果", color=discord.Color.blue())

            avatar_url = ctx.author.display_avatar.url if ctx.author.display_avatar else None
            if avatar_url:
                embed.set_author(name=ctx.author.name, icon_url=avatar_url)
            else:
                embed.set_author(name=ctx.author.name)

            for d in draws:
                date_str = d.draw_date.isoformat() if d.draw_date else "unknown"
                res = d.result or "(unknown)"
                embed.add_field(name=date_str, value=res, inline=False)

            await ctx.respond(embed=embed)
        except Exception as e:
            self.logger.error(f"Error responding to omikuji history: {e}")
            if not ctx.response.is_done():
                await ctx.respond("取得歷史紀錄失敗，請稍後再試。")

    @omikuji_admin_command_group.command(name="reset", description="重設指定使用者抽籤")
    @require_module("omikuji")
    async def reset_omikuji(self, ctx: discord.ApplicationContext, user: discord.Member):
        try:
            if not is_guild_admin(ctx.author):
                await ctx.respond("❌ 你沒有權限使用這個指令。", ephemeral=True)
                return

            if user is None:
                await ctx.respond("請指定一個使用者來重設抽籤名單。", ephemeral=True)
                return

            core_cfg = await asyncio.to_thread(config_store.get_core_config, ctx.guild.id)
            today = to_guild_local(utc_now_naive(), core_cfg.timezone).date()

            if await asyncio.to_thread(omikuji.has_drawn, ctx.guild.id, user.id, today):
                await asyncio.to_thread(omikuji.reset_user, ctx.guild.id, user.id, today)

            await ctx.respond(f"<@{user.id}> 已被重設。")
        except Exception as e:
            self.logger.error(f"Error responding to reset-omikuji command: {e}")

    @omikuji_admin_command_group.command(name="reset-all", description="重設所有使用者抽籤")
    @require_module("omikuji")
    async def reset_omikuji_all(self, ctx: discord.ApplicationContext):
        try:
            if not is_guild_admin(ctx.author):
                await ctx.respond("❌ 你沒有權限使用這個指令。", ephemeral=True)
                return

            core_cfg = await asyncio.to_thread(config_store.get_core_config, ctx.guild.id)
            today = to_guild_local(utc_now_naive(), core_cfg.timezone).date()
            await asyncio.to_thread(omikuji.reset_all, ctx.guild.id, today)

            await ctx.respond("所有使用者的抽籤已被重設。")
        except Exception as e:
            self.logger.error(f"Error responding to reset-omikuji-all command: {e}")

    @tasks.loop(minutes=15)
    async def daily_message(self):
        if not self.bot.is_ready():
            return
        now_utc = utc_now_naive()
        enabled_guilds = await asyncio.to_thread(config_store.list_enabled_guilds, "omikuji")
        for guild_id in enabled_guilds:
            try:
                core_cfg = await asyncio.to_thread(config_store.get_core_config, guild_id)
                local_now = to_guild_local(now_utc, core_cfg.timezone)
                if local_now.hour != 0:
                    continue

                if self._is_slot_dispatched(guild_id, local_now.date(), local_now.hour):
                    continue

                cfg: OmikujiConfig = await asyncio.to_thread(config_store.get_module_config, guild_id, "omikuji")  # type: ignore[assignment]
                channel_id = cfg.daily_reset_channel_id or core_cfg.bot_playground_channel_id
                if channel_id is None:
                    continue

                guild = self.bot.get_guild(guild_id)
                if guild is None:
                    continue

                channel = guild.get_channel(channel_id)
                if isinstance(channel, discord.TextChannel):
                    await channel.send("每日運勢抽籤已重設！")
                    self._mark_slot_dispatched(guild_id, local_now.date(), local_now.hour)
                else:
                    self.logger.warning(f"伺服器 {guild_id} 找不到可用的文字頻道 {channel_id} 作為每日重設通知頻道")
            except Exception as e:
                self.logger.error(f"Error sending daily omikuji reset message for guild {guild_id}: {e}")


def setup(bot: commands.Bot):
    bot.add_cog(Omikuji(bot))
