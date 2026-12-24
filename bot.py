import asyncio
import contextlib
import logging
import os
import signal
import sys
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Optional

import discord
from discord.ext import commands

from internal import db, utils
from internal.config import CONFIG, validate_web_config
from internal.guild_config import config_store
from internal.runtime import BotRuntime
from model import log as log_model
from model import web_session as web_session_model

SESSION_PRUNE_INTERVAL_SECONDS = 6 * 60 * 60  # 6 hours
LOG_PRUNE_INTERVAL_SECONDS = 6 * 60 * 60  # 6 hours
LOG_RETENTION_DAYS = 90


class MyBot(commands.Bot):
    def __init__(self, runtime: Optional[BotRuntime] = None):
        super().__init__(
            intents=discord.Intents.all(),
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True),
        )
        self.runtime = runtime
        self.request_shutdown = runtime.request_shutdown if runtime is not None else self._fallback_shutdown
        self.request_restart = runtime.request_restart if runtime is not None else self._fallback_restart
        self.date = datetime.now().strftime("%Y%m%d")
        self._guild_sync_lock = asyncio.Lock()
        self.initial_extensions = sorted(f"cog.{p.stem}" for p in Path("./cog").iterdir() if p.suffix == ".py")

    async def __aenter__(self) -> "MyBot":
        await super().__aenter__()
        return self

    def _fallback_shutdown(self) -> None:
        if not self.is_closed():
            asyncio.create_task(self.close())

    def _fallback_restart(self) -> None:
        self._fallback_shutdown()

    async def on_ready(self):
        game = discord.Game("🦪")
        print(f"✅ Logged in as {self.user}")
        await self.change_presence(status=discord.Status.online, activity=game)
        self.remove_command("help")
        # 防止斷線重連時重複創建 task
        if not hasattr(self, "midnight_log_task") or self.midnight_log_task.done():
            self.midnight_log_task = self.loop.create_task(self.auto_update_log_at_midnight())
        await self._sync_all_guilds()

    async def _sync_all_guilds(self) -> None:
        logger = logging.getLogger("bot")
        async with self._guild_sync_lock:
            guild_snapshots = [
                (g.id, g.name, g.icon.key if g.icon else None) for g in self.guilds if not getattr(g, "unavailable", False) and g.name
            ]
            if not guild_snapshots:
                return

            def _sync_sync() -> None:
                for gid, name, icon_hash in guild_snapshots:
                    try:
                        config_store.ensure_guild_record(gid, name, icon_hash)
                    except Exception as exc:
                        logger.warning("Failed to sync guild %s on_ready: %s", gid, exc)

            await asyncio.to_thread(_sync_sync)

    async def on_guild_join(self, guild: discord.Guild):
        logger = logging.getLogger("bot")
        async with self._guild_sync_lock:
            try:
                await asyncio.to_thread(
                    config_store.ensure_guild_record,
                    guild.id,
                    guild.name,
                    guild.icon.key if guild.icon else None,
                )
                logger.info("Joined guild %s (%s)", guild.name, guild.id)
            except Exception as exc:
                logger.error("Failed to record joined guild %s: %s", guild.id, exc)

    async def on_guild_remove(self, guild: discord.Guild):
        logger = logging.getLogger("bot")
        async with self._guild_sync_lock:
            try:
                await asyncio.to_thread(config_store.mark_guild_inactive, guild.id)
                logger.info("Removed from guild %s (%s)", guild.name, guild.id)
            except Exception as exc:
                logger.error("Failed to mark guild %s inactive: %s", guild.id, exc)

    async def on_guild_update(self, before: discord.Guild, after: discord.Guild):
        if before.name == after.name and before.icon == after.icon:
            return
        logger = logging.getLogger("bot")
        async with self._guild_sync_lock:
            try:
                await asyncio.to_thread(
                    config_store.ensure_guild_record,
                    after.id,
                    after.name,
                    after.icon.key if after.icon else None,
                )
            except Exception as exc:
                logger.warning("Failed to update guild %s metadata: %s", after.id, exc)

    async def on_application_command_error(self, ctx: discord.ApplicationContext, error: discord.DiscordException) -> None:
        if isinstance(error, (commands.CheckFailure, discord.CheckFailure)):
            return
        logger = logging.getLogger("bot")
        cmd_name = getattr(getattr(ctx, "command", None), "qualified_name", "unknown")
        logger.error("Unhandled error in application command %s: %s", cmd_name, error, exc_info=error)

    async def close(self):
        logger = logging.getLogger("bot")
        midnight_task = getattr(self, "midnight_log_task", None)
        if midnight_task is not None and not midnight_task.done():
            midnight_task.cancel()
            try:
                await midnight_task
            except asyncio.CancelledError:
                pass
        for ext in list(self.extensions.keys()):
            try:
                self.unload_extension(ext)
            except Exception as exc:
                logger.warning("Failed to unload extension %s during close: %s", ext, exc)
        await super().close()

    def load_extensions(self):
        for ext in self.initial_extensions:
            try:
                self.load_extension(ext)
                print(f"✅ 已加載擴展：{ext}")
            except Exception as e:
                print(f"❌ 無法加載擴展 {ext}: {e}")

    async def auto_update_log_at_midnight(self):
        while True:
            now = datetime.now()
            # 算到下個 0 點還有幾秒
            tomorrow = datetime.combine(now.date() + timedelta(days=1), time.min)
            seconds_to_midnight = max(1.0, (tomorrow - now).total_seconds())
            print(f"將於 {int(seconds_to_midnight) + 5} 秒後更新日誌")
            await asyncio.sleep(seconds_to_midnight + 5)  # 加上 5 秒的偏移
            print("每日 12 點已到，正在更新日誌...")
            setup_daily_logger()  # 更新日誌設定


