import os
"""One loopback feed for the desktop overlay and OBS."""
import asyncio
import collections
import http.server
import json
import pathlib
import functools
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
from Storage import CONFIG, account
from Translator import Engine,CODES,wire
import Emotes
engine=Engine()
authenticated=False
PORT = 18745
from TwitchSocket import connect

CHAT = "channel.chat.message"
CUSTOM = "channel.channel_points_custom_reward_redemption.add"
AUTO = "channel.channel_points_automatic_reward_redemption.add"
DELETE = "channel.chat.message_delete"
CLEAR = "channel.chat.clear"
CLEAR_USER = "channel.chat.clear_user_messages"
ENDPOINT = "wss://eventsub.wss.twitch.tv/ws"
condition = threading.Condition()
history = collections.deque(maxlen=600)
sequence = 0


def emit(platform, kind, data):
    global sequence
    if kind=="reward" and os.name=="nt":
        try:
            import winsound
            path=CONFIG/"window.json"
            if not path.exists() or json.loads(path.read_text()).get("sound",True):winsound.PlaySound("SystemNotification",winsound.SND_ALIAS|winsound.SND_ASYNC)
        except (OSError,ValueError,RuntimeError):pass
    if kind=="chat" and platform=="twitch":data["emotes"]=Emotes.spans(data["text"],data.get("emotes",[]))
    with condition:
        sequence += 1
        history.append((sequence, json.dumps(dict(platform=platform, kind=kind, data=data), ensure_ascii=False)))
        condition.notify_all()


def api(url, headers=None, body=None):
    req = urllib.request.Request(url, headers=headers or {}, data=json.dumps(body).encode() if body else None)
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response)


def twitch_event(kind, e):
    if kind in (CUSTOM, AUTO):
        reward = dict(e["reward"])
        labels = {"send_highlighted_message":"Выделить сообщение", "single_message_bypass_sub_mode":"Сообщение в режиме подписчиков", "random_sub_emote_unlock":"Случайный эмоут", "chosen_sub_emote_unlock":"Выбранный эмоут", "chosen_modified_sub_emote_unlock":"Изменённый эмоут"}
        if "channel_points" in reward: reward["cost"]=reward["channel_points"]
        reward.setdefault("title", labels.get(reward.get("type"),reward.get("type","Награда Twitch")))
        emit("twitch","reward",dict(user=e.get("user_id",""),login=e.get("user_login",""),user_name=e["user_name"],reward=reward,user_input=e.get("user_input") or (e.get("message") or {}).get("text","")))
    elif kind == CHAT:
        message = e["message"]
        parts = []
        mentions=[]
        offset = 0
        for f in message.get("fragments", []):
            value = f.get("text","")
            if f.get("mention") and value:mentions.append(dict(start=offset,end=offset+len(value)-1))
            emote = f.get("emote")
            gif = f.get("gif") or {}
            url = ("https://static-cdn.jtvnw.net/emoticons/v2/"+urllib.parse.quote(emote["id"],safe="")+"/default/dark/3.0") if emote else gif.get("url")
            if value and url:
                parts.append(dict(start=offset,end=offset+len(value)-1,url=url,gif=bool(gif)))
            offset += len(value)
        emit("twitch","chat",dict(id=e["message_id"],user=e["chatter_user_id"],login=e["chatter_user_login"],name=e["chatter_user_name"],text=message["text"],emotes=parts,mentions=mentions,color=e.get("color",""),highlight=e.get("message_type")=="channel_points_highlighted",badges=",".join(b["set_id"]+"/"+b["id"] for b in e.get("badges",[]))))
    elif kind in (DELETE,CLEAR,CLEAR_USER):
        emit("twitch","clear",dict(id=e.get("message_id"),user=e.get("target_user_id")))


async def background(function, *args):
    return await asyncio.get_running_loop().run_in_executor(None, functools.partial(function, *args))


