/* Macro cards follow the saved user selection, even if it is unverified. */
function x4PaintSelectedMacros(selection, failed, name, tr, openPicker){
  const model=selection?.selected?.manufacturer==="artillery"?selection.selected.model:null;
  for(const card of document.querySelectorAll?.("[data-macros-model]")||[]){
    card.hidden=card.dataset.macrosModel!==model;
  }
  const warning=document.getElementById("printer-selection-warning");
  if(!warning)return;
  const supported=["x4-pro","x4-plus","m1-pro"].includes(model);
  warning.hidden=!supported||(!failed&&selection.status==="match");
  warning.querySelector("h2").textContent=tr("warning_title");
  warning.querySelector("p").textContent=name+" — "+tr(failed?"error":selection?.status==="mismatch"?"saved_mismatch":"warning_unknown");
  const button=warning.querySelector("button");
  button.textContent=tr("heading");button.onclick=openPicker;
}
