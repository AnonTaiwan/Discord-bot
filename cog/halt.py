import asyncio
import inspect

import discord
from discord.ext import commands

from internal import utils
from internal.guild_config import config_store, is_developer
from internal.module_schemas import HaltConfig


async def _can_run_halt(ctx: discord.ApplicationContext) -> bool:
    if is_developer(ctx.author):
        return True
    if ctx.guild is None or not isinstance(ctx.author, discord.Member):
        return False
    guild_id = ctx.guild.id
    member_role_ids = {r.id for r in ctx.author.roles}
    if not await asyncio.to_thread(config_store.is_module_enabled, guild_id, "halt"):
        return False
    cfg: HaltConfig = await asyncio.to_thread(config_store.get_module_config, guild_id, "halt")  # type: ignore[assignment]
    if not cfg.allowed_role_ids:
        return False
    return any(rid in member_role_ids for rid in cfg.allowed_role_ids)


class Halt(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.logger = utils.get_logger(__name__)
        self.logger.info("cog/halt.py: 日誌系統初始化完成")

    @discord.slash_command(
        name="halt",
        description="停止機器人（僅限全域開發者或授權身分組）",
    )
    async def halt(self, ctx: discord.ApplicationContext):
        if not await _can_run_halt(ctx):
            embed = discord.Embed(
                title="權限不足",
                description="只有機器人全域開發者或經授權的身分組可以執行此指令。",
                color=discord.Color.red(),
            )
            await ctx.respond(embed=embed, ephemeral=True)
            self.logger.warning(f"❌ {ctx.author} (ID: {ctx.author.id}) 嘗試執行 /halt，但沒有權限。")
            return

        embed = discord.Embed(
            title="停止機器人",
            description=f"機器人將由 {ctx.author.mention} 安全停止。",
            color=discord.Color.orange(),
        )
        await ctx.respond(embed=embed, ephemeral=True)
        self.logger.info(f"機器人由開發者 {ctx.author} (ID: {ctx.author.id}) 觸發停止")

        request_shutdown = getattr(self.bot, "request_shutdown", None)
        if callable(request_shutdown):
            result = request_shutdown()
            if inspect.isawaitable(result):
                await result
            return

        await self.bot.close()


def setup(bot: commands.Bot):
    bot.add_cog(Halt(bot))
