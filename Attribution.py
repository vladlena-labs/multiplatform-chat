"""Cache the original official Google attribution graphic when Google is selected."""
import io
import threading
import time
import urllib.request
import zipfile
from Storage import CONFIG,atomic
lock=threading.Lock()
retry=0
def badge():
    global retry
    path=CONFIG/"google-translate-attribution.png"
    with lock:
        if path.exists():return path.read_bytes()
        if time.monotonic()<retry:return b""
        retry=time.monotonic()+300
        try:
            url="https://docs.cloud.google.com/static/translate/images/google-translate-attribution.zip"
            with urllib.request.urlopen(url,timeout=4) as r:data=r.read(3_000_001)
            if len(data)>3_000_000:return b""
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                options=[i for i in z.infolist() if i.filename.lower().endswith(".png") and not any(s.startswith((".","__")) for s in i.filename.split("/")) and i.file_size<500000]
                def rank(i):
                    n=i.filename.lower();return ("color" not in n,"white" in n,"2x" in n,i.file_size)
                candidate=z.read(min(options,key=rank))
            if candidate.startswith(b"\x89PNG\r\n\x1a\n"):atomic(path,candidate);return candidate
        except (ValueError,OSError,zipfile.BadZipFile):pass
    return b""
