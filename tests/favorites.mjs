import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
import assert from "node:assert/strict";
const source=readFileSync(process.argv[2],"utf8");
const id="system-klipper", store=new Map([["x4-manager-collapsed-"+id,"true"]]);
const start=source.indexOf(";(() => {\n  const labels=");
assert.ok(start>0);
const script=source.slice(start,source.indexOf("\n})();",start)+6);
const valid=runInNewContext(source.match(/const valid=(\/\^\(x4-language.*?\$\/);/)[1]);
assert.ok(valid.test("x4-manager-favorite-"+id));
assert.ok(!valid.test("x4-manager-favorite-../invalid"));
const orderContext={pinnedOrderIds:{},getPreference:()=>JSON.stringify(["second","gone","second"])};
runInNewContext(source.slice(source.indexOf("function savedOrder("),source.indexOf("function moduleIds(")),orderContext);
const order=orderContext.readOrder;
assert.equal(order("key",["first","second",id]).join(","),"second,first,"+id);
function test(view,lang){
  function node(kind){
    return {kind,children:[],dataset:{},parentNode:null,setAttribute(k,v){this[k]=v},
      append(...kids){for(const child of kids){child.remove();this.children.push(child);child.parentNode=this;}},
      prepend(child){child.remove();this.children.unshift(child);child.parentNode=this;},
      insertBefore(child,before){child.remove();const i=this.children.indexOf(before);this.children.splice(i<0?this.children.length:i,0,child);child.parentNode=this;},
      remove(){if(!this.parentNode)return;const p=this.parentNode;p.children.splice(p.children.indexOf(this),1);this.parentNode=null;},
      querySelector(k){return this.children.find(x=>k==="h2"?x.kind==="h2":k===".order-controls"?x.kind==="controls":k===".card-header"?x.kind==="header":x.className===k.slice(1))||this.children.map(x=>x.querySelector(k)).find(Boolean)||null;},
      closest(k){return this.kind==="page"?this:this.parentNode?.closest(k);}
    };
  }
  const heading=node("h2");heading.textContent="Klipper";
  const homePage=node("page"),origin=node("page");homePage.dataset.view="home";origin.dataset.view=view;
  const home=node("grid"),grid=node("grid");homePage.append(home);origin.append(grid);
  const controls=node("controls"),row=node("row");row.dataset.orderId=id;row.append(controls);
  const card=node("card"),header=node("header"),version=node("version");version.className="card-version";
  card.dataset.orderId=id;header.append(heading,version);card.append(header);grid.append(card);
  const document={documentElement:{lang},querySelector:k=>k.includes('home')?home:grid,querySelectorAll:()=>[card],createElement:node,getElementById:()=>({querySelectorAll:()=>[row]})};
  const location={hash:"#settings"},window={addEventListener(){}};
  const localStorage={getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v)};
  runInNewContext(script,{document,location,localStorage,window,MutationObserver:class{observe(){}}});
  return {home,grid,star:controls.children[0],window,card,header};
}
const first=test("system","ru");
assert.equal(first.star.title,"Добавить на главную");
assert.equal(first.header.querySelector(".x4-star").title,"Добавить на главную");
assert.equal(first.header.children[1].className,"x4-star");
assert.equal(first.header.children[2].className,"card-version");
first.star.onclick();
assert.equal(first.star["aria-pressed"],"true");
assert.equal(first.card.parentNode,first.grid);
first.window.X4Favorites.sync(true);
assert.equal(first.card.parentNode,first.home);
assert.equal(first.grid.children.length,0);
assert.equal(first.header.querySelector(".x4-star").title,"Убрать с главной");
first.window.X4Favorites.sync(false);
assert.equal(first.card.parentNode,first.grid);
assert.equal(first.header.querySelector(".x4-star").title,"Убрать с главной");
const moved=test(process.argv[3],"de");
assert.equal(moved.star.textContent,"★");
moved.window.X4Favorites.sync(true);
assert.equal(moved.card.parentNode,moved.home);
assert.equal(moved.card.dataset.originView,process.argv[3]);
moved.header.querySelector(".x4-star").onclick();
assert.equal(moved.card.parentNode,moved.grid);
assert.equal(store.get("x4-manager-collapsed-"+id),"true");
const element=()=>({handlers:{},classList:{add(){}},getAttribute(k){return this[k]},setAttribute(k,v){this[k]=v},addEventListener(k,v){(this.handlers[k]??=[]).push(v)},click(){for(const fn of this.handlers.click||[])fn.call(this)}});
const title=element(),body={},header={querySelector:k=>k==="h2"?title:null,appendChild(button){this.last=button}};
const card={dataset:{orderId:id},classList:{toggle(){}},querySelector:k=>k===".card-body"?body:header};
const document={querySelectorAll:()=>[card],createElement:element};
const init=runInNewContext("("+source.slice(source.indexOf("function initializeCards()"),source.indexOf("function updateCardLabels()")).trim()+")",{document,getPreference:k=>store.get(k),setPreference:(k,v)=>store.set(k,v),updateCardLabels(){}});
init();
assert.equal(body.hidden,true);
title.click();
assert.equal(body.hidden,false);
assert.equal(title["aria-expanded"],"true");
header.last.click();
assert.equal(body.hidden,true);
assert.equal(title["aria-expanded"],"false");
assert.equal(store.get("x4-manager-collapsed-"+id),"true");
