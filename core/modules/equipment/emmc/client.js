  function formatStorageBytes(value) {
    if (typeof value !== "number" || !isFinite(value) || value < 0) return "—";
    var amount = value;
    var units = ["B", "KiB", "MiB", "GiB", "TiB"];
    var unitIndex = 0;
    while (amount >= 1024 && unitIndex < units.length - 1) {
      amount /= 1024;
      unitIndex += 1;
    }
    var locale = activeLanguage === "ru" ? "ru-RU" : "en-US";
    return new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(amount) + " " + units[unitIndex];
  }

  function updateRootStorage(storage) {
    lastRootFilesystem = storage;
    var meter = document.getElementById("root-storage-meter");
    var valid = storage?.mountpoint === "/" && Number.isFinite(storage.total_bytes) &&
      Number.isFinite(storage.used_bytes) && storage.total_bytes > 0 && storage.used_bytes >= 0;
    var fraction = valid ? Math.min(1, storage.used_bytes / storage.total_bytes) : 0;
    meter.value = fraction * 100;
    meter.hidden = !valid;
    displayValue("root-storage-percent", valid ? new Intl.NumberFormat(activeLanguage, {style: "percent"}).format(fraction) : "—");
    if (!storage || storage.mountpoint !== "/" || storage.backing_device_confirmed !== false) {
      displayValue("root-storage-used", "—");
      displayValue("root-storage-total", "—");
      displayValue("root-storage-available", "—");
      displayValue("root-storage-mount", "—");
      return;
    }
    displayValue("root-storage-used", formatStorageBytes(storage.used_bytes), "—");
    displayValue("root-storage-total", formatStorageBytes(storage.total_bytes), "—");
    displayValue("root-storage-available", formatStorageBytes(storage.available_bytes), "—");
    displayValue("root-storage-mount", storage.mountpoint, "—");
  }

