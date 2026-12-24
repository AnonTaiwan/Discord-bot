import asyncio
import re
from datetime import date, datetime, timedelta

import aiohttp
import discord
from discord.ext import commands, tasks

from internal import utils
from internal.guild_config import (
    config_store,
    guild_config_mutation_lock,
    is_developer,
    is_guild_admin,
    to_guild_local,
    utc_now_naive,
)
from internal.module_schemas import RoutineManageConfig

_SAFE_TEMPLATE_TOKEN_RE = re.compile(r"\{(days|year|month|day|year_prefix|years|anni|date|target_date)\}")


def _render_safe_template(template: str, values: dict[str, object]) -> str:
    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key in values:
            return str(values[key])
        return match.group(0)

    return _SAFE_TEMPLATE_TOKEN_RE.sub(_replace, template)


class RoutineManage(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._dispatched_slots: dict[int, set[tuple[date, int, int]]] = {}
        self.logger = utils.get_logger(__name__)
        self.logger.info("cog/routine_manage.py: 日誌系統初始化完成")
        if self.bot.is_ready() and not self.channel_countdown_update.is_running():
            self.channel_countdown_update.start()

    def cog_unload(self):
        self.channel_countdown_update.cancel()

    def _is_slot_dispatched(self, guild_id: int, local_date: date, local_hour: int, channel_id: int) -> bool:
        slots = self._dispatched_slots.setdefault(guild_id, set())
        cutoff = local_date - timedelta(days=1)
        slots.difference_update({slot for slot in slots if slot[0] < cutoff})
        return (local_date, local_hour, channel_id) in slots

    def _mark_slot_dispatched(self, guild_id: int, local_date: date, local_hour: int, channel_id: int) -> None:
        slots = self._dispatched_slots.setdefault(guild_id, set())
        slots.add((local_date, local_hour, channel_id))

    @commands.Cog.listener()
    async def on_ready(self):
        if not self.channel_countdown_update.is_running():
            self.channel_countdown_update.start()
            enabled_guilds = await asyncio.to_thread(config_store.list_enabled_guilds, "routine_manage")
            for guild_id in enabled_guilds:
                try:
                    await self.update_guild_countdowns(guild_id)
                except Exception as e:
                    self.logger.error(f"Error executing initial countdown channel update for guild {guild_id}: {e}")

    def __get_countdown_channel_name(self, target_date_str: str, template: str, local_now: datetime) -> str | None:
        try:
            target = datetime.strptime(target_date_str, "%Y-%m-%d").date()
        except ValueError:
            self.logger.warning(f"Invalid countdown target_date: {target_date_str}")
            return None

        today = local_now.date()
        days = (target - today).days
        if days < 0:
            return None

        year_diff = target.year - today.year
        if year_diff == 1:
            year_prefix = "明年"
        elif year_diff == 0:
            year_prefix = ""
        else:
            year_prefix = f"{target.year} 年"

        return _render_safe_template(
            template,
            {
                "year_prefix": year_prefix,
                "year": target.year,
                "month": target.month,
                "day": target.day,
                "days": days,
            },
        )

    async def __update_channel_name(self, guild: discord.Guild, channel_id: int, new_name: str) -> bool:
        if not channel_id:
            return False

        channel = guild.get_channel(channel_id)
        if channel is None:
            try:
                fetched = await self.bot.fetch_channel(channel_id)
                if getattr(fetched, "guild", None) is None or fetched.guild.id != guild.id:
                    self.logger.warning(f"頻道 {channel_id} 不屬於伺服器 {guild.id}，略過更名")
                    return False
                channel = fetched
            except Exception as e:
                self.logger.error(f"Failed to fetch channel {channel_id} in guild {guild.id}: {e}")
                return False

        if not isinstance(channel, discord.abc.GuildChannel):
            self.logger.warning(f"頻道 {channel_id} 不是可更名的伺服器頻道，略過更名")
            return False

        if channel.name == new_name:
            return True

        try:
            await channel.edit(name=new_name)
            return True
        except discord.Forbidden:
            self.logger.error(
                f"Permission denied to edit channel {channel.name} ({channel_id}) in guild {guild.id} "
                "(requires 'Manage Channels' permission)."
            )
            return False
        except discord.HTTPException as e:
            self.logger.error(f"Failed to edit channel {channel.name} ({channel_id}) in guild {guild.id}: {e}")
            return False
        except Exception as e:
            self.logger.error(f"Unexpected error while editing channel {channel.name} ({channel_id}) in guild {guild.id}: {e}")
            return False

    async def update_guild_countdowns(self, guild_id: int) -> None:
        """Immediately refresh all countdown channels configured for `guild_id`."""
        if not await asyncio.to_thread(config_store.is_module_enabled, guild_id, "routine_manage"):
            return

        guild = self.bot.get_guild(guild_id)
        if guild is None:
            return

        core_cfg = await asyncio.to_thread(config_store.get_core_config, guild_id)
        cfg: RoutineManageConfig = await asyncio.to_thread(config_store.get_module_config, guild_id, "routine_manage")  # type: ignore[assignment]
        local_now = to_guild_local(utc_now_naive(), core_cfg.timezone)

        for item in cfg.countdowns:
            new_name = self.__get_countdown_channel_name(item.target_date, item.template, local_now)
            if new_name is None:
                continue
            await self.__update_channel_name(guild, item.channel_id, new_name)

    @tasks.loop(minutes=15)
    async def channel_countdown_update(self):
        if not self.bot.is_ready():
            return
        now_utc = utc_now_naive()
        enabled_guilds = await asyncio.to_thread(config_store.list_enabled_guilds, "routine_manage")
        for guild_id in enabled_guilds:
            try:
                core_cfg = await asyncio.to_thread(config_store.get_core_config, guild_id)
                local_now = to_guild_local(now_utc, core_cfg.timezone)
                if local_now.hour != 0:
                    continue

                guild = self.bot.get_guild(guild_id)
                if guild is None:
                    continue

                cfg: RoutineManageConfig = await asyncio.to_thread(config_store.get_module_config, guild_id, "routine_manage")  # type: ignore[assignment]
                for item in cfg.countdowns:
                    if self._is_slot_dispatched(guild_id, local_now.date(), local_now.hour, item.channel_id):
                        continue
                    new_name = self.__get_countdown_channel_name(item.target_date, item.template, local_now)
                    if new_name is None:
                        continue
                    if await self.__update_channel_name(guild, item.channel_id, new_name):
                        self._mark_slot_dispatched(guild_id, local_now.date(), local_now.hour, item.channel_id)
            except Exception as e:
                self.logger.error(f"Error updating countdown channels for guild {guild_id}: {e}")

    @discord.slash_command(name="channel-countdown", description="啟用或停用本伺服器的倒數頻道更名排程")
    async def toggle_countdown_loop(
        self,
        ctx: discord.ApplicationContext,
        enable: discord.Option(
            bool,
            description="是否啟用",
            required=True,
            choices=[True, False],
        ),  # type: ignore
    ):
        if ctx.guild is None:
            await ctx.respond("❌ 此指令只能在伺服器中使用。", ephemeral=True)
            return

        if not is_guild_admin(ctx.author):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            return

        async with guild_config_mutation_lock(ctx.guild.id):
            if enable and not (is_developer(ctx.author) or ctx.author.guild_permissions.administrator):
                cfg: RoutineManageConfig = await config_store.get_module_config_async(ctx.guild.id, "routine_manage")  # type: ignore[assignment]
                unique_channel_ids = list(dict.fromkeys(item.channel_id for item in cfg.countdowns))
                for channel_id in unique_channel_ids:
                    ch = ctx.guild.get_channel(channel_id)
                    if ch is None:
                        if not ctx.response.is_done():
                            await ctx.defer(ephemeral=True)
                        try:
                            ch = await self.bot.fetch_channel(channel_id)
                        except discord.NotFound:
                            continue
                        except (discord.HTTPException, discord.ClientException, aiohttp.ClientError, asyncio.TimeoutError):
                            await ctx.respond("❌ 無法驗證部分已設定倒數頻道的權限，請稍後再試或請伺服器管理員操作。", ephemeral=True)
                            return
                    if getattr(getattr(ch, "guild", None), "id", None) != ctx.guild.id or not hasattr(ch, "permissions_for"):
                        await ctx.respond("❌ 部分已設定的倒數頻道不屬於此伺服器或無法驗證權限，無法啟用此排程。", ephemeral=True)
                        return
                    perms = ch.permissions_for(ctx.author)
                    if not (perms.view_channel and perms.manage_channels):
                        await ctx.respond("❌ 您缺少部分已設定倒數頻道的「檢視頻道」與「管理頻道」權限，無法啟用此排程。", ephemeral=True)
                        return

            if not ctx.response.is_done():
                await ctx.defer()

            await asyncio.to_thread(
                config_store.bulk_update_module_enabled,
                guild_id=ctx.guild.id,
                module_keys=["routine_manage"],
                enabled=enable,
                updated_by=ctx.author.id,
            )

        if enable:
            if not self.channel_countdown_update.is_running():
                self.channel_countdown_update.start()
            try:
                await self.update_guild_countdowns(ctx.guild.id)
            except Exception as e:
                self.logger.error(f"Error refreshing countdown channels for guild {ctx.guild.id}: {e}")

        status_text = "🟢 已啟用" if enable else "🔴 已停用"
        await ctx.followup.send(f"本伺服器倒數頻道更名排程狀態：{status_text}")


def setup(bot: commands.Bot):
    bot.add_cog(RoutineManage(bot))
