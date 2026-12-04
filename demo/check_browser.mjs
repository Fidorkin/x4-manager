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
    for(const lang of ["ru","en"]){
        await page.goto(origin+"/");
        await page.waitForFunction(()=>!!document.querySelector("[data-lang][aria-pressed=true]"));
        await page.evaluate(lang=>setLanguage(lang),lang);
        for(const path of pages){
            await page.goto(origin+path);
            await page.waitForFunction(lang=>document.documentElement.lang===lang&&document.querySelector('[data-lang="'+lang+'"]')?.getAttribute("aria-pressed")==="true",lang);
            await page.waitForFunction(()=>Array.from(document.querySelectorAll("main button,main input,main select,main textarea")).every(el=>el.disabled));
            assert.equal(await page.locator(".demo-banner").innerText(),lang==="ru"?"Демонстрационная версия — принтер не подключён":"Demo version — no printer connected");
            assert.equal(await page.locator("#mobile-menu").inputValue(),path);
            assert.equal(await page.locator("#mobile-menu").isEnabled(),true);
            const missing=await page.evaluate(()=>[...document.querySelectorAll("[data-i18n]")].map(e=>e.dataset.i18n).filter(k=>!(k in translations)));
            assert.deepEqual(missing,[],path+" missing translations");
        }
    }
    const theme=page.locator("#theme-switch");
    assert.equal(await page.locator("html").getAttribute("data-theme"),"dark");
    await theme.click();
    assert.equal(await page.locator("html").getAttribute("data-theme"),"light");
    await page.reload();
    await page.waitForFunction(()=>document.documentElement.dataset.theme==="light");
    await page.locator("#theme-switch").click();
    assert.equal(await page.locator("html").getAttribute("data-theme"),"dark");
    await page.locator("#mobile-menu").selectOption("/hardware");
    await page.waitForURL(origin+"/hardware");
    assert.deepEqual(errors,[]);
    assert.deepEqual(unexpected,[]);
    console.log("Browser preview: 13 pages × 2 languages, mobile navigation, disabled hardware controls, no external requests");
}finally{
    await browser?.close();
    await new Promise(r=>server.close(r));
}
