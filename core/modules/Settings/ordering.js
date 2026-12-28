  var orderViews = ["home", "system", "equipment", "development", "settings"];
  var moduleOrderKey = "x4-manager-module-order";
  var cardOrderPrefix = "x4-manager-card-order-";
  var selectedOrderView = null;
  var defaultCardOrder = {};
  var pinnedOrderIds = /*pinned-order*/{};

  function savedOrder(key) {
    try {
      const parsed = JSON.parse(getPreference(key));
      if (Array.isArray(parsed)) {
        return Array.from(new Set(parsed.filter(id => typeof id === "string")));
      }
    } catch (_error) {}
    return [];
  }

  function fixedSlots(defaults, movable, pinned) {
    const fixed = new Set(pinned);
    let next = 0;
    return defaults.map(id => fixed.has(id) ? id : movable[next++]);
  }

  function readOrder(key, defaults) {
    const visible = new Set(defaults);
    const order = new Set(savedOrder(key).filter(id => visible.has(id)));
    defaults.forEach(id => order.add(id));
    const pinned = pinnedOrderIds[key] || [];
    const movable = Array.from(order).filter(id => !pinned.includes(id));
    return fixedSlots(defaults, movable, pinned);
  }

  function saveVisibleOrder(key, visibleOrder) {
    // Keep saved slots for components that are temporarily absent from this view.
    const visible = new Set(visibleOrder);
    let next = 0;
    const merged = savedOrder(key).map(id => visible.has(id) ? visibleOrder[next++] : id);
    merged.push(...visibleOrder.slice(next));
    setPreference(key, JSON.stringify(merged));
  }

  function moduleIds() {
    return Array.prototype.map.call(document.querySelectorAll('#main-nav .nav-module[data-module] .nav-item[data-page]'), function (item) {
      return item.getAttribute("data-page");
    });
  }

  function applyModuleOrder(order) {
    var nav = document.getElementById("main-nav");
    var items = {};
    nav.querySelectorAll(".nav-module[data-module]").forEach(function (item) { items[item.dataset.module] = item; });
    var settings = nav.querySelector('.nav-settings') || nav.querySelector('[data-page="settings"]');
    order.forEach(function (id) { if (items[id]) nav.insertBefore(items[id], settings); });
  }

  function cardIds(view) {
    var grid = document.querySelector('.page[data-view="' + view + '"] .card-grid');
    if (!grid) return [];
    return Array.prototype.map.call(grid.querySelectorAll(".card"), function (card, index) {
      if (!card.getAttribute("data-order-id")) {
        card.setAttribute("data-order-id", card.id || view + "-" + index);
      }
      return card.getAttribute("data-order-id");
    });
  }

  function applyCardOrder(view, order, editorGrid) {
    var grid = editorGrid || document.querySelector('.page[data-view="' + view + '"] .card-grid');
    if (!grid) return;
    var items = {};
    grid.querySelectorAll(".card").forEach(function (card) { items[card.getAttribute("data-order-id")] = card; });
    var columns = moduleColumns[view];
    grid.dataset.columns = columns === 1 || columns === 2 ? String(columns) : "";
    var fragment = document.createDocumentFragment();
    var group = [];
    function addColumns() {
      if (!group.length) return;
      var row = document.createElement("div");
      row.className = "card-columns";
      var size = columns === 1 ? group.length : Math.ceil(group.length / 2);
      [group.slice(0, size), group.slice(size)].filter(function (column) {
        return column.length > 0;
      }).forEach(function (cards) {
        var column = document.createElement("div");
        column.className = "card-column";
        cards.forEach(function (card) { column.appendChild(card); });
        row.appendChild(column);
      });
      fragment.appendChild(row);
      group = [];
    }
    order.forEach(function (id) {
      var card = items[id];
      if (!card) return;
      if (card.classList.contains("card-wide")) {
        addColumns();
        fragment.appendChild(card);
      } else {
        group.push(card);
      }
    });
    addColumns();
    grid.replaceChildren(fragment);
  }

  function reorderValues(values, from, to) {
    if (to < 0 || to >= values.length || from === to) return values;
    var next = values.slice();
    next.splice(to, 0, next.splice(from, 1)[0]);
    return next;
  }

  function orderLabel(id) {
    var navItem = document.querySelector('#main-nav [data-page="' + id + '"] .nav-label');
    return navItem ? navItem.textContent : id;
  }

  function createOrderRow(id, label, values, onChange, index, cardEditor, pinned = []) {
    var item = document.createElement(cardEditor ? "div" : "li");
    item.className = "order-item";

    item.dataset.orderId = id;
    var handle = document.createElement("span");
    handle.className = "order-handle";
    handle.setAttribute("aria-hidden", "true");
    for (var dot = 0; dot < 9; dot += 1) handle.appendChild(document.createElement("i"));
    var name = document.createElement("span");
    name.className = "order-name";
    name.textContent = label;
    var controls = document.createElement("span");
    controls.className = "order-controls";
    if (pinned.includes(id)) {
      item.append(name, controls);
      return item;
    }
    item.append(handle, name, controls);
    const movable = values.filter(value => !pinned.includes(value));
    const from = movable.indexOf(id);
    function commit(to) {
      onChange(fixedSlots(values, reorderValues(movable, from, to), pinned));
    }
    bindOrderHandle(handle, item, function (x, y) {
      var target = document.elementFromPoint(x, y)?.closest(".order-item");
      if (!target || target === item ||
          target.closest(".order-list, .card-editor-grid") !== item.closest(".order-list, .card-editor-grid")) return;
      var to = movable.indexOf(target.dataset.orderId);
      if (to < 0) return;
      var bounds = target.getBoundingClientRect();
      var after = y > bounds.top + bounds.height / 2;
      return {
        element: target,
        className: after ? "order-drop-after" : "order-drop-before",
        commit: function () {
          var destination = to + Number(after) - Number(from < to);
          if (destination !== from) commit(destination);
        }
      };
    }, function(delta){
      const list=item.closest(".order-list, .card-editor-grid");
      if(from+delta<0||from+delta>=movable.length)return;
      commit(from+delta);
      list.querySelector('[data-order-id="'+id+'"] .order-handle')?.focus();
    });
    return item;
  }

  function orderedCardIds(view){
    const current=cardIds(view),defaults=(defaultCardOrder[view]||[]).filter(id=>current.includes(id));
    return readOrder(cardOrderPrefix + view, [...defaults,...current.filter(id=>!defaults.includes(id))]);
  }

  window.X4ArrangeCards = function(view){
    applyCardOrder(view, orderedCardIds(view));
  };

  function renderOrderSettings() {
    window.X4Favorites?.sync((location.hash||"#home")==="#home" ||
      location.hash==="#settings" && selectedOrderView==="home");
    var moduleList = document.getElementById("module-order-list");
    var modules = readOrder(moduleOrderKey, moduleIds());
    applyModuleOrder(modules);
    moduleList.replaceChildren();
    modules.forEach(function (id, index) {
      moduleList.appendChild(createOrderRow(id, orderLabel(id), modules, function (next) {
        saveVisibleOrder(moduleOrderKey, next);
        renderOrderSettings();
      }, index, false, pinnedOrderIds[moduleOrderKey] || []));
    });
    var editor = document.getElementById("module-card-editor");
    var view = selectedOrderView;
    var labels = translations[activeLanguage];
    document.querySelectorAll(".module-card-edit").forEach(function (button) {
      var module = button.dataset.view;
      button.title = labels.editModuleCards + ": " + orderLabel(module);
      button.setAttribute("aria-label", button.title);
      button.setAttribute("aria-expanded", String(module === view));
    });
    editor.hidden = !view;
    document.getElementById("standard-settings").hidden = Boolean(view);
    document.getElementById("workspace-version").hidden = Boolean(view);
    if (!view) return;

    document.getElementById("module-card-editor-title").textContent = orderLabel(view);
    var cardList = document.getElementById("card-order-list");
    var cards = orderedCardIds(view);
    const visibleCards = cards.filter(id=>!document.querySelector('.page[data-view="'+view+'"] [data-order-id="'+id+'"]')?.hidden);
    function saveOrder(next) {
      saveVisibleOrder(cardOrderPrefix + view, next);
      applyCardOrder(view, orderedCardIds(view));
      renderOrderSettings();
    }
    editor.querySelectorAll("[data-column-choice]").forEach(function (button) {
      var choice = Number(button.dataset.columnChoice);
      var columns = moduleColumns[view] || (shell.classList.contains("single-column") ? 1 : 2);
      button.setAttribute("aria-pressed", String(choice === columns));
      button.onclick = function () {
        moduleColumns[view] = choice;
        setPreference("x4-manager-columns-" + view, String(choice));
        applyCardOrder(view, cards);
        renderOrderSettings();
      };
    });
    cardList.replaceChildren();
    visibleCards.forEach(function (id, index) {
      var card = document.querySelector('.page[data-view="' + view + '"] [data-order-id="' + id + '"]');
      var heading = card.querySelector("h2");
      var tile = createOrderRow(id, heading ? heading.textContent : id, visibleCards, saveOrder, index, true, pinnedOrderIds[cardOrderPrefix + view] || []);
      tile.classList.add("card");
      tile.classList.toggle("card-wide", card.classList.contains("card-wide"));
      cardList.appendChild(tile);
    });
    applyCardOrder(view, visibleCards, cardList);
  }

  function bindOrderHandle(handle, row, findTarget, step) {
    let drag=null, target=null, frame=null;
    const sidebar=row.closest(".sidebar");
    const scroll=sidebar||document.scrollingElement;
    handle.removeAttribute("aria-hidden");
    handle.tabIndex=0;
    handle.setAttribute("role","button");
    handle.setAttribute("aria-keyshortcuts","ArrowUp ArrowDown");
    function describe(){
      const name=row.querySelector(".order-name,.nav-label")?.textContent;
      handle.setAttribute("aria-label",name+" · "+(translations[activeLanguage]||translations.en).orderHelp);
    }
    describe();
    handle.addEventListener("focus",describe);
    handle.addEventListener("keydown",event=>{
      if(event.key==="Escape"&&drag){event.stopPropagation();finish();return}
      if(drag||!["ArrowUp","ArrowDown"].includes(event.key))return;
      event.preventDefault();
      step(event.key==="ArrowUp"?-1:1);
    });
    function clear(){
      if(target)target.element.classList.remove(target.className);
      target=null;
    }
    function finish(){
      if(frame!==null)cancelAnimationFrame(frame);
      frame=null;
      const pointer=drag?.id;
      drag=null;
      clear();
      row.classList.remove("is-dragging");
      if(pointer!==undefined&&handle.hasPointerCapture(pointer))handle.releasePointerCapture(pointer);
    }
    function refresh(){
      frame=null;
      if(!drag||!row.isConnected){finish();return}
      clear();
      target=findTarget(drag.x,drag.y);
      if(target)target.element.classList.add(target.className);
      const bounds=sidebar?sidebar.getBoundingClientRect():{top:0,bottom:window.innerHeight};
      const edge=Math.min(56,(bounds.bottom-bounds.top)/5);
      const delta=drag.y<bounds.top+edge?-1:drag.y>bounds.bottom-edge?1:0;
      if(!delta)return;
      const previous=scroll.scrollTop;
      scroll.scrollTop+=delta*10;
      if(scroll.scrollTop!==previous)frame=requestAnimationFrame(refresh);
    }
    handle.addEventListener("pointerdown",event=>{
      if(drag||!event.isPrimary||event.button!==0)return;
      event.preventDefault();
      handle.focus({preventScroll:true});
      handle.setPointerCapture(event.pointerId);
      drag={id:event.pointerId,x:event.clientX,y:event.clientY,active:false};
      row.classList.add("is-dragging");
    });
    handle.addEventListener("pointermove",event=>{
      if(!drag||drag.id!==event.pointerId)return;
      if(!drag.active&&Math.hypot(event.clientX-drag.x,event.clientY-drag.y)<6)return;
      drag.active=true;
      drag.x=event.clientX;
      drag.y=event.clientY;
      if(frame===null)refresh();
    });
    handle.addEventListener("pointerup",event=>{
      if(!drag||drag.id!==event.pointerId)return;
      const drop=drag.active&&findTarget(event.clientX,event.clientY);
      finish();
      if(drop)drop.commit();
    });
    for(const type of ["pointercancel","lostpointercapture"]){
      handle.addEventListener(type,event=>{if(drag?.id===event.pointerId)finish()});
    }
  }

  function addModuleCardEditorButton(row, view, grip) {
    var edit = document.createElement("button");
    edit.type = "button";
    edit.className = "icon-button module-card-edit";
    edit.dataset.view = view;
    edit.setAttribute("aria-controls", "module-card-editor");
    edit.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M4 5h16M4 12h16M4 19h16M8 2v6m8 1v6m-6 1v6"/></svg>';
    row.insertBefore(edit, grip || null);
    edit.onclick = function () {
      selectedOrderView = selectedOrderView === view ? null : view;
      renderOrderSettings();
      if (selectedOrderView) {
        closeMobileMenu();
        document.getElementById("module-card-editor-title").focus();
      }
    };
  }

  function initializeModuleHandles() {
    var nav = document.getElementById("main-nav");
    addModuleCardEditorButton(nav.querySelector(".nav-home"), "home");
    const settings=nav.querySelector(".nav-settings");
    if(settings)addModuleCardEditorButton(settings,"settings");
    nav.querySelectorAll(".nav-module[data-module]").forEach(function (row) {
      var grip = row.querySelector(".order-handle");
      addModuleCardEditorButton(row, row.dataset.module, grip);
      const pinned = pinnedOrderIds[moduleOrderKey] || [];
      if (pinned.includes(row.dataset.module)) {
        grip.remove();
        return;
      }
      function moveModule(targetId) {
        const values = readOrder(moduleOrderKey, moduleIds());
        const movable = values.filter(id => !pinned.includes(id));
        if (!movable.includes(targetId)) return;
        const reordered = reorderValues(movable, movable.indexOf(row.dataset.module), movable.indexOf(targetId));
        saveVisibleOrder(moduleOrderKey, fixedSlots(values, reordered, pinned));
        renderOrderSettings();
      }
      bindOrderHandle(grip, row, function (x, y) {
        var target = document.elementFromPoint(x, y)?.closest(".nav-module[data-module]");
        if (!target || target === row || target.parentElement !== nav || pinned.includes(target.dataset.module)) return;
        return {
          element: target,
          className: "order-drop-module",
          commit: function () {
            moveModule(target.dataset.module);
          }
        };
      }, function(delta){
        const movable=readOrder(moduleOrderKey,moduleIds()).filter(id => !pinned.includes(id));
        const from=movable.indexOf(row.dataset.module);
        if(from+delta<0||from+delta>=movable.length)return;
        moveModule(movable[from+delta]);
        grip.focus();
      });
    });
  }

  function initializeOrdering() {
    orderViews.forEach(function (view) {
      defaultCardOrder[view]=cardIds(view);
      const columns=Number(getPreference("x4-manager-columns-"+view));
      if(columns===1||columns===2)moduleColumns[view]=columns;
      applyCardOrder(view, orderedCardIds(view));
    });
    renderOrderSettings();
  }

