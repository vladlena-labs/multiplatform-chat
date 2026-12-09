"""Small bounded translation service shared by all local views."""
import collections
import concurrent.futures
import copy
import datetime
import html
import json
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from Storage import CONFIG, atomic, secret

PROFILE=dict(mode="both",target="ru",label=True,size=16,color="#445345",opacity=100,gap=5)
DEFAULT=dict(enabled=False,provider="mymemory",region="",source="auto",skip="",email="",libreUrl="http://127.0.0.1:5000",bots=True,
             commands=True,highlights=True,rewards=False,blocked="",botNames="Nightbot StreamElements Streamlabs Fossabot Moobot WizeBot",
             emoteNames="Kappa LUL PogChamp KEKW monkaS PogU pepeLaugh Sadge catJAM widepeepoHappy",
             guest="",desktop=dict(PROFILE),obs=dict(PROFILE,mode="original"))
LANG=re.compile(r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,2}$")
CODES="ru en ja zh-Hans zh-Hant ko uk de fr es pt it pl ar tr vi th nl id fil he hi el fi sv no da cs hu ro bg".split()
ALIASES={"zh-cn":"zh-hans","zh-tw":"zh-hant","iw":"he"}
def norm(code): return ALIASES.get(code.lower(),code.lower())
def excluded(code,skip):
    language=norm(code);return language in skip or language.split("-")[0] in skip
def words(s): return set(re.split(r"[,;\s]+",s.lower()))-{""}
def validate(raw):
    result=copy.deepcopy(DEFAULT)
    for k,default in DEFAULT.items():
        v=raw.get(k,default)
        if isinstance(default,bool): result[k]=v is True
        elif k in ("desktop","obs"):
            if not isinstance(v,dict): raise ValueError("Проверь режим отображения")
            profile=result[k]
            for f in profile:
                if f in v: profile[f]=v[f]
            if (profile["mode"] not in ("original","both","only") or not LANG.fullmatch(profile["target"])
                or not re.fullmatch(r"#[\da-fA-F]{6}",profile["color"])): raise ValueError("Проверь язык, режим и цвет")
            for f,lo,hi in [("size",10,40),("opacity",10,100),("gap",0,30)]:
                profile[f]=min(hi,max(lo,int(profile[f])))
            profile["label"]=bool(profile["label"])
        else: result[k]=str(v).strip()[:8192]
    if result["provider"] not in ("azure","google","mymemory","deepl","libre"): raise ValueError("Неизвестный сервис")
    if result["source"]!="auto" and not LANG.fullmatch(result["source"]): raise ValueError("Проверь исходный язык")
    if not re.fullmatch(r"[a-z0-9-]{0,40}",result["region"]): raise ValueError("Проверь регион Azure")
    if not re.fullmatch(r"[a-zA-Z0-9_]{0,25}",result["guest"]): raise ValueError("Проверь имя гостевого канала")
    if result["email"] and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",result["email"]): raise ValueError("Проверь email MyMemory")
    url=urllib.parse.urlsplit(result["libreUrl"])
    if result["provider"]=="libre" and (not url.hostname or url.username or url.password or url.query or url.fragment or not (url.scheme=="https" or url.scheme=="http" and url.hostname in ("localhost","127.0.0.1","::1"))): raise ValueError("Укажи HTTPS URL LibreTranslate или локальный HTTP сервер")
    return result

def load():
    try: return validate(json.loads((CONFIG/"international.json").read_text(encoding="utf-8")))
    except (OSError,ValueError,TypeError): return copy.deepcopy(DEFAULT)

