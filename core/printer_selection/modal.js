/* Native modal; standard dialog styles are supplied by the core. */
function x4PrinterSelectionModal(node) {
  const dialog=node("dialog","version-dialog printer-model-picker");
  dialog.id="printer-model-picker";
  dialog.setAttribute("aria-labelledby","printer-selection-heading");
  const head=node("div","version-dialog-head"), heading=node("h2");
  heading.id="printer-selection-heading";
  const close=node("button","icon-button","×");
  close.type="button";close.onclick=()=>dialog.close();
  head.append(heading,close);
  const body=node("div","version-dialog-body");
  const status=node("p","printer-model-status");status.setAttribute("role","status");
  const sample=node("p","printer-model-status");
  const form=node("div","printer-model-form");
  const makerLabel=node("label"), modelLabel=node("label");
  const makerText=node("span"), modelText=node("span");
  const maker=node("select"), model=node("select");
  maker.id="printer-manufacturer";model.id="printer-model";maker.required=model.required=true;
  makerLabel.append(makerText,maker);modelLabel.append(modelText,model);
  form.append(makerLabel,modelLabel);
  const checksHeading=node("h3"), checks=node("div","printer-model-checks");
  checks.setAttribute("role","list");
  const overall=node("p","printer-model-overall");overall.setAttribute("role","status");
  const buttons=node("div","printer-model-actions");
  const retry=node("button","secondary-button"),confirm=node("button","secondary-button");
  retry.type="button";confirm.type="button";buttons.append(retry,confirm);
  body.append(sample,status,form,buttons,checksHeading,checks,overall);dialog.append(head,body);
  document.body.append(dialog);
  return {dialog,heading,close,status,sample,makerText,modelText,maker,model,checksHeading,checks,overall,retry,confirm};
}
