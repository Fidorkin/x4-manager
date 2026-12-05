// Local browser smoke test of generated preview, never contact real printers.
import assert from "node:assert/strict";
import {createServer} from "node:http";
import {readFile} from "node:fs/promises";
import {join,resolve,extname} from "node:path";
import {createRequire} from "node:module";
const require=createRequire("/tmp/x4-browser/package.json");
const {chromium}=require("playwright");
const root=resolve("demo/dist");
const pages=["/","/settings","/hardware","/configuration","/packages","/firmware","/display","/updates","/diagnostics","/shops","/announcements","/help","/maintenance","/manager-settings"];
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
    assert.equal(await page.locator("#extra-language").count(),0);
    for(const lang of ["ru","en"]){
        await page.goto(origin+"/");
        await page.waitForFunction(()=>!!document.querySelector("[data-lang][aria-pressed=true]"));
        await page.evaluate(lang=>setLanguage(lang),lang);
        for(const path of pages){
            await page.goto(origin+path);
            await page.waitForFunction(lang=>document.documentElement.lang===lang&&document.querySelector('[data-lang="'+lang+'"]')?.getAttribute("aria-pressed")==="true",lang);
            await page.waitForFunction(()=>Array.from(document.querySelectorAll("main button,main input,main select,main textarea")).every(el=>el.disabled||el.dataset.layoutControl==="true"));
            assert.equal(await page.locator(".demo-brand").innerText(),"X4 Manager demo");
            assert.ok(await page.locator("#mobile-menu").inputValue());
            assert.equal(await page.locator("#nav-toggle").isVisible(),true);
            assert.equal(await page.locator("#mode-switch").isDisabled(),false);
            assert.equal(await page.locator("#mode-switch").getAttribute("data-mode"),"online");
            assert.equal(await page.locator("#x4-drawer").evaluate(e=>e.inert),true);
            const missing=await page.evaluate(()=>[...document.querySelectorAll("[data-i18n]")].map(e=>e.dataset.i18n).filter(k=>!(k in translations)));
            assert.deepEqual(missing,[],path+" missing translations");
        }
    }
    await page.goto(origin+"/manager-settings");
    await page.waitForFunction(()=>!document.querySelector("#mode-switch").disabled);
    await page.locator("#theme-switch").evaluate(el=>el.click());
    await page.setViewportSize({width:1400,height:1000});
    await page.reload();
    await page.locator(".menu-module-gear").first().click();
    assert.ok(await page.locator(".extension-preview-card").count()>0);
    assert.equal(await page.locator("#x4-drawer .extension-preview-card").count(),0);
    await page.goto(origin+"/");
    assert.equal(await page.locator(".card-grip").first().isVisible(),false);
    await page.locator(".demo-printer-switch").click();
    await page.locator("#demo-printer-select").selectOption("x4-pro");
    await page.locator("dialog[open] .mode-dialog-actions button").last().click();
    assert.equal(await page.locator(".demo-printer-switch").innerText(),"Sidewinder X4 Pro");
    await page.locator("#mode-switch").click();
    await page.locator("#demo-offline-dialog .mode-dialog-actions button").last().click();
    assert.equal(await page.locator("#mode-switch").getAttribute("data-mode"),"offline");
    await page.locator(".demo-reset-data").click();
    await page.locator("dialog[open] .mode-dialog-actions button").last().click();
    await page.waitForFunction(()=>document.querySelector("#mode-switch")?.dataset.mode==="online");
    assert.equal(await page.locator(".demo-printer-switch").getAttribute("data-mode"),"offline");
    // Exercise the real header logic with local mocked endpoints, separately
    // from the public demo. No requests reach a printer or remote API.
    const real=await browser.newContext({viewport:{width:393,height:873}});
    let mode=false,enabled=false,writes=0;
    const mock=await real.newPage();
    mock.on("pageerror",error=>errors.push(String(error)));
    await real.route(origin+"/",async route=>{
        let html=await readFile(join(root,"index.html"),"utf8");
        html=html.replace(/ data-demo-page="[^"]*"/,"").replace(/<script src="\/static\/(?:demo|menu-layout|visits)\.js[^"]*"><\/script>/g,"");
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