def setup_daily_logger():
    """設定每日日誌"""
    log_dir = Path("logs")
    log_dir.mkdir(parents=True, exist_ok=True)

    # 設定日誌檔案名稱
    log_file = log_dir / f"bot_{datetime.now():%Y%m%d}.log"

    # 重新配置日誌（force=True 會先安全關閉並移除既有的 handlers）
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[logging.FileHandler(log_file, encoding="utf-8"), logging.StreamHandler()],
        force=True,
    )

    return logging.getLogger()


def setup_tmp_dir():
    """確保 tmp 目錄存在"""
    tmp_dir = Path("tmp")
    if not tmp_dir.is_dir():
        tmp_dir.mkdir(parents=True, exist_ok=True)


async def _wait_interruptible(seconds: float, shutdown_event: asyncio.Event) -> None:
    try:
        await asyncio.wait_for(shutdown_event.wait(), timeout=seconds)
    except asyncio.TimeoutError:
        return


async def _prune_sessions_loop(shutdown_event: asyncio.Event) -> None:
    logger = logging.getLogger("web.session")
    while not shutdown_event.is_set():
        try:
            pruned = await asyncio.to_thread(web_session_model.prune_expired_sessions)
            if pruned:
                logger.info("Pruned %d expired web sessions", pruned)
        except Exception as exc:
            logger.warning("Failed to prune expired web sessions: %s", exc)
        await _wait_interruptible(SESSION_PRUNE_INTERVAL_SECONDS, shutdown_event)


async def _maintenance_loop(shutdown_event: asyncio.Event) -> None:
    logger = logging.getLogger("bot.maintenance")
    while not shutdown_event.is_set():
        try:
            pruned = await asyncio.to_thread(log_model.prune_old_logs, LOG_RETENTION_DAYS)
            if pruned:
                logger.info("Pruned %d command logs older than %d days", pruned, LOG_RETENTION_DAYS)
        except Exception as exc:
            logger.warning("Failed to prune old command logs: %s", exc)
        await _wait_interruptible(LOG_PRUNE_INTERVAL_SECONDS, shutdown_event)


async def run_web_server(runtime: BotRuntime, shutdown_event: asyncio.Event) -> None:
    """Run FastAPI + Uvicorn completely isolated from the Discord bot lifecycle."""
    logger = logging.getLogger("web")

    if not CONFIG.web.enabled:
        logger.warning("Web dashboard disabled: web.enabled is false")
        return
    web_errors = validate_web_config(CONFIG)
    if web_errors:
        for err in web_errors:
            logger.warning("Web dashboard disabled: %s", err)
        return

    try:
        import uvicorn

        from web.app import create_app
    except Exception as exc:
        logger.error("Web dashboard disabled: failed to import web dependencies (%s)", exc)
        return

    prune_task: Optional[asyncio.Task] = None
    try:
        app = create_app(runtime)
        uvicorn_config = uvicorn.Config(
            app,
            host=CONFIG.web.host,
            port=CONFIG.web.port,
            log_config=None,
            proxy_headers=True,
            forwarded_allow_ips=CONFIG.web.trusted_proxy_ips,
        )

        class _EmbeddedUvicornServer(uvicorn.Server):
            # Prevent Uvicorn from hijacking SIGINT/SIGTERM from bot.py's lifecycle coordinator
            @contextlib.contextmanager
            def capture_signals(self):
                yield

            def install_signal_handlers(self) -> None:
                return None

        server = _EmbeddedUvicornServer(uvicorn_config)
        runtime.web_server = server

        prune_task = asyncio.create_task(_prune_sessions_loop(shutdown_event), name="web-session-pruner")
        logger.info("Starting Web dashboard on http://%s:%s", CONFIG.web.host, CONFIG.web.port)
        await server.serve()
    except asyncio.CancelledError:
        raise
    except BaseException as exc:
        # Catch BaseException (including SystemExit raised by Uvicorn on port-bind errors)
        # so a web server failure NEVER crashes or stops the Discord bot.
        logger.error("Web server stopped unexpectedly (Discord bot continues running): %s", exc, exc_info=True)
    finally:
        runtime.web_server = None
        if prune_task is not None and not prune_task.done():
            prune_task.cancel()
            try:
                await prune_task
            except asyncio.CancelledError:
                pass


