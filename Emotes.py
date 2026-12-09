"""Public emote catalogs. Failure of any one service leaves chat running."""
import json
import re
import threading
import urllib.request
catalog={}
started=set()
lock=threading.Lock()
def fetch(url):
    with urllib.request.urlopen(url,timeout=5) as r: return json.load(r)
def load(uid=""):
    with lock:
        if uid in started:return
        started.add(uid)
    def run():
        found={}
        for service,url in [
            ("bttv","https://api.betterttv.net/3/cached/"+("users/twitch/"+uid if uid else "emotes/global")),
            ("ffz","https://api.frankerfacez.com/v1/"+("room/id/"+uid if uid else "set/global")),
            ("7tv","https://7tv.io/v3/"+("users/twitch/"+uid if uid else "emote-sets/global"))]:
            try:
                data=fetch(url)
                if service=="bttv":
                    for e in data if isinstance(data,list) else data.get("channelEmotes",[])+data.get("sharedEmotes",[]):
                        found[e["code"]]="https://cdn.betterttv.net/emote/"+e["id"]+"/2x"
                elif service=="ffz":
                    for group in data["sets"].values():
                        for e in group["emoticons"]:
                            url=e["urls"].get("2") or e["urls"]["1"]
                            found[e["name"]]="https:"+url if url.startswith("//") else url
                else:
                    for e in (data.get("emote_set") or data)["emotes"]:
                        found[e["name"]]="https://cdn.7tv.app/emote/"+e["id"]+"/2x.webp"
            except (OSError,ValueError,TypeError,KeyError):continue
        with lock:catalog.update(found)
    threading.Thread(target=run,daemon=True).start()
def spans(text,existing):
    taken=[(x["start"],x["end"]) for x in existing]
    extra=[]
    for m in re.finditer(r"\S+",text):
        url=catalog.get(m.group())
        if url and not any(a<m.end() and b>=m.start() for a,b in taken):
            extra.append(dict(start=m.start(),end=m.end()-1,url=url))
    return sorted(existing+extra,key=lambda x:x["start"])
