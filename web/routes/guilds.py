from fastapi import APIRouter

from web.routes import guilds_core, guilds_enrich, guilds_modules, guilds_ops

router = APIRouter(tags=["guilds"])
router.include_router(guilds_core.router)
router.include_router(guilds_modules.router)
router.include_router(guilds_enrich.router)
router.include_router(guilds_ops.router)