async def run_bot_loop(runtime: BotRuntime, shutdown_event: asyncio.Event) -> None:
    """Run the Discord bot with automatic reconnect until shutdown_event is set."""
    logger = logging.getLogger("bot")
    current_date = datetime.now().strftime("%Y%m%d")

    while not shutdown_event.is_set():
        today = datetime.now().strftime("%Y%m%d")
        if current_date != today:
            logger = setup_daily_logger()
            current_date = today
            logger.info(f"日誌系統已更新至 {today}")

        setup_tmp_dir()

        async with MyBot(runtime=runtime) as bot:
            runtime.bot = bot
            shutdown_watcher: Optional[asyncio.Task] = None
            try:
                if os.environ.get("CI_RUNNING") == "true":
                    logger.info("CI 環境中，將不會啟動機器人")
                    await _wait_interruptible(30, shutdown_event)
                    break

                async def _watch_shutdown() -> None:
                    await shutdown_event.wait()
                    if not bot.is_closed():
                        await bot.close()

                shutdown_watcher = asyncio.create_task(_watch_shutdown(), name="bot-shutdown-watcher")
                bot.load_extensions()
                # 交由外層 while-loop 負責重啟，避免在關閉時與內部重連產生競態
                await bot.start(utils.BOT_TOKEN)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("Discord bot encountered an error: %s", exc, exc_info=True)
            finally:
                if shutdown_watcher is not None and not shutdown_watcher.done():
                    if shutdown_event.is_set():
                        try:
                            await asyncio.wait_for(shutdown_watcher, timeout=10.0)
                        except asyncio.TimeoutError:
                            shutdown_watcher.cancel()
                            try:
                                await shutdown_watcher
                            except asyncio.CancelledError:
                                pass
                    else:
                        shutdown_watcher.cancel()
                        try:
                            await shutdown_watcher
                        except asyncio.CancelledError:
                            pass
                if not bot.is_closed():
                    await bot.close()
                runtime.bot = None

        if not shutdown_event.is_set():
            await _wait_interruptible(10, shutdown_event)


async def main() -> bool:
    setup_tmp_dir()
    db.run_migrations()
    logger = setup_daily_logger()
    logger.info("啟動 Discord 機器人與設定面板...")

    shutdown_event = asyncio.Event()
    runtime = BotRuntime(config_store=config_store, shutdown_event=shutdown_event)

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, runtime.request_shutdown)
        except NotImplementedError:
            pass

    maintenance_task = asyncio.create_task(_maintenance_loop(shutdown_event), name="log-maintenance")
    web_task = asyncio.create_task(run_web_server(runtime, shutdown_event), name="web-server")
    bot_task = asyncio.create_task(run_bot_loop(runtime, shutdown_event), name="discord-bot")

    try:
        # Wait for the Discord bot loop to exit (web_task failures are isolated and do NOT stop bot_task)
        await bot_task
    finally:
        shutdown_event.set()
        if runtime.web_server is not None:
            runtime.web_server.should_exit = True
        if not web_task.done():
            try:
                await asyncio.wait_for(web_task, timeout=10.0)
            except asyncio.TimeoutError:
                logger.warning("Timed out waiting for web server shutdown; cancelling task")
                web_task.cancel()
                try:
                    await web_task
                except asyncio.CancelledError:
                    pass
        if not maintenance_task.done():
            maintenance_task.cancel()
            try:
                await maintenance_task
            except asyncio.CancelledError:
                pass
        pending_bg = [t for t in list(runtime.background_tasks) if not t.done()]
        if pending_bg:
            _, still_pending = await asyncio.wait(pending_bg, timeout=15.0)
            for task in still_pending:
                task.cancel()
            if still_pending:
                await asyncio.gather(*still_pending, return_exceptions=True)
        await runtime.close_http_session()
        db.engine.dispose()

    return runtime.restart_requested


if __name__ == "__main__":
    should_restart = asyncio.run(main())
    if should_restart:
        logging.shutdown()
        os.execl(sys.executable, sys.executable, *sys.argv)
