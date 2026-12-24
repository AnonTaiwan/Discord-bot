import discord
from discord.ext import commands

from internal import utils
from internal.guild_config import is_developer


class Environment(commands.Cog):
    """環境維護模組（已停用舊版 JSON 熱覆寫與啟動期 pip 安裝）。"""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.logger = utils.get_logger(__name__)
        self.logger.info("cog/environment.py: 日誌系統初始化完成")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return

        if message.content == "!JSON_Update" and is_developer(message.author):
            await message.channel.send("⚠️ `!JSON_Update` 已停用，所有設定現已改由 SQLite 資料庫與 Web 管理面板統一管理。")
            self.logger.info(f"{message.author.name} 嘗試使用已停用的 !JSON_Update 指令")


def setup(bot: commands.Bot):
    bot.add_cog(Environment(bot))
