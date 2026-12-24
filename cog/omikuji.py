import random
from datetime import datetime, time

import discord
from discord.ext import commands, tasks

from internal import utils
from internal.security import validate_static_basename
from model import omikuji
from model.log import log_task

# "大吉" Daikichi
# "吉"   Kichi
# "中吉" Chukichi
# "小吉" Shokichi
# "末吉" Suekichi
# "凶"   Kyo
# "大凶" Daikyo
omikuji_results = ["Daikichi", "Kichi", "Chukichi", "Shokichi", "Suekichi", "Kyo", "Daikyo"]

daily_reset = time(hour=0, minute=0, second=0, tzinfo=utils.TIME_ZONE)  # 每日訊息時間設定

OMIKUJI_STATIC_DIR = utils.STATIC_DIR / "omikuji"

exam_days = [
    (1, 17),
    (1, 18),
    (1, 19),
    (5, 16),
    (5, 17),
]

events = [
    {
        "date": {
            "month": 1,
            "day": 8,
        },
        "pic_path": OMIKUJI_STATIC_DIR / "female_suit.png",
        "message": "抽到的籤是：大吉\n祝長期素食生日快樂",
        "users": [838291392047743016, 1083753847220076574, 741308613993300058, 776808814455685120, 654273506921414656],
    },
    {
        "date": {
            "month": 10,
            "day": 1,
        },
        "pic_path": OMIKUJI_STATIC_DIR / "fabao.jpeg",
        "message": "抽到的籤是：大吉\n祝法堡店長生日快樂",
    },
]


