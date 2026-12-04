// Local browser smoke test of generated preview, never contact real printers.
import assert from "node:assert/strict";
import {createServer} from "node:http";
import {readFile} from "node:fs/promises";
import {join,resolve,extname} from "node:path";
import {createRequire} from "node:module";
const require=createRequire("/tmp/x4-browser/package.json");
const {chromium}=require("playwright");
const root=resolve("demo/dist");
const pages=["/","/settings","/hardware","/configuration","/packages","/firmware","/display","/updates","/diagnostics","/shops","/announcements","/help","/maintenance"];
const mime={".html":"text/html; charset=utf-8",".js":"application/javascript",".css":"text/css",".json":"application/json"};
const errors=[],unexpected=[];
const server=createServer(async(req,res)=>{
    const path=new URL(req.url,"http://localhost").pathname;
    if(req.method==="GET"&&path==="/favicon.ico"){res.writeHead(204);res.end();return;}
    if(req.method!=="GET"||(!pages.includes(path)&&!path.startsWith("/static/"))){
        unexpected.push(req.method+" "+path);res.writeHead(404);res.end();return;
    }
    const file=pages.includes(path)?join(root,(path.slice(1)||"index")+".html"):resolve(root,"."+path);
    if(!file.startsWith(root+"/")){res.writeHead(403);res.end();return;}
    try{
        const data=await readFile(file);
        res.writeHead(200,{"Content-Type":mime[extname(file)]||"application/octet-stream"});
        res.end(data);
    }catch{res.writeHead(404);res.end();}
});
await new Promise(r=>server.listen(0,"127.0.0.1",r));
const origin="http://127.0.0.1:"+server.address().port;
let browser;
try{
    browser=await chromium.launch({headless:true});
    const context=await browser.newContext({viewport:{width:393,height:873}});
    await context.route("**/*",route=>{
        const url=new URL(route.request().url());
        if(url.origin!==origin){unexpected.push(url.origin);return route.abort();}
        return route.continue();
    });
    const page=await context.newPage();
    page.on("pageerror",error=>errors.push(String(error)));
    page.on("response",response=>{if(response.status()>=400)errors.push(response.status()+" "+response.url());});
    await page.goto(origin+"/");
    await page.waitForFunction(()=>document.querySelector("[data-lang][aria-pressed=true]"));
    assert.equal(await page.locator("#extra-language").isVisible(),false);
    for(const lang of ["ru","en"]){
        await page.goto(origin+"/");
        await page.waitForFunction(()=>!!document.querySelector("[data-lang][aria-pressed=true]"));
        await page.evaluate(lang=>setLanguage(lang),lang);
        for(const path of pages){
            await page.goto(origin+path);
            await page.waitForFunction(lang=>document.documentElement.lang===lang&&document.querySelector('[data-lang="'+lang+'"]')?.getAttribute("aria-pressed")==="true",lang);
            await page.waitForFunction(()=>Array.from(document.querySelectorAll("main button,main input,main select,main textarea")).every(el=>el.disabled||el.dataset.layoutControl==="true"));
            assert.equal(await page.locator(".demo-banner").innerText(),lang==="ru"?"Демонстрационная версия — принтер не подключён":"Demo version — no printer connected");
            assert.equal(await page.locator("#mobile-menu").inputValue(),path);
            assert.equal(await page.locator("#nav-toggle").isVisible(),true);
            assert.equal(await page.locator("#mode-switch").isDisabled(),true);
            assert.equal(await page.locator("#mode-switch").getAttribute("data-mode"),"unknown");
            assert.equal(await page.locator("#x4-drawer").evaluate(e=>e.inert),true);
            const missing=await page.evaluate(()=>[...document.querySelectorAll("[data-i18n]")].map(e=>e.dataset.i18n).filter(k=>!(k in translations)));
            assert.deepEqual(missing,[],path+" missing translations");
        }
    }
    await page.locator("#nav-toggle").click();
    const theme=page.locator("#theme-switch");
    assert.equal(await page.locator("html").getAttribute("data-theme"),"dark");
    await theme.click();
    assert.equal(await page.locator("html").getAttribute("data-theme"),"light");
    await page.reload();
    await page.waitForFunction(()=>document.documentElement.dataset.theme==="light");
    await page.locator("#nav-toggle").click();
    await page.locator("#theme-switch").click();
    assert.equal(await page.locator("html").getAttribute("data-theme"),"dark");
    await page.locator("#x4-drawer nav a[href=\"/hardware\"]").click();
    await page.waitForURL(origin+"/hardware");
    await page.setViewportSize({width:1400,height:1000});
    await page.goto(origin+"/");
    await page.locator("#nav-toggle").click();
    assert.equal(await page.locator("body").evaluate(e=>e.classList.contains("nav-collapsed")),true);
    assert.equal(await page.locator("#x4-drawer nav a").first().locator("svg").count(),1);
    await page.reload();
    assert.equal(await page.locator("body").evaluate(e=>e.classList.contains("nav-collapsed")),true);
    await page.locator("#nav-toggle").click();
    const board=page.locator("[data-layout-id=manager-dashboard]");
    const first=board.locator('[data-card-id="cpu"] .card-grip');
    const target=board.locator('[data-card-id="temperature"]');
    assert.equal(await first.locator("i").count(),9);
    const fold=board.locator('[data-card-id="cpu"] .card-fold');
    await fold.click();
    assert.equal(await fold.getAttribute("aria-expanded"),"false");
    assert.equal(await board.locator('[data-card-id="cpu"] .card-content').isVisible(),false);
    assert.equal(await first.isVisible(),true);
    await page.reload();
    assert.equal(await fold.getAttribute("aria-expanded"),"false");
    await page.locator(".card-reset").click();
    assert.equal(await fold.getAttribute("aria-expanded"),"true");
    assert.equal(await board.locator('[data-card-id="cpu"] .card-content').isVisible(),true);
    const before=await first.boundingBox(),dest=await target.boundingBox();
    await page.mouse.move(before.x+before.width/2,before.y+before.height/2);
    await page.mouse.down();await page.mouse.move(dest.x+dest.width/2,dest.y+dest.height/2+5,{steps:10});await page.mouse.up();
    assert.equal(await board.locator(".card-column").nth(1).locator('[data-card-id="cpu"]').count(),1);
    await page.reload();
    assert.equal(await board.locator(".card-column").nth(1).locator('[data-card-id="cpu"]').count(),1);
    await page.locator(".card-reset").click();
    assert.equal(await board.locator(".card-column").nth(0).locator('[data-card-id="cpu"]').count(),1);
    await first.focus();await page.keyboard.press("Space");await page.keyboard.press("ArrowRight");await page.keyboard.press("Enter");
    assert.equal(await board.locator(".card-column").nth(1).locator('[data-card-id="cpu"]').count(),1);
    await page.locator(".card-reset").click();
    await page.setViewportSize({width:393,height:873});
    const cols=await board.locator(".card-column").evaluateAll(es=>es.map(e=>e.getBoundingClientRect().x));
    assert.equal(cols[0],cols[1]);
    await page.locator("#nav-toggle").click();
    assert.equal(await page.locator("main").evaluate(e=>e.inert),true);
    await page.keyboard.press("Escape");
    assert.equal(await page.locator("main").evaluate(e=>e.inert),false);
    // Exercise the real header logic with local mocked endpoints, separately
    // from the public demo. No requests reach a printer or remote API.
    const real=await browser.newContext({viewport:{width:393,height:873}});
    let mode=false,enabled=false,writes=0;
    const mock=await real.newPage();
    mock.on("pageerror",error=>errors.push(String(error)));
    await real.route(origin+"/",async route=>{
        let html=await readFile(join(root,"index.html"),"utf8");
        html=html.replace(/ data-demo-page="[^"]*"/,"").replace(/<script src="\/static\/demo\.js[^"]*"><\/script>/,"");
        await route.fulfill({contentType:"text/html; charset=utf-8",body:html});
    });
    await real.route(origin+"/api/settings",async route=>{
        if(route.request().method()==="POST"){const d=route.request().postDataJSON();assert.equal(d.online,false);mode=false;writes++;}
        await route.fulfill({json:{model:"x4-plus",online:mode}});
    });
    await real.route(origin+"/api/feedback",async route=>{
        if(route.request().method()==="POST"){
            const d=route.request().postDataJSON();assert.equal(d.action,"online_mode");assert.equal(d.expected_enabled,enabled);
            enabled=d.enabled;mode=true;writes++;
            await route.fulfill({json:{model:"x4-plus",online:mode,feedback:{enabled,online:mode,last_day:null,automatic:false}}});return;
        }
        await route.fulfill({json:{enabled,online:mode,last_day:null,automatic:false}});
    });
    await mock.goto(origin+"/");
    await mock.evaluate(()=>initLanguage());
    await mock.waitForFunction(()=>document.querySelector("#mode-switch").dataset.mode==="offline");
    await mock.locator("#mode-switch").click();
    assert.equal(await mock.locator("#mode-statistics").isChecked(),false);
    await mock.locator("#mode-dialog button[value=cancel]").click();
    assert.equal(writes,0);
    await mock.locator("#mode-switch").click();
    await mock.locator("#mode-statistics").check();
    await mock.locator("#mode-dialog button[value=online]").click();
    await mock.waitForFunction(()=>document.querySelector("#mode-switch").dataset.mode==="online");
    assert.equal(enabled,true);
    mock.once("dialog",d=>d.accept());
    await mock.locator("#mode-switch").click();
    await mock.waitForFunction(()=>document.querySelector("#mode-switch").dataset.mode==="offline");
    await mock.locator("#mode-switch").click();
    assert.equal(await mock.locator("#mode-statistics").isChecked(),true);
    await mock.locator("#mode-statistics").uncheck();
    await mock.locator("#mode-dialog button[value=online]").click();
    await mock.waitForFunction(()=>document.querySelector("#mode-switch").dataset.mode==="online");
    assert.equal(enabled,false);assert.equal(writes,3);
    await real.close();
    assert.deepEqual(errors,[]);
    assert.deepEqual(unexpected,[]);
    console.log("Browser preview: 13 pages × 2 languages, mobile navigation, disabled hardware controls, no external requests");
}finally{
    await browser?.close();
    await new Promise(r=>server.close(r));
}
