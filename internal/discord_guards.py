from typing import Any

import discord
from discord.ext import commands

from internal.config import CONFIG
from internal.guild_config import MODULE_REGISTRY, config_store

__all__ = [
    "is_developer",
    "is_guild_admin",
    "is_operator",
    "is_operator_async",
    "is_worker",
    "is_worker_async",
    "is_in_bot_playground",
    "is_in_bot_playground_async",
    "is_unlimited",
    "is_unlimited_async",
    "require_module",
]


def is_developer(user: discord.abc.User | discord.Member | Any) -> bool:
    """Check whether `user` is a global bot developer."""
    user_id = getattr(user, "id", None)
    return user_id is not None and user_id in CONFIG.discord.developer_ids


def is_guild_admin(member: discord.Member | discord.abc.User | Any) -> bool:
    """Check whether `member` is a global developer or has Administrator / Manage Guild."""
    if is_developer(member):
        return True
    if not isinstance(member, discord.Member):
        return False
    perms = getattr(member, "guild_permissions", None)
    if perms is None:
        return False
    return bool(perms.administrator or perms.manage_guild)


def is_operator(member: discord.Member | discord.abc.User | Any) -> bool:
    """Check whether `member` is a developer, guild admin, or holds a configured operator role."""
    if is_developer(member) or is_guild_admin(member):
        return True
    if not isinstance(member, discord.Member):
        return False
    core_cfg = config_store.get_core_config(member.guild.id)
    if not core_cfg.operator_role_ids:
        return False
    operator_ids = set(core_cfg.operator_role_ids)
    return any(role.id in operator_ids for role in member.roles)


async def is_operator_async(member: discord.Member | discord.abc.User | Any) -> bool:
    """Async-safe operator check: reads Discord objects on the event loop and only offloads config lookup."""
    if is_developer(member) or is_guild_admin(member):
        return True
    if not isinstance(member, discord.Member):
        return False
    guild_id = member.guild.id
    role_ids = frozenset(role.id for role in member.roles)
    core_cfg = await config_store.get_core_config_async(guild_id)
    if not core_cfg.operator_role_ids:
        return False
    return bool(role_ids.intersection(core_cfg.operator_role_ids))


def is_worker(member: discord.Member | discord.abc.User | Any) -> bool:
    """Check whether `member` is a developer, operator, or holds a configured worker role."""
    if is_developer(member) or is_operator(member):
        return True
    if not isinstance(member, discord.Member):
        return False
    core_cfg = config_store.get_core_config(member.guild.id)
    if not core_cfg.worker_role_ids:
        return False
    worker_ids = set(core_cfg.worker_role_ids)
    return any(role.id in worker_ids for role in member.roles)


async def is_worker_async(member: discord.Member | discord.abc.User | Any) -> bool:
    """Async-safe worker check: reads Discord objects on the event loop and only offloads config lookup."""
    if is_developer(member) or is_guild_admin(member):
        return True
    if not isinstance(member, discord.Member):
        return False
    guild_id = member.guild.id
    role_ids = frozenset(role.id for role in member.roles)
    core_cfg = await config_store.get_core_config_async(guild_id)
    allowed_ids = set(core_cfg.operator_role_ids) | set(core_cfg.worker_role_ids)
    if not allowed_ids:
        return False
    return bool(role_ids.intersection(allowed_ids))


def is_in_bot_playground(channel: Any) -> bool:
    """Check whether `channel` is the guild's configured Bot Playground channel."""
    guild = getattr(channel, "guild", None)
    channel_id = getattr(channel, "id", None)
    if guild is None or channel_id is None:
        return False
    core_cfg = config_store.get_core_config(guild.id)
    return core_cfg.bot_playground_channel_id is not None and channel_id == core_cfg.bot_playground_channel_id


async def is_in_bot_playground_async(channel: Any) -> bool:
    """Async-safe playground check: reads channel/guild IDs on the event loop and only offloads config lookup."""
    guild = getattr(channel, "guild", None)
    channel_id = getattr(channel, "id", None)
    if guild is None or channel_id is None:
        return False
    guild_id = guild.id
    core_cfg = await config_store.get_core_config_async(guild_id)
    return core_cfg.bot_playground_channel_id is not None and channel_id == core_cfg.bot_playground_channel_id


def is_unlimited(member: discord.Member | discord.abc.User | Any, channel: Any) -> bool:
    """Check whether `member` bypasses rate limits / channel restrictions in `channel`."""
    return is_developer(member) or is_guild_admin(member) or is_in_bot_playground(channel)


async def is_unlimited_async(member: discord.Member | discord.abc.User | Any, channel: Any) -> bool:
    """Async-safe rate-limit / channel restriction bypass check."""
    if is_developer(member) or is_guild_admin(member):
        return True
    return await is_in_bot_playground_async(channel)


def require_module(module_key: str):
    """py-cord check decorator enforcing guild-only usage and per-guild module enablement."""
    defn = MODULE_REGISTRY.get(module_key)
    display_name = defn.display_name if defn is not None else module_key

    async def predicate(ctx: discord.ApplicationContext) -> bool:
        if ctx.guild is None:
            if not ctx.response.is_done():
                await ctx.respond("❌ 此指令只能在伺服器中使用。", ephemeral=True)
            return False
        if not await config_store.is_module_enabled_async(ctx.guild.id, module_key):
            if not ctx.response.is_done():
                await ctx.respond(
                    f"❌ 此伺服器尚未啟用「{display_name}」模組，請由伺服器管理員前往設定面板開啟。",
                    ephemeral=True,
                )
            return False
        return True

    return commands.check(predicate)
