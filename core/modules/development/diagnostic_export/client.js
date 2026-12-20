  function initializeDataSelection() {
    var key = "x4-manager-diagnostic-selection";
    var checkboxes = Array.prototype.slice.call(document.querySelectorAll('input[name="diagnostic-item"]'));
    var saved = getPreference(key);
    if (saved) {
      try {
        var selected = JSON.parse(saved);
        if (Array.isArray(selected)) {
          checkboxes.forEach(function (box) { box.checked = selected.indexOf(box.value) !== -1; });
        }
      } catch (_error) { /* default to the displayed checked choices */ }
    }
    var saveButton = document.getElementById("save-data-selection");
    var downloadButton = document.getElementById("download-diagnostic-bundle");
    var status = document.getElementById("data-selection-status");
    if (!saveButton || !downloadButton || !status) return;

    function currentSelection() {
      return checkboxes.filter(function (box) { return box.checked; }).map(function (box) { return box.value; });
    }

    saveButton.addEventListener("click", function () {
      setPreference(key, JSON.stringify(currentSelection()));
      status.dataset.saved = "true";
      status.textContent = translations[activeLanguage].selectionSaved;
    });

    downloadButton.addEventListener("click", function () {
      var labels = {...translations[activeLanguage], ...local["development-diagnostic-export"][activeLanguage]};
      var selected = currentSelection();
      if (!selected.length) {
        status.textContent = labels.nothingSelected;
        return;
      }
      setPreference(key, JSON.stringify(selected));
      var progress=typeof x4BeginOperation==="function"?x4BeginOperation(downloadButton,activeLanguage==="ru"?"Сбор диагностических данных…":"Collecting diagnostics…",activeLanguage==="ru"?"Выполняется…":"Working…"):null;
      downloadButton.disabled = true;
      status.textContent = labels.downloadInProgress;
      var bundle = {
        format: "x4-manager-diagnostic-selection-v1",
        created_at: new Date().toISOString(),
        selected: selected,
        included: {},
        not_included: ["klipper_log", "moonraker_log", "screen_log", "printer_configuration"],
        note: "Diagnostics collected from the local Manager API."
      };
      var tasks = [];
      if (selected.indexOf("system") !== -1) {
        tasks.push(fetch("/api/system", { cache: "no-store", headers: { "Accept": "application/json" } })
          .then(function (response) { if (!response.ok) throw new Error("system"); return response.json(); })
          .then(function (data) { bundle.included.system = data; }));
      }
      if (selected.indexOf("manager") !== -1 || selected.indexOf("services") !== -1) {
        var model = document.getElementById("report-model")?.value;
        var reportUrl = "/api/report" + (model ? "?model=" + encodeURIComponent(model) : "");
        tasks.push(fetch(reportUrl, { cache: "no-store", headers: { "Accept": "application/json" } })
          .then(function (response) { if (!response.ok) throw new Error("report"); return response.json(); })
          .then(function (report) {
            if (selected.indexOf("manager") !== -1) {
              bundle.included.manager = {
                manager: report.manager,
                installer_preview: report.installer_preview,
                compatibility_preview: report.compatibility_preview,
                adapter_resolution: report.adapter_resolution,
                nginx_preflight: report.nginx_preflight
              };
            }
            if (selected.indexOf("services") !== -1) bundle.included.services = report.printer_services || {};
          }));
      }
      Promise.all(tasks).then(function () {
        progress?.set(activeLanguage==="ru"?"Формирование и сохранение файла…":"Preparing and saving the file…");
        var blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
        var objectUrl = URL.createObjectURL(blob);
        var link = document.createElement("a");
        link.href = objectUrl;
        link.download = "x4-manager-diagnostic-" + bundle.created_at.slice(0, 10) + ".json";
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.setTimeout(function () { URL.revokeObjectURL(objectUrl); }, 1000);
        status.dataset.saved = "true";
        status.textContent = labels.downloadSuccess;
      }).catch(function () {
        status.textContent = labels.downloadFailure;
      }).finally(function () {
        progress?.finish();
        downloadButton.disabled = false;
      });
    });
  }

