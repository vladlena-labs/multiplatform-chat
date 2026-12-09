"""Windows overlay using a dedicated Edge app window and the system window manager."""
import ctypes as C
from ctypes import wintypes as W
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import tkinter as tk
from tkinter import messagebox
import urllib.request
import webbrowser
from Storage import CONFIG,atomic

URL="http://127.0.0.1:18745"
TITLE="MultiChat International Overlay"
def main():
    root=tk.Tk();root.title("MultiChat 3.0 International Update")
    root.configure(bg="#f2f5fa");root.resizable(False,False)
    u=C.windll.user32
    u.FindWindowW.argtypes=[W.LPCWSTR,W.LPCWSTR];u.FindWindowW.restype=W.HWND
    for func,args in [(u.GetWindowLongW,[W.HWND,C.c_int]),(u.SetWindowLongW,[W.HWND,C.c_int,C.c_long]),(u.SetWindowPos,[W.HWND,W.HWND,C.c_int,C.c_int,C.c_int,C.c_int,C.c_uint]),(u.SetLayeredWindowAttributes,[W.HWND,W.DWORD,C.c_ubyte,W.DWORD]),(u.PostMessageW,[W.HWND,W.UINT,W.WPARAM,W.LPARAM])]:func.argtypes=args
    statefile=CONFIG/"window.json"
    try: prefs=json.loads(statefile.read_text())
    except (ValueError,OSError):prefs={}
    passthrough=tk.BooleanVar(value=prefs.get("pass",True))
    corner=tk.StringVar(value=prefs.get("corner","Справа снизу"))
    scale=tk.DoubleVar(value=prefs.get("scale",1.0))
    sound=tk.BooleanVar(value=prefs.get("sound",True))
    msg=tk.StringVar(value="Запускаю локальный чат…")
    bridge=subprocess.Popen([sys.executable,"-u",str(Path(__file__).with_name("Bridge.py"))])
    handle=None;edge=None
    def locate():
        # Edge appends a localized application suffix; match our unique document title.
        hits=[]
        callback=C.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
        def each(hwnd,_):
            title=C.create_unicode_buffer(512);u.GetWindowTextW(W.HWND(hwnd),title,512)
            cls=C.create_unicode_buffer(128);u.GetClassNameW(W.HWND(hwnd),cls,128)
            if cls.value.startswith("Chrome_WidgetWin") and title.value.startswith(TITLE):hits.append(hwnd)
            return True
        u.EnumWindows(callback(each),0)
        return hits[0] if hits else None
    def adjust():
        nonlocal handle
        handle=locate()
        if not handle:return
        # Hide frame/title bar and keep chat above borderless games.
        style=u.GetWindowLongW(handle,-16)
        u.SetWindowLongW(handle,-16,style & ~0x00CF0000)
        ext=u.GetWindowLongW(handle,-20)|0x80000
        u.SetWindowLongW(handle,-20,ext|0x20 if passthrough.get() else ext & ~0x20)
        u.SetLayeredWindowAttributes(handle,0xFF00FF,255,1)
        rect=W.RECT();u.SystemParametersInfoW(48,0,C.byref(rect),0)
        width,height=int(420*scale.get()),int(490*scale.get())
        x=rect.right-width if "Справа" in corner.get() else rect.left
        y=rect.bottom-height if "снизу" in corner.get() else rect.top
        u.SetWindowPos(handle,W.HWND(-1),x,y,width,height,0x30)
        atomic(statefile,json.dumps({"pass":passthrough.get(),"corner":corner.get(),"scale":scale.get(),"sound":sound.get()}).encode())
    def start():
        nonlocal edge
        candidates=[Path(os.environ.get(k,"."))/"Microsoft/Edge/Application/msedge.exe" for k in ("ProgramFiles(x86)","ProgramFiles","LOCALAPPDATA")]
        exe=next((str(p) for p in candidates if p.is_file()),shutil.which("msedge"))
        if not exe:raise RuntimeError("Установи Microsoft Edge для окна поверх игры.")
        for _ in range(50):
            time.sleep(.1)
            if bridge.poll() is not None:raise RuntimeError("Локальный чат уже открыт или порт 18745 занят.")
            try:
                with urllib.request.urlopen(URL+"/ready",timeout=.4):break
            except OSError:pass
        else:raise RuntimeError("Сервис не запустился. Подробности в консоли.")
        edge=subprocess.Popen([exe,"--user-data-dir="+str(CONFIG/"EdgeOverlay"),"--app="+URL+"/desktop?windows=1","--no-first-run","--disable-background-mode","--disable-extensions"])
        def await_window(left):
            if locate():adjust();msg.set("Чат запущен");return
            if left:root.after(400,lambda:await_window(left-1))
            else:msg.set("Окно Edge не найдено. Проверь запуск Edge.")
        await_window(60)
    def close():
        hwnd=locate() if edge else None
        if hwnd:u.PostMessageW(hwnd,0x10,0,0)
        if bridge.poll() is None:bridge.terminate();bridge.wait()
        root.destroy()
    tk.Label(root,text="🌐 MultiChat 3.0",font=("Segoe UI",18,"bold"),bg="#f2f5fa").pack(padx=24,pady=8)
    tk.Label(root,textvariable=msg).pack(fill="x")
    tk.Button(root,text="Переводчик / Translator",command=lambda:webbrowser.open(URL+"/settings")).pack(fill="x")
    tk.Checkbutton(root,text="Пропускать клики в игру",variable=passthrough,command=adjust).pack(anchor="w")
    tk.Checkbutton(root,text="Звук наград",variable=sound,command=adjust).pack(anchor="w")
    tk.OptionMenu(root,corner,"Справа снизу","Слева снизу","Справа сверху","Слева сверху",command=lambda _:adjust()).pack(fill="x")
    tk.Scale(root,label="Размер окна",from_=.65,to=1.5,resolution=.05,orient="horizontal",variable=scale,command=lambda _:adjust()).pack(fill="x")
    tk.Button(root,text="Закрыть чат",command=close).pack(fill="x");root.protocol("WM_DELETE_WINDOW",close)
    try:start()
    except Exception as e:messagebox.showerror("MultiChat",str(e));close();return
    root.mainloop()
if __name__=="__main__":main()
