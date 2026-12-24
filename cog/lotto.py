import asyncio
import random

import discord
from discord.ext import commands

from internal import utils
from internal.guild_config import config_store, is_operator_async, is_unlimited_async, require_module
from internal.module_schemas import LottoConfig
from internal.rate_limit import SlidingWindowRateLimiter
from model import lotto

MAX_EMBED_DESCRIPTION_LEN = 4096


class Lotto(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

        self.logger = utils.get_logger(__name__)
        self.logger.info("cog/lotto.py: 日誌系統初始化完成")

        self.rate_limiter = SlidingWindowRateLimiter(limit=1, window_seconds=5)

    lotto_command_group = discord.SlashCommandGroup(name="lotto", description="樂透相關指令")

    @lotto_command_group.command(name="draw", description="隨機抽選成員")
    @require_module("lotto")
    async def draw(self, ctx: discord.ApplicationContext):
        try:
            cfg: LottoConfig = await asyncio.to_thread(config_store.get_module_config, ctx.guild.id, "lotto")  # type: ignore[assignment]
            if not await is_unlimited_async(ctx.author, ctx.channel):
                allowed, retry_after = self.rate_limiter.allow(
                    (ctx.guild.id, ctx.author.id, "lotto:draw"),
                    limit=1,
                    window_seconds=cfg.rate_limit_sec,
                )

                if not allowed:
                    await ctx.respond(f"❌ 操作過於頻繁，請在 {retry_after:.0f} 秒後再試。", ephemeral=True)
                    return

            pool = await asyncio.to_thread(lotto.list_pool, ctx.guild.id)
            if not pool:
                await ctx.respond("抽選池目前沒有成員")
                return
            user = random.choice(pool)

            embed = discord.Embed(title="🎉 抽選結果 🎉", description=f"抽到 <@{user}> 了！", color=discord.Color.gold())

            await ctx.respond(embed=embed)
        except Exception as e:
            self.logger.error(f"抽選成員時發生錯誤：{e}")
            await ctx.respond("❌ 發生錯誤，無法完成抽選", ephemeral=True)

    @lotto_command_group.command(name="add-user", description="新增成員至抽選池")
    @require_module("lotto")
    async def add_user(
        self,
        ctx: discord.ApplicationContext,
        user: discord.Option(discord.Member, description="欲加入抽選池的成員", required=True, default=None),  # type: ignore
    ):
        cfg: LottoConfig = await asyncio.to_thread(config_store.get_module_config, ctx.guild.id, "lotto")  # type: ignore[assignment]
        if cfg.admin_only_manage and not await is_operator_async(ctx.author):
            await ctx.respond("❌ 此伺服器僅限管理員或操作者管理抽選池。", ephemeral=True)
            return

        if user is None:
            await ctx.respond("❌ 請指定欲加入抽選池的成員")
            return

        added = await asyncio.to_thread(lotto.add_user, ctx.guild.id, user.id)
        if not added:
            await ctx.respond(f"❌ <@{user.id}> 已在抽選池中")
            return

        try:
            await ctx.respond(f"✅ 已將 <@{user.id}> 新增至抽選池")
        except Exception as e:
            self.logger.error(f"Error responding to lotto add-user command: {e}")
            await ctx.respond("❌ 發生錯誤，請稍後再試", ephemeral=True)

    @lotto_command_group.command(name="remove-user", description="從抽選池移除成員")
    @require_module("lotto")
    async def remove_user(
        self,
        ctx: discord.ApplicationContext,
        user: discord.Option(discord.Member, description="欲從抽選池移除的成員", required=True, default=None),  # type: ignore
    ):
        cfg: LottoConfig = await asyncio.to_thread(config_store.get_module_config, ctx.guild.id, "lotto")  # type: ignore[assignment]
        if cfg.admin_only_manage and not await is_operator_async(ctx.author):
            await ctx.respond("❌ 此伺服器僅限管理員或操作者管理抽選池。", ephemeral=True)
            return

        if user is None:
            await ctx.respond("❌ 請指定欲從抽選池移除的成員")
            return

        removed = await asyncio.to_thread(lotto.remove_user, ctx.guild.id, user.id)
        if not removed:
            await ctx.respond(f"❌ <@{user.id}> 不在抽選池中")
            return

        try:
            await ctx.respond(f"✅ 已將 <@{user.id}> 從抽選池移除")
        except Exception as e:
            self.logger.error(f"Error responding to lotto remove-user command: {e}")
            await ctx.respond("❌ 發生錯誤，請稍後再試", ephemeral=True)

    @lotto_command_group.command(name="list-users", description="列出抽選池中的成員")
    @require_module("lotto")
    async def list_users(self, ctx: discord.ApplicationContext):
        pool = await asyncio.to_thread(lotto.list_pool, ctx.guild.id)
        if not pool:
            await ctx.respond("抽選池目前沒有成員")
            return

        lines: list[str] = []
        current_len = 0
        omitted = 0
        max_body_len = MAX_EMBED_DESCRIPTION_LEN - 64

        for idx, user_id in enumerate(pool):
            mention = f"<@{user_id}>"
            added_len = len(mention) + (1 if lines else 0)
            if current_len + added_len > max_body_len:
                omitted = len(pool) - idx
                break
            lines.append(mention)
            current_len += added_len

        if omitted > 0:
            lines.append(f"… 另有 {omitted} 名成員未顯示")

        embed = discord.Embed(title="抽選池成員列表", color=discord.Color.blue())
        embed.description = "\n".join(lines)
        embed.set_footer(text=f"共 {len(pool)} 名成員")

        try:
            await ctx.respond(embed=embed)
        except Exception as e:
            self.logger.error(f"Error responding to lotto list-users command: {e}")
            await ctx.respond("❌ 發生錯誤，請稍後再試", ephemeral=True)


def setup(bot: commands.Bot):
    bot.add_cog(Lotto(bot))
