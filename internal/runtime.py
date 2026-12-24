import asyncio
import logging
import time
from collections.abc import Coroutine
from dataclasses import dataclass, field
from typing import Any, Optional

from internal.guild_config import GuildConfigStore
from internal.guild_config import config_store as default_config_store

logger = logging.getLogger(__name__)


@dataclass
class BotRuntime:
    """Shared in-process runtime holder connecting Discord bot and FastAPI web server."""

    bot: Any = None
    config_store: GuildConfigStore = field(default_factory=lambda: default_config_store)
    started_at: float = field(default_factory=time.monotonic)
    shutdown_event: Optional[asyncio.Event] = None
    restart_requested: bool = False
    web_server: Any = None
    background_tasks: set[asyncio.Task[Any]] = field(default_factory=set)
    http_session: Any = None

    async def get_http_session(self) -> Any:
        """Return a lazily-initialized shared `aiohttp.ClientSession`."""
        import aiohttp

        if self.http_session is None or self.http_session.closed:
            self.http_session = aiohttp.ClientSession()
        return self.http_session

    async def close_http_session(self) -> None:
        """Close the shared `aiohttp.ClientSession` if currently open."""
        if self.http_session is not None and not self.http_session.closed:
            await self.http_session.close()
        self.http_session = None

    def create_background_task(
        self,
        coro: Coroutine[Any, Any, Any],
        *,
        name: Optional[str] = None,
    ) -> asyncio.Task[Any]:
        """Spawn a strongly-referenced background task with automatic cleanup and error logging."""
        task: asyncio.Task[Any] = asyncio.create_task(coro, name=name)
        self.background_tasks.add(task)

        def _on_done(done_task: asyncio.Task[Any]) -> None:
            self.background_tasks.discard(done_task)
            if done_task.cancelled():
                return
            exc = done_task.exception()
            if exc is not None:
                logger.error(
                    "Background task %s failed: %s",
                    done_task.get_name(),
                    exc,
                    exc_info=(type(exc), exc, exc.__traceback__),
                )

        task.add_done_callback(_on_done)
        return task

    def request_shutdown(self) -> None:
        """Signal graceful shutdown for both Uvicorn and the Discord bot."""
        self.restart_requested = False
        if self.web_server is not None:
            self.web_server.should_exit = True
        if self.shutdown_event is not None:
            self.shutdown_event.set()

    def request_restart(self) -> None:
        """Signal graceful shutdown followed by clean process re-exec.

        Becomes a no-op if shutdown is already in progress to prevent SIGINT/restart races.
        """
        if self.shutdown_event is not None and self.shutdown_event.is_set():
            return
        self.restart_requested = True
        if self.web_server is not None:
            self.web_server.should_exit = True
        if self.shutdown_event is not None:
            self.shutdown_event.set()


__all__ = ["BotRuntime"]