# Preserve these ranges byte-for-byte; send only intervening linguistic segments.
TOKEN=re.compile(r"(?:https?://|www\.)[^\s<>]+|(?:[\w-]+\.)+[a-zA-Z]{2,}(?:/[^\s<>]*)?|[@#][\w.-]+|(?<!\S)[!/]\w+|:[\w+-]+:|[0-9#*]\ufe0f?\u20e3|[\U0001f000-\U0001faff\u200d\u2600-\u27bf\ufe0e\ufe0f\U000e0020-\U000e007f]+",re.I)
def split_text(text,spans,names):
    ranges=[m.span() for m in TOKEN.finditer(text)]
    ranges.extend((i,i+1) for i,c in enumerate(text) if unicodedata.category(c) in ("So","Sk"))
    ranges.extend((m.start(),m.end()) for m in re.finditer(r"[^\s]+",text) if m.group().strip('.,!?()') in names)
    ranges.extend((s['start'],s['end']+1) for s in spans if isinstance(s,dict) and isinstance(s.get('start'),int) and isinstance(s.get('end'),int) and 0<=s['start']<=s['end']<len(text))
    parts=[]
    def add(s,mutable):
        if not s:return
        if not mutable or not any(c.isalpha() for c in s):parts.append((False,s));return
        m=re.fullmatch(r"(\s*)(.*?)(\s*)",s,re.S)
        for flag,chunk in zip((False,True,False),m.groups()):
            if chunk:parts.append((flag,chunk))
    end=0
    for a,b in sorted(ranges):
        if b<=end: continue
        if a>end:add(text[end:a],True)
        add(text[max(end,a):b],False); end=b
    add(text[end:],True)
    return parts

def guess(s):
    letters=''.join(c for c in s if c.isalpha())
    if not letters:return ""
    if re.fullmatch(r"[А-Яа-яЁё]+",letters):return "ru"
    if re.search(r"[가-힣]",letters) and not re.search(r"[A-Za-zА-Яа-я]",letters):return "ko"
    if re.search(r"[ぁ-ヿ]",letters) and not re.search(r"[A-Za-zА-Яа-я]",letters):return "ja"
    return ""

def wire(url,headers,body=None):
    req=urllib.request.Request(url,headers=headers,data=json.dumps(body).encode() if body is not None else None)
    with urllib.request.urlopen(req,timeout=5) as r: return json.load(r)

def code(service,lang):
    return {"zh-hans":"zh-CN","zh-hant":"zh-TW"}.get(norm(lang),lang) if service=="google" else {"zh-hans":"zh-Hans","zh-hant":"zh-Hant"}.get(norm(lang),lang)

class Cloud:
    def __init__(self,svc,key,region):
        self.azure=svc=="azure"
        self.headers={"Content-Type":"application/json"}
        if self.azure:
            self.base="https://api.cognitive.microsofttranslator.com/"
            self.headers["Ocp-Apim-Subscription-Key"]=key
            if region:self.headers["Ocp-Apim-Subscription-Region"]=region
        else:
            self.base="https://translation.googleapis.com/language/translate/v2"
            self.headers["X-Goog-Api-Key"]=key
    def detect(self,text):
        if self.azure:return wire(self.base+"detect?api-version=3.0",self.headers,[{"Text":text}])[0]["language"]
        return wire(self.base+"/detect",self.headers,{"q":text})["data"]["detections"][0][0]["language"]
    def translate(self,texts,target,source):
        if self.azure:
            params={"api-version":"3.0","to":target}
            if source:params["from"]=source
            rows=wire(self.base+"translate?"+urllib.parse.urlencode(params),self.headers,[{"Text":t} for t in texts])
            return [r["translations"][0]["text"] for r in rows], next((r["detectedLanguage"]["language"] for r in rows if "detectedLanguage" in r),source)
        body=dict(q=texts,target=target,format="text")
        if source:body["source"]=source
        rows=wire(self.base,self.headers,body)["data"]["translations"]
        return [html.unescape(r["translatedText"]) for r in rows],next((r["detectedSourceLanguage"] for r in rows if "detectedSourceLanguage" in r),source)

class QuotaError(ValueError): pass

def local_language(text):
    # Script hints avoid extra cloud requests. Optional langdetect covers other languages.
    if re.search(r"[ぁ-ヿ]",text):return "ja"
    if re.search(r"[가-힣]",text):return "ko"
    if re.search(r"[一-鿿]",text):
        return "zh-TW" if re.search(r"[謝體國學會說這個們來時還對開關歡愛龍語見聽話讓麼點無萬與為後發經過實臺灣電廣]",text) else "zh-CN"
    try:
        from langdetect import detect, DetectorFactory
        DetectorFactory.seed=0
        return detect(text)
    except Exception:
        # Short Latin chat messages are most often English; manual source overrides.
        for pattern,lang in [(r"[іїєґІЇЄҐ]","uk"),(r"[А-Яа-яЁё]","ru"),(r"[؀-ۿ]","ar"),(r"[א-ת]","he"),(r"[ऀ-ॿ]","hi"),(r"[ก-๛]","th"),(r"[Α-ω]","el"),(r"[A-Za-z]","en")]:
            if re.search(pattern,text):return lang
    raise ValueError("Не удалось определить язык. Укажи исходный язык вручную.")

