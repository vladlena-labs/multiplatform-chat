'use strict';
const form=document.querySelector('form'), $=id=>document.getElementById(id);
const bools={bots:'Пропускать сообщения ботов',commands:'Пропускать команды',highlights:'Переводить выделенные сообщения',rewards:'Переводить текст зрителя при выкупе награды'};
const views={desktop:'Мой экран / поверх игры',obs:'Источник OBS'};
for(const [k,v] of Object.entries(bools))$('flags').insertAdjacentHTML('beforeend','<label><input type="checkbox" name="'+k+'"> '+v+'</label>');
for(const [k,title] of Object.entries(views)){
  const field=document.createElement('fieldset');
  field.innerHTML='<legend>'+title+'</legend><label>Показывать <select name="'+k+'-mode"><option value="original">Только оригинал</option><option value="both">Оригинал и перевод</option><option value="only">Только перевод</option></select></label>';
  for(const [name,label,type,extra] of [['target','Целевой язык','text','list="langs" required'],['label','Показывать исходный язык','checkbox',''],['size','Размер перевода, px','number','min="10" max="40"'],['color','Цвет','color',''],['opacity','Непрозрачность, %','number','min="10" max="100"'],['gap','Отступ, px','number','min="0" max="30"']])
    field.insertAdjacentHTML('beforeend','<label>'+label+' <input name="'+k+'-'+name+'" type="'+type+'" '+extra+'></label>');
  $('profiles').append(field);
}
function options(codes){
 const dl=$('langs');dl.replaceChildren();
 let names;try{names=new Intl.DisplayNames(['ru'],{type:'language'})}catch{}
 for(const c of codes){const o=document.createElement('option');o.value=c;try{o.label=names.of(c)}catch{}dl.append(o)}
}
options('ru en ja zh-Hans zh-Hant ko uk de fr es pt it pl ar tr vi th nl id'.split(' '));
function attribution(){
 const provider=form.elements.provider.value, google=provider==='google';
 $('keyRow').hidden=provider==='mymemory';$('regionRow').hidden=$('regionHint').hidden=provider!=='azure';
 $('memoryRow').hidden=provider!=='mymemory';$('deepRow').hidden=provider!=='deepl';$('libreRow').hidden=provider!=='libre';
 $('key').placeholder=provider==='libre'?'Необязательный ключ':'Пусто — оставить сохранённый';
 $('test').textContent=google?'Тест · Translate with Google':'Тестовое сообщение';
 $('reply').textContent=google?'Ответ · Translate with Google':'Перевести ответ с русского';
}
form.elements.provider.addEventListener('change',()=>{$('key').value='';attribution();$('saved').textContent='Сохрани настройки перед тестом';});
let ready=false;
async function request(path,data){
 const r=await fetch(path,data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{cache:'no-store'});
 const out=await r.json();if(!r.ok)throw Error(out.error||'Ошибка подключения');return out;
}
async function init(){
 const c=await request('/preferences');
 for(const el of form.elements){if(!el.name)continue;const [k,v]=el.name.split('-');const value=v?c[k][v]:c[k];if(el.type==='checkbox')el.checked=value;else el.value=value}
 ready=true;attribution();
}
form.onsubmit=async e=>{
 e.preventDefault();if(!ready)return;const patch={};
 for(const el of form.elements){if(!el.name)continue;const [k,v]=el.name.split('-');const val=el.type==='checkbox'?el.checked:el.value;
 if(v){patch[k]=patch[k]||{};patch[k][v]=val}else patch[k]=val}
 try{await request('/save',{patch,key:patch.provider==='mymemory'?'':$('key').value.trim()});$('key').value='';$('saved').textContent='Сохранено'}catch(e){$('saved').textContent=e.message}
};
$('languages').onclick=async()=>{try{options(await request('/languages'));$('saved').textContent='Список языков обновлён'}catch(e){$('saved').textContent=e.message}};
let translated='';
async function translate(action){
 $('googleBadge').hidden=true;$('result').textContent='Перевожу…';$('copy').disabled=true;
 try{const r=await request('/translate',{text:$('sample').value,target:$('to').value,action,view:'desktop'});
 if(r.provider==='google'){$('googleBadge').firstElementChild.src='/google-badge.png';$('googleBadge').hidden=false}translated=r.text||(r.same?$('sample').value:'');$('result').textContent=translated+(r.provider==='google'?' · Google Translate':r.provider==='azure'?' · Microsoft Translator':r.provider==='mymemory'?' · MyMemory':r.provider==='deepl'?' · DeepL':r.provider==='libre'?' · LibreTranslate':'');$('copy').disabled=!translated}
 catch(e){$('result').textContent=e.message}
}
$('test').onclick=()=>translate('test');$('reply').onclick=()=>translate('reply');
$('copy').onclick=async()=>{try{await navigator.clipboard.writeText(translated);$('saved').textContent='Перевод скопирован'}catch{$('result').textContent=translated;const range=document.createRange();range.selectNodeContents($('result'));const s=getSelection();s.removeAllRanges();s.addRange(range)}};
async function status(){try{const r=await request('/status');$('status').textContent=r.status+' · в очереди '+r.pending+(r.usage?' · MyMemory: '+r.usage.used+' / '+r.usage.limit+' символов сегодня (локальный счётчик)':'')}catch{$('status').textContent='Нет связи с MultiChat'}}
init().catch(e=>$('saved').textContent=e.message);status();setInterval(()=>{if(!document.hidden)status()},6000);

$('suite').onclick=async()=>{
 const b=$('suite');b.disabled=true;$('copy').disabled=true;$('result').textContent='';translated='';
 const samples=['Привет, друзья!','gg wp, that was close!','今日も配信ありがとう！','谢谢你的直播！','謝謝你的直播！','오늘 방송도 고마워요!','Привет gg wp @Sakura KEKW 🌐 https://example.com'];
 for(const text of samples){
   try{
     const r=await request('/translate',{action:'test',target:'ru',text,view:'desktop'});
     if(r.provider==='google'){$('googleBadge').firstElementChild.src='/google-badge.png';$('googleBadge').hidden=false}
     $('result').append(document.createTextNode(text+'\n'+(r.same?'Уже на русском':(r.text||'Пропущено'))+'\n\n'));
   }catch(e){$('result').append(document.createTextNode(e.message));break}
 }
 b.disabled=false;
};

$('usage').onclick=async()=>{try{const r=await request('/usage');$('saved').textContent='DeepL: '+r.character_count+' / '+r.character_limit+' символов (сохрани настройки перед проверкой)'}catch(e){$('saved').textContent=e.message}};
