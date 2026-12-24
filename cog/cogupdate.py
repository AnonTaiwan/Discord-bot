import discord
from discord.ext import commands

from internal import utils
from internal.guild_config import is_developer


class CogManager(commands.Cog):
    """Cog 更新模組（已停用舊版 Discord 附件熱覆寫）。"""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.logger = utils.get_logger(__name__)
        self.logger.info("cog/cogupdate.py: 日誌系統初始化完成")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return

        if message.content == "!Cog_Update" and is_developer(message.author):
            await message.channel.send("⚠️ `!Cog_Update` 已停用，請透過 Git 部署程式碼並使用 Web 設定面板的「開發者控制面板」重新載入 Cog。")
            self.logger.info(f"{message.author.name} 嘗試使用已停用的 !Cog_Update 指令")


def setup(bot: commands.Bot):
    bot.add_cog(CogManager(bot))
