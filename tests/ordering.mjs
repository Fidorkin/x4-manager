import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
import assert from "node:assert/strict";
const source=readFileSync(process.argv[2],"utf8");
const code=source.slice(source.indexOf("  var orderViews ="),source.indexOf("  var versionDialog ="));
assert.ok(code.includes("function bindOrderHandle"));
assert.ok(!code.includes("order-move"));
function node(){
  const classes=new Set(),handlers={},children=[];
  return {isConnected:true,children,dataset:{},classList:{add:k=>classes.add(k),remove:k=>classes.delete(k),contains:k=>classes.has(k)},
    appendChild(n){children.push(n)},append(...nodes){children.push(...nodes)},
    querySelector(){return {textContent:"Test",focus(){}}},closest(sel){return sel===".sidebar"?null:this},
    focus(){this.focused=true},removeAttribute(){},setAttribute(){},addEventListener(k,f){handlers[k]=f},
    send(k,args={}){handlers[k]({preventDefault(){},stopPropagation(){},button:0,isPrimary:true,pointerId:1,clientX:40,clientY:100,...args})},
    setPointerCapture(id){this.id=id},releasePointerCapture(){this.id=null},hasPointerCapture(id){return id===this.id}};
}
for(const pointerType of ["touch","mouse"]){
  const scroll={scrollTop:0},storage=new Map(),list=node();
  const destination=node();
  destination.dataset.orderId="c";
  destination.closest=()=>list;
  destination.getBoundingClientRect=()=>({top:170,height:40});
  const context={window:{innerHeight:500},document:{scrollingElement:scroll,createElement:node,elementFromPoint:()=>({closest:()=>destination})},
    activeLanguage:"en",translations:{en:{orderHelp:"Drag"}},getPreference:k=>storage.get(k),setPreference:(k,v)=>storage.set(k,v),
    requestAnimationFrame:fn=>{context.next=fn;return 1},cancelAnimationFrame:()=>{context.next=null}};
  runInNewContext(code,context);
  const items=["a","b","c"];
  const row=context.createOrderRow("a","A",items,order=>storage.set("order",JSON.stringify(order)),0,true);
  row.closest=sel=>sel===".sidebar"?null:list;
  const grip=row.children[0];
  assert.equal(grip.children.length,9);
  const send=(type,clientY=100,pointerId=1)=>grip.send(type,{pointerType,clientY,pointerId});
  send("pointerdown");assert.ok(row.classList.contains("is-dragging"));send("pointermove",104);send("pointerup",104);assert.ok(!row.classList.contains("is-dragging"));
  assert.equal(storage.size,0);
  send("pointerdown");send("pointermove",490);
  assert.equal(scroll.scrollTop,10);context.next();assert.equal(scroll.scrollTop,20);
  send("pointercancel",490,2);assert.ok(row.classList.contains("is-dragging"));
  send("pointercancel");assert.equal(context.next,null);
  assert.ok(!row.classList.contains("is-dragging"));assert.equal(storage.size,0);
  send("pointerdown");send("pointermove",200);
  assert.equal(grip.focused,true);
  grip.send("keydown",{key:"Escape"});send("pointerup",200);
  assert.equal(storage.size,0);
  send("pointerdown");send("pointermove",200);send("pointerup",200);
  assert.equal(context.readOrder("order",items).join(),"b,c,a");
  grip.send("keydown",{key:"ArrowDown"});
  assert.equal(context.readOrder("order",items).join(),"b,a,c");
  const sidebar={scrollTop:30,getBoundingClientRect:()=>({top:50,bottom:400})};
  const module=node(),handle=node();
  module.closest=()=>sidebar;
  let committed=false;
  context.bindOrderHandle(handle,module,()=>({element:destination,className:"drop",commit(){committed=true}}),()=>{});
  handle.send("pointerdown");handle.send("pointermove",{clientY:56});
  assert.equal(sidebar.scrollTop,20);
  handle.send("lostpointercapture");handle.send("pointerup");
  assert.equal(committed,false);
  handle.send("pointerdown");handle.send("pointermove",{clientY:250});handle.send("pointerup");
  assert.equal(committed,true);
}

const preferences=new Map();
const ctx={window:{},getPreference:key=>preferences.get(key),setPreference:(key,value)=>preferences.set(key,value)};
runInNewContext(code,ctx);
for (const key of ["x4-manager-card-order-system","x4-manager-module-order"]) {
  preferences.set(key,'["a","hidden","b","a",null]');
  assert.equal(ctx.readOrder(key,["a","b","new"]).join(),"a,b,new");
  ctx.saveVisibleOrder(key,["new","b","a"]);
  assert.equal(preferences.get(key),'["new","hidden","b","a"]');
  assert.equal(ctx.readOrder(key,["a","b","hidden","new"]).join(),"new,hidden,b,a");
}

ctx.pinnedOrderIds["x4-manager-module-order"]=["b"];
preferences.set("x4-manager-module-order",'["c","a","b"]');
assert.equal(ctx.readOrder("x4-manager-module-order",["a","b","c"]).join(),"c,b,a");
