# Запусти ОДИН раз на своєму пристрої: pip install telethon
from telethon.sync import TelegramClient
from telethon.sessions import StringSession

api_id = int(input("API_ID: "))
api_hash = input("API_HASH: ")
with TelegramClient(StringSession(), api_id, api_hash) as client:
    print("TG_SESSION (нікому не показуй):")
    print(client.session.save())
