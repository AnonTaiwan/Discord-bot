import asyncio
import logging
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from pydantic import ValidationError

from internal.guild_config import MODULE_REGISTRY
from internal.security import PRIVILEGED_ROLE_PERMISSIONS, DiscordPermission
from web.deps import (
    GuildAdminContext,
    get_runtime,
    require_guild_admin,
    require_guild_admin_mutation,
)
from web.routes.guilds_common import (
    guild_config_mutation_lock,
    to_module_dto,
    validate_module_actor_permissions,
    validate_module_guild_ownership,
    visible_module_dtos,
)
from web.schemas import (
    BulkModuleToggleRequest,
    BulkModuleToggleResponse,
    GuildModulesResponse,
    ModuleStatusDTO,
    ModuleUpdateRequest,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/guilds", tags=["guilds"])


def _validate_member_missing_role(ctx: GuildAdminContext, missing_role_id: Optional[int]) -> None:
    """Prevent privilege escalation via member.missing_role_id auto-assignment."""
    if missing_role_id is None:
        return

    role = ctx.guild.get_role(missing_role_id)
    if role is None:
        raise HTTPException(
            status_code=422,
            detail=f"身分組 ID {missing_role_id} 不屬於此伺服器或不存在",
        )

    if ctx.user.is_developer or getattr(ctx.guild, "owner_id", None) == ctx.user.user_id:
        return

    actor_member = ctx.member if ctx.member is not None else ctx.guild.get_member(ctx.user.user_id)
    if actor_member is None:
        raise HTTPException(
            status_code=403,
            detail="無法驗證您在此伺服器的身分組權限，無法設定自動指派身分組",
        )

    if not getattr(actor_member.guild_permissions, DiscordPermission.MANAGE_ROLES, False):
        raise HTTPException(
            status_code=403,
            detail="設定自動指派身分組需要「管理身分組」權限",
        )

    if getattr(role, "is_default", lambda: False)():
        raise HTTPException(
            status_code=422,
            detail="不可將預設身分組 @everyone 設為自動指派身分組",
        )

    if getattr(role, "managed", False):
        raise HTTPException(
            status_code=422,
            detail="不可將受外部整合或機器人管理的身分組設為自動指派身分組",
        )

    role_perms = getattr(role, "permissions", None)
    if role_perms is not None and any(getattr(role_perms, perm, False) for perm in PRIVILEGED_ROLE_PERMISSIONS):
        raise HTTPException(
            status_code=422,
            detail="基於安全考量，不可將具有管理或高風險權限的身分組設為自動指派身分組",
        )

    if not (role < actor_member.top_role):
        raise HTTPException(
            status_code=403,
            detail="不可設定位階高於或等於您最高身分組的自動指派身分組",
        )


async def _run_routine_manage_refresh(cog: Any, guild_id: int) -> None:
    try:
        await cog.update_guild_countdowns(guild_id)
    except Exception as exc:
        logger.warning("Failed to refresh routine_manage countdowns for guild %s: %s", guild_id, exc)


@router.get("/{guild_id}/modules", response_model=GuildModulesResponse)
async def list_guild_modules(
    request: Request,
    ctx: GuildAdminContext = Depends(require_guild_admin),
) -> GuildModulesResponse:
    runtime = get_runtime(request)
    states = await asyncio.to_thread(runtime.config_store.get_all_module_states, ctx.guild_id)
    return GuildModulesResponse(modules=visible_module_dtos(states, is_developer=ctx.user.is_developer))


@router.post("/{guild_id}/modules/bulk", response_model=BulkModuleToggleResponse)
async def bulk_toggle_guild_modules(
    body: BulkModuleToggleRequest,
    request: Request,
    ctx: GuildAdminContext = Depends(require_guild_admin_mutation),
) -> BulkModuleToggleResponse:
    runtime = get_runtime(request)
    if body.module_keys is not None:
        target_keys: list[str] = []
        seen: set[str] = set()
        for key in body.module_keys:
            if key in seen:
                continue
            defn = MODULE_REGISTRY.get(key)
            if defn is None:
                raise HTTPException(status_code=404, detail=f"找不到模組：{key}")
            if defn.is_global_dev_only and not ctx.user.is_developer:
                raise HTTPException(status_code=403, detail="此系統模組僅限全域開發者設定")
            seen.add(key)
            target_keys.append(key)
    else:
        target_keys = [key for key, defn in MODULE_REGISTRY.items() if not defn.is_global_dev_only]

    async with guild_config_mutation_lock(ctx.guild_id):
        states = await asyncio.to_thread(runtime.config_store.get_all_module_states, ctx.guild_id)
        updated_keys: list[str] = []
        skipped_keys: list[str] = []

        if body.enabled:
            core_config = await runtime.config_store.get_core_config_async(ctx.guild_id)
            for key in target_keys:
                defn = MODULE_REGISTRY[key]
                current_state = states.get(key)
                current_config = current_state.config if current_state is not None else defn.schema()
                raw_config = current_config.model_dump(mode="json")
                try:
                    validated = await asyncio.to_thread(
                        lambda d=defn, rc=raw_config: d.schema.model_validate(rc, context={"skip_dns": False})
                    )
                    validate_module_guild_ownership(validated, ctx.guild, module_key=key)
                    validate_module_actor_permissions(
                        ctx,
                        key,
                        validated,
                        current_config,
                        check_channel_perms=True,
                        core_config=core_config,
                    )
                    if key == "member":
                        _validate_member_missing_role(ctx, getattr(validated, "missing_role_id", None))
                except (ValidationError, HTTPException):
                    skipped_keys.append(key)
                    continue
                updated_keys.append(key)
        else:
            updated_keys = list(target_keys)

        refreshed_states = await asyncio.to_thread(
            runtime.config_store.bulk_update_module_enabled,
            ctx.guild_id,
            updated_keys,
            body.enabled,
            ctx.user.user_id,
        )

    if body.enabled and "routine_manage" in updated_keys and runtime.bot is not None:
        routine_cog = runtime.bot.get_cog("RoutineManage")
        if routine_cog is not None and hasattr(routine_cog, "update_guild_countdowns"):
            runtime.create_background_task(
                _run_routine_manage_refresh(routine_cog, ctx.guild_id),
                name=f"countdown-refresh-{ctx.guild_id}",
            )

    return BulkModuleToggleResponse(
        updated_keys=updated_keys,
        skipped_keys=skipped_keys,
        modules=visible_module_dtos(refreshed_states, is_developer=ctx.user.is_developer),
    )


@router.put("/{guild_id}/modules/{module_key}", response_model=ModuleStatusDTO)
async def update_guild_module(
    module_key: str,
    body: ModuleUpdateRequest,
    request: Request,
    ctx: GuildAdminContext = Depends(require_guild_admin_mutation),
) -> ModuleStatusDTO:
    defn = MODULE_REGISTRY.get(module_key)
    if defn is None:
        raise HTTPException(status_code=404, detail=f"找不到模組：{module_key}")

    if defn.is_global_dev_only and not ctx.user.is_developer:
        raise HTTPException(status_code=403, detail="此系統模組僅限全域開發者設定")

    runtime = get_runtime(request)
    async with guild_config_mutation_lock(ctx.guild_id):
        existing_config = await runtime.config_store.get_module_config_async(ctx.guild_id, module_key)

        # Validate in worker thread (HealthConfig performs DNS resolution for SSRF checks).
        # When disabling a module without modifying its stored config, skip live DNS and
        # guild-resource checks so admins can always disable a module even if a channel/role
        # was deleted or a host is down. Any config change ALWAYS runs full live checks.
        raw_config = body.config or {}
        if body.enabled:
            try:
                validated = await asyncio.to_thread(lambda: defn.schema.model_validate(raw_config, context={"skip_dns": False}))
            except ValidationError as exc:
                raise HTTPException(status_code=422, detail=jsonable_encoder(exc.errors(include_context=False))) from exc
            run_live_checks = True
        else:
            try:
                validated = await asyncio.to_thread(lambda: defn.schema.model_validate(raw_config, context={"skip_dns": True}))
            except ValidationError as exc:
                raise HTTPException(status_code=422, detail=jsonable_encoder(exc.errors(include_context=False))) from exc
            config_changed = validated.model_dump(mode="python") != existing_config.model_dump(mode="python")
            if config_changed:
                try:
                    validated = await asyncio.to_thread(lambda: defn.schema.model_validate(raw_config, context={"skip_dns": False}))
                except ValidationError as exc:
                    raise HTTPException(status_code=422, detail=jsonable_encoder(exc.errors(include_context=False))) from exc
            run_live_checks = config_changed

        # Enforce Google Drive trust boundary: only developer_ids may change Drive fields
        if module_key == "record" and not ctx.user.is_developer:
            if getattr(validated, "drive_upload_enabled", False) != getattr(existing_config, "drive_upload_enabled", False) or getattr(
                validated, "google_drive_folder_id", None
            ) != getattr(existing_config, "google_drive_folder_id", None):
                raise HTTPException(
                    status_code=403,
                    detail="僅限全域開發者修改 Google 雲端硬碟上傳設定",
                )

        # Enforce dev-command role grant boundary on log module
        if module_key == "log" and not ctx.user.is_developer:
            if getattr(validated, "allowed_role_ids", []) != getattr(existing_config, "allowed_role_ids", []):
                raise HTTPException(
                    status_code=403,
                    detail="僅限全域開發者修改開發者指令授權身分組",
                )

        # Enforce sink-channel Administrator boundary even when disabling with modified config
        validate_module_actor_permissions(ctx, module_key, validated, existing_config, check_channel_perms=False)

        if run_live_checks:
            core_config = await runtime.config_store.get_core_config_async(ctx.guild_id)
            validate_module_guild_ownership(validated, ctx.guild, module_key=module_key)
            validate_module_actor_permissions(
                ctx,
                module_key,
                validated,
                existing_config,
                check_channel_perms=True,
                core_config=core_config,
            )

        # Enforce role-hierarchy & non-privileged constraints on member.missing_role_id
        if module_key == "member":
            new_missing_role_id = getattr(validated, "missing_role_id", None)
            old_missing_role_id = getattr(existing_config, "missing_role_id", None)
            if new_missing_role_id is not None and (new_missing_role_id != old_missing_role_id or body.enabled):
                _validate_member_missing_role(ctx, new_missing_role_id)

        updated_state = await asyncio.to_thread(
            runtime.config_store.update_module_config,
            ctx.guild_id,
            module_key,
            body.enabled,
            validated.model_dump(mode="python"),
            ctx.user.user_id,
            skip_dns=True,
        )

    if module_key == "routine_manage" and body.enabled and runtime.bot is not None:
        routine_cog = runtime.bot.get_cog("RoutineManage")
        if routine_cog is not None and hasattr(routine_cog, "update_guild_countdowns"):
            runtime.create_background_task(
                _run_routine_manage_refresh(routine_cog, ctx.guild_id),
                name=f"routine-manage-refresh-{ctx.guild_id}",
            )

    return to_module_dto(module_key, updated_state)
