"""
Discord Bot - 범용 시스템 봇
discord.py 2.7.x 기반 | commands.Bot + Cog 아키텍처
Python 3.8+ 호환
"""

import discord
from discord.ext import commands
from typing import Optional
import os
import datetime
import random
import logging

# ──────────────────────────────────────────────
# 로깅 설정 (파일 + 콘솔 동시 출력)
# ──────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler("bot.log", encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger("discord_bot")


# ──────────────────────────────────────────────
# 데이터 디렉토리 경로 (실행 위치 기준)
# ──────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DIR_VOICE = os.path.join(BASE_DIR, "data", "voice")
DIR_KEYWORD = os.path.join(BASE_DIR, "data", "keywords")
DIR_CONFIG = os.path.join(BASE_DIR, "data", "config")


# ──────────────────────────────────────────────
# 봇 인스턴스 생성
# ──────────────────────────────────────────────
intents = discord.Intents.all()
bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)


# ──────────────────────────────────────────────
# 유틸리티 함수
# ──────────────────────────────────────────────

def ensure_dirs(guild_id: int):
    """길드별 데이터 디렉토리가 없으면 생성"""
    for base in (DIR_VOICE, DIR_KEYWORD, DIR_CONFIG):
        os.makedirs(os.path.join(base, str(guild_id)), exist_ok=True)


def get_config_path(guild_id: int, channel_id: int, feature: str) -> str:
    """채널별 기능 설정 파일 경로 반환"""
    return os.path.join(DIR_CONFIG, str(guild_id), str(channel_id), f"{feature}.txt")


def is_feature_on(guild_id: int, channel_id: int, feature: str) -> bool:
    """해당 채널에서 기능이 활성화되어 있는지 확인"""
    path = get_config_path(guild_id, channel_id, feature)
    if not os.path.exists(path):
        return False
    with open(path, "r") as f:
        return f.read().strip() == "1"


def toggle_feature(guild_id: int, channel_id: int, feature: str) -> bool:
    """기능 ON/OFF 토글. 변경 후 상태(True=ON) 반환"""
    path = get_config_path(guild_id, channel_id, feature)
    os.makedirs(os.path.dirname(path), exist_ok=True)

    current = "0"
    if os.path.exists(path):
        with open(path, "r") as f:
            current = f.read().strip()

    new_state = "0" if current == "1" else "1"
    with open(path, "w") as f:
        f.write(new_state)
    return new_state == "1"


def make_embed(title: str, description: str = "", colour: int = 0x555555) -> discord.Embed:
    """공통 Embed 생성 헬퍼"""
    return discord.Embed(title=title, description=description, colour=colour)


# ──────────────────────────────────────────────
# 이벤트 핸들러
# ──────────────────────────────────────────────

@bot.event
async def on_ready():
    """봇 준비 완료 시 상태 출력 및 presence 설정"""
    log.info(f"Bot ready | {bot.user.name} ({bot.user.id})")
    await bot.change_presence(activity=discord.Game(name="!명령어"))


@bot.event
async def on_command_error(ctx: commands.Context, error: commands.CommandError):
    """처리되지 않은 커맨드 오류 로깅"""
    if isinstance(error, commands.CommandNotFound):
        return  # !키워드 검색과 충돌 방지를 위해 무시
    log.error(f"Command error in {ctx.guild} / #{ctx.channel}: {error}")


# ──────────────────────────────────────────────
# Cog: 음성채널 추적
# ──────────────────────────────────────────────

