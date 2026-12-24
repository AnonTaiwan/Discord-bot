import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError

from model import enrich as enrich_model
from web.deps import (
    BotRuntime,
    GuildAdminContext,
    get_runtime,
    require_guild_admin,
    require_guild_admin_mutation,
)
from web.routes.guilds_common import (
    CHANNEL_PERM_WEBHOOK_POST,
    assert_actor_channel_permissions,
    is_guild_administrator,
    is_unique_violation,
    resolve_discord_user,
)
from web.schemas import (
    EnrichPersonaReadDTO,
    EnrichProfileCreateRequest,
    EnrichProfileReadDTO,
    EnrichProfileReadListResponse,
    EnrichProfileUpdateRequest,
)

router = APIRouter(prefix="/api/guilds", tags=["guilds"])


def _serialize_enrich_profile_read(
    profile: enrich_model.EnrichProfile,
    personas: list[enrich_model.EnrichPersona],
    *,
    ctx: GuildAdminContext,
    runtime: BotRuntime,
) -> EnrichProfileReadDTO:
    persona_dtos: list[EnrichPersonaReadDTO] = []
    for p in personas:
        try:
            msgs = json.loads(p.custom_messages_json) if p.custom_messages_json else []
            if not isinstance(msgs, list):
                msgs = []
        except Exception:
            msgs = []
        persona_dtos.append(
            EnrichPersonaReadDTO.model_construct(
                id=p.id,
                name=p.name or "",
                avatar_b64=p.avatar_b64,
                custom_messages=[str(m) for m in msgs],
            )
        )
    return EnrichProfileReadDTO.model_construct(
        id=profile.id or 0,
        guild_id=profile.guild_id,
        user_id=profile.user_id,
        user=resolve_discord_user(
            ctx.guild,
            runtime.bot,
            profile.user_id,
            allow_global_lookup=ctx.user.is_developer,
        ),
        gender=profile.gender or "",
        status=bool(profile.status),
        online_remind=bool(profile.online_remind),
        personas=persona_dtos,
    )


async def _assert_enrich_write_permissions(ctx: GuildAdminContext, runtime: BotRuntime) -> None:
    if is_guild_administrator(ctx):
        return
    core_cfg = await runtime.config_store.get_core_config_async(ctx.guild_id)
    enrich_cfg = await runtime.config_store.get_module_config_async(ctx.guild_id, "enrich")
    enrich_cids: list[int | None] = list(getattr(enrich_cfg, "allowed_channel_ids", []))
    remind_cid = getattr(enrich_cfg, "online_remind_channel_id", None)
    if remind_cid is None:
        remind_cid = core_cfg.offtopic_channel_id
    enrich_cids.append(remind_cid)
    assert_actor_channel_permissions(
        ctx,
        enrich_cids,
        CHANNEL_PERM_WEBHOOK_POST,
        action_label="檢視頻道、傳送訊息與管理 Webhook",
    )


@router.get("/{guild_id}/enrich/profiles", response_model=EnrichProfileReadListResponse)
async def list_enrich_profiles(
    ctx: GuildAdminContext = Depends(require_guild_admin),
    runtime: BotRuntime = Depends(get_runtime),
) -> EnrichProfileReadListResponse:
    rows = await asyncio.to_thread(enrich_model.list_profiles, ctx.guild_id)
    return EnrichProfileReadListResponse(
        profiles=[_serialize_enrich_profile_read(profile, personas, ctx=ctx, runtime=runtime) for profile, personas in rows]
    )


@router.post(
    "/{guild_id}/enrich/profiles",
    response_model=EnrichProfileReadDTO,
    status_code=status.HTTP_201_CREATED,
)
async def create_enrich_profile(
    body: EnrichProfileCreateRequest,
    ctx: GuildAdminContext = Depends(require_guild_admin_mutation),
    runtime: BotRuntime = Depends(get_runtime),
) -> EnrichProfileReadDTO:
    await _assert_enrich_write_permissions(ctx, runtime)
    personas_payload = [p.model_dump(mode="python") for p in body.personas]
    try:
        profile, personas = await asyncio.to_thread(
            enrich_model.create_profile,
            ctx.guild_id,
            body.user_id,
            body.gender,
            body.status,
            body.online_remind,
            personas_payload,
        )
    except enrich_model.EnrichProfileLimitError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except IntegrityError as exc:
        if is_unique_violation(exc, "uq_enrichprofile_guild_user", "enrichprofile.guild_id, enrichprofile.user_id"):
            raise HTTPException(status_code=409, detail="此使用者在本伺服器已有 Enrich 設定檔") from exc
        if is_unique_violation(exc, "uq_enrichpersona_profile_name", "enrichpersona.profile_id, enrichpersona.name"):
            raise HTTPException(status_code=409, detail="同一個設定檔中不可有重複的分身名稱") from exc
        raise
    return _serialize_enrich_profile_read(profile, personas, ctx=ctx, runtime=runtime)


@router.put("/{guild_id}/enrich/profiles/{profile_id}", response_model=EnrichProfileReadDTO)
async def update_enrich_profile(
    profile_id: int,
    body: EnrichProfileUpdateRequest,
    ctx: GuildAdminContext = Depends(require_guild_admin_mutation),
    runtime: BotRuntime = Depends(get_runtime),
) -> EnrichProfileReadDTO:
    await _assert_enrich_write_permissions(ctx, runtime)
    personas_payload = [p.model_dump(mode="python") for p in body.personas] if body.personas is not None else None
    try:
        result = await asyncio.to_thread(
            enrich_model.update_profile,
            ctx.guild_id,
            profile_id,
            gender=body.gender,
            status=body.status,
            online_remind=body.online_remind,
            personas=personas_payload,
        )
    except IntegrityError as exc:
        if is_unique_violation(exc, "uq_enrichpersona_profile_name", "enrichpersona.profile_id, enrichpersona.name"):
            raise HTTPException(status_code=409, detail="同一個設定檔中不可有重複的分身名稱") from exc
        raise
    if result is None:
        raise HTTPException(status_code=404, detail="找不到指定的 Enrich 設定檔")
    profile, personas = result
    return _serialize_enrich_profile_read(profile, personas, ctx=ctx, runtime=runtime)


@router.delete("/{guild_id}/enrich/profiles/{profile_id}")
async def delete_enrich_profile(
    profile_id: int,
    ctx: GuildAdminContext = Depends(require_guild_admin_mutation),
    runtime: BotRuntime = Depends(get_runtime),
) -> dict[str, bool]:
    await _assert_enrich_write_permissions(ctx, runtime)
    deleted = await asyncio.to_thread(enrich_model.delete_profile, ctx.guild_id, profile_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="找不到指定的 Enrich 設定檔")
    return {"ok": True}
