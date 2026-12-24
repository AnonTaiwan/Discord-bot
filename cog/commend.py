import asyncio
from collections import defaultdict
from datetime import timedelta

import discord
from discord.ext import commands

from internal import utils
from internal.guild_config import config_store, is_developer, is_guild_admin, require_module
from internal.module_schemas import CommendConfig
from model import commend

MAX_EMBED_FIELDS = 25
MAX_FIELD_VALUE_LEN = 1024


def _can_timeout_target(
    actor: discord.Member | discord.User,
    target: discord.Member,
    guild: discord.Guild,
) -> bool:
    if target.id == guild.owner_id:
        return False
    if is_developer(actor):
        return True
    if not isinstance(actor, discord.Member):
        return False
    if actor.id == guild.owner_id:
        return True
    if not actor.guild_permissions.moderate_members:
        return False
    return target.top_role < actor.top_role


def _truncate_field_value(lines: list[str], limit: int = MAX_FIELD_VALUE_LEN) -> str:
    text = "\n".join(lines)
    if len(text) <= limit:
        return text
    out: list[str] = []
    used = 0
    suffix = "\n... (其餘已省略)"
    budget = limit - len(suffix)
    for line in lines:
        extra = len(line) + (1 if out else 0)
        if used + extra > budget:
            break
        out.append(line)
        used += extra
    return "\n".join(out) + suffix