class VoiceTracker(commands.Cog):
    """
    음성채널 입·퇴장 감지 및 마지막 접속 시간 기록
    - 입장/이동/퇴장 이벤트마다 채팅채널에 알림 전송
    - 마지막 접속 시간을 guild별 텍스트 파일로 저장
    """

    # 입/퇴장 메시지 풀 (랜덤 선택)
    GREET = ["음성채널에 두두둥장!", "이 몸, 등장!", "님이 입장하셨습니다.", "와따!"]
    BYE   = ["퇴근!", "행복을 찾아 떠납니다~", "님이 나가셨습니다.", "가따!"]

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    def _save_voice_time(self, guild_id: int, member_id: int):
        """현재 시각을 member의 마지막 음성 접속 시간으로 저장"""
        ensure_dirs(guild_id)
        path = os.path.join(DIR_VOICE, str(guild_id), f"{member_id}.txt")
        with open(path, "w") as f:
            f.write(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    def _get_notify_channel(self, guild: discord.Guild) -> Optional[discord.TextChannel]:
        """설정 파일에서 알림 채널 ID를 읽어 채널 객체 반환"""
        path = os.path.join(DIR_CONFIG, str(guild.id), "notify_channel.txt")
        if not os.path.exists(path):
            return None
        with open(path, "r") as f:
            try:
                return guild.get_channel(int(f.read().strip()))
            except (ValueError, TypeError):
                return None

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ):
        """음성채널 상태 변경 처리"""
        guild = member.guild
        ensure_dirs(guild.id)

        # 마지막 접속 시간 갱신 (채널 이동 포함)
        if after.channel is not None or before.channel is not None:
            self._save_voice_time(guild.id, member.id)

        notify_ch = self._get_notify_channel(guild)
        if not notify_ch:
            return

        display = member.display_name.split("/")[0]  # '/' 앞 부분만 사용

        # 신규 입장
        if before.channel is None and after.channel is not None:
            em = make_embed(f"{display} {random.choice(self.GREET)}")
            await notify_ch.send(embed=em)

        # 완전 퇴장
        elif before.channel is not None and after.channel is None:
            em = make_embed(f"{display} {random.choice(self.BYE)}")
            await notify_ch.send(embed=em)

        # 채널 간 이동 (같은 채널 자체 상태 변경은 제외)
        elif (
            before.channel is not None
            and after.channel is not None
            and before.channel.id != after.channel.id
        ):
            em = make_embed(f"{display} 채널 이동!")
            await notify_ch.send(embed=em)


# ──────────────────────────────────────────────
# Cog: 음성채널 관리 명령어 (관리자 전용)
# ──────────────────────────────────────────────

class VoiceCommands(commands.Cog, name="음성채널 관리"):
    """마지막 음성 접속 시간 조회 (채널 관리 권한 필요)"""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="확인")
    @commands.has_permissions(manage_channels=True)
    async def check_voice(self, ctx: commands.Context, user_id: str = ""):
        """
        !확인 [유저ID] — 특정 멤버 또는 전체 멤버의 마지막 음성 접속 시간 출력
        권한: 채널 관리
        """
        ensure_dirs(ctx.guild.id)
        guild_voice_dir = os.path.join(DIR_VOICE, str(ctx.guild.id))

        if user_id:
            # 특정 유저 조회
            uid = "".join(c for c in user_id if c.isdigit())
            path = os.path.join(guild_voice_dir, f"{uid}.txt")
            if not os.path.exists(path):
                await ctx.send(embed=make_embed("기록 없음", f"ID {uid} 의 접속 기록이 없습니다."))
                return
            with open(path, "r") as f:
                em = make_embed("마지막 음성 접속 시간", f"<@{uid}> : {f.read()}")
            await ctx.send(embed=em)
            return

        # 전체 멤버 조회
        lines = []
        for member in ctx.guild.members:
            if member.bot:
                continue
            path = os.path.join(guild_voice_dir, f"{member.id}.txt")
            if os.path.exists(path):
                with open(path, "r") as f:
                    name = member.display_name.split("/")[0]
                    lines.append(f"{name} : {f.read()}")

        description = "\n".join(lines) if lines else "기록이 없습니다."
        await ctx.send(embed=make_embed("전체 멤버 마지막 음성 접속 시간", description))

    @check_voice.error
    async def check_voice_error(self, ctx: commands.Context, error):
        if isinstance(error, commands.MissingPermissions):
            await ctx.send(embed=make_embed("권한 없음", "채널 관리 권한이 필요합니다."))

    @commands.command(name="알림채널")
    @commands.has_permissions(manage_channels=True)
    async def set_notify_channel(self, ctx: commands.Context):
        """
        !알림채널 — 현재 채널을 음성 입퇴장 알림 채널로 설정
        권한: 채널 관리
        """
        ensure_dirs(ctx.guild.id)
        path = os.path.join(DIR_CONFIG, str(ctx.guild.id), "notify_channel.txt")
        with open(path, "w") as f:
            f.write(str(ctx.channel.id))
        await ctx.send(embed=make_embed("알림채널 설정 완료", f"#{ctx.channel.name} 을 음성 알림 채널로 설정했습니다."))


# ──────────────────────────────────────────────
# Cog: 키워드 저장/검색
# ──────────────────────────────────────────────

