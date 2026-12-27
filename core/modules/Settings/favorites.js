;(() => {
  const labels=/*favorite-labels*/null;
  const editor=document.getElementById("card-order-list");
  const home=document.querySelector('.page[data-view="home"] .card-grid');
  const cards=new Map();
  for(const card of document.querySelectorAll("article.card[data-order-id]")){
    const view=card.closest(".page")?.dataset.view;
    if(!view||view==="settings"||view==="home")continue;
    card.dataset.originView=view;
    cards.set(card.dataset.orderId,card);
  }
  const prefix="x4-manager-favorite-";
  const session=new Map();
  function saved(id){
    if(session.has(id))return session.get(id);
    try{return localStorage.getItem(prefix+id)==="true"}catch{return false}
  }
  function change(id){
    const value=!saved(id);
    try{localStorage.setItem(prefix+id,String(value));session.delete(id)}
    catch{session.set(id,value)}
    render();
  }
  function star(id,existing){
    const button=existing||document.createElement("button");
    const on=saved(id),t=labels[document.documentElement.lang]||labels.en;
    button.type="button";button.className="x4-star";
    button.textContent=on?"★":"☆";
    button.title=on?t.unfavorite:t.favorite;
    button.setAttribute("aria-label",button.title);
    button.setAttribute("aria-pressed",String(on));
    button.onclick=()=>change(id);
    return button;
  }
  let showHome=location.hash===""||location.hash==="#home";
  function place(){
    const affected=new Set();
    for(const [id,card] of cards){
      const origin=card.dataset.originView;
      const current=card.closest(".page")?.dataset.view;
      const wanted=showHome&&saved(id)&&!card.hidden?"home":origin;
      const header=card.querySelector(".card-header");
      let button=header.querySelector(".x4-star");
      if(wanted==="home"){
        button=star(id,button);
        if(!button.parentNode)header.insertBefore(button,header.querySelector(".card-version")||header.querySelector(".card-collapse"));
      }else if(button)button.remove();
      if(current===wanted)continue;
      const target=wanted==="home"?home:document.querySelector('.page[data-view="'+origin+'"] .card-grid');
      if(!target)continue;
      target.append(card);affected.add(current);affected.add(wanted);
    }
    for(const view of affected)if(view)window.X4ArrangeCards?.(view);
  }
  function render(){
    place();
    for(const row of editor.querySelectorAll(".order-item[data-order-id]")){
      const id=row.dataset.orderId;
      if(!cards.has(id))continue;
      const existing=row.querySelector(".x4-star"),button=star(id,existing);
      if(!existing)row.querySelector(".order-controls").prepend(button);
    }
  }
  window.X4Favorites={sync(value){showHome=Boolean(value);render()}};
  const changes=new MutationObserver(render);
  changes.observe(editor,{childList:true,subtree:false});
  changes.observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  for(const card of cards.values())changes.observe(card,{attributes:true,attributeFilter:["hidden"]});
  window.addEventListener("storage",render);
  render();
})();
