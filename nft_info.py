"""Посилання на NFT-подарунок -> власник, профіль і всі дані зі сторінки.
pip install aiogram aiohttp beautifulsoup4
"""
import asyncio
import html
import logging
import os
import re
import unicodedata

import aiohttp
from aiogram import Bot, Dispatcher, F, Router
from aiogram.types import LinkPreviewOptions, Message
from bs4 import BeautifulSoup
from telethon import TelegramClient, functions
from telethon.sessions import StringSession

router = Router()
tg: TelegramClient | None = None  # акаунт для запитів до API Telegram
LINK_RE = re.compile(r"(?:t\.me|telegram\.me)/nft/([A-Za-z0-9]+-\d+)")
USER_RE = re.compile(
    r"(?:(?:https?:)?//(?:t\.me|telegram\.me)/|tg://resolve\?domain=)"
    r"([A-Za-z0-9_]{4,32})/?(?:\?.*)?"
)


def extract_slugs(message: Message) -> list[str]:
    text = message.text or message.caption or ""
    entities = message.entities or message.caption_entities or []
    text += " " + " ".join(e.url for e in entities if e.url)  # сховані посилання
    return list(dict.fromkeys(LINK_RE.findall(text)))[:5]


def safe_name(name: str) -> str:
    """Прибирає невидимі й керуючі символи, обрізає та екранує HTML."""
    clean = "".join(c for c in name if unicodedata.category(c)[0] != "C")
    clean = " ".join(clean.split())[:64]
    return html.escape(clean or "Без імені")


def parse_page(page: str) -> dict | None:
    table = BeautifulSoup(page, "html.parser").select_one("table.tgme_gift_table")
    if not table:
        return None
    data = {"fields": [], "owner": None, "profile": None}
    for row in table.select("tr"):
        th, td = row.find("th"), row.find("td")
        if not th or not td:
            continue
        key = th.get_text(strip=True)
        value = " ".join(td.get_text(" ", strip=True).split())
        if key == "Owner":
            data["owner"] = value
            for a in td.find_all("a", href=True):
                match = USER_RE.fullmatch(a["href"])
                if match:
                    data["profile"] = f"https://t.me/{match[1]}"
                    break
            else:  # видно в логах, що саме віддав Telegram
                logging.info("Немає профілю, комірка Owner: %s", td)
        else:
            data["fields"].append((key, value))
    return data


def format_reply(slug: str, data: dict) -> str:
    title, number = slug.rsplit("-", 1)
    lines = [f'🎁 <a href="https://t.me/nft/{slug}">{title} #{number}</a>']
    profile = data["profile"]
    owner = safe_name(data["owner"]) if data["owner"] else "не вказаний"
    if profile:  # ім'я власника саме стає посиланням на профіль
        owner = f'<a href="{profile}">{owner}</a>'
    lines.append(f"👤 Власник: <b>{owner}</b>")
    if profile and profile.startswith("https://"):
        lines.append(f"🔗 Профіль: @{profile.rsplit('/', 1)[1]}")
    elif not profile:
        lines.append("🔒 Публічного посилання на профіль немає")
    for key, value in data["fields"]:
        lines.append(f"• {html.escape(key)}: {html.escape(value)}")
    return "\n".join(lines)


async def api_profile(slug: str) -> str | None:
    """Публічний юзернейм власника так, як його віддає сам Telegram."""
    if not tg:
        return None
    try:
        res = await tg(functions.payments.GetUniqueStarGiftRequest(slug=slug))
        owner_id = getattr(res.gift.owner_id, "user_id", None)
        for user in res.users:
            if user.id != owner_id:
                continue
            names = [user.username] + [u.username for u in user.usernames or [] if u.active]
            username = next((n for n in names if n), None)
            if username:
                return f"https://t.me/{username}"
            return f"tg://user?id={owner_id}" if owner_id else None
    except Exception:
        logging.exception("API не відповів для %s", slug)
    return None


async def lookup(session: aiohttp.ClientSession, slug: str) -> str:
    try:
        async with session.get(f"https://t.me/nft/{slug}") as r:
            if r.status == 429:
                return f"⏳ {slug}: Telegram обмежив запити, спробуй пізніше"
            r.raise_for_status()
            data = parse_page(await r.text())
        if data and not data["profile"]:
            data["profile"] = await api_profile(slug)
    except (aiohttp.ClientError, asyncio.TimeoutError):
        return f"⚠️ {slug}: не вдалося завантажити сторінку"
    return format_reply(slug, data) if data else f"❌ {slug}: NFT не знайдено"


@router.message(F.func(extract_slugs).as_("slugs"))
async def nft_link(message: Message, slugs: list[str]):
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as s:
        for slug in slugs:
            await message.answer(
                await lookup(s, slug),
                parse_mode="HTML",
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )


async def main():
    logging.basicConfig(level=logging.INFO)
    global tg
    if os.environ.get("TG_SESSION"):
        client = TelegramClient(
            StringSession(os.environ["TG_SESSION"]),
            int(os.environ["API_ID"]),
            os.environ["API_HASH"],
        )
        await client.connect()
        if await client.is_user_authorized():
            tg = client
        else:
            logging.warning("TG_SESSION недійсна")
    dp = Dispatcher()
    dp.include_router(router)
    await dp.start_polling(Bot(os.environ["BOT_TOKEN"]))


if __name__ == "__main__":
    asyncio.run(main())
