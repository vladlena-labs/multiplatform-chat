"""Optional integration check: start the local fixture and open a real browser."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import webbrowser
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import Bridge
import Translator

class CheckHandler(Bridge.Feed):
    def do_GET(self):
        if self.path!="/harness":return super().do_GET()
        self.send_response(200);self.send_header("Content-Type","text/html");self.end_headers()
        self.wfile.write(Path(__file__).with_name("browser_test.html").read_bytes())
    def do_POST(self):
        if self.path!="/result":return super().do_POST()
        self.server.result=self.rfile.read(min(1024,int(self.headers["Content-Length"]))).decode()
        self.send_response(204);self.end_headers();self.server.finished.set()

def response(url,headers,body):
    time.sleep(.6)
    return [dict(detectedLanguage=dict(language="ja"),translations=[dict(text="Спасибо за стрим!")]) for row in body]

if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp,patch.object(Translator,"CONFIG",Path(tmp)),patch.object(Translator,"wire",response):
        Bridge.engine=Translator.Engine()
        Bridge.engine.keys["azure"]="fixture"
        Bridge.engine.settings["enabled"]=True
        Bridge.engine.settings["provider"]="azure"
        with Bridge.http.server.ThreadingHTTPServer(("127.0.0.1",0),CheckHandler) as server:
            Bridge.PORT=server.server_port;server.result="timeout";server.finished=threading.Event()
            threading.Thread(target=server.serve_forever,daemon=True).start()
            url="http://127.0.0.1:%s/harness"%Bridge.PORT
            print(url,flush=True);webbrowser.open(url)
            for i in range(60):
                if server.finished.wait(1):break
                if i%5==1:Bridge.emit("youtube","chat",dict(id=str(i),user="sakura",name="Sakura",text="今日もありがとう",highlight=True))
            server.shutdown()
            print(server.result)
            sys.exit(0 if server.result=="OK" else 1)
