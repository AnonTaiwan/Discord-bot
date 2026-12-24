import asyncio
from datetime import datetime, timedelta, timezone
from typing import List, Optional

import discord
from discord.ext import commands, tasks

from internal import utils
from internal.guild_config import (
    config_store,
    guild_config_mutation_lock,
    is_developer,
    is_guild_admin,
    require_module,
)
from internal.module_schemas import MemberConfig
from internal.security import PRIVILEGED_ROLE_PERMISSIONS


def _is_unsafe_auto_role(role: discord.Role) -> bool:
    if role.managed or role.is_default():
        return True
    perms = role.permissions
    return any(getattr(perms, perm_name, False) for perm_name in PRIVILEGED_ROLE_PERMISSIONS)


def _can_kick_in_guild(actor: discord.Member | discord.User, guild: discord.Guild) -> bool:
    if is_developer(actor):
        return True
    if not isinstance(actor, discord.Member):
        return False
    return actor.id == guild.owner_id or bool(actor.guild_permissions.kick_members)


def _can_kick_target(actor: discord.Member | discord.User, target: discord.Member, guild: discord.Guild) -> bool:
    if target.id == guild.owner_id or target.id == actor.id:
        return False
    if is_developer(actor):
        return True
    if not isinstance(actor, discord.Member):
        return False
    if actor.id == guild.owner_id:
        return True
    if not actor.guild_permissions.kick_members:
        return False
    return target.top_role < actor.top_role


def _can_manage_role(actor: discord.Member | discord.User, role: discord.Role, guild: discord.Guild) -> bool:
    if role.managed or role.is_default():
        return False
    if is_developer(actor):
        return True
    if not isinstance(actor, discord.Member):
        return False
    if actor.id == guild.owner_id:
        return True
    if not actor.guild_permissions.manage_roles:
        return False
    return role < actor.top_role


def _can_modify_member(actor: discord.Member | discord.User, target: discord.Member, guild: discord.Guild) -> bool:
    if is_developer(actor):
        return True
    if not isinstance(actor, discord.Member):
        return False
    if actor.id == guild.owner_id:
        return True
    if target.id == guild.owner_id:
        return False
    return target.top_role < actor.top_role


def _format_join_time(member: discord.Member) -> str:
    if member.joined_at is None:
        return "`N/A`"
    return f"`{member.joined_at.strftime('%Y-%m-%d %H:%M:%S')}`"


