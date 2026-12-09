"""Per-user configuration and native credential storage. No plaintext fallback."""
import ctypes as C
import json
import os
from pathlib import Path
import sys
import tempfile

CONFIG = (Path(os.environ.get("LOCALAPPDATA",Path.home())) / "MultiChatDesktop" if os.name=="nt"
          else Path.home() / "Library/Application Support/MultiChatDesktop")

def atomic(path, value):
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=str(path.parent),delete=False) as f:
        tmp=f.name
        f.write(value)
        f.flush()
        os.fsync(f.fileno())
    try: os.replace(tmp,str(path))
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def secret(name,value=None):
    if sys.platform=="darwin":
        sec=C.CDLL("/System/Library/Frameworks/Security.framework/Security")
        cf=C.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        app=b"MultiChat"; account=name.encode(); length=C.c_uint32(); data=C.c_void_p(); item=C.c_void_p()
        status=sec.SecKeychainFindGenericPassword(None,len(app),app,len(account),account,C.byref(length),C.byref(data),C.byref(item))
        if status not in (0,-25300): raise OSError("Связка ключей недоступна")
        try:
            if value is None: return C.string_at(data,length.value).decode() if status==0 else ""
            raw=value.encode()
            if status==0: result=sec.SecKeychainItemModifyAttributesAndData(item,None,len(raw),raw)
            else: result=sec.SecKeychainAddGenericPassword(None,len(app),app,len(account),account,len(raw),raw,None)
            if result: raise OSError("Связка ключей отклонила сохранение")
        finally:
            if data.value: sec.SecKeychainItemFreeContent(None,data)
            if item.value: cf.CFRelease(item)
        return
    if os.name!="nt": raise OSError("Требуется macOS или Windows")
    class Blob(C.Structure):
        _fields_=[("size",C.c_uint32),("data",C.c_void_p)]
    path=CONFIG/(name+".dpapi")
    if value is None and not path.exists(): return ""
    raw=path.read_bytes() if value is None else value.encode()
    buf=C.create_string_buffer(raw); inp=Blob(len(raw),C.cast(buf,C.c_void_p)); out=Blob()
    crypt=C.windll.crypt32
    fn=crypt.CryptUnprotectData if value is None else crypt.CryptProtectData
    if not fn(C.byref(inp),None,None,None,None,1,C.byref(out)): raise OSError("Windows DPAPI недоступен")
    try:
        result=C.string_at(out.data,out.size)
        if value is None: return result.decode()
        atomic(path,result)
    finally: C.windll.kernel32.LocalFree(C.c_void_p(out.data))

def account(name):
    old=CONFIG/(name+".json")
    if old.exists():
        raw=old.read_text(encoding="utf-8")
        obj=json.loads(raw)
        secret(name,raw)
        if secret(name)!=raw: raise OSError("Проверь системное хранилище ключей")
        old.unlink()
        return obj
    raw=secret(name)
    return json.loads(raw) if raw else {}