async def twitch(auth):
    headers = {"Client-Id":auth["client"],"Authorization":"Bearer "+auth["token"],"Content-Type":"application/json"}
    seen = collections.OrderedDict()
    delay = 2
    while True:
        ws = None
        try:
            user = await background(api,"https://id.twitch.tv/oauth2/validate",{"Authorization":"OAuth "+auth["token"]})
            uid = user["user_id"]
            Emotes.load(uid)
            ws = await connect(ENDPOINT)
            async def welcome(socket):
                packet = json.loads(await asyncio.wait_for(socket.recv(),15))
                if packet["metadata"]["message_type"] != "session_welcome":
                    raise ValueError("welcome")
                return packet["payload"]["session"]
            session = await welcome(ws)
            for topic in (CUSTOM,CHAT,AUTO,DELETE,CLEAR,CLEAR_USER):
                filt = {"broadcaster_user_id":uid}
                if topic.startswith("channel.chat."):
                    filt["user_id"] = uid
                body = dict(type=topic,version="2" if topic==AUTO else "1",condition=filt,transport=dict(method="websocket",session_id=session["id"]))
                try:
                    await background(api,"https://api.twitch.tv/helix/eventsub/subscriptions",headers,body)
                    print("Twitch ✓",topic,flush=True)
                except urllib.error.HTTPError as ex:
                    if ex.code not in (400,401,403): raise
                    print("Twitch ·",topic,ex.code,"· проверь вход и права.",flush=True)
            while True:
                packet=json.loads(await asyncio.wait_for(ws.recv(),(session.get("keepalive_timeout_seconds") or 10)+8))
                meta,payload=packet["metadata"],packet["payload"]
                event=meta["message_type"]
                delay=2
                if event=="session_reconnect":
                    new=await connect(payload["session"]["reconnect_url"])
                    try: session=await welcome(new)
                    except BaseException:
                        await new.close()
                        raise
                    old,ws=ws,new
                    await old.close()
                elif event=="revocation":
                    print("Twitch · отозвана подписка",payload["subscription"]["type"],"· повтори вход.",flush=True)
                elif event=="notification" and meta["message_id"] not in seen:
                    seen[meta["message_id"]]=True
                    if len(seen)>2000: seen.popitem(last=False)
                    twitch_event(meta["subscription_type"],payload["event"])
        except Exception as ex:
            print("Twitch ·",type(ex).__name__,getattr(ex,"code",""),"· повтор через",delay,"с.",flush=True)
        finally:
            if ws: await ws.close()
        await asyncio.sleep(delay)
        delay=min(delay*2,60)


def youtube_event(item):
    s=item["snippet"]
    kind=s["type"]
    if kind=="messageDeletedEvent":
        emit("youtube","clear",dict(id=s["messageDeletedDetails"]["deletedMessageId"]))
    elif kind=="userBannedEvent":
        emit("youtube","clear",dict(user=s["userBannedDetails"]["bannedUserDetails"]["channelId"]))
    elif s.get("displayMessage"):
        author=item.get("authorDetails",{})
        badge=next((role for flag,role in [("isChatOwner","broadcaster"),("isChatModerator","moderator"),("isChatSponsor","subscriber")] if author.get(flag)),"")
        emit("youtube","chat",dict(id=item["id"],user=author.get("channelId",""),name=author.get("displayName","YouTube"),badges=badge,system=kind not in ("textMessageEvent","superChatEvent"),text=s["displayMessage"]))


