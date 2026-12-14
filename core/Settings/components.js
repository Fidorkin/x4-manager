;(() => {
  const panel=document.querySelector('[data-view="settings"]');
  const box=document.createElement("details");
  box.className="x4-components";
  panel.append(box);
  const el=(tag,text)=>{const a=document.createElement(tag);a.textContent=text;return a};
  const label=(ru,en)=>document.documentElement.lang==="ru"?ru:en;
  const summary=el("summary","");
  const feedback=el("p","");
  feedback.setAttribute("role","status");
  const content=el("div","");
  box.append(summary,feedback,content);
  const title=()=>summary.textContent=label("Модули, расширения и корзина","Modules, extensions and trash");
  title();
  const hex=s=>Array.from(new TextEncoder().encode(s),x=>x.toString(16).padStart(2,"0")).join("");
  async function send(action,path="",file){
    const headers={"X-X4-Action":action};
    if(file)headers["X-X4-Module"]=hex(path);
    const res=await fetch("/api/components",{method:"POST",headers,body:file || JSON.stringify({path,confirm:true})});
    if(!res.ok)throw Error(res.status===403?label("Доступ с компьютера, с которого установлен менеджер.","Use the computer that installed Manager."):label("Действие отменено. Проверьте состояние печати, доступность Moonraker и файлы расширения.","Action cancelled. Check printer status, Moonraker and extension files."));
    return res;
  }
  async function render(){
    title();
    if(!box.open)return;
    content.replaceChildren();
    feedback.textContent="";
    try{
      const {rows}=await (await send("list")).json();
      for(const row of rows){
        const group=el("div","");
        group.append(el("strong",row.kind==="trash"?row.id:row.path));
        if(row.kind==="trash")group.append(el("small",label("До ","Until ")+new Date(row.expires*1000).toLocaleString()));
        else group.append(el("small",row.id));
        const actions=el("div","");
        group.append(actions);
        content.append(group);
        const add=(action,ru,en)=>{
          const btn=el("button",label(ru,en));
          btn.type="button";
          actions.append(btn);
          async function run(file){
            if(action!=="export" && !confirm(btn.textContent+" — "+(row.kind==="trash"?row.id:row.path)+(file?" · "+file.name:"")+"?"))return;
            btn.disabled=true;
            try{
              const response=await send(action,row.path,file);
              if(action==="export"){
                const a=el("a","");
                a.download=row.id+".zip";
                a.href=URL.createObjectURL(await response.blob());
                a.click();
                setTimeout(()=>URL.revokeObjectURL(a.href),1000);
              }else location.reload();
            }catch(err){feedback.textContent=err.message}
            finally{btn.disabled=false}
          }
          btn.onclick=()=>{
            if(action!=="install")return run();
            const file=el("input","");
            file.type="file";
            file.accept=".zip";
            file.onchange=()=>{if(file.files[0])run(file.files[0])};
            file.click();
          };
        };
        if(row.kind==="trash"){add("restore","Восстановить","Restore");continue}
        if(row.disabled)add("enable","Включить","Enable");
        else add("disable","Отключить","Disable");
        if(row.kind==="module"){add("install","Импорт ZIP как копии","Import ZIP as copy");continue}
        add("export","Экспорт ZIP","Export ZIP");
        if(rows.filter(x=>x.id===row.id).length>1)add("detach","Сделать независимой копией","Make independent");
        add("trash","В корзину","Move to trash");
        add("purge","Удалить навсегда","Delete permanently");
      }
    }catch(err){feedback.textContent=err.message}
  }
  box.ontoggle=render;
  new MutationObserver(render).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
})();
