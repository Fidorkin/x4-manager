;(() => {
  const title=document.querySelector('[data-order-id="macros-klipper-config"] .card-header h2');
  if(!title)return;
  const locales=/*component-locales*/;
  const paint=()=>{title.textContent=(locales[document.documentElement.lang]||locales.en).title;};
  paint();
  new MutationObserver(paint).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
})();