class Omikuji(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

        self.logger = utils.get_logger(__name__)
        self.logger.info("cog/omikuji.py: 日誌系統初始化完成")
        if self.bot.is_ready():
            self.commend_cog = self.bot.get_cog("Commend")
            if not self.daily_message.is_running():
                self.daily_message.start()

    def cog_unload(self):
        self.daily_message.cancel()

    omikuji_command_group = discord.SlashCommandGroup("omikuji", "每日運勢抽籤相關指令")

    omikuji_admin_command_group = discord.SlashCommandGroup("omikuji-admin", "每日運勢抽籤管理員指令")

    def __is_valid_request(self, ctx: discord.ApplicationContext):
        return utils.is_developer(ctx.author) or utils.is_in_bot_playground(ctx.channel)

    async def __send_no_permission_message(self, ctx: discord.ApplicationContext):
        await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
        self.logger.warning(f"❌ {ctx.author.name} 嘗試使用指令，但沒有權限。")

    async def __fun_event(self, ctx: discord.ApplicationContext) -> bool:
        now = datetime.now(utils.TIME_ZONE)
        for e in events:
            if e["date"]["month"] == now.month and e["date"]["day"] == now.day:
                if "users" in e and ctx.author.id not in e["users"]:
                    return False

                try:
                    if e["pic_path"]:
                        safe_pic = validate_static_basename(e["pic_path"].name, OMIKUJI_STATIC_DIR)
                        if safe_pic.exists():
                            pic = discord.File(str(safe_pic), filename=safe_pic.name)
                            await ctx.respond(file=pic, content=e["message"])
                            return True
                    await ctx.respond(content=e["message"])
                    return True
                except Exception as e:
                    self.logger.error(f"Error sending sticker: {e}")
                    return True
        return False

    def __is_exam_days(self) -> bool:
        now = datetime.now(utils.TIME_ZONE)
        return (now.month, now.day) in exam_days

    @commands.Cog.listener()
    async def on_ready(self):
        if not self.daily_message.is_running():
            self.daily_message.start()

        self.commend_cog = self.bot.get_cog("Commend")
        if not self.commend_cog:
            print("CommendCog not found!")

    @omikuji_command_group.command(name="draw", description="每日運勢抽籤 (此功能由 Kevin 提供)")
    async def draw_omikuji(self, ctx: discord.ApplicationContext):
        try:
            if not self.__is_valid_request(ctx):
                await self.__send_no_permission_message(ctx)
                return

            if omikuji.has_drawn(ctx.author.id):
                await ctx.respond("你今天已經抽過籤了！請明天再來。")
                return

            weights = [0.05, 0.1, 0.2, 0.3, 0.2, 0.1, 0.05]
            result = random.choices(omikuji_results, weights=weights)[0]

            if self.__is_exam_days():
                result = "Daikichi"

            if await self.__fun_event(ctx):
                return

            PIC_PATH = validate_static_basename(f"{result}.jpg", OMIKUJI_STATIC_DIR)
            if PIC_PATH.exists():
                pic = discord.File(str(PIC_PATH), filename=PIC_PATH.name)
                if self.__is_exam_days():
                    await ctx.respond(file=pic, content=f"抽到的籤是：{result}，祝各位考生考試順利！")
                else:
                    await ctx.respond(file=pic, content=f"抽到的籤是：{result}")
            else:
                await ctx.respond(f"抽到的籤是：{result}")
            omikuji.record_draw(ctx.author.id, result=result)

            if result == "Daikyo" and self.commend_cog:
                await self.commend_cog.send_commendation(ctx, ctx.author, "抽到大凶，給予安慰表揚")
        except Exception as e:
            self.logger.error(f"Error responding to omikuji command: {e}")
            await ctx.respond("抽籤失敗，請稍後再試。")

    @omikuji_command_group.command(name="history", description="查看最近 5 天的抽籤紀錄")
    async def omikuji_history(self, ctx: discord.ApplicationContext):
        try:
            if not self.__is_valid_request(ctx):
                await self.__send_no_permission_message(ctx)
                return

            draws = omikuji.recent_draws(ctx.author.id, days=5)
            if not draws:
                await ctx.respond("最近 5 天內沒有抽籤紀錄。")
                return

            embed = discord.Embed(title="最近 5 天抽籤結果", color=discord.Color.blue())

            try:
                avatar_url = getattr(ctx.author, "avatar.url", None) or getattr(ctx.author, "avatar", None)
            except Exception:
                avatar_url = None

            if avatar_url:
                embed.set_author(name=ctx.author.name, icon_url=avatar_url)
            else:
                embed.set_author(name=ctx.author.name)

            for d in draws:
                date_str = d.draw_date.isoformat() if d.draw_date else "unknown"
                res = d.result or "(unknown)"
                embed.add_field(name=date_str, value=res, inline=False)

            await ctx.respond(embed=embed)
        except Exception as e:
            self.logger.error(f"Error responding to omikuji history: {e}")
            await ctx.respond("取得歷史紀錄失敗，請稍後再試。")

    @omikuji_admin_command_group.command(name="reset", description="重置指定使用者抽籤")
    async def reset_omikuji(self, ctx: discord.ApplicationContext, user: discord.Member):
        try:
            if not utils.is_developer(ctx.author):
                await ctx.respond("❌ 你沒有權限使用這個指令。", ephemeral=True)
                return

            if user is None:
                await ctx.respond("請指定一個使用者來重置抽籤名單。", ephemeral=True)
                return

            if omikuji.has_drawn(user.id):
                omikuji.reset_user(user.id)

            await ctx.respond(f"<@{user.id}> 已被重置。")
        except Exception as e:
            self.logger.error(f"Error responding to reset-omikuji command: {e}")

    @omikuji_admin_command_group.command(name="reset-all", description="重置所有使用者抽籤")
    async def reset_omikuji_all(self, ctx: discord.ApplicationContext):
        try:
            if not utils.is_developer(ctx.author):
                await ctx.respond("❌ 你沒有權限使用這個指令。", ephemeral=True)
                return

            omikuji.reset_all()

            await ctx.respond("所有使用者的抽籤已被重置。")
        except Exception as e:
            self.logger.error(f"Error responding to reset-omikuji-all command: {e}")

    @tasks.loop(time=daily_reset)
    @log_task("daily_message")
    async def daily_message(self):
        omikuji.reset_all()

        try:
            channel = self.bot.get_channel(utils.BOT_PLAYGROUND_CHANNEL_ID)
            if channel:
                await channel.send("每日運勢抽籤已重置！")
            else:
                self.logger.error("無法找到指定的頻道。")
        except Exception as e:
            self.logger.error(f"Error sending daily reset message: {e}")


def setup(bot: commands.Bot):
    bot.add_cog(Omikuji(bot))