class KeywordCog(commands.Cog, name="키워드 관리"):
    """
    서버별 키워드-정보 저장소
    - !+ keyword 내용  → 저장 (관리자)
    - !- keyword       → 삭제 (관리자)
    - ! keyword        → 조회 (활성화된 채널)
    - !?               → 목록 (DM 전송)
    # 접두사 키워드는 비공개로 DM으로만 전송됨
    """

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    def _keyword_path(self, guild_id: int, keyword: str) -> str:
        return os.path.join(DIR_KEYWORD, str(guild_id), f"{keyword}.txt")

    @commands.command(name="+")
    @commands.has_permissions(manage_channels=True)
    async def save_keyword(self, ctx: commands.Context, keyword: str, *, content: str):
        """!+ [키워드] [내용] — 키워드와 정보 저장 (관리자)"""
        ensure_dirs(ctx.guild.id)
        with open(self._keyword_path(ctx.guild.id, keyword), "w", encoding="utf-8") as f:
            f.write(content)
        await ctx.send(embed=make_embed(f"'{keyword}' 저장 완료"))

    @commands.command(name="-")
    @commands.has_permissions(manage_channels=True)
    async def del_keyword(self, ctx: commands.Context, keyword: str):
        """!- [키워드] — 저장된 키워드 삭제 (관리자)"""
        ensure_dirs(ctx.guild.id)
        # 일반 키워드와 비공개(#) 키워드 모두 탐색
        for name in (keyword, f"#{keyword}"):
            path = self._keyword_path(ctx.guild.id, name)
            if os.path.exists(path):
                os.remove(path)
                await ctx.send(embed=make_embed(f"'{keyword}' 삭제 완료"))
                return
        await ctx.send(embed=make_embed("없는 키워드", f"'{keyword}' 키워드를 찾을 수 없습니다."))

    @commands.command(name="?")
    async def list_keywords(self, ctx: commands.Context):
        """!? — 저장된 키워드 목록을 DM으로 전송"""
        ensure_dirs(ctx.guild.id)
        if not is_feature_on(ctx.guild.id, ctx.channel.id, "find"):
            return

        kw_dir = os.path.join(DIR_KEYWORD, str(ctx.guild.id))
        names = []
        for fname in os.listdir(kw_dir):
            stem = os.path.splitext(fname)[0]
            # 비공개 키워드는 '#' 제거 후 표시
            names.append(stem.lstrip("#"))

        desc = " ".join(names) if names else "저장된 키워드가 없습니다."
        await ctx.author.send(embed=make_embed("! 키워드 목록", desc))

    @commands.Cog.listener("on_message")
    async def _find_keyword(self, message: discord.Message):
        """
        '! [키워드]' 형식 메시지 처리.
        commands.Command로 등록하면 '!' 단일 문자 prefix와 충돌하므로 Cog 리스너로 분리.
        Cog.listener 사용으로 Cog unload 시 자동 해제됨.
        """
        if not message.guild or message.author.bot:
            return
        if not message.content.startswith("! "):
            return
        if not is_feature_on(message.guild.id, message.channel.id, "find"):
            return

        ensure_dirs(message.guild.id)
        keyword = message.content[2:].strip().split()[0] if len(message.content) > 2 else ""
        if not keyword:
            return

        kw_dir = os.path.join(DIR_KEYWORD, str(message.guild.id))
        for fname in os.listdir(kw_dir):
            stem = os.path.splitext(fname)[0]
            # 비공개 키워드: DM 전송
            if stem == f"#{keyword}":
                with open(os.path.join(kw_dir, fname), "r", encoding="utf-8") as f:
                    em = make_embed(keyword, f.read())
                    footer = message.guild.name
                    # guild.icon 은 Asset | None (v2.0+). Embed.Empty 는 v2.0 에서 제거됨
                    icon_url = message.guild.icon.url if message.guild.icon else None
                    em.set_footer(text=f"By. {footer}", icon_url=icon_url)
                await message.author.send(embed=em)
                return
            # 공개 키워드: 채널 전송
            if stem == keyword:
                with open(os.path.join(kw_dir, fname), "r", encoding="utf-8") as f:
                    em = make_embed(keyword, f.read())
                await message.channel.send(embed=em)
                return


# ──────────────────────────────────────────────
# Cog: 닉네임 변경
# ──────────────────────────────────────────────

class NicknameCog(commands.Cog, name="닉네임 관리"):
    """
    사용자 스스로 닉네임 변경 기능
    채널별 'nick' 기능이 활성화된 경우에만 동작
    """

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="닉")
    async def change_nick(self, ctx: commands.Context, *, new_name: str):
        """!닉 [이름] — 자신의 서버 닉네임 변경 (채널 기능 ON 필요)"""
        if not is_feature_on(ctx.guild.id, ctx.channel.id, "nick"):
            return
        try:
            await ctx.author.edit(nick=new_name)
            await ctx.send(embed=make_embed(f"닉네임 변경 완료", f"'{new_name}' 으로 변경되었습니다."))
        except discord.Forbidden:
            await ctx.send(embed=make_embed("권한 오류", "닉네임을 변경할 수 없습니다."))


