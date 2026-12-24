import asyncio
import random

import discord
from discord.ext import commands

from internal import utils
from internal.guild_config import (
    config_store,
    is_developer,
    is_guild_admin,
    is_in_bot_playground_async,
    require_module,
)
from internal.module_schemas import GachaConfig


class Gacha(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

        self.logger = utils.get_logger(__name__)
        self.logger.info("cog/gacha.py: 日誌系統初始化完成")

    gacha_command_group = discord.SlashCommandGroup("gacha", "蔚藍檔案抽卡模擬相關指令")

    def __get_gacha_result(self, cfg: GachaConfig, is_fes: bool = False) -> str:
        """隨機抽取一個結果"""
        emojis = [cfg.emoji_n, cfg.emoji_r, cfg.emoji_sr]
        rates = cfg.fes_rates if is_fes else cfg.normal_rates
        return random.choices(emojis, weights=rates, k=1)[0]

    async def __is_valid_request(self, ctx: discord.ApplicationContext, cfg: GachaConfig) -> bool:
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
        await ctx.respond("❌ 你沒有權限在此頻道使用此指令", ephemeral=True)
        self.logger.warning(f"❌ {ctx.author.name} 嘗試使用指令，但沒有權限。")

    @gacha_command_group.command(name="normal", description="抽一抽普通池")
    @require_module("gacha")
    async def gacha(self, ctx: discord.ApplicationContext):
        cfg: GachaConfig = await asyncio.to_thread(config_store.get_module_config, ctx.guild.id, "gacha")  # type: ignore[assignment]
        if not await self.__is_valid_request(ctx, cfg):
            await self.__send_no_permission_message(ctx)
            return

        result = self.__get_gacha_result(cfg, is_fes=False)

        try:
            await ctx.respond(result)
        except Exception as e:
            await ctx.respond("❌ 發生錯誤，請稍後再試")
            self.logger.error(f"Error in gacha command: {e}")

    @gacha_command_group.command(name="normal10", description="抽十抽普通池")
    @require_module("gacha")
    async def gacha10(self, ctx: discord.ApplicationContext):
        cfg: GachaConfig = await asyncio.to_thread(config_store.get_module_config, ctx.guild.id, "gacha")  # type: ignore[assignment]
        if not await self.__is_valid_request(ctx, cfg):
            await self.__send_no_permission_message(ctx)
            return

        result1 = [self.__get_gacha_result(cfg, is_fes=False) for _ in range(5)]
        result2 = [self.__get_gacha_result(cfg, is_fes=False) for _ in range(5)]

        if result2[4] == cfg.emoji_n:
            result2[4] = cfg.emoji_r  # 保底

        results = " ".join(result1) + "\n" + " ".join(result2)

        try:
            await ctx.respond(results)
        except Exception as e:
            await ctx.respond("❌ 發生錯誤，請稍後再試")
            self.logger.error(f"Error in gacha10 command: {e}")

    @gacha_command_group.command(name="fes", description="抽一抽 FES 池")
    @require_module("gacha")
    async def fes_gacha(self, ctx: discord.ApplicationContext):
        cfg: GachaConfig = await asyncio.to_thread(config_store.get_module_config, ctx.guild.id, "gacha")  # type: ignore[assignment]
        if not await self.__is_valid_request(ctx, cfg):
            await self.__send_no_permission_message(ctx)
            return

        result = self.__get_gacha_result(cfg, is_fes=True)

        try:
            await ctx.respond(result)
        except Exception as e:
            await ctx.respond("❌ 發生錯誤，請稍後再試")
            self.logger.error(f"Error in fes_gacha command: {e}")

    @gacha_command_group.command(name="fes10", description="抽十抽 FES 池")
    @require_module("gacha")
    async def fes_gacha10(self, ctx: discord.ApplicationContext):
        cfg: GachaConfig = await asyncio.to_thread(config_store.get_module_config, ctx.guild.id, "gacha")  # type: ignore[assignment]
        if not await self.__is_valid_request(ctx, cfg):
            await self.__send_no_permission_message(ctx)
            return

        result1 = [self.__get_gacha_result(cfg, is_fes=True) for _ in range(5)]
        result2 = [self.__get_gacha_result(cfg, is_fes=True) for _ in range(5)]

        if result2[4] == cfg.emoji_n:
            result2[4] = cfg.emoji_r  # 保底

        results = " ".join(result1) + "\n" + " ".join(result2)

        try:
            await ctx.respond(results)
        except Exception as e:
            await ctx.respond("❌ 發生錯誤，請稍後再試")
            self.logger.error(f"Error in fes_gacha10 command: {e}")


def setup(bot: commands.Bot):
    bot.add_cog(Gacha(bot))