def chunks_utf8(text,limit=500):
    while text:
        end=0; size=0
        for ch in text:
            n=len(ch.encode("utf-8"))
            if size+n>limit:break
            size+=n;end+=1
        if end<len(text):
            space=text.rfind(" ",0,end)
            if space>end//2:end=space+1
        yield text[:end];text=text[end:]

def memory_code(lang):
    return {"zh-hans":"zh-CN","zh-hant":"zh-TW","fil":"tl"}.get(norm(lang),lang)

class MyMemory:
    def __init__(self,email,request,reserve):self.email=email;self.request=request;self.reserve=reserve
    def detect(self,text):return local_language(text)
    def translate(self,texts,target,source):
        src=source or self.detect(" ".join(texts));out=[]
        for text in texts:
            if norm(src)==norm(target):out.append(text);continue
            translated=[]
            for part in chunks_utf8(text):
                self.reserve(len(part),bool(self.email))
                params={"q":part,"langpair":memory_code(src)+"|"+memory_code(target)}
                if self.email:params["de"]=self.email
                row=self.request(wire,"https://api.mymemory.translated.net/get?"+urllib.parse.urlencode(params),{},None)
                status=str(row.get("responseStatus",""));details=str(row.get("responseDetails",""))
                translated_text=row.get("responseData",{}).get("translatedText","")
                if status in ("429","403") or "quota" in details.lower() or "limit" in details.lower() or "MYMEMORY WARNING:" in translated_text.upper():raise QuotaError("Лимит MyMemory исчерпан. Попробуй позже.")
                if status!="200":raise ValueError("MyMemory не смог перевести: проверь языковую пару.")
                if not isinstance(translated_text,str) or not translated_text:raise ValueError("MyMemory вернул пустой перевод")
                translated.append(html.unescape(translated_text))
            out.append("".join(translated))
        return out,src

class DeepL:
    def __init__(self,key):
        self.base="https://api-free.deepl.com/v2" if key.endswith(":fx") else "https://api.deepl.com/v2"
        self.headers={"Authorization":"DeepL-Auth-Key "+key,"Content-Type":"application/json"}
    def detect(self,text):return local_language(text)
    def translate(self,texts,target,source):
        dest={"en":"EN-US","pt":"PT-BR","zh-hans":"ZH-HANS","zh-hant":"ZH-HANT","zh":"ZH-HANS"}.get(norm(target),target.upper())
        body=dict(text=texts,target_lang=dest)
        if source:body["source_lang"]={"zh-hans":"ZH","zh-hant":"ZH","en-us":"EN","en-gb":"EN","pt-br":"PT","pt-pt":"PT"}.get(norm(source),source.upper())
        rows=wire(self.base+"/translate",self.headers,body)["translations"]
        return [r["text"] for r in rows],rows[0].get("detected_source_language",source).lower()
    def usage(self):return wire(self.base+"/usage",self.headers)

class Libre:
    def __init__(self,url,key):self.base=url.rstrip("/");self.key=key
    def detect(self,text):
        body={"q":text}
        if self.key:body["api_key"]=self.key
        return wire(self.base+"/detect",{"Content-Type":"application/json"},body)[0]["language"]
    def translate(self,texts,target,source):
        body={"q":texts,"source":source or "auto","target":target,"format":"text"}
        if self.key:body["api_key"]=self.key
        row=wire(self.base+"/translate",{"Content-Type":"application/json"},body)
        out=row["translatedText"];det=row.get("detectedLanguage",{})
        if isinstance(det,list):det=det[0] if det else {}
        return ([out] if isinstance(out,str) else out),det.get("language",source)

