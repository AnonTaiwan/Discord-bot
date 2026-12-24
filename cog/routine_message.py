import asyncio
import re
from datetime import date, datetime, timedelta

import discord
from discord.ext import commands, tasks

from internal import utils
from internal.guild_config import config_store, to_guild_local, utc_now_naive
from internal.module_schemas import CustomRoutineItem, RoutineMessageConfig

WEEKDAYS_ZH = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
_SAFE_TEMPLATE_TOKEN_RE = re.compile(r"\{(days|year|month|day|year_prefix|years|anni|date|target_date)\}")
SAFE_ALLOWED_MENTIONS = discord.AllowedMentions(everyone=False, roles=False, users=True)


def _render_safe_template(template: str, values: dict[str, object]) -> str:
    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key in values:
            return str(values[key])
        return match.group(0)

    return _SAFE_TEMPLATE_TOKEN_RE.sub(_replace, template)


class RoutineMessage(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._dispatched_slots: dict[int, set[tuple[date, int, str]]] = {}

        self.logger = utils.get_logger(__name__)
        self.logger.info("cog/routine_message.py: 日誌系統初始化完成")
        if self.bot.is_ready() and not self.hourly_dispatcher.is_running():
            self.hourly_dispatcher.start()

    def cog_unload(self):
        self.hourly_dispatcher.cancel()

    def _is_slot_dispatched(self, guild_id: int, local_date: date, local_hour: int, slot_key: str) -> bool:
        slots = self._dispatched_slots.setdefault(guild_id, set())
        cutoff = local_date - timedelta(days=1)
        slots.difference_update({slot for slot in slots if slot[0] < cutoff})
        return (local_date, local_hour, slot_key) in slots

    def _mark_slot_dispatched(self, guild_id: int, local_date: date, local_hour: int, slot_key: str) -> None:
        slots = self._dispatched_slots.setdefault(guild_id, set())
        slots.add((local_date, local_hour, slot_key))

    @commands.Cog.listener()
    async def on_ready(self):
        if not self.hourly_dispatcher.is_running():
            self.hourly_dispatcher.start()

    def _render_custom_routine(
        self,
        routine: CustomRoutineItem,
        local_now: datetime,
    ) -> str | None:
        local_today: date = local_now.date()

        if routine.kind == "daily":
            text = routine.message
        elif routine.kind == "countdown":
            if not routine.target_date:
                return None
            try:
                target = datetime.strptime(routine.target_date, "%Y-%m-%d").date()
            except ValueError:
                return None
            days = (target - local_today).days
            if days > 0:
                text = _render_safe_template(
                    routine.message,
                    {
                        "days": days,
                        "date": routine.target_date,
                        "target_date": routine.target_date,
                        "year": target.year,
                        "month": target.month,
                        "day": target.day,
                    },
                )
            elif days == 0:
                if routine.event_days > 1:
                    text = f"今天是 {routine.name} Day 1！"
                else:
                    text = f"今天是 {routine.name}！"
            elif routine.event_days > 1 and -routine.event_days < days < 0:
                text = f"今天是 {routine.name} Day {1 - days}！"
            else:
                return None
        elif routine.kind == "anniversary":
            if not routine.target_date:
                return None
            try:
                target = datetime.strptime(routine.target_date, "%Y-%m-%d").date()
            except ValueError:
                return None
            if local_today.month != target.month or local_today.day != target.day:
                return None
            years = local_today.year - target.year
            if years < 0:
                return None
            text = _render_safe_template(
                routine.message,
                {
                    "years": years,
                    "anni": years,
                    "year": local_today.year,
                    "month": target.month,
                    "day": target.day,
                },
            )
        elif routine.kind == "one_time":
            if not routine.target_date:
                return None
            try:
                target = datetime.strptime(routine.target_date, "%Y-%m-%d").date()
            except ValueError:
                return None
            if local_today != target:
                return None
            text = routine.message
        else:
            return None

        if routine.mention_user_ids:
            mentions = "\n".join(f"<@{uid}>" for uid in routine.mention_user_ids)
            text = f"{text}\n\n{mentions}"

        return text

    async def _dispatch_guild(self, guild: discord.Guild, now_utc: datetime) -> None:
        core_cfg = await asyncio.to_thread(config_store.get_core_config, guild.id)
        cfg: RoutineMessageConfig = await asyncio.to_thread(config_store.get_module_config, guild.id, "routine_message")  # type: ignore[assignment]
        local_now = to_guild_local(now_utc, core_cfg.timezone)
        local_date = local_now.date()
        local_hour = local_now.hour

        if (
            cfg.greeting_enabled
            and local_hour == cfg.greeting_hour
            and not self._is_slot_dispatched(guild.id, local_date, local_hour, "__greeting__")
        ):
            greeting_channel_id = cfg.greeting_channel_id or core_cfg.offtopic_channel_id
            if greeting_channel_id is not None:
                channel = guild.get_channel(greeting_channel_id)
                if isinstance(channel, discord.TextChannel):
                    try:
                        await channel.send(
                            f"早安 {WEEKDAYS_ZH[local_now.weekday()]}",
                            allowed_mentions=SAFE_ALLOWED_MENTIONS,
                        )
                        self._mark_slot_dispatched(guild.id, local_date, local_hour, "__greeting__")
                    except Exception as e:
                        self.logger.error(f"Error sending greeting message in guild {guild.id}: {e}")
                else:
                    self.logger.warning(f"伺服器 {guild.id} 找不到可用的早安通知文字頻道 {greeting_channel_id}")

        for routine in cfg.custom_routines:
            try:
                if local_hour not in routine.hours:
                    continue

                slot_key = f"routine:{routine.id}"
                if self._is_slot_dispatched(guild.id, local_date, local_hour, slot_key):
                    continue

                channel = guild.get_channel(routine.channel_id)
                if not isinstance(channel, discord.TextChannel):
                    self.logger.warning(f"伺服器 {guild.id} 的自訂排程 '{routine.id}' 目標頻道 {routine.channel_id} 不存在或非文字頻道")
                    continue

                content = self._render_custom_routine(routine, local_now)
                if not content:
                    continue

                await channel.send(content, allowed_mentions=SAFE_ALLOWED_MENTIONS)
                self._mark_slot_dispatched(guild.id, local_date, local_hour, slot_key)
            except Exception as e:
                self.logger.error(f"Error executing custom routine '{routine.id}' in guild {guild.id}: {e}")

    @tasks.loop(minutes=15)
    async def hourly_dispatcher(self):
        if not self.bot.is_ready():
            return
        now_utc = utc_now_naive()
        enabled_guilds = await asyncio.to_thread(config_store.list_enabled_guilds, "routine_message")
        for guild_id in enabled_guilds:
            try:
                guild = self.bot.get_guild(guild_id)
                if guild is None:
                    continue
                await self._dispatch_guild(guild, now_utc)
            except Exception as e:
                self.logger.error(f"Error dispatching routine messages for guild {guild_id}: {e}")


def setup(bot: commands.Bot):
    bot.add_cog(RoutineMessage(bot))
