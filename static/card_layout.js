/* Independent card columns. Only the nine-dot grip starts a move. */
(() => {
    const labels={ru:{move:"Переместить блок",reset:"Сбросить расположение",hint:"Перетащите за девять точек. Клавиатура: пробел, стрелки, Enter; Esc — отмена.",saved:"Расположение сохранено",cancel:"Перемещение отменено",collapse:"Свернуть блок",expand:"Развернуть блок"},en:{move:"Move card",reset:"Reset layout",hint:"Drag using the nine dots. Keyboard: Space, arrows, Enter; Esc cancels.",saved:"Layout saved",cancel:"Move cancelled",collapse:"Collapse card",expand:"Expand card"}};
    const lang=()=>labels[document.documentElement.lang]||labels.en;
    function control(text,cls){
        const b=document.createElement("button");b.type="button";b.className=cls;b.dataset.layoutControl="true";b.textContent=text;return b;
    }
    function mount(board,namespace){
        if(!board||board.dataset.layoutMounted)return;
        const columns=[...board.children].filter(e=>e.classList.contains("card-column"));
        if(columns.length!==2)return;
        const initial=columns.map(c=>[...c.children].filter(e=>e.dataset.cardId).map(e=>e.dataset.cardId));
        const cards=new Map(columns.flatMap(c=>[...c.children].filter(e=>e.dataset.cardId).map(e=>[e.dataset.cardId,e])));
        if(cards.size!==initial.flat().length||!cards.size)return;
        board.dataset.layoutMounted="true";
        const key="x4_layout_v1:"+namespace, collapseKey=key+":collapsed";
        let collapsed=new Set();
        try{const saved=JSON.parse(localStorage.getItem(collapseKey));if(Array.isArray(saved))collapsed=new Set(saved.filter(id=>cards.has(id)));}catch{}
        const order=()=>columns.map(c=>[...c.children].filter(e=>cards.get(e.dataset.cardId)===e).map(e=>e.dataset.cardId));
        const valid=o=>Array.isArray(o)&&o.length===2&&o.every(Array.isArray)&&o.flat().length===cards.size&&new Set(o.flat()).size===cards.size&&o.flat().every(id=>cards.has(id));
        function apply(o){if(!valid(o))return;columns.forEach((c,i)=>o[i].forEach(id=>c.append(cards.get(id))));}
        try{apply(JSON.parse(localStorage.getItem(key)));}catch{}
        const toolbar=document.createElement("div");toolbar.className="card-layout-toolbar";
        const reset=control(lang().reset,"card-reset"),hint=document.createElement("span"),notice=document.createElement("span");
        notice.setAttribute("role","status");toolbar.append(reset,hint,notice);board.before(toolbar);
        let drag=null,keyboard=null;
        const grips=[],folds=[];
        function renderFold(fold,card,content){
            const closed=collapsed.has(card.dataset.cardId);
            content.hidden=closed;card.classList.toggle("card-collapsed",closed);
            fold.setAttribute("aria-expanded",String(!closed));fold.textContent=closed?"▸":"▾";
            const name=card.querySelector("h2,h3,label")?.textContent||card.dataset.cardId;
            fold.title=(closed?lang().expand:lang().collapse)+": "+name;fold.setAttribute("aria-label",fold.title);
        }
        function persistFold(){try{localStorage.setItem(collapseKey,JSON.stringify([...collapsed]));}catch{}}
        function translate(){
            reset.textContent=lang().reset;hint.textContent=lang().hint;
            for(const [grip,card] of grips){const name=card.querySelector("h2,h3,label")?.textContent||card.dataset.cardId;grip.title=lang().move+": "+name;grip.setAttribute("aria-label",grip.title);}
            for(const [fold,card,content] of folds)renderFold(fold,card,content);
        }
        function persist(){try{localStorage.setItem(key,JSON.stringify(order()));}catch{}notice.textContent=lang().saved;}
        function clearTarget(){
            for(const e of board.querySelectorAll(".card-drop-before,.card-drop-after,.card-drop-column"))e.classList.remove("card-drop-before","card-drop-after","card-drop-column");
        }
        function hit(x,y,card){
            const el=document.elementFromPoint(x,y),col=el?.closest(".card-column");
            if(!columns.includes(col))return null;
            const target=el.closest("[data-card-id]");
            if(target===card)return null;
            if(target&&cards.get(target.dataset.cardId)===target){
                const rect=target.getBoundingClientRect();
                return {col,target,after:y>rect.top+rect.height/2};
            }
            return {col,target:null,after:false};
        }
        function place(card,target){
            if(!target)return;
            if(target.target)target.col.insertBefore(card,target.after?target.target.nextSibling:target.target);
            else target.col.append(card);
        }
        function finish(cancel=false){
            if(!drag)return;
            const {card,grip,id,target}=drag;drag=null;
            clearTarget();card.classList.remove("card-moving");
            if(!cancel&&target){place(card,target);persist();}
            if(grip.hasPointerCapture(id))grip.releasePointerCapture(id);
        }
        for(const card of cards.values()){
            const grip=control("","card-grip");grip.setAttribute("aria-pressed","false");
            const dots=document.createElement("span");dots.className="nine-dots";dots.setAttribute("aria-hidden","true");for(let i=0;i<9;i++)dots.append(document.createElement("i"));grip.append(dots);
            const heading=card.querySelector("h2,h3,label");
            const head=document.createElement("div");head.className="card-heading";card.prepend(head);head.append(grip);
            if(heading&&heading.parentElement===card)head.append(heading);
            grips.push([grip,card]);
            const content=document.createElement("div");content.className="card-content";content.id=namespace+"-content-"+card.dataset.cardId;
            for(const child of [...card.childNodes])if(child!==head)content.append(child);
            card.append(content);
            const fold=control("","card-fold");fold.setAttribute("aria-controls",content.id);head.append(fold);folds.push([fold,card,content]);
            fold.onclick=()=>{if(drag||keyboard)return;const id=card.dataset.cardId;if(collapsed.has(id))collapsed.delete(id);else collapsed.add(id);renderFold(fold,card,content);persistFold();};
            grip.addEventListener("pointerdown",e=>{
                if(e.button!==0||drag||keyboard)return;
                e.preventDefault();grip.focus();drag={card,grip,id:e.pointerId,x:e.clientX,y:e.clientY,target:null,moved:false};grip.setPointerCapture(e.pointerId);
            });
            grip.addEventListener("pointermove",e=>{
                if(drag?.id!==e.pointerId||drag.grip!==grip)return;
                if(!drag.moved&&Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<6)return;
                drag.moved=true;card.classList.add("card-moving");clearTarget();
                if(e.clientY<45)window.scrollBy(0,-18);else if(e.clientY>innerHeight-45)window.scrollBy(0,18);
                drag.target=hit(e.clientX,e.clientY,card);
                if(drag.target){const {col,target,after}=drag.target;(target||col).classList.add(target?(after?"card-drop-after":"card-drop-before"):"card-drop-column");}
            });
            grip.addEventListener("pointerup",e=>{if(drag?.id===e.pointerId&&drag.grip===grip)finish();});
            grip.addEventListener("pointercancel",()=>{if(drag?.grip===grip)finish(true);});
            grip.addEventListener("lostpointercapture",()=>{if(drag?.grip===grip)finish(true);});
            grip.addEventListener("keydown",e=>{
                if((e.key===" "||e.key==="Enter")&&!keyboard&&!drag){
                    e.preventDefault();keyboard={card,original:order()};grip.setAttribute("aria-pressed","true");card.classList.add("card-moving");return;
                }
                if(keyboard?.card!==card)return;
                if(e.key==="Escape"||e.key==="Enter"||e.key===" "){
                    e.preventDefault();if(e.key==="Escape"){apply(keyboard.original);notice.textContent=lang().cancel;}else persist();
                    keyboard=null;grip.setAttribute("aria-pressed","false");card.classList.remove("card-moving");grip.focus();return;
                }
                if(e.key==="Tab"){persist();keyboard=null;grip.setAttribute("aria-pressed","false");card.classList.remove("card-moving");return;}
                const col=card.parentElement,idx=columns.indexOf(col);
                if(!["ArrowUp","ArrowDown","ArrowLeft","ArrowRight"].includes(e.key))return;
                e.preventDefault();
                if(e.key==="ArrowUp"&&card.previousElementSibling)col.insertBefore(card,card.previousElementSibling);
                if(e.key==="ArrowDown"&&card.nextElementSibling)col.insertBefore(card,card.nextElementSibling.nextElementSibling);
                if(e.key==="ArrowLeft"&&idx===1)columns[0].append(card);
                if(e.key==="ArrowRight"&&idx===0)columns[1].append(card);
                grip.focus();
            });
        }
        reset.onclick=()=>{finish(true);if(keyboard){keyboard.card.classList.remove("card-moving");keyboard.card.querySelector(".card-grip").setAttribute("aria-pressed","false");keyboard=null;}apply(initial);collapsed.clear();persistFold();translate();persist();};
        // Language changes are routed explicitly by both apps.
        board.addEventListener("x4-layout-language",translate);
        translate();
    }
    window.X4CardLayout={mount,translate:()=>document.querySelectorAll("[data-layout-mounted]").forEach(b=>b.dispatchEvent(new Event("x4-layout-language")))};
    document.addEventListener("languageChanged",window.X4CardLayout.translate);
    document.querySelectorAll("[data-layout-id]").forEach(b=>mount(b,b.dataset.layoutId));
})();
