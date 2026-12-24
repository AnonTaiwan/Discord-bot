import asyncio
import os
import shutil
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

import discord
from discord import sinks
from discord.ext import commands, tasks
from pydub import AudioSegment

import internal.GoogleDrive as gdrive
from internal import utils
from internal.guild_config import config_store, is_operator_async, require_module
from internal.module_schemas import RecordConfig


@dataclass
class RecordingSession:
    guild_id: int
    voice_client: discord.VoiceClient
    text_channel_id: int
    voice_channel_id: int
    timestamp: str
    session_dir: Path
    started_at: float
    last_restarted_at: float


class TimedWaveSink(sinks.WaveSink):
    def __init__(self, guild_id: int, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.guild_id = guild_id
        self.start_recording_time = time.time()
        self.user_offsets: dict[int, float] = {}

    def write(self, data, user_id):
        """記錄音訊偏移時間並寫入緩衝區。"""
        try:
            if user_id not in self.user_offsets:
                self.user_offsets[user_id] = time.time() - self.start_recording_time
            super().write(data, user_id)
        except Exception as e:
            utils.get_logger("record").error(f"寫入音訊包時發生錯誤 (Guild: {self.guild_id}, User: {user_id}): {e}")


class Record(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.logger = utils.get_logger("record")
        self.sessions: dict[int, RecordingSession] = {}
        self._guild_locks: dict[int, asyncio.Lock] = {}
        self.recordings_dir = utils.TMP_DIR / "recordings"
        os.makedirs(self.recordings_dir, exist_ok=True)

    def _get_guild_lock(self, guild_id: int) -> asyncio.Lock:
        lock = self._guild_locks.get(guild_id)
        if lock is None:
            lock = asyncio.Lock()
            self._guild_locks[guild_id] = lock
        return lock

    @property
    def connections(self) -> dict[int, discord.VoiceClient]:
        return {gid: s.voice_client for gid, s in self.sessions.items()}

    @commands.Cog.listener()
    async def on_ready(self):
        self.logger.info("Record Cog is ready.")

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ):
        if self.bot.user is None or member.id != self.bot.user.id:
            return
        if before.channel is not None and after.channel is None:
            guild_id = member.guild.id
            async with self._get_guild_lock(guild_id):
                session = self.sessions.get(guild_id)
                if session is None:
                    return
                vc = session.voice_client
                if vc.is_connected() and member.voice is not None and member.voice.channel is not None:
                    return
                self.sessions.pop(guild_id, None)
                self.logger.info(f"機器人已從伺服器 {guild_id} 的語音頻道中斷連線，清理錄音工作階段。")
                try:
                    if vc.recording:
                        vc.stop_recording()
                except Exception as e:
                    self.logger.warning(f"停止已中斷連線的錄音時發生錯誤 (guild={guild_id})：{e}")
                if not self.sessions and self.restart_recording.is_running():
                    self.restart_recording.cancel()

    async def finished_callback(
        self,
        sink: TimedWaveSink,
        guild_id: int,
        session_dir: Path,
        timestamp: str,
        fallback_channel_id: int,
        *args,
    ):
        """將錄音轉檔與上傳放到受追蹤的背景任務，避免阻塞事件循環。"""
        coro = self._process_recording(sink, guild_id, session_dir, timestamp, fallback_channel_id)
        runtime = getattr(self.bot, "runtime", None)
        if runtime is not None:
            runtime.create_background_task(coro, name=f"record-process-{guild_id}-{timestamp}")
        else:
            asyncio.create_task(coro)

    async def _resolve_output_channel(
        self,
        guild_id: int,
        cfg: RecordConfig,
        fallback_channel_id: int,
    ) -> Optional[discord.TextChannel]:
        core_cfg = await asyncio.to_thread(config_store.get_core_config, guild_id)
        for candidate_id in (cfg.output_channel_id, core_cfg.worker_channel_id, fallback_channel_id):
            if candidate_id is None:
                continue
            ch = self.bot.get_channel(candidate_id)
            if isinstance(ch, discord.TextChannel) and ch.guild.id == guild_id:
                return ch
        return None

    def _mix_and_zip_recording_sync(
        self,
        sink: TimedWaveSink,
        user_names: dict[int, str],
        guild_id: int,
        session_dir: Path,
        timestamp: str,
        zip_base: Path,
        zip_file_path: Path,
    ) -> tuple[list[str], int]:
        """在工作執行緒中完成 PCM 解碼、疊軌、剪輯、淡入、MP3 匯出與 ZIP 打包。"""
        os.makedirs(session_dir, exist_ok=True)
        combined = AudioSegment.silent(duration=0)
        users_with_audio: list[str] = []

        for user_id, audio in sink.audio_data.items():
            user_name = user_names.get(user_id, f"user_{user_id}")
            try:
                audio.file.seek(0, 2)
                if audio.file.tell() < 1000:
                    continue
                audio.file.seek(0)

                audio_segment = AudioSegment.from_raw(audio.file, sample_width=2, frame_rate=48000, channels=2)
                offset_ms = max(0, int(sink.user_offsets.get(user_id, 0) * 1000))

                safe_user_name = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in user_name) or f"user_{user_id}"
                filepath = session_dir / f"{safe_user_name}_{user_id}.mp3"
                audio_segment.export(filepath, format="mp3", bitrate="128k")
                users_with_audio.append(user_name)

                padded_audio = AudioSegment.silent(duration=offset_ms) + audio_segment
                if len(combined) == 0:
                    combined = padded_audio
                else:
                    if len(padded_audio) > len(combined):
                        combined = combined + AudioSegment.silent(duration=len(padded_audio) - len(combined))
                    combined = combined.overlay(padded_audio)
            except Exception as e:
                self.logger.error(f"轉換用戶 {user_name} 失敗 (guild={guild_id})：{e}")

        if not users_with_audio:
            return [], 0

        if len(combined) > 500:
            combined = combined[500:]
        combined = combined.fade_in(300)

        combined_path = session_dir / f"開會集合_{timestamp}.mp3"
        combined.export(combined_path, format="mp3", bitrate="192k")
        shutil.make_archive(str(zip_base), "zip", str(session_dir))
        return users_with_audio, zip_file_path.stat().st_size

    def _cleanup_recording_files_sync(self, session_dir: Path, zip_file_path: Path) -> None:
        try:
            if session_dir.exists():
                shutil.rmtree(session_dir)
        except Exception as cleanup_err:
            self.logger.warning(f"清理錄音暫存目錄失敗 ({session_dir}): {cleanup_err}")
        try:
            if zip_file_path.exists():
                zip_file_path.unlink()
        except Exception as cleanup_err:
            self.logger.warning(f"清理錄音壓縮檔失敗 ({zip_file_path}): {cleanup_err}")

    async def _process_recording(
        self,
        sink: TimedWaveSink,
        guild_id: int,
        session_dir: Path,
        timestamp: str,
        fallback_channel_id: int,
    ):
        """處理單一伺服器的單段錄音檔案並輸出至 Google Drive 或 Discord 頻道。"""
        zip_base = utils.TMP_DIR / f"recordings_{guild_id}_{session_dir.name}"
        zip_file_path = Path(f"{zip_base}.zip")
        mix_state_lock = threading.Lock()
        mix_running = False
        cleanup_requested = False

        def run_mix_sync() -> tuple[list[str], int]:
            nonlocal mix_running
            with mix_state_lock:
                if cleanup_requested:
                    return [], 0
                mix_running = True
            try:
                return self._mix_and_zip_recording_sync(
                    sink,
                    user_names,
                    guild_id,
                    session_dir,
                    timestamp,
                    zip_base,
                    zip_file_path,
                )
            finally:
                with mix_state_lock:
                    mix_running = False
                    deferred_cleanup = cleanup_requested
                if deferred_cleanup:
                    self._cleanup_recording_files_sync(session_dir, zip_file_path)

        try:
            cfg: RecordConfig = await asyncio.to_thread(config_store.get_module_config, guild_id, "record")  # type: ignore[assignment]
            channel = await self._resolve_output_channel(guild_id, cfg, fallback_channel_id)
            if channel is None:
                self.logger.warning(f"找不到伺服器 {guild_id} 的錄音輸出頻道，略過傳送。")
                return

            guild = self.bot.get_guild(guild_id)
            user_names: dict[int, str] = {}
            for user_id in sink.audio_data.keys():
                user = self.bot.get_user(user_id)
                if user is None and guild is not None:
                    user = guild.get_member(user_id)
                user_names[user_id] = user.name if user is not None else f"user_{user_id}"

            self.logger.info(f"開始處理伺服器 {guild_id} 的錄音檔案並轉換為 MP3...")
            users_with_audio, zip_size = await asyncio.to_thread(run_mix_sync)

            if not users_with_audio:
                self.logger.warning(f"伺服器 {guild_id} 沒有錄製到任何有效音訊。")
                return

            if cfg.drive_upload_enabled and cfg.google_drive_folder_id:
                folder_id = cfg.google_drive_folder_id

                def upload_to_drive_sync():
                    with mix_state_lock:
                        nonlocal mix_running
                        if cleanup_requested:
                            return {}
                        mix_running = True
                    try:
                        creds = gdrive.get_detailed_token_info(
                            utils.GOOGLE_CLIENT_ID,
                            utils.GOOGLE_CLIENT_SECRET,
                            utils.GOOGLE_REFRESH_TOKEN,
                        )
                        return gdrive.upload_to_drive(
                            file_path=str(zip_file_path),
                            folder_id=folder_id,
                            creds=creds,
                            name=f"會議錄音_{guild_id}_{timestamp}",
                        )
                    finally:
                        with mix_state_lock:
                            mix_running = False
                            deferred_cleanup = cleanup_requested
                        if deferred_cleanup:
                            self._cleanup_recording_files_sync(session_dir, zip_file_path)

                result = await asyncio.to_thread(upload_to_drive_sync)
                if not result:
                    return
                await channel.send(
                    f"🎙️ 錄音已上傳至 Google Drive！\n參與者：{', '.join(users_with_audio)}\n下載連結：{result.get('webViewLink')}"
                )
            else:
                max_bytes = guild.filesize_limit if guild is not None else 8 * 1024 * 1024
                if zip_size <= max_bytes:
                    file = discord.File(zip_file_path, filename=f"recordings_{timestamp}.zip")
                    await channel.send(
                        f"🎙️ 錄音已轉為 MP3 並處理完成！\n參與者：{', '.join(users_with_audio)}",
                        file=file,
                    )
                else:
                    size_mb = zip_size / (1024 * 1024)
                    limit_mb = max_bytes / (1024 * 1024)
                    await channel.send(
                        f"⚠️ 錄音檔案過大（{size_mb:.1f} MB，超過此伺服器附件上限 {limit_mb:.1f} MB），"
                        "無法直接上傳至 Discord。請聯繫機器人開發者啟用 Google Drive 上傳，或縮短單次錄音時長。"
                    )

            self.logger.info(f"伺服器 {guild_id} 錄音處理與發送完成。")
        except Exception as e:
            self.logger.error(f"處理伺服器 {guild_id} 錄音檔案時發生錯誤：{e}", exc_info=True)
        finally:
            with mix_state_lock:
                cleanup_requested = True
                cleanup_now = not mix_running
            if cleanup_now:
                await asyncio.to_thread(self._cleanup_recording_files_sync, session_dir, zip_file_path)

    command_group = discord.SlashCommandGroup("record", "語音錄製相關指令")

    @command_group.command(name="start", description="開始錄製語音頻道")
    @require_module("record")
    async def start_recording(self, ctx: discord.ApplicationContext):
        """開始錄製當前語音頻道"""
        if not await is_operator_async(ctx.author):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            self.logger.warning(f"❌ {ctx.author.name} 嘗試使用開始錄音指令，但沒有權限")
            return

        if not ctx.author.voice or ctx.author.voice.channel is None:
            await ctx.respond("❌ 你必須先加入一個語音頻道！", ephemeral=True)
            return

        guild = ctx.guild
        guild_id = guild.id
        voice_channel = ctx.author.voice.channel
        bot_member = guild.get_member(self.bot.user.id) if self.bot.user is not None else None
        if bot_member is None:
            await ctx.respond("❌ 無法確認機器人權限，請稍後再試。", ephemeral=True)
            return
        if not voice_channel.permissions_for(bot_member).connect:
            await ctx.respond("❌ Bot 沒有連接語音頻道的權限！", ephemeral=True)
            return
        if not voice_channel.permissions_for(bot_member).speak:
            await ctx.respond("❌ Bot 沒有在語音頻道說話的權限！", ephemeral=True)
            return

        lock = self._get_guild_lock(guild_id)
        if lock.locked() or guild_id in self.sessions:
            await ctx.respond("❌ 此伺服器已經在錄音或正在初始化錄音中！", ephemeral=True)
            return

        await ctx.defer()

        async with lock:
            if guild_id in self.sessions:
                await ctx.followup.send("❌ 此伺服器已經在錄音中！", ephemeral=True)
                return

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            session_dir = self.recordings_dir / str(guild_id) / f"{timestamp}_{uuid.uuid4().hex[:8]}"
            await asyncio.to_thread(os.makedirs, session_dir, exist_ok=True)
            self.logger.info(f"為 guild {guild_id} 建立錄音目錄：{session_dir}")

            if guild.voice_client:
                self.logger.info(f"伺服器 {guild_id} 檢測到殘留連接，執行強制中斷...")
                await guild.voice_client.disconnect(force=True)
                await asyncio.sleep(2)

            vc: Optional[discord.VoiceClient] = None
            try:
                await ctx.edit(content="🔄 正在連接語音頻道...")
                vc = await voice_channel.connect(cls=discord.VoiceClient)

                for i in range(5):
                    if vc.is_connected():
                        break
                    await asyncio.sleep(1)
                    self.logger.info(f"等待語音連線穩定中 (guild={guild_id})... ({i + 1})")

                if not vc.is_connected():
                    raise RuntimeError("語音連線超時，無法啟動錄音。")

                now_mono = time.monotonic()
                session = RecordingSession(
                    guild_id=guild_id,
                    voice_client=vc,
                    text_channel_id=ctx.channel.id,
                    voice_channel_id=voice_channel.id,
                    timestamp=timestamp,
                    session_dir=session_dir,
                    started_at=now_mono,
                    last_restarted_at=now_mono,
                )
                self.sessions[guild_id] = session

                vc.start_recording(
                    TimedWaveSink(guild_id=guild_id),
                    self.finished_callback,
                    guild_id,
                    session_dir,
                    timestamp,
                    ctx.channel.id,
                )

                if not self.restart_recording.is_running():
                    self.restart_recording.start()

                await ctx.edit(
                    content=f"🎙️ 開始錄製 {voice_channel.mention}！\n使用 `/record stop` 停止錄製。\n\n⚠️ 注意：請確認頻道內的人有開啟麥克風並說話。"
                )
                self.logger.info(f"開始在 {voice_channel.name} (guild={guild_id}) 錄音，由 {ctx.author.name} 觸發")

            except Exception as e:
                self.logger.error(f"開始錄音時發生錯誤 (guild={guild_id})：{e}")
                self.sessions.pop(guild_id, None)
                if vc is not None:
                    try:
                        await vc.disconnect(force=True)
                    except Exception:
                        pass
                await asyncio.to_thread(shutil.rmtree, session_dir, True)
                if ctx.response.is_done():
                    await ctx.followup.send("❌ 開始錄音時發生錯誤，請稍後再試或聯繫管理員。", ephemeral=True)
                else:
                    await ctx.respond("❌ 開始錄音時發生錯誤，請稍後再試或聯繫管理員。", ephemeral=True)

    @command_group.command(name="stop", description="停止錄製語音頻道")
    async def stop_recording(self, ctx: discord.ApplicationContext):
        """停止錄製並保存檔案"""
        if ctx.guild is None:
            await ctx.respond("❌ 此指令只能在伺服器中使用。", ephemeral=True)
            return

        if not await is_operator_async(ctx.author):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            self.logger.warning(f"❌ {ctx.author.name} 嘗試使用停止錄音指令，但沒有權限")
            return

        guild_id = ctx.guild.id
        await ctx.defer()

        async with self._get_guild_lock(guild_id):
            session = self.sessions.pop(guild_id, None)
            if session is None:
                if not await asyncio.to_thread(config_store.is_module_enabled, guild_id, "record"):
                    await ctx.followup.send("❌ 此伺服器尚未啟用「語音錄製」模組，且目前沒有正在進行的錄音。", ephemeral=True)
                else:
                    await ctx.followup.send("❌ 目前沒有正在進行的錄音！", ephemeral=True)
                return

            vc = session.voice_client
            had_error = False

            try:
                if vc.recording:
                    vc.stop_recording()
            except Exception as stop_err:
                had_error = True
                self.logger.error(f"停止伺服器 {guild_id} 錄音時發生錯誤：{stop_err}")

            try:
                if vc.is_connected():
                    await vc.disconnect()
            except Exception as disc_err:
                had_error = True
                self.logger.error(f"中斷伺服器 {guild_id} 語音連線時發生錯誤：{disc_err}")

            if not self.sessions and self.restart_recording.is_running():
                self.restart_recording.cancel()

        if had_error:
            await ctx.followup.send("❌ 停止錄音時發生部分錯誤，已嘗試清理連線；請稍後確認狀態或聯繫管理員。", ephemeral=True)
        else:
            await ctx.followup.send("⏹️ 正在停止錄音並處理檔案...")
            self.logger.info(f"停止伺服器 {guild_id} 錄音，由 {ctx.author.name} 觸發")

    @command_group.command(name="status", description="查看錄音狀態")
    @require_module("record")
    async def recording_status(self, ctx: discord.ApplicationContext):
        """查看當前伺服器的錄音狀態"""
        if not await is_operator_async(ctx.author):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            return

        session = self.sessions.get(ctx.guild.id)
        if session is not None:
            vc = session.voice_client
            channel_name = vc.channel.name if vc.channel else "未知頻道"
            await ctx.respond(f"🎙️ 正在錄音中：{channel_name}")
        else:
            await ctx.respond("⏸️ 目前沒有正在進行的錄音")

    def cog_unload(self):
        """Cog 卸載時清理連接與排程"""
        if self.restart_recording.is_running():
            self.restart_recording.cancel()
        runtime = getattr(self.bot, "runtime", None)
        for session in list(self.sessions.values()):
            vc = session.voice_client
            try:
                if vc.recording:
                    vc.stop_recording()
            except Exception as stop_err:
                self.logger.warning(f"卸載 Record Cog 時停止錄音失敗 (guild={session.guild_id})：{stop_err}")
            try:
                if runtime is not None:
                    runtime.create_background_task(vc.disconnect(force=True), name=f"record-unload-disconnect-{session.guild_id}")
                else:
                    self.bot.loop.create_task(vc.disconnect(force=True))
            except Exception:
                pass
        self.sessions.clear()

    @tasks.loop(minutes=1)
    async def restart_recording(self):
        """依各伺服器設定定時分段重啟錄音，避免單段過長造成問題。"""
        now_mono = time.monotonic()
        for guild_id in list(self.sessions.keys()):
            async with self._get_guild_lock(guild_id):
                session = self.sessions.get(guild_id)
                if session is None:
                    continue
                try:
                    vc = session.voice_client
                    if not await asyncio.to_thread(config_store.is_module_enabled, guild_id, "record"):
                        self.logger.info(f"伺服器 {guild_id} 已停用 record 模組，停止並清理進行中的錄音工作階段。")
                        self.sessions.pop(guild_id, None)
                        try:
                            if vc.recording:
                                vc.stop_recording()
                        except Exception as stop_err:
                            self.logger.warning(f"停止伺服器 {guild_id} 錄音時發生錯誤：{stop_err}")
                        try:
                            if vc.is_connected():
                                await vc.disconnect(force=True)
                        except Exception as disc_err:
                            self.logger.warning(f"中斷伺服器 {guild_id} 語音連線時發生錯誤：{disc_err}")
                        continue

                    if not vc.is_connected():
                        self.logger.info(f"伺服器 {guild_id} 語音連線已中斷，清理殘留錄音工作階段。")
                        self.sessions.pop(guild_id, None)
                        try:
                            if vc.recording:
                                vc.stop_recording()
                        except Exception as stop_err:
                            self.logger.warning(f"清理伺服器 {guild_id} 已斷線錄音時發生錯誤：{stop_err}")
                        continue

                    cfg: RecordConfig = await asyncio.to_thread(config_store.get_module_config, guild_id, "record")  # type: ignore[assignment]
                    interval_sec = max(5, cfg.auto_restart_minutes) * 60
                    if (now_mono - session.last_restarted_at) < interval_sec:
                        continue

                    if not vc.recording:
                        continue

                    self.logger.info(f"定時分段重啟伺服器 {guild_id} 錄音中...")
                    vc.stop_recording()
                    await asyncio.sleep(2)

                    # 若重啟等待期間使用者已手動停止或模組被停用，則不再重啟
                    if (
                        guild_id not in self.sessions
                        or not vc.is_connected()
                        or not await asyncio.to_thread(config_store.is_module_enabled, guild_id, "record")
                    ):
                        self.sessions.pop(guild_id, None)
                        try:
                            await vc.disconnect(force=True)
                        except Exception as disc_err:
                            self.logger.warning(f"重啟中止時中斷伺服器 {guild_id} 語音連線失敗：{disc_err}")
                        continue

                    new_timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    new_session_dir = self.recordings_dir / str(guild_id) / f"{new_timestamp}_{uuid.uuid4().hex[:8]}"
                    await asyncio.to_thread(os.makedirs, new_session_dir, exist_ok=True)

                    session.timestamp = new_timestamp
                    session.session_dir = new_session_dir
                    session.last_restarted_at = time.monotonic()

                    try:
                        vc.start_recording(
                            TimedWaveSink(guild_id=guild_id),
                            self.finished_callback,
                            guild_id,
                            new_session_dir,
                            new_timestamp,
                            session.text_channel_id,
                        )
                    except Exception as start_err:
                        self.logger.error(f"定時重啟伺服器 {guild_id} 開始新錄音失敗，清理工作階段：{start_err}")
                        self.sessions.pop(guild_id, None)
                        await asyncio.to_thread(shutil.rmtree, new_session_dir, True)
                        try:
                            if vc.is_connected():
                                await vc.disconnect(force=True)
                        except Exception as disc_err:
                            self.logger.warning(f"重啟失敗後中斷伺服器 {guild_id} 語音連線失敗：{disc_err}")
                        continue
                    self.logger.info(f"伺服器 {guild_id} 錄音已成功分段重啟，新目錄：{new_session_dir}")
                except Exception as e:
                    self.logger.error(f"定時重啟伺服器 {guild_id} 錄音時發生錯誤：{e}")

        if not self.sessions and self.restart_recording.is_running():
            self.restart_recording.cancel()


def setup(bot: commands.Bot):
    bot.add_cog(Record(bot))
