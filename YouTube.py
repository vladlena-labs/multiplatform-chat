from Storage import account,secret
import getpass
import json
import os
import pathlib
import re
import tempfile
from urllib.parse import parse_qs, urlsplit

def video_id(value):
    if re.fullmatch(r"[A-Za-z0-9_-]{11}",value): return value
    url=urlsplit(value if "://" in value else "https://"+value)
    if url.hostname in ("youtube.com","www.youtube.com","m.youtube.com","studio.youtube.com","youtu.be"):
        candidate=parse_qs(url.query).get("v",[""])[0] or next((p for p in url.path.split("/") if re.fullmatch(r"[A-Za-z0-9_-]{11}",p)),"")
        if re.fullmatch(r"[A-Za-z0-9_-]{11}",candidate): return candidate
    raise SystemExit("Нужна ссылка на конкретный эфир YouTube.")

if __name__=="__main__":
    previous=account("youtube")
    video=video_id(input("Вставь ссылку на эфир YouTube: ").strip())
    key=getpass.getpass("Ключ YouTube Data API v3"+(" (Enter — оставить прежний)" if previous.get("key") else "")+": ").strip() or previous.get("key")
    if not key: raise SystemExit("Ключ обязателен.")
    secret("youtube",json.dumps(dict(key=key,video=video)))
    print("Готово. Перезапусти чат.")