class MemberPage(discord.ui.View):
    def __init__(
        self,
        logger,
        members: List[discord.Member],
        requester_id: Optional[int] = None,
        per_page: int = 25,
    ):
        super().__init__(timeout=300)
        self.logger = logger
        self.members = members
        self.requester_id = requester_id
        self.per_page = per_page
        self.current_page = 0

    def _total_pages(self) -> int:
        return max(1, (len(self.members) - 1) // self.per_page + 1)

    def get_page_embed(self) -> discord.Embed:
        return discord.Embed()

    async def _check_requester(self, interaction: discord.Interaction) -> bool:
        if self.requester_id is not None and (interaction.user is None or interaction.user.id != self.requester_id):
            if interaction.response.is_done():
                await interaction.followup.send("❌ 只有發起此指令的使用者可以操作分頁按鈕。", ephemeral=True)
            else:
                await interaction.response.send_message("❌ 只有發起此指令的使用者可以操作分頁按鈕。", ephemeral=True)
            return False
        return True

    async def _update_page(self, interaction: discord.Interaction) -> None:
        try:
            await interaction.response.edit_message(embed=self.get_page_embed(), view=self)
        except Exception as e:
            self.logger.error(f"Error updating member page: {e}")
            if interaction.response.is_done():
                await interaction.followup.send("❌ 發生錯誤，無法更新頁面。", ephemeral=True)
            else:
                await interaction.response.send_message("❌ 發生錯誤，無法更新頁面。", ephemeral=True)

    @discord.ui.button(label="⏮️ First", style=discord.ButtonStyle.primary)
    async def go_to_first(self, button: discord.ui.Button, interaction: discord.Interaction):
        if not await self._check_requester(interaction):
            return
        self.current_page = 0
        await self._update_page(interaction)

    @discord.ui.button(label="⏪ Prev", style=discord.ButtonStyle.secondary)
    async def prev_page(self, button: discord.ui.Button, interaction: discord.Interaction):
        if not await self._check_requester(interaction):
            return
        if self.current_page > 0:
            self.current_page -= 1
        await self._update_page(interaction)

    @discord.ui.button(label="⏩ Next", style=discord.ButtonStyle.secondary)
    async def next_page(self, button: discord.ui.Button, interaction: discord.Interaction):
        if not await self._check_requester(interaction):
            return
        if self.current_page < self._total_pages() - 1:
            self.current_page += 1
        await self._update_page(interaction)

    @discord.ui.button(label="⏭️ End", style=discord.ButtonStyle.primary)
    async def go_to_end(self, button: discord.ui.Button, interaction: discord.Interaction):
        if not await self._check_requester(interaction):
            return
        self.current_page = self._total_pages() - 1
        await self._update_page(interaction)


class NonMygoMemberPage(MemberPage):
    def __init__(
        self,
        logger,
        members: List[discord.Member],
        requester_id: int,
        required_role_name: str,
        per_page: int = 25,
    ):
        super().__init__(logger, members, requester_id=requester_id, per_page=per_page)
        self.required_role_name = required_role_name

    def get_page_embed(self) -> discord.Embed:
        embed = discord.Embed(title=f"未領取「{self.required_role_name}」身分組的成員", color=discord.Color.blue())
        start = self.current_page * self.per_page
        end = start + self.per_page

        embed.add_field(
            name="Member",
            value="\n".join(member.mention for member in self.members[start:end]) or "N/A",
            inline=True,
        )
        embed.add_field(
            name="Join Time",
            value="\n".join(_format_join_time(member) for member in self.members[start:end]) or "N/A",
            inline=True,
        )
        embed.set_footer(text=f"共 {len(self.members)} 名成員 | Page {self.current_page + 1}/{self._total_pages()}")
        return embed

    @discord.ui.button(label="❌ kick", style=discord.ButtonStyle.danger)
    async def kick(self, button: discord.ui.Button, interaction: discord.Interaction):
        if (
            interaction.guild is None
            or interaction.user is None
            or interaction.user.id != self.requester_id
            or not is_guild_admin(interaction.user)
            or not _can_kick_in_guild(interaction.user, interaction.guild)
        ):
            await interaction.response.send_message("❌ 只有具備踢出成員權限且發起此指令的伺服器管理員可以執行踢出操作。", ephemeral=True)
            return

        view = KickMenu(self.logger, self.members, self.requester_id, self.required_role_name)
        await interaction.response.send_message("請選擇要踢出的成員條件：", view=view)


class KickConfirmPage(MemberPage):
    def __init__(
        self,
        logger,
        days: int,
        members: List[discord.Member],
        requester_id: int,
        required_role_name: str,
        per_page: int = 25,
    ):
        super().__init__(logger, members, requester_id=requester_id, per_page=per_page)
        self.days = days
        self.required_role_name = required_role_name
        self._handled = False

    def get_page_embed(self) -> discord.Embed:
        embed = discord.Embed(title="確認要踢出以下成員嗎？", color=discord.Color.orange())
        start = self.current_page * self.per_page
        end = start + self.per_page

        embed.add_field(
            name="Member",
            value="\n".join(member.mention for member in self.members[start:end]) or "N/A",
            inline=True,
        )
        embed.add_field(
            name="Join Time",
            value="\n".join(_format_join_time(member) for member in self.members[start:end]) or "N/A",
            inline=True,
        )
        embed.set_footer(text=f"共 {len(self.members)} 名成員 | Page {self.current_page + 1}/{self._total_pages()}")
        return embed

    @discord.ui.button(label="❌ Confirm Kick", style=discord.ButtonStyle.danger)
    async def kick(self, button: discord.ui.Button, interaction: discord.Interaction):
        if (
            interaction.guild is None
            or interaction.user is None
            or interaction.user.id != self.requester_id
            or not is_guild_admin(interaction.user)
            or not _can_kick_in_guild(interaction.user, interaction.guild)
        ):
            await interaction.response.send_message("❌ 只有具備踢出成員權限且發起此指令的伺服器管理員可以確認踢出。", ephemeral=True)
            return

        if self._handled:
            if not interaction.response.is_done():
                await interaction.response.send_message("❌ 此踢出確認已處理。", ephemeral=True)
            return

        self._handled = True
        self.disable_all_items()
        self.stop()

        guild = interaction.guild
        actor = interaction.user
        try:
            await interaction.response.defer()
            cfg: MemberConfig = await asyncio.to_thread(config_store.get_module_config, guild.id, "member")  # type: ignore[assignment]
            exempt_ids = {rid for rid in (cfg.required_role_id, cfg.bot_role_id) if rid is not None}
            if not exempt_ids:
                await interaction.followup.send("❌ 必要身分組設定已清空，為避免誤踢已中止操作。", ephemeral=True)
                return

            bot_member = guild.me
            if bot_member is None or not bot_member.guild_permissions.kick_members:
                await interaction.followup.send("❌ 機器人缺少踢出成員權限。", ephemeral=True)
                return

            threshold_time = datetime.now(timezone.utc) - timedelta(days=self.days)
            kicked: List[discord.Member] = []
            for snapshot_member in self.members:
                live_member = guild.get_member(snapshot_member.id)
                if live_member is None:
                    continue
                if any(role.id in exempt_ids for role in live_member.roles):
                    continue
                if live_member.joined_at is None or live_member.joined_at >= threshold_time:
                    continue
                if not _can_kick_target(actor, live_member, guild):
                    continue
                if not (live_member.top_role < bot_member.top_role):
                    continue
                try:
                    await live_member.kick(reason=f"未領取「{self.required_role_name}」身分組超過 {self.days} 天")
                    kicked.append(live_member)
                except discord.Forbidden:
                    self.logger.error(f"無法踢出成員 {live_member.name}，缺少權限。")
                except Exception as e:
                    self.logger.error(f"踢出成員 {live_member.name} 時發生錯誤：{e}")

            view = KickMemberPage(self.logger, kicked, self.required_role_name, requester_id=self.requester_id)
            await interaction.followup.send(embed=view.get_page_embed(), view=view)
        except Exception as e:
            self.logger.error(f"Error kicking members: {e}")
            if interaction.response.is_done():
                await interaction.followup.send("❌ 發生錯誤，無法執行指令。", ephemeral=True)
            else:
                await interaction.response.send_message("❌ 發生錯誤，無法執行指令。", ephemeral=True)


class KickMemberPage(MemberPage):
    def __init__(
        self,
        logger,
        members: List[discord.Member],
        required_role_name: str,
        requester_id: Optional[int] = None,
        per_page: int = 25,
    ):
        super().__init__(logger, members, requester_id=requester_id, per_page=per_page)
        self.required_role_name = required_role_name

    def get_page_embed(self) -> discord.Embed:
        embed = discord.Embed(title=f"已踢出未領取「{self.required_role_name}」身分組的人", color=discord.Color.red())
        start = self.current_page * self.per_page
        end = start + self.per_page

        embed.add_field(
            name="Member",
            value="\n".join(member.mention for member in self.members[start:end]) or "N/A",
            inline=True,
        )
        embed.add_field(
            name="Join Time",
            value="\n".join(_format_join_time(member) for member in self.members[start:end]) or "N/A",
            inline=True,
        )
        embed.set_footer(text=f"共踢出 {len(self.members)} 名成員 | Page {self.current_page + 1}/{self._total_pages()}")
        return embed


class RemoveRolePage(MemberPage):
    def __init__(
        self,
        logger,
        role_name: str,
        members: List[discord.Member],
        requester_id: Optional[int] = None,
        per_page: int = 25,
    ):
        super().__init__(logger, members, requester_id=requester_id, per_page=per_page)
        self.role_name = role_name

    def get_page_embed(self) -> discord.Embed:
        embed = discord.Embed(title=f"已移除所有「{self.role_name}」身分組", color=discord.Color.green())
        start = self.current_page * self.per_page
        end = start + self.per_page

        embed.add_field(
            name="Member",
            value="\n".join(member.mention for member in self.members[start:end]) or "N/A",
            inline=True,
        )
        embed.set_footer(text=f"共 {len(self.members)} 名成員 | Page {self.current_page + 1}/{self._total_pages()}")
        return embed


class KickMenu(discord.ui.View):
    def __init__(self, logger, members: List[discord.Member], requester_id: int, required_role_name: str):
        super().__init__(timeout=300)
        self.logger = logger
        self.members = members
        self.requester_id = requester_id
        self.required_role_name = required_role_name

        self._options = [
            discord.SelectOption(label="5 天", value="5", description="踢出 5 天未領取身分組的成員"),
            discord.SelectOption(label="10 天", value="10", description="踢出 10 天未領取身分組的成員"),
            discord.SelectOption(label="15 天", value="15", description="踢出 15 天未領取身分組的成員"),
            discord.SelectOption(label="30 天", value="30", description="踢出 30 天未領取身分組的成員"),
            discord.SelectOption(label="60 天", value="60", description="踢出 60 天未領取身分組的成員"),
            discord.SelectOption(label="90 天", value="90", description="踢出 90 天未領取身分組的成員"),
        ]

        select_menu = discord.ui.Select(placeholder="選擇要踢出的成員條件", options=self._options, min_values=1, max_values=1)
        select_menu.callback = self.kick_member
        self.add_item(select_menu)

    async def kick_member(self, interaction: discord.Interaction):
        if interaction.user is None or interaction.guild is None:
            return

        if (
            interaction.user.id != self.requester_id
            or not is_guild_admin(interaction.user)
            or not _can_kick_in_guild(interaction.user, interaction.guild)
        ):
            await interaction.response.send_message("❌ 只有具備踢出成員權限且發起此指令的伺服器管理員可以使用此功能。", ephemeral=True)
            return

        selected_days = int(interaction.data["values"][0])  # type: ignore[index]
        threshold_time = datetime.now(timezone.utc) - timedelta(days=selected_days)
        members_to_kick = [
            member
            for member in self.members
            if member.joined_at is not None
            and member.joined_at < threshold_time
            and _can_kick_target(interaction.user, member, interaction.guild)
        ]

        if not members_to_kick:
            await interaction.response.send_message("沒有成員符合踢出的條件。", ephemeral=True)
            return

        try:
            view = KickConfirmPage(
                self.logger,
                selected_days,
                members_to_kick,
                self.requester_id,
                self.required_role_name,
            )
            await interaction.response.send_message(embed=view.get_page_embed(), view=view)
        except Exception as e:
            self.logger.error(f"Error creating kick confirmation page: {e}")
            await interaction.response.send_message("❌ 發生錯誤，無法執行指令。", ephemeral=True)


class Member(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.logger = utils.get_logger(__name__)
        self.logger.info("cog/member.py: 日誌系統初始化完成")
        if self.bot.is_ready() and not self.auto_detect_non_mygo_members.is_running():
            self.auto_detect_non_mygo_members.start()

    member_command_group = discord.SlashCommandGroup(name="member", description="成員相關指令")
    non_mygo_command_group = member_command_group.create_subgroup(name="non-mygo", description="未領取必要身分組相關指令")
    notify_command_group = member_command_group.create_subgroup(name="notify", description="通知身分組相關指令")

    @commands.Cog.listener()
    async def on_ready(self):
        if not self.auto_detect_non_mygo_members.is_running():
            self.auto_detect_non_mygo_members.start()

    def cog_unload(self):
        if self.auto_detect_non_mygo_members.is_running():
            self.auto_detect_non_mygo_members.cancel()

    def _get_exempt_role_ids(self, cfg: MemberConfig) -> set[int]:
        ids: set[int] = set()
        if cfg.required_role_id is not None:
            ids.add(cfg.required_role_id)
        if cfg.bot_role_id is not None:
            ids.add(cfg.bot_role_id)
        return ids

    def _get_non_mygo_members(self, guild: discord.Guild, cfg: MemberConfig) -> List[discord.Member]:
        exempt_ids = self._get_exempt_role_ids(cfg)
        if not exempt_ids:
            return []
        members = [member for member in guild.members if not any(role.id in exempt_ids for role in member.roles)]
        members.sort(key=lambda m: m.joined_at or discord.utils.snowflake_time(m.id))
        return members

    def _get_role_members(self, guild: discord.Guild, role: discord.Role) -> List[discord.Member]:
        members = [member for member in guild.members if role in member.roles]
        members.sort(key=lambda m: m.joined_at or discord.utils.snowflake_time(m.id))
        return members

    @tasks.loop(minutes=1)
    async def auto_detect_non_mygo_members(self):
        if not self.bot.is_ready():
            return
        enabled_guilds = await asyncio.to_thread(config_store.list_enabled_guilds, "member")
        for guild_id in enabled_guilds:
            try:
                cfg: MemberConfig = await asyncio.to_thread(config_store.get_module_config, guild_id, "member")  # type: ignore[assignment]
                if not cfg.auto_detect or cfg.required_role_id is None or cfg.missing_role_id is None:
                    continue

                guild = self.bot.get_guild(guild_id)
                if guild is None:
                    continue

                missing_role = guild.get_role(cfg.missing_role_id)
                if missing_role is None:
                    continue

                if _is_unsafe_auto_role(missing_role):
                    self.logger.warning(
                        f"伺服器 {guild_id} 的缺少身分組標記 (role={missing_role.id}) 為受託管或具特權權限之身分組，拒絕自動指派。"
                    )
                    continue

                bot_member = guild.me
                if bot_member is None or not bot_member.guild_permissions.manage_roles or not (missing_role < bot_member.top_role):
                    self.logger.warning(f"伺服器 {guild_id} 缺少管理身分組權限或身分組階層不足，略過自動偵測 (role={missing_role.id})")
                    continue

                exempt_ids = self._get_exempt_role_ids(cfg)
                if not exempt_ids:
                    continue

                for member in guild.members:
                    has_exempt = any(role.id in exempt_ids for role in member.roles)
                    has_missing = missing_role in member.roles
                    if not has_exempt and not has_missing:
                        try:
                            await member.add_roles(missing_role, reason="自動偵測未領取必要身分組")
                            self.logger.info(f"Added missing role to {member.name} ({member.id}) in guild {guild_id}")
                        except discord.Forbidden as e:
                            self.logger.warning(f"伺服器 {guild_id} 權限不足，停止本輪新增缺少身分組 ({member.name})：{e}")
                            break
                        except Exception as e:
                            self.logger.error(f"為成員 {member.name} 添加缺少身分組時發生錯誤 (guild={guild_id})：{e}")
                    elif has_exempt and has_missing:
                        try:
                            await member.remove_roles(missing_role, reason="自動偵測已領取必要身分組")
                            self.logger.info(f"Removed missing role from {member.name} ({member.id}) in guild {guild_id}")
                        except discord.Forbidden as e:
                            self.logger.warning(f"伺服器 {guild_id} 權限不足，停止本輪移除缺少身分組 ({member.name})：{e}")
                            break
                        except Exception as e:
                            self.logger.error(f"為成員 {member.name} 移除缺少身分組時發生錯誤 (guild={guild_id})：{e}")
            except Exception as e:
                self.logger.error(f"Error during auto-detection of non-mygo members (guild={guild_id}): {e}")

    @non_mygo_command_group.command(name="list", description="取得所有未領取必要身分組的人")
    @require_module("member")
    async def non_mygo_members(self, ctx: discord.ApplicationContext):
        if not is_guild_admin(ctx.author):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            return

        cfg: MemberConfig = await asyncio.to_thread(config_store.get_module_config, ctx.guild.id, "member")  # type: ignore[assignment]
        if cfg.required_role_id is None:
            await ctx.respond("❌ 此伺服器尚未設定必要身分組，請先至管理面板設定。", ephemeral=True)
            return

        required_role = ctx.guild.get_role(cfg.required_role_id)
        required_role_name = required_role.name if required_role is not None else "必要"

        try:
            non_mygo_members = self._get_non_mygo_members(ctx.guild, cfg)
            if not non_mygo_members:
                await ctx.respond(f"所有成員都已領取「{required_role_name}」身分組。")
                return

            view = NonMygoMemberPage(self.logger, non_mygo_members, ctx.author.id, required_role_name)
            await ctx.respond(embed=view.get_page_embed(), view=view)
        except Exception as e:
            self.logger.error(f"Error responding to non_mygo_members command: {e}")
            await ctx.respond("❌ 發生錯誤，無法取得成員列表。", ephemeral=True)

    @non_mygo_command_group.command(name="kick", description="踢出未領取必要身分組的人")
    @require_module("member")
    async def kick_non_mygo_members(self, ctx: discord.ApplicationContext):
        if not is_guild_admin(ctx.author) or not _can_kick_in_guild(ctx.author, ctx.guild):
            await ctx.respond("❌ 你沒有踢出成員的權限。", ephemeral=True)
            return

        cfg: MemberConfig = await asyncio.to_thread(config_store.get_module_config, ctx.guild.id, "member")  # type: ignore[assignment]
        if cfg.required_role_id is None:
            await ctx.respond("❌ 此伺服器尚未設定必要身分組，請先至管理面板設定。", ephemeral=True)
            return

        required_role = ctx.guild.get_role(cfg.required_role_id)
        required_role_name = required_role.name if required_role is not None else "必要"

        try:
            non_mygo_members = self._get_non_mygo_members(ctx.guild, cfg)
            await ctx.respond(
                "請選擇要踢出的成員條件：",
                view=KickMenu(self.logger, non_mygo_members, ctx.author.id, required_role_name),
            )
        except Exception as e:
            self.logger.error(f"Error responding to kick_non_mygo_members command: {e}")
            await ctx.respond("❌ 發生錯誤，無法取得成員列表。", ephemeral=True)

    @non_mygo_command_group.command(
        name="auto-detect",
        description="開啟或關閉自動偵測未領取必要身分組的成員，並為其加上標記身分組",
    )
    @require_module("member")
    async def detect_non_mygo_member(self, ctx: discord.ApplicationContext, toggle: bool):
        if not is_guild_admin(ctx.author):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            return

        try:
            async with guild_config_mutation_lock(ctx.guild.id):
                state = await asyncio.to_thread(config_store.get_module_state, ctx.guild.id, "member")
                cfg: MemberConfig = state.config  # type: ignore[assignment]
                if toggle and cfg.missing_role_id is not None:
                    missing_role = ctx.guild.get_role(cfg.missing_role_id)
                    if missing_role is not None:
                        if _is_unsafe_auto_role(missing_role):
                            await ctx.respond("❌ 已設定的缺少身分組標記為受託管或具特權權限之身分組，無法啟用自動偵測。", ephemeral=True)
                            return
                        if not _can_manage_role(ctx.author, missing_role, ctx.guild):
                            await ctx.respond("❌ 你的權限或身分組階層不足，無法管理已設定的缺少身分組標記。", ephemeral=True)
                            return

                updated_cfg = state.config.model_dump(mode="python")
                updated_cfg["auto_detect"] = bool(toggle)
                await asyncio.to_thread(
                    config_store.update_module_config,
                    ctx.guild.id,
                    "member",
                    enabled=state.enabled,
                    config=updated_cfg,
                    updated_by=ctx.author.id,
                )
            if toggle:
                await ctx.respond("✅ 已啟用自動偵測未領取必要身分組的成員功能。")
            else:
                await ctx.respond("✅ 已停用自動偵測未領取必要身分組的成員功能。")
        except Exception as e:
            self.logger.error(f"Error toggling detect_non_mygo_member: {e}")
            await ctx.respond("❌ 發生錯誤，無法更新設定。", ephemeral=True)

    @notify_command_group.command(name="remove-role", description="移除所有成員的通知身分組")
    @require_module("member")
    async def remove_all_notify_role(self, ctx: discord.ApplicationContext):
        if not is_guild_admin(ctx.author):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            return

        cfg: MemberConfig = await asyncio.to_thread(config_store.get_module_config, ctx.guild.id, "member")  # type: ignore[assignment]
        notify_role = ctx.guild.get_role(cfg.notify_role_id) if cfg.notify_role_id is not None else None
        if notify_role is None:
            await ctx.respond("❌ 此伺服器尚未設定有效的通知身分組，請先至管理面板設定。", ephemeral=True)
            return

        if not _can_manage_role(ctx.author, notify_role, ctx.guild):
            await ctx.respond("❌ 你的權限或身分組階層不足，無法管理此通知身分組。", ephemeral=True)
            return

        bot_member = ctx.guild.me
        if bot_member is None or not bot_member.guild_permissions.manage_roles or not (notify_role < bot_member.top_role):
            await ctx.respond("❌ 機器人缺少管理身分組權限或身分組階層不足。", ephemeral=True)
            return

        try:
            await ctx.defer()
            members_with_notify = self._get_role_members(ctx.guild, notify_role)
            if not members_with_notify:
                await ctx.followup.send(f"沒有成員擁有「{notify_role.name}」身分組。")
                return

            removed: List[discord.Member] = []
            for member in members_with_notify:
                if not _can_modify_member(ctx.author, member, ctx.guild):
                    continue
                try:
                    await member.remove_roles(notify_role, reason=f"移除所有成員的「{notify_role.name}」身分組")
                    removed.append(member)
                except Exception as e:
                    self.logger.error(f"移除成員 {member.name} 的「{notify_role.name}」身分組時發生錯誤：{e}")

            view = RemoveRolePage(self.logger, notify_role.name, removed, requester_id=ctx.author.id)
            await ctx.followup.send(embed=view.get_page_embed(), view=view)
        except Exception as e:
            self.logger.error(f"Error removing all notify roles: {e}")
            await ctx.followup.send("❌ 發生錯誤，無法執行指令。", ephemeral=True)

    @non_mygo_command_group.command(name="remove-role", description="移除所有成員的未領取必要身分組標記")
    @require_module("member")
    async def remove_all_no_mygo_role(self, ctx: discord.ApplicationContext):
        if not is_guild_admin(ctx.author):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            return

        cfg: MemberConfig = await asyncio.to_thread(config_store.get_module_config, ctx.guild.id, "member")  # type: ignore[assignment]
        missing_role = ctx.guild.get_role(cfg.missing_role_id) if cfg.missing_role_id is not None else None
        if missing_role is None:
            await ctx.respond("❌ 此伺服器尚未設定有效的缺少身分組標記，請先至管理面板設定。", ephemeral=True)
            return

        if not _can_manage_role(ctx.author, missing_role, ctx.guild):
            await ctx.respond("❌ 你的權限或身分組階層不足，無法管理此缺少身分組標記。", ephemeral=True)
            return

        bot_member = ctx.guild.me
        if bot_member is None or not bot_member.guild_permissions.manage_roles or not (missing_role < bot_member.top_role):
            await ctx.respond("❌ 機器人缺少管理身分組權限或身分組階層不足。", ephemeral=True)
            return

        try:
            await ctx.defer()
            members_with_missing = self._get_role_members(ctx.guild, missing_role)
            if not members_with_missing:
                await ctx.followup.send(f"沒有成員擁有「{missing_role.name}」身分組。")
                return

            removed: List[discord.Member] = []
            for member in members_with_missing:
                if not _can_modify_member(ctx.author, member, ctx.guild):
                    continue
                try:
                    await member.remove_roles(missing_role, reason=f"移除所有成員的「{missing_role.name}」身分組")
                    removed.append(member)
                except Exception as e:
                    self.logger.error(f"移除成員 {member.name} 的「{missing_role.name}」身分組時發生錯誤：{e}")

            view = RemoveRolePage(self.logger, missing_role.name, removed, requester_id=ctx.author.id)
            await ctx.followup.send(embed=view.get_page_embed(), view=view)
        except Exception as e:
            self.logger.error(f"Error removing all missing roles: {e}")
            await ctx.followup.send("❌ 發生錯誤，無法執行指令。", ephemeral=True)


def setup(bot: commands.Bot):
    bot.add_cog(Member(bot))
