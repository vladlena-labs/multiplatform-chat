'use strict';
const international=(()=>{
  const view=location.pathname==='/desktop'?'desktop':'obs';
  const records=new WeakMap(),active=new Set(),recentNames=new Set();
  const flags={ru:'🇷🇺',ja:'🇯🇵',en:'EN',ko:'🇰🇷','zh-hans':'简中','zh-cn':'简中','zh-hant':'繁中','zh-tw':'繁中'};
  let cfg,menu,revision=0;
  async function post(url,body){
    const res=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const result=await res.json();if(!res.ok)throw Error(result.error||'Ошибка подключения');return result;
  }
  async function reload(){
    const id=++revision;
    const c=await (await fetch('/preferences',{cache:'no-store'})).json();
    if(id!==revision)return;
    cfg=c;
    for(const node of active){
      if(!node.isConnected){active.delete(node);continue}
      update(records.get(node));
    }
  }
  function status(s){
    if(view==='obs')return;
    const el=document.querySelector('#state');if(!el)return;
    el.hidden=false;el.textContent=s;
    setTimeout(()=>{if(el.textContent===s)el.hidden=true},5500);
  }
  async function copy(s){
    if(!s)return;
    try{await navigator.clipboard.writeText(s)}catch{
      const t=document.createElement('textarea');t.value=s;document.body.append(t);t.select();document.execCommand('copy');t.remove();
    }
  }
  function lang(code){return flags[(code||'').toLowerCase()]||String(code||'?').toUpperCase()}
  async function update(r,action='auto'){
    if(!cfg)return;
    const ticket=++r.ticket, p=cfg[view];
    r.original.hidden=false;r.line.hidden=true;r.result=null;
    if(action==='auto'&&(!cfg.enabled||p.mode==='original'))return;
    try{
      const result=await post('/translate',{...r.data,view,action,names:[...recentNames].filter(n=>r.data.text.includes(n)).slice(-32)});
      if(r.ticket!==ticket)return;
      r.result=result;
      if(!result.text)return;
      r.line.replaceChildren();
      if(p.label)r.line.append(document.createTextNode(lang(result.source)+' → '+lang(result.target)+'  '));
      r.line.append(document.createTextNode(result.text));
      const tag=document.createElement('a');tag.target='_blank';tag.rel='noopener';
      if(result.provider==='google'){tag.href='https://translate.google.com/';const img=document.createElement('img');img.src='/google-badge.png';img.alt='Powered by Google Translate';img.style.maxHeight='17px';tag.append(img)}
      else{const providers={azure:['https://aka.ms/MicrosoftTranslatorAttribution','Microsoft Translator'],mymemory:['https://mymemory.translated.net/','MyMemory'],deepl:['https://www.deepl.com/','DeepL'],libre:['https://libretranslate.com/','LibreTranslate']};const info=providers[result.provider];if(info){tag.href=info[0];tag.textContent=' · '+info[1];tag.style.fontSize='.7em'}}
      r.line.append(tag);
      Object.assign(r.line.style,{fontSize:p.size+'px',color:p.color,opacity:p.opacity/100,marginTop:p.gap+'px'});
      r.line.hidden=false;r.original.hidden=p.mode==='only';
      window.dispatchEvent(new Event('resize'));
      if(typeof window.fitChat==='function')window.fitChat();
    }catch(e){if(r.ticket===ticket && (action!=='auto'||active.has(r.node)))status(e.message)}
  }
  function close(){if(menu){menu.remove();menu=null}}
  function open(e,r){
    if(view!=='desktop')return;
    e.preventDefault();close();menu=document.createElement('div');menu.id='contextMenu';
    const user=r.data.user?r.data.platform+':'+r.data.user:r.data.login;
    const options=[
      ['Перевести сообщение',()=>update(r,'manual')],
      ['Повторить перевод',()=>update(r,'retry')],
      ['Показать оригинал',()=>{r.original.hidden=false}],
      ['Скопировать оригинал',()=>copy(r.data.text)],
      ['Скопировать перевод',()=>copy(r.result.text),!r.result?.text],
      ['Не переводить этого пользователя',()=>post('/exclude',{field:'blocked',value:user}),!user],
      ['Не переводить этот язык',()=>post('/exclude',{field:'skip',value:r.result.source}),!r.result?.source],
    ];
    for(const [label,action,disabled] of options){
      const b=document.createElement('button');b.textContent=label;b.disabled=!!disabled;b.onclick=async()=>{close();try{await action()}catch(e){status(e.message)}};menu.append(b);
    }
    document.body.append(menu);menu.style.left=Math.max(0,Math.min(e.clientX,innerWidth-menu.offsetWidth))+'px';menu.style.top=Math.max(0,Math.min(e.clientY,innerHeight-menu.offsetHeight))+'px';
  }
  document.addEventListener('pointerdown',e=>{if(menu&&!menu.contains(e.target))close()});
  document.addEventListener('keydown',e=>{if(e.key==='Escape')close()});
  function attach(node,card,original,data){
    for(const name of [data.name,data.login])if(name){recentNames.add(name);if(recentNames.size>256)recentNames.delete(recentNames.values().next().value)}
    for(const old of active)if(!old.isConnected)active.delete(old);
    const line=document.createElement('span');line.className='translation';line.hidden=true;card.append(line);
    const r={node,original,line,data,ticket:0};records.set(node,r);active.add(node);
    node.addEventListener('contextmenu',e=>open(e,r));if(cfg)update(r);else ready.then(()=>{if(!r.ticket)update(r)});
  }
  const ready=reload().catch(()=>status('Не удалось загрузить настройки перевода'));
  return {attach,reload:()=>reload().catch(()=>status('Настройки временно недоступны'))};
})();