class Engine:
    def __init__(self):
        self.settings=load(); self.pool=concurrent.futures.ThreadPoolExecutor(2)
        self.lock=threading.RLock(); self.pending={}; self.cache=collections.OrderedDict()
        self.users=collections.OrderedDict(); self.keys={}; self.last=0; self.until=0
        self.quota_lock=threading.RLock()
        self.status="Готов к переводу" if self.settings["enabled"] else "Автоперевод выключен"; self.generation=0
    def configure(self,raw,key=""):
        cfg=validate(raw)
        with self.lock:
            if key:
                if len(key)>1024 or not key.isascii() or not key.isprintable():raise ValueError("Проверь ключ")
                secret(cfg["provider"],key);self.keys[cfg["provider"]]=key
            atomic(CONFIG/"international.json",json.dumps(cfg,ensure_ascii=False).encode())
            self.settings=cfg;self.generation+=1;self.until=0;self.cache.clear()
            self.status="Готов к переводу" if cfg["enabled"] else "Автоперевод выключен"
    def memory_usage(self):
        day=datetime.datetime.now(datetime.timezone.utc).date().isoformat()
        try:row=json.loads((CONFIG/"mymemory-usage.json").read_text())
        except FileNotFoundError:row={}
        return (int(row.get("used",0)) if row.get("day")==day else 0),day
    def reserve_memory(self,count,email):
        with self.quota_lock:
            used,day=self.memory_usage();limit=50000 if email else 5000
            if used+count>limit:raise QuotaError("Локальный дневной лимит MyMemory исчерпан")
            atomic(CONFIG/"mymemory-usage.json",json.dumps({"day":day,"used":used+count}).encode())
    def provider(self,svc,cfg):
        if svc=="mymemory":return MyMemory(cfg["email"],self.paced,self.reserve_memory)
        with self.lock:
            if svc not in self.keys:self.keys[svc]=secret(svc)
            token=self.keys[svc]
        if svc=="libre":return Libre(cfg["libreUrl"],token)
        if not token:raise ValueError("Добавь API-ключ в настройках переводчика")
        if svc=="deepl":return DeepL(token)
        return Cloud(svc,token,cfg["region"])
    def paced(self,call,*args):
        with self.lock:
            if time.monotonic()<self.until: raise ValueError(self.status)
            at=max(self.last+.65,time.monotonic());self.last=at
        time.sleep(max(0,at-time.monotonic()))
        return call(*args)
    def submit(self,d):
        cfg=self.settings; manual=d.get("action") in ("manual","retry","test","reply")
        view=d.get("view","desktop")
        if view not in ("obs","desktop"):raise ValueError("Неизвестное окно")
        target=d.get("target") if d.get("action") in ("reply","test") else cfg[view]["target"]
        if not target:target=cfg[view]["target"]
        if not LANG.fullmatch(target):raise ValueError("Проверь код языка")
        text=d.get("text","")
        if not isinstance(text,str) or len(text)>2000:raise ValueError("Максимум 2000 символов")
        user=str(d.get("user","")).lower();login=str(d.get("login","")).lower()
        if not manual and (not cfg["enabled"] or cfg[view]["mode"]=="original" or d.get("system")
          or (d.get("reward") and not cfg["rewards"]) or (d.get("highlight") and not cfg["highlights"])
          or (str(d.get("platform",""))+":"+user) in words(cfg["blocked"]) or user in words(cfg["blocked"]) or login in words(cfg["blocked"])
          or (cfg["bots"] and login in words(cfg["botNames"]))
          or (cfg["commands"] and text.lstrip().startswith(("!","/")))):return {}
        if d.get("system"):return {}
        names=set(cfg["emoteNames"].split())|set(d.get("names",[])[:32])
        parts=split_text(text,d.get("emotes",[])[:300],names)
        # Keep Russian portions of mixed-script messages local when translating into Russian.
        # A foreign greeting followed by Russian must not be discarded as "same language".
        if norm(target)=="ru":
            mixed=[]
            for use,s in parts:
                if use and re.search(r"[А-Яа-яЁё]",s) and re.search(r"[A-Za-zぁ-ヿ一-鿿가-힣]",s):
                    for chunk in re.split(r"([А-Яа-яЁё]+(?:[ \t]+[А-Яа-яЁё]+)*)",s):
                        if not chunk:continue
                        if guess(chunk)=="ru" or not any(c.isalpha() for c in chunk):mixed.append((False,chunk))
                        else:
                            left,body,right=re.fullmatch(r"(\s*)(.*?)(\s*)",chunk,re.S).groups()
                            mixed.extend((flag,value) for flag,value in [(False,left),(True,body),(False,right)] if value)
                else:mixed.append((use,s))
            parts=mixed
        texts=[s for use,s in parts if use]
        if not texts:return {}
        if len(texts)>100:raise ValueError("Слишком много фрагментов в сообщении")
        source="ru" if d.get("action")=="reply" else cfg["source"]
        hinted=guess(" ".join(texts)) if source=="auto" else source
        skip=words(cfg["skip"]) if not manual else set()
        skip={norm(x) for x in skip}|{norm(target)}
        if hinted and excluded(hinted,skip):return {"source":hinted,"same":True}
        svc=cfg["provider"];generation=self.generation
        key=(generation,svc,tuple(texts),target,source,tuple(sorted(skip)))
        with self.lock:
            now=time.monotonic()
            if key in self.cache and self.cache[key][0]>now and d.get("action")!="retry":
                result=self.cache[key][1]
                fut=None
            else:
                fut=self.pending.get(key)
                if fut is None:
                    if now<self.until:raise ValueError(self.status)
                    if len(self.pending)>=24:raise ValueError("Очередь заполнена")
                    if user and not manual:
                        times=[t for t in self.users.get(user,[]) if t>now-10]
                        if len(times)>=6:return {}
                        self.users[user]=times+[now];self.users.move_to_end(user)
                        if len(self.users)>512:self.users.popitem(last=False)
                    fut=self.pool.submit(self.work,svc,copy.deepcopy(cfg),texts,target,source,skip,generation)
                    self.pending[key]=fut
                    def done(f):
                        with self.lock:
                            self.pending.pop(key,None)
                            if not f.exception() and generation==self.generation:
                                self.cache[key]=(time.monotonic()+300,f.result())
                                if len(self.cache)>512:self.cache.popitem(last=False)
                    fut.add_done_callback(done)
        if fut is not None:result=fut.result(timeout=45)
        converted,detected=result
        if not converted:return {"source":detected,"same":True}
        it=iter(converted)
        return dict(text="".join(next(it) if change else s for change,s in parts),source=detected,target=target,provider=svc)
    def work(self,svc,cfg,texts,target,source,skip,generation):
        with self.lock:
            if generation!=self.generation:raise ValueError("Настройки изменились")
        try:cloud=self.provider(svc,cfg)
        except (ValueError,OSError) as ex:
            self.status=str(ex);raise
        for attempt in range(2):
            try:
                src=None if source=="auto" else code(svc,source)
                if src is None and (svc=="mymemory" or len(skip)>1 and svc!="deepl"):
                    src=self.paced(cloud.detect," ".join(texts))
                    if excluded(src,skip):return [],src
                if svc=="mymemory":out,detected=cloud.translate(texts,target,src)
                else:out,detected=self.paced(cloud.translate,texts,code(svc,target),src)
                if len(out)!=len(texts): raise ValueError("Неполный ответ переводчика")
                self.status="Переводчик подключён"
                if norm(detected or "")==norm(target) and any(a.strip()!=b.strip() for a,b in zip(texts,out)):
                    return out,detected
                return ([] if excluded(detected or "",skip) else out),detected or "und"
            except urllib.error.HTTPError as ex:
                if ex.code>=500 and attempt==0:time.sleep(.8);continue
                try: info=json.loads(ex.read(8192)).get("error",{})
                except (ValueError,OSError): info={}
                quota=ex.code in (429,456) or "quota" in str(info).lower() or str(info.get("code","") if isinstance(info,dict) else "").startswith("403001")
                message="Лимит сервиса. Попробуем позже." if quota else ("Проверь API-ключ, регион и доступ к API." if ex.code in (400,401,403) else "Сбой сервиса перевода.")
                retry=ex.headers.get("Retry-After","") if ex.headers else ""
                seconds=min(3600,max(10,int(retry))) if retry.isdigit() else (60 if quota else 20)
            except QuotaError as ex:
                message=str(ex);seconds=60
            except (OSError,TimeoutError):
                if attempt==0:time.sleep(.8);continue
                message="Нет связи с переводчиком. Повторим после паузы.";seconds=15
            with self.lock:self.until=time.monotonic()+seconds;self.status=message
            raise ValueError(message)
