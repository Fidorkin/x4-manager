let currentLanguage = "ru";
let translations = {};

try {
    const saved = localStorage.getItem("asm_language");

    if (["ru", "en"].includes(saved)) {
        currentLanguage = saved;
    }
} catch (error) {
    console.warn(error);
}

function t(key) {
    return translations[key] ?? key;
}

async function setLanguage(language) {
    if (!["ru", "en"].includes(language)) {
        language = "ru";
    }

    const response = await fetch(
        `/static/locales/${language}.json`,
        { cache: "no-store" }
    );

    if (!response.ok) {
        throw new Error("Translation loading failed");
    }

    translations = await response.json();
    currentLanguage = language;

    try {
        localStorage.setItem("asm_language", language);
    } catch (error) {
        console.warn(error);
    }

    document.documentElement.lang = language;

    document.querySelectorAll("[data-i18n]").forEach(node => {
        node.textContent = t(node.dataset.i18n);
    });

    document.querySelectorAll("[data-lang]").forEach(button => {
        const active = button.dataset.lang === language;

        button.classList.toggle("lang-active", active);
        button.setAttribute("aria-pressed", String(active));
    });

    document.dispatchEvent(new Event("languageChanged"));
}

async function initLanguage() {
    document.querySelectorAll("[data-lang]").forEach(button => {
        button.addEventListener("click", async () => {
            try {
                await setLanguage(button.dataset.lang);
            } catch (error) {
                console.error(error);
            }
        });
    });

    await setLanguage(currentLanguage);
}

const mobileMenu = document.getElementById("mobile-menu");
if (mobileMenu) mobileMenu.addEventListener("change", () => { if (mobileMenu.value) location.assign(mobileMenu.value); });


// Visual preference only; never contacts Manager or changes printer settings.
(() => {
    const button=document.getElementById("theme-switch");
    let theme="dark";
    try {if(localStorage.getItem("x4_theme")==="light")theme="light";} catch {}
    function renderTheme(){
        document.documentElement.dataset.theme=theme;
        if(!button)return;
        const key=theme==="dark"?"theme_light":"theme_dark";
        button.dataset.i18n=key;
        button.textContent=t(key);
        button.setAttribute("aria-pressed",String(theme==="light"));
    }
    if(button)button.addEventListener("click",()=>{
        theme=theme==="dark"?"light":"dark";
        try{localStorage.setItem("x4_theme",theme);}catch{}
        renderTheme();
    });
    document.addEventListener("languageChanged",renderTheme);
    renderTheme();
})();
