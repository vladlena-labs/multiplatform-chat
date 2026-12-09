from Storage import secret,account
import errno
import http.server, json, os, pathlib, secrets, urllib.parse, webbrowser, time


client = input("Client ID приложения Twitch: ").strip()
if not client.isalnum(): raise SystemExit("Проверь Client ID.")
state = secrets.token_urlsafe(32)
scopes = "user:read:chat channel:read:redemptions"
class Callback(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def do_GET(self):
        if self.path != "/callback": return self.send_error(404)
        body = b"""<!doctype html><meta charset=utf-8><script>
const p=new URLSearchParams(location.hash.slice(1));history.replaceState(null,'','/callback');
fetch('/finish',{method:'POST',body:p.toString()}).then(r=>document.body.textContent=r.ok?'Twitch connected. Close this tab.':'Connection failed. Retry.');</script><body>Connecting...</body>"""
        self.send_response(200);self.send_header("Cache-Control","no-store");self.end_headers();self.wfile.write(body)
    def do_POST(self):
        if self.path!="/finish" or self.headers.get("Origin")!=origin: return self.send_error(403)
        n=int(self.headers.get("Content-Length",0))
        if not 0<n<8192: return self.send_error(400)
        p=urllib.parse.parse_qs(self.rfile.read(n).decode())
        if p.get("state")!=[state] or not p.get("access_token"): return self.send_error(403)
        data=json.dumps(dict(token=p["access_token"][0],client=client))
        if not p["access_token"][0].isalnum(): return self.send_error(400)
        account("auth")
        secret("auth",data)
        self.server.done=True
        self.send_response(200);self.end_headers()
def bind_callback():
    try:
        return http.server.HTTPServer(("127.0.0.1", 18743), Callback)
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
    try:
        return http.server.HTTPServer(("127.0.0.1", 18744), Callback)
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
        raise SystemExit("Оба порта заняты. Если открыто предыдущее окно входа, заверши вход там или подожди пять минут и повтори.")

with bind_callback() as server:
    origin = f"http://localhost:{server.server_port}"
    redirect = origin + "/callback"
    if server.server_port != 18743:
        print("Основной порт занят. В консоли Twitch → Manage добавь ещё один OAuth Redirect URL и сохрани:", redirect)
        input("Нажми Enter после сохранения адреса. ")
    server.timeout=1;server.done=False
    webbrowser.open("https://id.twitch.tv/oauth2/authorize?"+urllib.parse.urlencode(dict(client_id=client,response_type="token",redirect_uri=redirect,scope=scopes,state=state,force_verify="true")))
    deadline=time.monotonic()+300
    while not server.done and time.monotonic()<deadline:server.handle_request()
    print("Готово. Перезапусти оверлей." if server.done else "Время входа истекло.")
