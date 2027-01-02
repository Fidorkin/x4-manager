;(() => {
  const panel=document.querySelector('[data-klipper-config-backup]');
  if(!panel)return;
  const card=panel.closest('.card'),locales=/*component-locales*/;
  const t=key=>(locales[document.documentElement.lang]||locales.en)[key]||locales.en[key]||key;
  const make=(tag,cls)=>{const e=document.createElement(tag);if(cls)e.className=cls;return e};
  const fields=new Map(),titles=new Map(),paths=new Map(),status=make('p','muted');
  status.setAttribute('role','status');
  function section(key,keys,button,pathKeys){
    const group=make('section'),title=make('h3');
    titles.set(key,title);group.append(title);
    for(const k of keys){
      const row=make('p'),label=make('strong'),value=make('span');
      row.append(label,document.createTextNode(' '),value);group.append(row);
      fields.set(k,{label,value});
    }
    for(const k of pathKeys){
      const row=make('p','muted');
      paths.set(k,row);group.append(row);
    }
    const actions=make('div','file-toolbar');
    actions.append(button);group.append(actions);return group;
  }
  const backup=make('button'),transfer=make('button','secondary-button');
  backup.type=transfer.type='button';
  panel.append(
    section('configTitle',['snapshots','last'],backup,['configPath']),
    make('hr'),
    section('printerTitle',['current','stored'],transfer,['printerPath']),
    status
  );
  let busy=false,loaded=false,state=null,message='',result=null;
  function size(bytes){
    if(bytes<1024)return bytes+' B';
    if(bytes<1024*1024)return (bytes/1024).toFixed(1)+' KiB';
    return (bytes/1024/1024).toFixed(2)+' MiB';
  }
  function paint(){
    card.querySelector('h2').textContent=t('title');
    for(const [key,title] of titles)title.textContent=t(key);
    for(const [key,path] of paths)path.textContent=t(key);
    for(const [key,row] of fields){
      row.label.textContent=t(key)+':';
      row.value.textContent=!state?'—':key==='last'?(state.snapshots.last||t('never')):
        state[key].count+' · '+size(state[key].bytes);
    }
    backup.textContent=t('backup');transfer.textContent=t('transfer');
    backup.disabled=transfer.disabled=busy||!state||state.printer_state!=='idle';
    if(state&&state.current.count===0)transfer.disabled=true;
    status.textContent=message?t(message):state&&state.printer_state!=='idle'?t('idleOnly'):'';
    if(result&&message==='moved'){
      status.textContent=t('moved')+' '+result.moved+' · '+t('duplicates')+' '+result.duplicates+
        ' · '+t('renamed')+' '+result.renamed+' · '+t('errors')+' '+result.errors;
    }
  }
  async function send(action,button){
    if(busy)return;
    busy=true;if(action!=='list'){message='';result=null;}paint();
    const progress=button&&typeof x4BeginOperation==='function'?x4BeginOperation(button,t('working'),t('working')):null;
    try{
      const response=await fetch('/api/components',{method:'POST',
        headers:{'X-X4-Action':'klipper-config-'+action},body:JSON.stringify(action==='list'?{}:{confirm:true})});
      if(!response.ok)throw Error('request');
      const data=await response.json();
      if(!data.snapshots||!data.current||!data.stored)throw Error('response');
      state=data;
      if(action!=='list'){message=action==='backup'?'created':'moved';result=data.result;}
      else if(message==='unavailable')message='';
    }catch(_){state=null;message='unavailable';}
    finally{progress?.finish();busy=false;paint();}
  }
  backup.onclick=()=>send('backup',backup);
  transfer.onclick=()=>send('transfer',transfer);
  const page=card.closest('.page'),body=card.querySelector('.card-body');
  function activate(){
    if(page?.classList.contains('active')&&!body.hidden){
      if(!loaded){loaded=true;send('list');}
    }else loaded=false;
  }
  new MutationObserver(paint).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
  if(page)new MutationObserver(activate).observe(page,{attributes:true,attributeFilter:['class']});
  new MutationObserver(activate).observe(body,{attributes:true,attributeFilter:['hidden']});
  // Refresh while the visible card is idle so a completed print enables the buttons.
  setInterval(()=>{if(loaded&&!busy)send('list');},15000);
  paint();activate();
})();
