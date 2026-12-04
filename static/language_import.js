(() => {
    const button=document.getElementById("pack-import"), result=document.getElementById("pack-result");
    if (!button) return;
    button.addEventListener("click", async () => {
        const file=document.getElementById("pack-file").files[0], language=document.getElementById("pack-language").value;
        if (!file || file.size>262144) {result.textContent=t("language_import_failed");return;}
        if (!confirm(t("language_import_confirm"))) return;
        button.disabled=true;
        try {
            const response=await fetch("/api/languages/"+language,{method:"POST",headers:{"Content-Type":"application/json","X-X4-Request":"local","X-X4-Confirm":"import"},body:await file.text()});
            if(!response.ok) throw Error();
            const data=await response.json();
            await refreshInstalledLanguages();
            result.textContent=t("language_import_done")+" "+data.translated+"/"+data.total;
        } catch {result.textContent=t("language_import_failed");}
        finally {button.disabled=false;}
    });
})();