def youtube(cfg):
    def get(resource,**params):
        return api("https://www.googleapis.com/youtube/v3/"+resource+"?"+urllib.parse.urlencode(dict(params,key=cfg["key"])))
    chat=token=None
    seen=collections.OrderedDict()
    delay=5
    while True:
        try:
            if not chat:
                items=get("videos",part="liveStreamingDetails",id=cfg["video"]).get("items",[])
                details=items[0].get("liveStreamingDetails",{}) if items else {}
                if details.get("actualEndTime"):
                    print("YouTube · эфир завершён.",flush=True)
                    return
                chat=details.get("activeLiveChatId")
                if not chat:
                    print("YouTube · ожидаю начала эфира и включения чата.",flush=True)
                    time.sleep(45)
                    continue
            page=get("liveChat/messages",part="id,snippet,authorDetails",liveChatId=chat,**({"pageToken":token} if token else {}))
            if token is None: print("YouTube ✓ чат подключён",flush=True)
            for item in page.get("items",[]):
                if token and item["id"] not in seen: youtube_event(item)
                seen[item["id"]]=True
                if len(seen)>3000: seen.popitem(last=False)
            token=page["nextPageToken"]
            if page.get("offlineAt"): return
            delay=5
            time.sleep(max(5,page.get("pollingIntervalMillis",5000)/1000))
        except urllib.error.HTTPError as ex:
            try: reason=json.load(ex.fp)["error"]["errors"][0]["reason"]
            except (KeyError,IndexError,ValueError): reason=str(ex.code)
            print("YouTube ·",reason,flush=True)
            if reason in ("liveChatEnded","liveChatDisabled","quotaExceeded","dailyLimitExceeded","keyInvalid","accessNotConfigured","forbidden") or ex.code==401: return
            if reason in ("invalidPageToken","pageTokenInvalid"): token=None
            time.sleep(delay)
            delay=min(delay*2,120)
        except (OSError,ValueError,KeyError):
            print("YouTube · сбой соединения. Повторяю.",flush=True)
            time.sleep(delay)
            delay=min(delay*2,120)


