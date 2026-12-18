import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
import assert from "node:assert/strict";
const source=readFileSync(process.argv[2]||"core/modules/Settings/user_backups.js","utf8");
const code=source.includes('const box=document.createElement("details");')&&source.indexOf('x4-user-backups')>0?source:null;
assert.ok(code);
function node(tag){
 const n={tag,children:[],dataset:{},disabled:false,textContent:"",
 append(...x){this.children.push(...x)},replaceChildren(...x){this.children=x},
 setAttribute(){},removeAttribute(){},scrollIntoView(){},click(){this.clicked=true},
 querySelectorAll(selector){
  const found=[];function visit(x){if(typeof x!=="object")return;
   if(selector==="button,input"&&["button","input"].includes(x.tag)||selector==="[data-ru][data-en]"&&x.dataset?.ru!==undefined)found.push(x);
   for(const c of x.children||[])visit(c);}
  for(const c of this.children)visit(c);return found;
 }};return n;
}
const panel=node("section"),document={documentElement:{lang:"ru"},querySelector:()=>panel,createElement:node,body:node("body")};
let language;
const calls=[];
let fail=false,paused=null,hold=false;
const archive={name:"user-backup.test.zip",bytes:100,modified:0};
const result={archive_version:"0.32.0-dev",manager_version:"0.33.0-dev",token:"test",groups:[{source:"shared",status:"ready",metadata:{},files:1},{source:"bad",status:"incompatible_manager",metadata:{id:"bad"},files:1}]};
runInNewContext(code,{document,MutationObserver:class{constructor(cb){language=cb}observe(){}},
confirm:()=>true,fetch:async(url,request)=>{
 const action=request.headers["X-X4-Action"];
 calls.push(action);
 if(fail){fail=false;throw Error("simulated network interruption")}
 if(hold){hold=false;await new Promise(resolve=>{paused=resolve;});}
 if(action==="user-backup-list")return {ok:true,json:async()=>({rows:[archive]})};
 if(action==="user-backup-plan")return {ok:true,json:async()=>result};
 if(action==="user-backup-upload")return {ok:true,json:async()=>archive};
 if(action==="user-backup-restore")return {ok:false,status:409,json:async()=>({error:"backup_plan_changed"})};
 throw Error(action);
}});
const box=panel.children[0],[summary,description,actions,feedback,list,plan]=box.children;
box.open=true;
await box.ontoggle();
const open=()=>list.children[0].children[3].onclick();
hold=true;const opening=open();
assert.equal(actions.children[1].disabled,true);
document.documentElement.lang="en";language();
paused();await opening;
assert.equal(actions.children[1].disabled,false);
assert.equal(plan.children[0].textContent,"Restore plan");
document.documentElement.lang="ru";language();
const checkbox=plan.children[2].children[0].children[0];
const unavailable=plan.children[3].children[0].children[0];
checkbox.checked=true;
assert.equal(unavailable.disabled,true);
document.documentElement.lang="en";language();
assert.equal(summary.textContent,"Manager data backups");
assert.equal(checkbox.checked,true);
assert.equal(plan.children[0].textContent,"Restore plan");
assert.equal(plan.children[3].children[0].children[1].textContent.includes("Different Manager version"),true);
assert.equal(calls.length,2);
fail=true;await actions.children[3].onclick();
assert.match(feedback.textContent,/Connection to Manager lost/);
assert.equal(actions.children[1].disabled,false);
const upload=actions.children[1],file=actions.children[0];
upload.onclick();assert.equal(file.clicked,true);
file.files=[{name:"test.zip"}];
await file.onchange();
assert.equal(calls.at(-1),"user-backup-plan");
assert.equal(plan.children[3].children[0].children[0].disabled,true);
plan.children[2].children[0].children[0].checked=true;
await plan.children.at(-1).onclick();
assert.match(feedback.textContent,/Archive or plan changed/);
assert.equal(plan.children.length,0);
console.log("Backup UI: language, network loss, file selection, upload plan, stale plan OK");
