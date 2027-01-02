;(() => {
  const card=document.querySelector('[data-order-id="macros-klipper-config"]');
  if(!card)return;
  const locales=/*component-locales*/;
  const paint=()=>{card.querySelector('h2').textContent=(locales[document.documentElement.lang]||locales.en).title;};
  new MutationObserver(paint).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
  paint();
})();
