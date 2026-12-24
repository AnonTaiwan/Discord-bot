import re
from datetime import datetime

import discord
from discord.ext import commands

from internal import utils
from internal.security import validate_static_basename

COG_DIR = utils.ROOT_DIR / "cog"
VALID_COG_FILENAME_RE = re.compile(r"^[a-zA-Z0-9_]+\.py$")


class CogManager(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

        self.logger = utils.get_logger(__name__)
        self.logger.info("cog/cogupdate.py: 日誌系統初始化完成")

        self.date = datetime.now().strftime("%Y%m%d")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return

        if message.content == "!Cog_Update" and message.attachments and message.author.id in utils.DEVELOPER:
            # 檢查是否有附加檔案
            for attachment in message.attachments:
                if attachment.filename.endswith(".py"):
                    if not VALID_COG_FILENAME_RE.fullmatch(attachment.filename):
                        await message.channel.send(f"❌ 不合法的檔案名稱：`{attachment.filename}`")
                        continue
                    try:
                        cog_path_obj = validate_static_basename(attachment.filename, COG_DIR)
                    except ValueError as exc:
                        await message.channel.send(f"❌ 檔案路徑驗證失敗：`{exc}`")
                        continue
                    await attachment.save(fp=cog_path_obj)
                    await message.channel.send(f"✅ 已更新 `{attachment.filename}`")
                    self.logger.info(f"{message.author.name}: 更新 {attachment.filename}")

                    # 取得 cog 的模組名稱（例如：cog.my_cog）
                    cog_name = "cog." + attachment.filename[:-3]  # 去掉 .py

                    try:
                        # 如果已加載，先卸載
                        if cog_name in self.bot.extensions:
                            self.bot.reload_extension(cog_name)
                            self.logger.info(f"♻️ 已重新加載 `{cog_name}`")
                            await message.channel.send(f"♻️ 已重新加載 `{cog_name}`")
                        else:
                            self.bot.load_extension(cog_name)
                            self.logger.info(f"📥 已載入新的 Cog `{cog_name}`")
                            await message.channel.send(f"📥 已載入新的 Cog `{cog_name}`")
                    except Exception as e:
                        self.logger.warning(f"❌ 加載失敗：`{e}`")
                        await message.channel.send(f"❌ 加載失敗：`{e}`")


def setup(bot: commands.Bot):
    bot.add_cog(CogManager(bot))
