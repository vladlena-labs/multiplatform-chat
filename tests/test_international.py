import concurrent.futures
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import Translator as t
import Bridge as bridge
import Emotes
import Storage
import YouTube

SAMPLES={"Hello stream":("en","Привет, стрим"),"今日も配信ありがとう！":("ja","Спасибо за сегодняшний стрим!"),"谢谢直播":("zh-Hans","Спасибо за стрим"),"謝謝直播":("zh-Hant","Спасибо за стрим"),"방송 고마워":("ko","Спасибо за эфир"),"gg wp":("en","Хорошая игра"),"Привет":("ru","Hello")}
class Translation(unittest.TestCase):
    def setUp(self):
        self.engine=t.Engine();self.engine.settings=copy.deepcopy(t.DEFAULT)
        self.engine.settings["enabled"]=True;self.engine.settings["provider"]="azure";self.engine.keys={"azure":"TEST","google":"TEST"}
        self.engine.paced=lambda f,*a:f(*a)
        self.calls=[]
        self.hook=patch.object(t,"wire",self.cloud);self.hook.start()
    def tearDown(self):
        self.engine.pool.shutdown();self.hook.stop()
    def cloud(self,url,headers,body):
        self.calls.append((url,headers,body))
        if "cognitive.microsoft" in url:
            if "/detect?" in url:return [{"language":SAMPLES[body[0]["Text"]][0]}]
            return [{"detectedLanguage":{"language":SAMPLES[x["Text"]][0]},"translations":[{"text":SAMPLES[x["Text"]][1]}]} for x in body]
        return {"data":{"translations":[{"detectedSourceLanguage":SAMPLES[x][0],"translatedText":SAMPLES[x][1]} for x in body["q"]]}}
    def tr(self,text,**kw):return self.engine.submit(dict(text=text,**kw))
    def test_languages(self):
        for provider in ("azure","google"):
            self.engine.settings["provider"]=provider
            for src,(lang,expected) in SAMPLES.items():
                if lang!="ru":
                    r=self.tr(src);self.assertEqual((r["source"],r["text"]),(lang,expected))
    def test_local_ru(self):
        self.assertTrue(self.tr("Спасибо, друг! 🌐 @Sakura https://example.com")["same"])
        self.assertFalse(self.calls)
    def test_protection_and_mixed(self):
        text="Привет Hello stream @Neko KEKW ⭐👩🏽‍🚀 https://example.com/a?b=1"
        r=self.tr(text)
        self.assertEqual(r["text"],text.replace("Hello stream","Привет, стрим"))
        self.assertEqual(self.calls[0][2],[{"Text":"Hello stream"}])
    def test_emotes(self):
        text="gg wp CustomCode"
        self.assertEqual(self.tr(text,emotes=[dict(start=6,end=15)])["text"],"Хорошая игра CustomCode")
        self.assertEqual(self.tr("🌐💚 https://example.com @DemoUser KEKW"),{})
    def test_modes_filters(self):
        for data in [dict(view="obs"),dict(login="Nightbot"),dict(reward=True),dict(system=True)]:
            self.assertEqual(self.tr("Hello stream",**data),{})
        self.assertEqual(self.tr("!музыка Hello stream"),{})
        self.engine.settings.update(highlights=False,blocked="twitch:111")
        self.assertEqual(self.tr("Hello stream",highlight=True),{})
        self.assertEqual(self.tr("Hello stream",platform="twitch",user="111"),{})
        self.assertFalse(self.calls)
        self.engine.settings["rewards"]=True
        self.assertEqual(self.tr("Hello stream",reward=True)["source"],"en")
    def test_manual_and_reply(self):
        self.engine.settings["enabled"]=False
        self.assertEqual(self.tr("Hello stream"),{})
        self.assertEqual(self.tr("Hello stream",action="manual")["source"],"en")
        self.assertEqual(self.tr("Привет",action="reply",target="en")["text"],"Hello")
        self.assertIn("from=ru",self.calls[-1][0])
    def test_exclusion(self):
        self.engine.settings["skip"]="en, ko"
        self.assertTrue(self.tr("Hello stream")["same"])
        self.assertIn("/detect?",self.calls[-1][0])
        self.assertTrue(self.tr("방송 고마워")["same"])
        self.assertEqual(len(self.calls),1)
    def test_queue_cache_retry(self):
        with concurrent.futures.ThreadPoolExecutor(4) as ex:
            results=list(ex.map(lambda _:self.tr("Hello stream"),range(12)))
        self.assertEqual(len(self.calls),1)
        self.tr("Hello stream",action="retry");self.assertEqual(len(self.calls),2)
        self.assertTrue(all(r["text"]=="Привет, стрим" for r in results))
    def test_quota(self):
        error=urllib.error.HTTPError("https://example.test",429,"quota",{},io.BytesIO(b"{}"))
        with patch.object(t,"wire",side_effect=error) as call:
            for _ in range(2):
                with self.assertRaisesRegex(ValueError,"Лимит"):self.tr("Hello stream")
            self.assertEqual(call.call_count,1)
    def test_transient_recovery(self):
        good=self.cloud("https://api.cognitive.microsofttranslator.com/translate",{},[{"Text":"Hello stream"}])
        with patch.object(t,"wire",side_effect=[OSError(),good]):
            self.assertEqual(self.tr("Hello stream")["source"],"en")
    def test_profiles_persist(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(t,"CONFIG",Path(tmp)):
            cfg=copy.deepcopy(t.DEFAULT);cfg["obs"].update(target="ja",mode="only",gap=12,color="#ffcc33")
            self.engine.configure(cfg);self.assertEqual(t.load(),cfg)
    def test_spam(self):
        for i in range(6):self.tr("Hello stream",user="42",action="auto");self.engine.cache.clear()
        self.assertEqual(self.tr("Hello stream",user="42"),{})
    def test_migration(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(Storage,"CONFIG",Path(tmp)):
            saved={}
            def vault(k,v=None):
                if v is not None:saved[k]=v
                return saved.get(k,"")
            path=Path(tmp)/"auth.json";path.write_text('{"client":"fixture"}')
            with patch.object(Storage,"secret",side_effect=OSError()):
                with self.assertRaises(OSError):Storage.account("auth")
                self.assertTrue(path.exists())
            with patch.object(Storage,"secret",side_effect=vault):
                self.assertEqual(Storage.account("auth"),{"client":"fixture"})
                self.assertFalse(path.exists());self.assertEqual(Storage.account("auth"),{"client":"fixture"})

class Integration(unittest.TestCase):
    def test_real_loopback(self):
        server=bridge.http.server.ThreadingHTTPServer(("127.0.0.1",0),bridge.Feed)
        port=server.server_port
        with patch.object(bridge,"PORT",port):
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            base="http://127.0.0.1:"+str(port)
            try:
                for route in ["/settings","/intl.js","/preferences","/desktop","/?source=twitch"]:
                    with urllib.request.urlopen(base+route) as r:self.assertEqual(r.status,200)
                with urllib.request.urlopen(base+"/events",timeout=3) as r:
                    self.assertIn(b"connected",r.readline())
                    bridge.twitch_event(bridge.CHAT,dict(message_id="1",message=dict(text="Hello stream"),chatter_user_login="stream",chatter_user_name="Stream",chatter_user_id="2",message_type="channel_points_highlighted"))
                    bridge.twitch_event(bridge.CUSTOM,dict(user_name="Stream",reward=dict(title="Мяукнуть",cost=100)))
                    bridge.youtube_event(dict(snippet=dict(type="textMessageEvent",displayMessage="謝謝直播"),id="a",authorDetails=dict(displayName="Neko")))
                    rows=[]
                    while len(rows)<3:
                        line=r.readline()
                        if line.startswith(b"data:"):rows.append(json.loads(line[5:]))
                    self.assertTrue(rows[0]["data"]["highlight"]);self.assertEqual(rows[1]["kind"],"reward");self.assertEqual(rows[2]["platform"],"youtube")
                req=urllib.request.Request(base+"/save",data=b"{}",headers={"Origin":"http://example.test","Content-Type":"application/json"})
                with self.assertRaises(urllib.error.HTTPError) as err:urllib.request.urlopen(req)
                self.assertEqual(err.exception.code,403)
            finally:server.shutdown();server.server_close()
    def test_catalog_ranges(self):
        with patch.dict(Emotes.catalog,{"peepoHappy":"https://example.test/e"}):
            self.assertEqual(Emotes.spans("🌐 peepoHappy",[])[0]["start"],2)
    def test_youtube_url(self):self.assertEqual(YouTube.video_id("https://youtu.be/abcd1234XYZ"),"abcd1234XYZ")
if __name__=="__main__":unittest.main()
