(() => {
  const button = document.getElementById("manager-uninstall-open");
  const dialog = document.getElementById("manager-uninstall-dialog");
  const form = document.getElementById("manager-uninstall-form");
  const input = document.getElementById("manager-uninstall-confirmation");
  const status = document.getElementById("manager-uninstall-status");
  const cancel = document.getElementById("manager-uninstall-cancel");
  if (!button || !dialog || !form) return;
  button.addEventListener("click", () => { status.textContent = ""; form.reset(); dialog.showModal(); });
  cancel.addEventListener("click", () => dialog.close());
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const language = document.querySelector('[data-i18n="uninstall_phrase"]').textContent.trim();
    const english = language === "REMOVE X4 MANAGER";
    if (input.value.trim() !== language) {
      status.dataset.i18n = "uninstall_mismatch";
      status.textContent = english ? "The confirmation phrase does not match." : "Фраза подтверждения не совпадает.";
      return;
    }
    const submit = form.querySelector('[type="submit"]');
    submit.disabled = true;
    input.disabled = true;
    status.dataset.i18n = "uninstall_starting";
    status.textContent = english ? "Starting removal…" : "Запускается удаление…";
    try {
      const response = await fetch("/api/manager/uninstall", {
        method: "POST",
        headers: {"Content-Type":"application/json","X-X4-Request":"local"},
        body: JSON.stringify({confirmation: language})
      });
      if (!response.ok) throw new Error("request rejected");
      form.innerHTML = '<h2>' + (english ? "X4 Manager removal started" : "Удаление X4 Manager запущено") + '</h2><p>' + (english ? "The printer services will continue running." : "Службы принтера продолжат работу.") + '</p>';
    } catch (_) {
      submit.disabled = false;
      input.disabled = false;
      status.dataset.i18n = "uninstall_error";
      status.textContent = english ? "Could not start removal. The installation was not removed." : "Не удалось запустить удаление. Установка не удалена.";
    }
  });
})();