class Commend(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

        self.logger = utils.get_logger(__name__)
        self.logger.info("cog/commend.py: 日誌系統初始化完成")

    commend_command_group = discord.SlashCommandGroup(name="commend", description="表揚相關指令")

    async def __timeout_user(self, ctx: discord.ApplicationContext, user: discord.Member, duration: timedelta, reason: str) -> bool:
        if ctx.guild is None or not _can_timeout_target(ctx.author, user, ctx.guild):
            await ctx.send(f"❌ 你的權限或身分組階層不足，無法禁言 {user.mention}。")
            return False

        bot_member = ctx.guild.me
        if bot_member is None or not bot_member.guild_permissions.moderate_members or not (user.top_role < bot_member.top_role):
            await ctx.send(f"❌ 機器人權限或身分組階層不足，無法禁言 {user.mention}。")
            return False

        try:
            await user.timeout_for(duration, reason=reason)
        except discord.Forbidden:
            await ctx.send(f"❌ 我沒有權限禁言 {user.mention}")
            return False
        except Exception as e:
            self.logger.error(f"禁言成員 {user} 時發生錯誤：{e}")
            await ctx.send(f"❌ 發生錯誤，無法禁言 {user.mention}")
            return False

        return True

    async def send_commendation(
        self,
        ctx: discord.ApplicationContext,
        user: discord.Member,
        reason: str,
    ):
        if ctx.guild is None:
            return

        await asyncio.to_thread(commend.create_or_update, ctx.guild.id, user.id, increment=1)

        embed = discord.Embed(title="已表揚成員", color=discord.Color.green())
        embed.add_field(name="被表揚成員", value=f"{user.mention}", inline=False)
        embed.add_field(name="表揚理由", value=reason if reason else "N/A", inline=False)

        try:
            await ctx.send(embed=embed)
        except Exception as e:
            self.logger.error(f"表揚成員時發生錯誤：{e}")
            if ctx.channel is not None:
                try:
                    await ctx.channel.send("❌ 發生錯誤，無法完成表揚。")
                except Exception:
                    pass

    @commend_command_group.command(name="new", description="表揚成員")
    @require_module("commend")
    async def commend(
        self,
        ctx: discord.ApplicationContext,
        user: discord.Option(discord.Member, description="要表揚的成員", required=True, default=None),  # type: ignore
        reason: discord.Option(description="表揚理由", required=False, default=""),  # type: ignore
        record: discord.Option(bool, description="是否紀錄", required=False, default=True),  # type: ignore
    ):
        if not is_guild_admin(ctx.author):
            await ctx.respond("❌ 你沒有權限使用這個指令。", ephemeral=True)
            return

        if user is None:
            await ctx.respond("請指定一個使用者來表揚。", ephemeral=True)
            return

        cfg: CommendConfig = await asyncio.to_thread(config_store.get_module_config, ctx.guild.id, "commend")  # type: ignore[assignment]
        commendation = None
        if record:
            commendation = await asyncio.to_thread(commend.create_or_update, ctx.guild.id, user.id, increment=1)

        embed = discord.Embed(title="已表揚成員", color=discord.Color.green())
        embed.add_field(name="被表揚成員", value=f"{user.mention}", inline=False)
        embed.add_field(name="表揚理由", value=reason if reason else "N/A", inline=False)

        try:
            await ctx.respond(embed=embed)

            if record and commendation is not None and cfg.enable_auto_timeout and commendation.amount >= cfg.timeout_threshold:
                reward_reason = f"達成 {cfg.timeout_threshold} 次表揚，獲得 {cfg.timeout_seconds} 秒的禁言獎勵"
                if not await self.__timeout_user(ctx, user, timedelta(seconds=cfg.timeout_seconds), reason=reward_reason):
                    return

                await asyncio.to_thread(commend.create_or_update, ctx.guild.id, user.id, set_amount=0)

                reward_embed = discord.Embed(title="獲得禁言獎勵", color=discord.Color.gold())
                reward_embed.add_field(name="成員", value=f"{user.mention}", inline=False)
                reward_embed.add_field(name="獎勵", value=reward_reason, inline=False)

                await ctx.send(embed=reward_embed)
        except Exception as e:
            self.logger.error(f"表揚成員時發生錯誤：{e}")
            if ctx.channel is not None:
                try:
                    await ctx.channel.send("❌ 發生錯誤，無法完成表揚。")
                except Exception:
                    pass

    @commend_command_group.command(name="list", description="查看成員的表揚次數")
    @require_module("commend")
    async def show_commendations(self, ctx: discord.ApplicationContext):
        try:
            await ctx.defer(ephemeral=True)
        except Exception as e:
            self.logger.error(f"Error deferring response in show_commendations: {e}")
            await ctx.respond("❌ 發生錯誤", ephemeral=True)
            return

        embed = discord.Embed(title="所有表揚次數", color=discord.Color.purple())
        commendations = await asyncio.to_thread(commend.list_all, ctx.guild.id)

        grouped: dict[int, list[str]] = defaultdict(list)
        try:
            for item in commendations:
                if item.amount <= 0:
                    continue
                member = ctx.guild.get_member(item.user_id)
                if member:
                    grouped[item.amount].append(member.mention)

            if not grouped:
                embed.add_field(name="目前沒有任何表揚紀錄。", value="\u200b", inline=False)
            else:
                sorted_counts = sorted(grouped.keys())
                display_counts = sorted_counts[: MAX_EMBED_FIELDS - 1] if len(sorted_counts) > MAX_EMBED_FIELDS else sorted_counts
                for count in display_counts:
                    embed.add_field(
                        name=f"已被表揚 {count} 次",
                        value=_truncate_field_value(grouped[count]),
                        inline=False,
                    )
                if len(sorted_counts) > MAX_EMBED_FIELDS:
                    omitted = len(sorted_counts) - len(display_counts)
                    embed.add_field(
                        name="其餘紀錄",
                        value=f"另有 {omitted} 個表揚次數分組未顯示（已達單一 Embed 25 欄上限）。",
                        inline=False,
                    )

            await ctx.respond(embed=embed, ephemeral=True)
        except Exception as e:
            self.logger.error(f"查看表揚次數時發生錯誤：{e}")
            await ctx.respond("❌ 發生錯誤", ephemeral=True)


def setup(bot: commands.Bot):
    bot.add_cog(Commend(bot))
