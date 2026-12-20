  function refreshReport() {
    var labels = {...translations[activeLanguage], ...local["system-diagnostics"][activeLanguage]};
    var status = document.getElementById("report-status");
    var model = document.getElementById("report-model")?.value;
    var url = "/api/report" + (model ? "?model=" + encodeURIComponent(model) : "");
    status.textContent = labels.reportLoading;
    var reportButton=document.getElementById("run-report");
    var progress=typeof x4BeginOperation==="function"?x4BeginOperation(reportButton,labels.reportLoading,activeLanguage==="ru"?"Выполняется…":"Working…"):null;
    reportButton.disabled=true;
    fetch(url, { cache: "no-store", headers: { "Accept": "application/json" } })
      .then(function (response) {
        if (!response.ok) throw new Error("status");
        return response.json();
      })
      .then(function (report) {
        var summary = document.getElementById("report-summary");
        var services = document.getElementById("report-services");
        var findings = document.getElementById("report-findings");
        var linux = report.system || {};
        var serviceMap = report.printer_services || {};
        lastPrinterServices = serviceMap;
        summary.replaceChildren();
        var modes = document.getElementById("report-modes");
        services.replaceChildren();
        modes.replaceChildren();
        findings.replaceChildren();
        addReportRow(summary, labels.reportLinux, [linux.os_name, linux.os_version_id, linux.architecture].filter(Boolean).join(" · "));
        addReportRow(summary, labels.reportModel, report.printer_model && report.printer_model.value ? report.printer_model.value : labels.unknown);
        addReportRow(summary, labels.reportCompatibility, reportText(report.compatibility_preview && report.compatibility_preview.status, labels));
        addReportRow(summary, labels.reportManager, reportText(report.manager && report.manager.state, labels));
        addReportRow(summary, labels.reportDecision, reportText(report.installer_preview && report.installer_preview.decision, labels));
        addReportRow(summary, labels.reportReadiness, reportText(report.installer_preview && report.installer_preview.readiness, labels));
        addReportRow(summary, labels.reportNginx, reportText(report.nginx_preflight && report.nginx_preflight.state, labels));
        updateServicePill("klipper-service-state", serviceMap.klipper, labels);
        updateServicePill("screen-service-state", serviceMap.screen_client, labels);
        summary.hidden = false;
        var modesTitle = document.createElement("h3");
        modesTitle.textContent = labels.reportModes;
        modes.appendChild(modesTitle);
        var previewNote = document.createElement("p");
        previewNote.className = "muted";
        previewNote.textContent = labels.modePreviewOnly;
        modes.appendChild(previewNote);
        var modeNames = { clean_install: labels.modeClean, test_install: labels.modeTestInstall, update: labels.modeUpdate, core_recovery: labels.modeRecovery, printer_stack_check: labels.modePrinterStackCheck, printer_stack_recovery: labels.modePrinterStackRecovery, full_reinstall: labels.modeReinstall, remove: labels.modeRemove };
        var candidateModes = report.installer_preview && report.installer_preview.candidate_modes || [];
        if (!candidateModes.length) {
          var noModes = document.createElement("p");
          noModes.className = "muted";
          noModes.textContent = labels.noModes;
          modes.appendChild(noModes);
        } else {
          var modeList = document.createElement("ul");
          modeList.className = "mode-list";
          candidateModes.forEach(function (mode) {
            var item = document.createElement("div");
            var readiness = report.installer_preview.mode_readiness && report.installer_preview.mode_readiness[mode] || {};
            var stateLabel = readiness.status === "blocked" ? labels.modeBlocked : readiness.status === "confirmation_or_action_required" ? labels.modeNeedsConfirmation : labels.modeExecutorMissing;
            item.textContent = (modeNames[mode] || mode) + " — " + stateLabel;
            if (mode === "test_install") {
              var warning = document.createElement("p");
              warning.className = "mode-warning";
              warning.textContent = labels.modeTestWarning;
              item.appendChild(warning);
            }
            var pending = readiness.pending_requirements || readiness.blocked_requirements || [];
            if (pending.length) {
              var detail = document.createElement("ul");
              pending.forEach(function (requirement) {
                var detailItem = document.createElement("li");
                detailItem.textContent = labels.requirements[requirement] || requirement;
                detail.appendChild(detailItem);
              });
              item.appendChild(detail);
            }
            modeList.appendChild(item);
          });
          modes.appendChild(modeList);
        }
        modes.hidden = false;
        var serviceTitle = document.createElement("h3");
        serviceTitle.textContent = labels.reportServices;
        services.appendChild(serviceTitle);
        var serviceKeys = Object.keys(serviceMap);
        if (!serviceKeys.length) {
          var empty = document.createElement("p");
          empty.className = "muted";
          empty.textContent = labels.noServiceData;
          services.appendChild(empty);
        } else {
          serviceKeys.forEach(function (key) {
            var line = document.createElement("p");
            var service = serviceMap[key] || {};
            line.textContent = key.replace(/_/g, " ") + ": " + (labels.serviceStates[service.active_state] || service.active_state || service.load_state || labels.unknown);
            services.appendChild(line);
          });
        }
        services.hidden = false;
        var notes = [];
        if (report.compatibility_preview && report.compatibility_preview.reason) notes.push(report.compatibility_preview.reason);
        if (report.adapter_resolution && report.adapter_resolution.reason) notes.push(report.adapter_resolution.reason);
        notes = notes.concat(report.manager && report.manager.diagnostic_findings || [], report.installer_preview && report.installer_preview.reasons || []);
        var heading = document.createElement("strong");
        heading.textContent = labels.reportFindings;
        findings.appendChild(heading);
        if (!notes.length) {
          var noNotes = document.createElement("li");
          noNotes.textContent = labels.noFindings;
          findings.appendChild(noNotes);
        } else {
          notes.forEach(function (note) {
            var item = document.createElement("div");
            item.textContent = note;
            findings.appendChild(item);
          });
        }
        findings.hidden = false;
        var readOnly = document.createElement("p");
        readOnly.className = "muted report-readonly";
        readOnly.textContent = labels.readOnlyNotice;
        services.appendChild(readOnly);
        status.textContent = "";
      })
      .catch(function () {
        status.textContent = labels.reportError;
      })
      .finally(function () {
        progress?.finish();
        reportButton.disabled=false;
      });
  }