class Feed(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send_json(self,obj,status=200):
        data=json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers();self.wfile.write(data)

    def do_POST(self):
        host=self.headers.get("Host","")
        if host not in (f"127.0.0.1:{PORT}",f"localhost:{PORT}") or self.headers.get("Origin")!="http://"+host or self.headers.get_content_type()!="application/json":
            return self.send_error(403)
        try:
            n=int(self.headers.get("Content-Length",0))
            if not 0<n<=65536: return self.send_error(413)
            d=json.loads(self.rfile.read(n))
            if self.path=="/translate": result=engine.submit(d)
            elif self.path=="/save":
                with engine.lock:
                    cfg=dict(engine.settings,**d.get("patch",{}))
                    engine.configure(cfg,d.get("key",""))
                emit("app","preferences",{})
                result={"ok":True}
            elif self.path=="/exclude":
                field=d["field"];value=d["value"]
                if field not in ("skip","blocked") or not value or len(value)>130:raise ValueError("Проверь значение")
                with engine.lock:
                    cfg=dict(engine.settings);cfg[field]=(cfg[field]+" "+value).strip();engine.configure(cfg)
                emit("app","preferences",{});result={"ok":True}
            else:return self.send_error(404)
            return self.send_json(result)
        except (BrokenPipeError,ConnectionResetError):return
        except (ValueError,TypeError,KeyError,OSError,TimeoutError) as e:
            return self.send_json({"error":str(e) if isinstance(e,ValueError) else "Проверь подключение и доступ к хранилищу."},400)

    def do_GET(self):
        if self.headers.get("Host") not in (f"127.0.0.1:{PORT}",f"localhost:{PORT}"):
            return self.send_error(403)
        path=urllib.parse.urlsplit(self.path).path
        assets={"/settings":"Settings.html","/settings.js":"Settings.js","/intl.js":"International.js"}
        if path=="/google-badge.png":
            from Attribution import badge
            data=badge()
            if not data:return self.send_error(404)
            self.send_response(200);self.send_header("Content-Type","image/png");self.send_header("Cache-Control","max-age=86400");self.end_headers();self.wfile.write(data);return
        if path=="/guest-emotes":return self.send_json(Emotes.catalog.copy())
        if path in assets:
            self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8" if path=="/settings" else "application/javascript; charset=utf-8")
            self.end_headers();self.wfile.write((ROOT/assets[path]).read_bytes());return
        if path=="/preferences":return self.send_json(engine.settings)
        if path=="/status":
            data={"status":engine.status,"pending":len(engine.pending)}
            if engine.settings["provider"]=="mymemory":
                try:data["usage"]={"used":engine.memory_usage()[0],"limit":50000 if engine.settings["email"] else 5000,"period":"day"}
                except (ValueError,OSError):pass
            return self.send_json(data)
        if path=="/usage":
            try:
                if engine.settings["provider"]!="deepl":raise ValueError("Счётчик доступен для DeepL")
                return self.send_json(engine.provider("deepl",engine.settings).usage())
            except (ValueError,OSError,KeyError):return self.send_json({"error":"Не удалось получить квоту DeepL. Проверь ключ."},400)
        if path=="/languages":
            try:
                if engine.settings["provider"]=="azure":
                    rows=wire("https://api.cognitive.microsofttranslator.com/languages?api-version=3.0&scope=translation",{})["translation"]
                    codes=list(rows)
                elif engine.settings["provider"]=="libre":
                    rows=wire(engine.settings["libreUrl"].rstrip("/")+"/languages",{})
                    codes=[r["code"] for r in rows]
                elif engine.settings["provider"]=="deepl":
                    cloud=engine.provider("deepl",engine.settings)
                    codes=[r["language"].lower() for r in wire(cloud.base+"/languages?type=target",cloud.headers)]
                elif engine.settings["provider"]=="mymemory":codes=CODES
                else:
                    from Storage import secret
                    token=engine.keys.get("google") or secret("google")
                    if not token: raise ValueError()
                    rows=wire("https://translation.googleapis.com/language/translate/v2/languages",{"X-Goog-Api-Key":token})
                    codes=[r["language"] for r in rows["data"]["languages"]]
            except (ValueError,OSError,KeyError): codes=CODES
            return self.send_json(codes)
        if path=="/ready":
            self.send_response(204)
            self.end_headers()
        elif path in ("/","/desktop"):
            self.send_response(200)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write((ROOT/"Desktop.html").read_bytes().replace(b"/*GUEST*/false",b"true" if not authenticated and engine.settings["guest"] else b"false").replace(b"__GUEST_CHANNEL__",engine.settings["guest"].encode()))
        elif path=="/events":
            try: last=int(self.headers.get("Last-Event-ID",sequence))
            except ValueError: last=sequence
            if last>sequence: last=sequence
            self.send_response(200)
            self.send_header("Content-Type","text/event-stream")
            self.send_header("Cache-Control","no-cache")
            self.end_headers()
            try:
                self.wfile.write(b": connected\n\n")
                self.wfile.flush()
                while True:
                    with condition:
                        batch=[row for row in history if row[0]>last]
                        if not batch:
                            condition.wait(8)
                            batch=[row for row in history if row[0]>last]
                    if batch:
                        for last,data in batch: self.wfile.write(f"id: {last}\ndata: {data}\n\n".encode())
                    else: self.wfile.write(b": alive\n\n")
                    self.wfile.flush()
            except (OSError,ConnectionError): pass
        else: self.send_error(404)


def main():
    global authenticated
    server=http.server.ThreadingHTTPServer(("127.0.0.1",PORT),Feed)
    if engine.settings["guest"]:Emotes.load()
    for service,filename,run in [("Twitch","auth.json",lambda cfg:asyncio.run(twitch(cfg))),("YouTube","youtube.json",youtube)]:
        try:
            cfg=account(filename.split(".")[0])
            if not cfg:raise ValueError()
            if service=="Twitch":authenticated=True;Emotes.load()
        except (OSError,ValueError):
            print(service,"· для подключения запусти «Подключить",service+".command».",flush=True)
            continue
        threading.Thread(target=run,args=(cfg,),daemon=True).start()
    print("MultiChat · http://127.0.0.1:18745 · оставь это окно открытым.",flush=True)
    server.serve_forever()

if __name__=="__main__": main()
