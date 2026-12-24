import asyncio
import time
from datetime import date, timedelta

import discord
from curl_cffi import CurlOpt, requests
from discord.ext import commands, tasks

from internal import utils
from internal.guild_config import (
    config_store,
    is_guild_admin,
    require_module,
    to_guild_local,
    utc_now_naive,
)
from internal.module_schemas import MAX_HEALTH_ENDPOINTS, HealthConfig, resolve_public_http_url

SAFE_ALLOWED_MENTIONS = discord.AllowedMentions(everyone=False, roles=False, users=True)
EDIT_DEBOUNCE_SECONDS = 1.5


class Health(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._dispatched_slots: dict[int, set[tuple[date, int]]] = {}

        self.logger = utils.get_logger(__name__)
        self.logger.info("cog/health.py: 日誌系統初始化完成")
        if self.bot.is_ready() and not self.health_message.is_running():
            self.health_message.start()

    def cog_unload(self):
        self.health_message.cancel()

    @commands.Cog.listener()
    async def on_ready(self):
        if not self.health_message.is_running():
            self.health_message.start()

    def _is_slot_dispatched(self, guild_id: int, local_date: date, local_hour: int) -> bool:
        slots = self._dispatched_slots.setdefault(guild_id, set())
        cutoff = local_date - timedelta(days=1)
        slots.difference_update({slot for slot in slots if slot[0] < cutoff})
        return (local_date, local_hour) in slots

    def _mark_slot_dispatched(self, guild_id: int, local_date: date, local_hour: int) -> None:
        slots = self._dispatched_slots.setdefault(guild_id, set())
        slots.add((local_date, local_hour))

    @tasks.loop(minutes=15)
    async def health_message(self):
        if not self.bot.is_ready():
            return
        now_utc = utc_now_naive()
        enabled_guilds = await asyncio.to_thread(config_store.list_enabled_guilds, "health")
        for guild_id in enabled_guilds:
            try:
                core_cfg = await asyncio.to_thread(config_store.get_core_config, guild_id)
                cfg: HealthConfig = await asyncio.to_thread(config_store.get_module_config, guild_id, "health")  # type: ignore[assignment]

                local_now = to_guild_local(now_utc, core_cfg.timezone)
                if local_now.hour not in cfg.schedule_hours:
                    continue

                if self._is_slot_dispatched(guild_id, local_now.date(), local_now.hour):
                    continue

                if not cfg.endpoints:
                    continue

                channel_id = cfg.channel_id or core_cfg.test_channel_id
                if channel_id is None:
                    continue

                guild = self.bot.get_guild(guild_id)
                if guild is None:
                    continue

                channel = guild.get_channel(channel_id)
                if not isinstance(channel, discord.TextChannel):
                    self.logger.warning(f"伺服器 {guild_id} 找不到可用的健康檢查文字頻道 {channel_id}")
                    continue

                message = await channel.send("正在確認服務運作狀態...", allowed_mentions=SAFE_ALLOWED_MENTIONS)
                self._mark_slot_dispatched(guild_id, local_now.date(), local_now.hour)
                await self.__health_check(message, cfg.endpoints)
                self.logger.info(f"Health check completed for guild {guild_id}.")
            except Exception as e:
                self.logger.error(f"Error sending health check message for guild {guild_id}: {e}")

    @discord.slash_command(name="healthcheck", description="確認服務運作狀態")
    @require_module("health")
    async def health_check_command(self, ctx: discord.ApplicationContext):
        if not is_guild_admin(ctx.author):
            await ctx.respond("❌ 你沒有權限使用這個指令。", ephemeral=True)
            return

        cfg: HealthConfig = await asyncio.to_thread(config_store.get_module_config, ctx.guild.id, "health")  # type: ignore[assignment]
        if not cfg.endpoints:
            await ctx.respond("❌ 此伺服器尚未設定任何健康檢查端點，請前往設定面板新增。", ephemeral=True)
            return

        message = await ctx.respond("正在確認服務運作狀態...", allowed_mentions=SAFE_ALLOWED_MENTIONS)
        await self.__health_check(message, cfg.endpoints)

    @staticmethod
    def _fetch_endpoint(url: str, resolve_entries: list[str]) -> int:
        curl_options: dict = {}
        if resolve_entries:
            curl_options[CurlOpt.RESOLVE] = resolve_entries
        headers = {"Accept-Encoding": "identity"}
        with requests.Session(curl_options=curl_options) as session:
            head_resp = session.head(
                url,
                timeout=5,
                allow_redirects=False,
                headers=headers,
            )
            try:
                status_code = head_resp.status_code
            finally:
                head_resp.close()
            if status_code not in (405, 501):
                return status_code

            response = session.get(
                url,
                timeout=5,
                allow_redirects=False,
                stream=True,
                headers=headers,
            )
            try:
                return response.status_code
            finally:
                response.close()

    async def __health_check(
        self,
        message: discord.Message | discord.Interaction,
        endpoints: list[str],
    ):
        try:
            content = "### Health Check:"
            limited_endpoints = list(endpoints)[:MAX_HEALTH_ENDPOINTS]
            last_edit_at = time.monotonic()
            dirty = False

            for endpoint in limited_endpoints:
                try:
                    safe_url, resolve_entries = await asyncio.to_thread(resolve_public_http_url, endpoint, True)
                except ValueError:
                    content += f"\n- 🚫 <{endpoint}> (Blocked URL)"
                    self.logger.warning(f"Blocked unsafe health check URL: {endpoint}")
                    dirty = True
                else:
                    try:
                        status_code = await asyncio.wait_for(
                            asyncio.to_thread(self._fetch_endpoint, safe_url, resolve_entries),
                            timeout=10,
                        )
                        if status_code == 200:
                            content += f"\n- ✅ <{safe_url}>"
                        else:
                            content += f"\n- ❌ <{safe_url}> (Status: {status_code})"
                    except asyncio.TimeoutError:
                        content += f"\n- ⏱️ <{safe_url}> (Timeout)"
                        self.logger.warning(f"Health check timeout for {safe_url}")
                    except Exception as e:
                        content += f"\n- ❌ <{safe_url}> (Connection Error)"
                        self.logger.error(f"Health check error for {safe_url}: {e}")
                    dirty = True

                now = time.monotonic()
                if dirty and (now - last_edit_at) >= EDIT_DEBOUNCE_SECONDS:
                    await message.edit(content=content, allowed_mentions=SAFE_ALLOWED_MENTIONS)
                    last_edit_at = now
                    dirty = False

            if dirty:
                await message.edit(content=content, allowed_mentions=SAFE_ALLOWED_MENTIONS)
        except Exception as e:
            self.logger.error(f"Health check failed: {e}")
            return False


def setup(bot: commands.Bot):
    bot.add_cog(Health(bot))