# ──────────────────────────────────────────────
# Cog: 서버 설정 (관리자 전용)
# ──────────────────────────────────────────────

class ConfigCog(commands.Cog, name="서버 설정"):
    """
    채널별 기능 활성화/비활성화 토글
    관리자(채널 관리 권한) 전용
    """

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def _toggle(self, ctx: commands.Context, feature: str, label: str):
        ensure_dirs(ctx.guild.id)
        state = toggle_feature(ctx.guild.id, ctx.channel.id, feature)
        status = "ON" if state else "OFF"
        await ctx.send(embed=make_embed(f"{label} {status}", colour=0x00aa00 if state else 0xaa0000))

    @commands.command(name="설정검색")
    @commands.has_permissions(manage_channels=True)
    async def toggle_find(self, ctx: commands.Context):
        """#! → !설정검색 — 이 채널의 키워드 검색 기능 ON/OFF"""
        await self._toggle(ctx, "find", "키워드 검색")

    @commands.command(name="설정닉")
    @commands.has_permissions(manage_channels=True)
    async def toggle_nick(self, ctx: commands.Context):
        """#닉 → !설정닉 — 이 채널의 닉네임 변경 기능 ON/OFF"""
        await self._toggle(ctx, "nick", "닉네임 변경")

    @commands.command(name="설정상태")
    @commands.has_permissions(manage_channels=True)
    async def show_config(self, ctx: commands.Context):
        """!설정상태 — 현재 채널의 기능 활성화 현황 조회"""
        ensure_dirs(ctx.guild.id)
        find_state = "✅ ON" if is_feature_on(ctx.guild.id, ctx.channel.id, "find") else "❌ OFF"
        nick_state  = "✅ ON" if is_feature_on(ctx.guild.id, ctx.channel.id, "nick")  else "❌ OFF"
        em = make_embed("현재 채널 설정 상태")
        em.add_field(name="키워드 검색 (!설정검색)", value=find_state, inline=False)
        em.add_field(name="닉네임 변경 (!설정닉)",   value=nick_state,  inline=False)
        await ctx.send(embed=em)


# ──────────────────────────────────────────────
# Cog: 도움말
# ──────────────────────────────────────────────

class HelpCog(commands.Cog, name="도움말"):
    """커스텀 !명령어 도움말"""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="명령어")
    async def help_cmd(self, ctx: commands.Context):
        """!명령어 — 전체 명령어 목록 출력"""
        em = make_embed("명령어 목록", colour=0xfb00ff)
        em.add_field(
            name="👤 일반 명령어",
            value=(
                "`! [키워드]` — 키워드 정보 조회\n"
                "`!?` — 키워드 목록 (DM)\n"
                "`!닉 [이름]` — 닉네임 변경\n"
            ),
            inline=False,
        )
        em.add_field(
            name="🔧 관리자 명령어 (채널 관리 권한)",
            value=(
                "`!확인 [유저ID]` — 마지막 음성 접속 시간 조회\n"
                "`!알림채널` — 음성 입퇴장 알림 채널 설정\n"
                "`!+ [키워드] [내용]` — 키워드 저장\n"
                "`!- [키워드]` — 키워드 삭제\n"
                "`!설정검색` — 키워드 검색 ON/OFF\n"
                "`!설정닉` — 닉네임 변경 ON/OFF\n"
                "`!설정상태` — 현재 채널 설정 확인\n"
            ),
            inline=False,
        )
        em.set_footer(text="# 접두사 키워드는 DM으로만 전송됩니다.")
        await ctx.send(embed=em)


# ──────────────────────────────────────────────
# Cog 등록 및 봇 실행
# ──────────────────────────────────────────────

async def setup():
    """모든 Cog를 봇에 등록"""
    await bot.add_cog(VoiceTracker(bot))
    await bot.add_cog(VoiceCommands(bot))
    await bot.add_cog(KeywordCog(bot))
    await bot.add_cog(NicknameCog(bot))
    await bot.add_cog(ConfigCog(bot))
    await bot.add_cog(HelpCog(bot))


import asyncio

if __name__ == "__main__":
    TOKEN = os.environ.get("DISCORD_BOT_TOKEN", "")
    if not TOKEN:
        raise RuntimeError(
            "환경변수 DISCORD_BOT_TOKEN 이 설정되지 않았습니다.\n"
            "  export DISCORD_BOT_TOKEN=your_token_here"
        )

    async def main():
        async with bot:
            await setup()
            await bot.start(TOKEN)

    asyncio.run(main())
