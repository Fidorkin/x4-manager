(function () {
  "use strict";

  var translations = {
    ru: {
      home: "Главная", system: "Система", equipment: "Оборудование", development: "Помощь в разработке", settings: "Настройки менеджера", core: "Ядро", workspace: "Рабочий стол", about: "О проекте", managerTitle: "X4 Manager", aboutText: "Локальная панель управления и диагностики принтера. Ядро определяет среду Linux и подключает подходящие модули.", previewNote: "Сейчас доступна базовая диагностика. Установка и изменение системы пока отключены.", currentSystem: "Текущая система", linuxVersion: "Версия Linux", architecture: "Архитектура", details: "Подробнее о системе →", printer: "Принтер", boardNote: "Название платы — только наблюдение. Модель принтера нужно подтвердить вручную.", compatibility: "Совместимость", notVerified: "Не проверена", nextSteps: "Следующие возможности", modulesExtensions: "Модули и расширения", systemModule: "Система", systemModuleText: "Информация о Linux и компонентах принтера.", available: "Доступно", lifecycle: "Установщик", lifecycleText: "Установка, восстановление, переустановка и удаление.", inDevelopment: "В разработке", modules: "Модули", operatingSystem: "Операционная система", distribution: "Дистрибутив", version: "Версия", codename: "Кодовое имя", kernel: "Ядро Linux", runtime: "Среда", pythonNote: "Версия среды, в которой запущено ядро X4 Manager.", printerService: "Служба принтера", servicePending: "Нажмите «Обновить диагностику» ниже, чтобы проверить службы Klipper и Moonraker.", notChecked: "Не проверено", webInterface: "Веб-интерфейс", fluiddPending: "Подключение Fluidd будет добавлено отдельным расширением.", storage: "Накопитель", storagePending: "Сведения будут отображаться после проверки модели и накопителя.", screen: "Экран", screenClient: "Экранный клиент", screenPending: "Нажмите «Обновить диагностику» ниже, чтобы проверить экранную службу X4 Plus.", sensors: "Датчики", sensorStatus: "Состояние датчиков", sensorsPending: "Модуль датчиков запланирован.", planned: "Запланировано", extension: "Расширение", sendData: "Отправить данные принтера", sendDataText: "Перед отправкой пользователь сможет выбрать, какие диагностические сведения включить.", notReady: "Расширение пока не подключено; данные не собираются и не отправляются.", preferences: "Предпочтения", appearance: "Внешний вид", theme: "Тема", themeText: "Выберите светлое или тёмное оформление.", switchTheme: "Переключить тему", localRuntime: "Локальное ядро X4 Manager", loading: "Загрузка…", unknown: "Не определён", offline: "Нет связи", online: "На связи", openingMenu: "Открыть меню", closeMenu: "Закрыть меню", collapseMenu: "Свернуть", expandMenu: "Развернуть", collapseCard: "Свернуть карточку", expandCard: "Развернуть карточку", connecting: "Подключение…", systemError: "Данные системы недоступны"
    },
    en: {
      home: "Home", system: "System", equipment: "Equipment", development: "Development help", settings: "Manager settings", core: "Core", workspace: "Workspace", about: "About", managerTitle: "X4 Manager", aboutText: "A local printer management and diagnostic panel. The core identifies the Linux environment and connects suitable modules.", previewNote: "Basic diagnostics are available now. Installation and system changes are disabled.", currentSystem: "Current system", linuxVersion: "Linux version", architecture: "Architecture", details: "System details →", printer: "Printer", boardNote: "The board name is only an observation. Confirm the printer model manually.", compatibility: "Compatibility", notVerified: "Not verified", nextSteps: "Coming capabilities", modulesExtensions: "Modules and extensions", systemModule: "System", systemModuleText: "Linux and printer component information.", available: "Available", lifecycle: "Installer", lifecycleText: "Install, recover, reinstall, and remove.", inDevelopment: "In development", modules: "Modules", operatingSystem: "Operating system", distribution: "Distribution", version: "Version", codename: "Codename", kernel: "Linux kernel", runtime: "Runtime", pythonNote: "Runtime used by the X4 Manager core.", printerService: "Printer service", servicePending: "Click “Refresh diagnostics” below to check Klipper and Moonraker services.", notChecked: "Not checked", webInterface: "Web interface", fluiddPending: "Fluidd integration will be added as a separate extension.", storage: "Storage", storagePending: "Storage details will appear after the model and device are verified.", screen: "Screen", screenClient: "Screen client", screenPending: "Click “Refresh diagnostics” below to check the X4 Plus screen service.", sensors: "Sensors", sensorStatus: "Sensor status", sensorsPending: "The sensor module is planned.", planned: "Planned", extension: "Extension", sendData: "Send printer data", sendDataText: "Before sending, the user will be able to choose which diagnostic details to include.", notReady: "The extension is not connected yet; no data is collected or sent.", preferences: "Preferences", appearance: "Appearance", theme: "Theme", themeText: "Choose a light or dark appearance.", switchTheme: "Switch theme", localRuntime: "Local X4 Manager core", loading: "Loading…", unknown: "Not identified", offline: "Offline", online: "Online", openingMenu: "Open menu", closeMenu: "Close menu", collapseMenu: "Collapse", expandMenu: "Expand", collapseCard: "Collapse card", expandCard: "Expand card", connecting: "Connecting…", systemError: "System data is unavailable"
    }
  };

  Object.assign(translations.ru, {
    versionHistory: "История версий", coreVersionTitle: "Ядро X4 Manager", apiVersionTitle: "API", installerVersionTitle: "Установщик", currentVersion: "Текущая версия", publishedOn: "Опубликовано", printerConnection: "Подключение к принтеру", unpublishedCore: "Сборка разработки; дата публикации не назначена.", unpublishedApi: "Версия API включена в сборку; отдельная публикация не выпускалась.", sourceRevision: "Ревизия исходного кода", noPublishedHistory: "История опубликованных версий появится после выпуска первого релиза.", closeVersionDialog: "Закрыть", versionDialogLabel: "История версий ядра, API и установщика", sshGuide: "Подключение к принтеру", puttyTitle: "PuTTY и SSH", puttyIntro: "Иллюстрация показывает, какие параметры выбрать для подключения к принтеру в локальной сети.", puttyImageCaption: "Пример окна PuTTY; у принтера укажите его фактический IP-адрес.", puttyStepIp: "Найдите IP-адрес принтера в Fluidd или в списке устройств роутера.", puttyStepConnect: "Укажите IP-адрес, порт 22 и тип соединения SSH, затем нажмите Open.", puttyStepLogin: "Войдите под пользователем mks. При вводе пароля символы не отображаются.", puttyStepCheck: "Для чтения сведений о системе выполните команды:", puttyInstallStatus: "Это подготовка SSH, а не установка Manager. Команды установки появятся после реализации и проверки установщика.", sourceRevisionUnavailable: "Ревизия не включена в метаданные сборки.",
    dataScopeNote: "В пакет входят только сведения о системе, диагностика Manager и состояние служб. Журналы и файлы конфигурации пока не включены.", downloadDiagnostic: "Сформировать и скачать отчёт", downloadInProgress: "Сбор выбранных сведений…", downloadSuccess: "Отчёт скачан на это устройство. Данные не отправлялись.", downloadFailure: "Не удалось сформировать отчёт.", nothingSelected: "Выберите хотя бы один пункт.",
    usedSpace: "Занято", totalSpace: "Всего", availableSpace: "Доступно", rootPartition: "Раздел", storageNote: "Это данные файловой системы /; тип физического накопителя не подтверждён.",
    firmware: "Прошивка", firmwareTitle: "Прошивка платы", firmwarePending: "Версия прошивки платы пока не проверялась. Обновление прошивки здесь не выполняется.", sendDataSelection: "Что включить в диагностический пакет", sendSystem: "Сведения о Linux, Python и архитектуре", sendManager: "Отчёт диагностики X4 Manager", sendServices: "Состояние служб Klipper, Moonraker и экрана", sendKlipperLog: "Журнал Klipper", sendMoonrakerLog: "Журнал Moonraker", sendScreenLog: "Журнал экранного клиента", sendPrinterConfig: "Конфигурация принтера и макросы", configPrivacyNote: "Файлы конфигурации могут содержать пароли и токены. Перед будущей отправкой их нужно будет просмотреть.", saveSelection: "Сохранить выбор", selectionNotSaved: "Настройки выбора хранятся только в этом браузере.", selectionSaved: "Выбор сохранён в этом браузере. Данные не отправлялись.",
    orderSettings: "Порядок модулей и карточек", orderHelp: "Перетащите строку за значок с девятью точками. На телефоне используйте стрелки.", moduleOrder: "Порядок модулей", cardOrder: "Карточки раздела", reorderUp: "Переместить вверх", reorderDown: "Переместить вниз",
    diagnostics: "Диагностика", hostReport: "Состояние и совместимость",
    modelConfirmationNote: "Выберите модель принтера вручную. Название платы само по себе её не подтверждает.",
    printerModel: "Модель принтера", modelUnknown: "Не подтверждена",
    runDiagnostics: "Обновить диагностику", reportNotRun: "Диагностика ещё не запускалась.",
    reportLoading: "Сбор локальных сведений…", reportError: "Не удалось получить диагностический отчёт.",
    reportLinux: "Linux", reportModel: "Подтверждённая модель", reportCompatibility: "Совместимость",
    reportManager: "Установка X4 Manager", reportNginx: "Веб-интерфейс Nginx", reportDecision: "Решение установщика",
    reportReadiness: "Готовность операций",
    reportModes: "Предварительно доступные режимы", noModes: "Для текущего состояния вариант установки не предложен.", modeClean: "Чистая установка", modeTestInstall: "Тестовая установка", modeTestWarning: "Только для запланированной, ещё не проверенной комбинации. Установка не означает подтверждение совместимости.", modeUpdate: "Обновление", modeRecovery: "Восстановление ядра", modePrinterStackCheck: "Проверка Klipper, Moonraker и Fluidd", modePrinterStackRecovery: "Восстановление Klipper, Moonraker и Fluidd", modeReinstall: "Полная переустановка", modeRemove: "Удаление X4 Manager", modePreviewOnly: "Отчёт только показывает состояние. Для действий используйте PuTTY установщик из комплекта.", modeBlocked: "Есть блокирующие проверки", modeNeedsConfirmation: "Нужны проверки и подтверждение", modeExecutorMissing: "Проверки пройдены; запустите PuTTY установщик для подтверждения",
    requirements: { root_privileges: "Нужны права администратора", confirm_printer_model: "Нужно вручную подтвердить модель принтера", confirm_linux_release: "Нужно вручную подтвердить определённую версию Linux", confirm_architecture: "Нужно вручную подтвердить архитектуру принтера", accept_unverified_compatibility: "Нужно явно принять риск непроверенной совместимости", linux_adapter_available: "Нет подходящего адаптера Linux", verify_linux_adapter: "Нужно проверить адаптер Linux", nginx_proxy_ready: "Прокси Nginx нельзя безопасно подключить к активному веб-интерфейсу", python_runtime_compatible: "Версия Python не подходит", service_unit_template_valid: "Шаблон службы не прошёл проверку", systemd_version_compatible: "Версия systemd не подходит", service_identity_available: "Нет безопасного системного пользователя службы", compatibility_verified: "Совместимость этой модели и Linux ещё не подтверждена испытаниями", check_compatibility_evidence: "Нужно проверить доказательства совместимости", confirm_install_target: "Нужно подтвердить цель установки", confirm_no_existing_manager_installation: "Нужно подтвердить отсутствие другой установки X4 Manager", manager_owned_scope_verified: "Область файлов X4 Manager не подтверждена манифестом", backup_created: "Нужна проверенная резервная копия", factory_archive_available: "Заводской архив будет загружен и проверен при запуске режима", backup_offered_or_skipped: "Нужно выбрать резервное копирование или отказ от него", explicit_confirmation: "Нужно явное подтверждение действия", healthy_manager: "Текущий X4 Manager не прошёл проверку состояния", recognized_manager_installation: "Существующая установка не распознана", manual_diagnosis: "Требуется ручная диагностика", repair_core_package: "Пакет ядра неполный или некорректный" },
    reportServices: "Службы принтера", reportFindings: "Замечания диагностики",
    noServiceData: "Службы для выбранной модели не определены.", noFindings: "Замечаний нет.",
    readOnlyNotice: "Отчёт только читает сведения. Он не меняет файлы, службы, прошивку или настройки принтера.",
    serviceStates: { active: "Работает", inactive: "Остановлена", failed: "Ошибка", activating: "Запускается", deactivating: "Останавливается", unknown: "Не определено" },
    statusLabels: { supported_unverified: "В плане, не проверена", planned_not_verified: "В плане, не проверена", not_in_target_plan: "Не входит в план проверки", verified: "Проверена", blocked: "Заблокировано", invalid_verification_record: "Запись проверки некорректна", core_revision_unknown: "Ревизия ядра неизвестна", tested_on_another_core_revision: "Проверена другая ревизия ядра", unsupported: "Не поддерживается", unknown: "Не определена", ready: "Готово", gates_satisfied_for_explicit_installer_confirmation: "Проверки пройдены; требуется подтверждение в PuTTY установщике", diagnostic_only: "Только диагностика", clean_install_candidate: "Возможна чистая установка (предварительно)", installed_and_responding: "Установлен и отвечает", installed_but_needs_recovery: "Установлен, требуется восстановление", healthy: "Работает", unavailable: "Недоступно", installation_markers_found: "Найдены признаки установки", possible_partial_installation: "Возможно, установлена частично", no_standard_installation_markers_found: "В стандартных местах не найдена" }
  });
  Object.assign(translations.en, {
    versionHistory: "Version history", coreVersionTitle: "X4 Manager core", apiVersionTitle: "API", installerVersionTitle: "Installer", currentVersion: "Current version", publishedOn: "Published", printerConnection: "Printer connection", unpublishedCore: "Development build; no publication date is assigned.", unpublishedApi: "The API version is included in this build; no separate release has been published.", sourceRevision: "Source revision", noPublishedHistory: "Published version history will appear after the first release.", closeVersionDialog: "Close", versionDialogLabel: "Core, API and installer version history", sshGuide: "Connect to the printer", puttyTitle: "PuTTY and SSH", puttyIntro: "This illustration shows the settings to use when connecting to the printer on your local network.", puttyImageCaption: "Example PuTTY window; enter the printer's actual IP address.", puttyStepIp: "Find the printer IP address in Fluidd or your router's device list.", puttyStepConnect: "Enter the IP address, port 22, and SSH connection type, then click Open.", puttyStepLogin: "Sign in as mks. Password characters are not displayed while typing.", puttyStepCheck: "Run these commands to read system details:", puttyInstallStatus: "These steps prepare an SSH connection; they do not install Manager. Installation commands will appear after the installer is implemented and checked.", sourceRevisionUnavailable: "No source revision is included in build metadata.",
    dataScopeNote: "The package includes system details, the Manager report, and service states. Logs and configuration files are not included yet.", downloadDiagnostic: "Create and download report", downloadInProgress: "Collecting the selected details…", downloadSuccess: "Report downloaded to this device. No data was sent.", downloadFailure: "Could not create the report.", nothingSelected: "Select at least one item.",
    usedSpace: "Used", totalSpace: "Total", availableSpace: "Available", rootPartition: "Mount point", storageNote: "These figures describe the / filesystem; the physical storage device is not confirmed.",
    firmware: "Firmware", firmwareTitle: "Controller firmware", firmwarePending: "The controller firmware version has not been checked. Firmware is not updated here.", sendDataSelection: "Choose what to include in a diagnostic package", sendSystem: "Linux, Python, and architecture details", sendManager: "X4 Manager diagnostic report", sendServices: "Klipper, Moonraker, and screen service states", sendKlipperLog: "Klipper log", sendMoonrakerLog: "Moonraker log", sendScreenLog: "Screen client log", sendPrinterConfig: "Printer configuration and macros", configPrivacyNote: "Configuration files may contain passwords or tokens. They will need review before any future upload.", saveSelection: "Save selection", selectionNotSaved: "Selection preferences are stored only in this browser.", selectionSaved: "Selection saved in this browser. No data was sent.",
    orderSettings: "Module and card order", orderHelp: "Drag a row by the nine-dot handle. On phones, use the arrows.", moduleOrder: "Module order", cardOrder: "Cards in section", reorderUp: "Move up", reorderDown: "Move down",
    diagnostics: "Diagnostics", hostReport: "State and compatibility",
    modelConfirmationNote: "Select the printer model manually. The board name alone does not confirm it.",
    printerModel: "Printer model", modelUnknown: "Not confirmed",
    runDiagnostics: "Refresh diagnostics", reportNotRun: "Diagnostics have not run yet.",
    reportLoading: "Collecting local information…", reportError: "Could not retrieve the diagnostic report.",
    reportLinux: "Linux", reportModel: "Confirmed model", reportCompatibility: "Compatibility",
    reportManager: "X4 Manager installation", reportNginx: "Nginx web access", reportDecision: "Installer decision",
    reportReadiness: "Operation readiness",
    reportModes: "Candidate modes", noModes: "No installation option is suggested for the current state.", modeClean: "Clean install", modeTestInstall: "Test install", modeTestWarning: "Only for a planned, unverified combination. Installing does not approve compatibility.", modeUpdate: "Update", modeRecovery: "Core recovery", modePrinterStackCheck: "Check Klipper, Moonraker and Fluidd", modePrinterStackRecovery: "Restore Klipper, Moonraker and Fluidd", modeReinstall: "Full reinstall", modeRemove: "Remove X4 Manager", modePreviewOnly: "This report only shows status. Use the PuTTY installer from the kit for actions.", modeBlocked: "Blocking checks remain", modeNeedsConfirmation: "Checks and confirmation required", modeExecutorMissing: "Checks pass; use the PuTTY installer to confirm",
    requirements: { root_privileges: "Administrator privileges are required", confirm_printer_model: "Confirm the printer model manually", confirm_linux_release: "Manually confirm the detected Linux release", confirm_architecture: "Manually confirm the detected printer architecture", accept_unverified_compatibility: "Explicitly accept the unverified compatibility risk", linux_adapter_available: "No matching Linux adapter", verify_linux_adapter: "Verify the Linux adapter", nginx_proxy_ready: "Nginx cannot safely expose the Manager web interface", python_runtime_compatible: "Python version is not supported", service_unit_template_valid: "Service unit template did not pass validation", systemd_version_compatible: "systemd version is not supported", service_identity_available: "No safe service identity is available", compatibility_verified: "This printer and Linux combination has not been verified by testing", check_compatibility_evidence: "Check compatibility evidence", confirm_install_target: "Confirm the installation target", confirm_no_existing_manager_installation: "Confirm no other X4 Manager installation exists", manager_owned_scope_verified: "The Manager file scope is not confirmed by its manifest", backup_created: "A verified backup is required", factory_archive_available: "The pinned factory archive will be downloaded and checked when recovery starts", backup_offered_or_skipped: "Choose whether to create a backup", explicit_confirmation: "Explicit action confirmation is required", healthy_manager: "The current Manager health check failed", recognized_manager_installation: "The existing installation is not recognized", manual_diagnosis: "Manual diagnosis is required", repair_core_package: "The core package is incomplete or invalid" },
    reportServices: "Printer services", reportFindings: "Diagnostic notes",
    noServiceData: "No services are defined for the selected model.", noFindings: "No notes.",
    readOnlyNotice: "This report only reads system information. It does not change files, services, firmware, or printer settings.",
    serviceStates: { active: "Active", inactive: "Inactive", failed: "Failed", activating: "Starting", deactivating: "Stopping", unknown: "Unknown" },
    statusLabels: { supported_unverified: "Planned, unverified", planned_not_verified: "Planned, unverified", not_in_target_plan: "Not in validation plan", verified: "Verified", blocked: "Blocked", invalid_verification_record: "Invalid verification record", core_revision_unknown: "Core revision unknown", tested_on_another_core_revision: "Tested on another core revision", unsupported: "Unsupported", unknown: "Unknown", ready: "Ready", gates_satisfied_for_explicit_installer_confirmation: "Checks pass; confirmation is required in the PuTTY installer", diagnostic_only: "Diagnostics only", clean_install_candidate: "Clean install candidate (preview)", installed_and_responding: "Installed and responding", installed_but_needs_recovery: "Installed, recovery needed", healthy: "Healthy", unavailable: "Unavailable", installation_markers_found: "Installation markers found", possible_partial_installation: "Possible partial installation", no_standard_installation_markers_found: "Not found in standard paths" }
  });

  var root = document.documentElement;
  var shell = document.getElementById("app-shell");
  function getPreference(key) {
    try { return window.localStorage.getItem(key); } catch (_error) { return null; }
  }
  function setPreference(key, value) {
    try { window.localStorage.setItem(key, value); } catch (_error) { /* preference remains session-only */ }
  }
  var activeLanguage = getPreference("x4-language") || "ru";
  var lastPrinterServices = null;
  var lastRootFilesystem = null;

  function applyLanguage(language) {
    activeLanguage = translations[language] ? language : "ru";
    setPreference("x4-language", activeLanguage);
    root.lang = activeLanguage;
    document.querySelectorAll("[data-i18n]").forEach(function (element) {
      var value = translations[activeLanguage][element.getAttribute("data-i18n")];
      if (value) element.textContent = value;
    });
    document.querySelectorAll("[data-language]").forEach(function (button) {
      button.classList.toggle("active", button.getAttribute("data-language") === activeLanguage);
    });
    var labels = translations[activeLanguage];
    document.getElementById("menu-button").setAttribute("aria-label", labels.openingMenu);
    document.getElementById("versions-button").setAttribute("aria-label", labels.versionDialogLabel);
    document.getElementById("version-dialog-close").setAttribute("aria-label", labels.closeVersionDialog);
    document.getElementById("connection-dialog-close").setAttribute("aria-label", labels.closeVersionDialog);
    document.getElementById("sidebar-backdrop").setAttribute("aria-label", labels.closeMenu);
    updateSidebarLabel();
    updateThemeLabel();
    updateConnectionLabel();
    updateCardLabels();
    if (lastPrinterServices) {
      updateServicePill("klipper-service-state", lastPrinterServices.klipper, labels);
      updateServicePill("screen-service-state", lastPrinterServices.screen_client, labels);
    }
    updatePageTitle();
    renderOrderSettings();
    updateRootStorage(lastRootFilesystem);
    var selectionStatus = document.getElementById("data-selection-status");
    if (selectionStatus && selectionStatus.dataset.saved === "true") selectionStatus.textContent = labels.selectionSaved;
  }

  function initializeCards() {
    document.querySelectorAll(".card").forEach(function (card, index) {
      var body = card.querySelector(".card-body");
      var header = card.querySelector(".card-header");
      if (!body || !header) return;
      body.id = "x4-card-body-" + index;
      var button = document.createElement("button");
      button.type = "button";
      button.className = "card-collapse";
      button.textContent = "▾";
      button.setAttribute("aria-controls", body.id);
      var preference = "x4-manager-collapsed-" + (card.dataset.orderId || index);
      var closed = getPreference(preference) === "true";
      body.hidden = closed;
      card.classList.toggle("is-collapsed", closed);
      button.textContent = closed ? "▸" : "▾";
      button.setAttribute("aria-expanded", String(!closed));
      button.addEventListener("click", function () {
        var expanded = this.getAttribute("aria-expanded") !== "false";
        this.setAttribute("aria-expanded", expanded ? "false" : "true");
        body.hidden = expanded;
        card.classList.toggle("is-collapsed", expanded);
        button.textContent = expanded ? "▸" : "▾";
        setPreference(preference, String(expanded));
        updateCardLabels();
      });
      if (card.dataset.orderId) {
        var version = document.createElement("button");
        version.type = "button";
        version.className = "card-version";
        version.textContent = "—";
        version.addEventListener("click", openVersions);
        header.appendChild(version);
      }
      header.appendChild(button);
    });
  }

  function updateCardLabels() {
    if (!translations[activeLanguage]) return;
    document.querySelectorAll(".card-version").forEach(function (button) {
      button.title = translations[activeLanguage].coreVersionTitle + " · " + translations[activeLanguage].versionHistory;
      button.setAttribute("aria-label", button.title + " " + button.textContent);
    });
    document.querySelectorAll(".card-collapse").forEach(function (button) {
      var expanded = button.getAttribute("aria-expanded") !== "false";
      button.setAttribute("aria-label", translations[activeLanguage][expanded ? "collapseCard" : "expandCard"]);
      button.title = translations[activeLanguage][expanded ? "collapseCard" : "expandCard"];
    });
  }

  function applyTheme(theme) {
    var selected = theme === "dark" ? "dark" : "light";
    root.setAttribute("data-theme", selected);
    setPreference("x4-theme", selected);
    updateThemeLabel();
  }

  function updateThemeLabel() {
    var light = root.getAttribute("data-theme") === "light";
    var button = document.getElementById("theme-button");
    var label = activeLanguage === "ru" ? (light ? "Тёмная тема" : "Светлая тема") :
      (light ? "Dark theme" : "Light theme");
    button.setAttribute("aria-label", label);
    button.title = label;
  }

  function updateSidebarLabel() {
    var labels = translations[activeLanguage];
    var collapsed = shell.classList.contains("sidebar-collapsed");
    var button = document.getElementById("collapse-button");
    button.setAttribute("aria-expanded", collapsed ? "false" : "true");
    button.setAttribute("aria-label", collapsed ? labels.expandMenu : labels.collapseMenu);
    button.querySelector(".collapse-label").textContent = collapsed ? labels.expandMenu : labels.collapseMenu;
  }

  function applySidebarState(collapsed, persist) {
    shell.classList.toggle("sidebar-collapsed", Boolean(collapsed));
    if (persist) setPreference("x4-sidebar-collapsed", collapsed ? "true" : "false");
    updateSidebarLabel();
  }

  function toggleTheme() {
    applyTheme(root.getAttribute("data-theme") === "dark" ? "light" : "dark");
  }

  function routePage() {
    var page = (window.location.hash || "#home").slice(1);
    if (page === "dev-help") page = "development";
    if (["home", "system", "equipment", "development", "settings"].indexOf(page) < 0) {
      page = "home";
      window.location.hash = "#home";
    }
    document.querySelectorAll(".page").forEach(function (section) {
      section.classList.toggle("active", section.getAttribute("data-view") === page);
    });
    document.querySelectorAll(".nav-item[data-page]").forEach(function (link) {
      var selected = link.getAttribute("data-page") === page;
      link.classList.toggle("active", selected);
      if (selected) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
    shell.classList.toggle("menu-editing", page === "settings");
    updatePageTitle();
    closeMobileMenu();
  }

  function updatePageTitle() {
    var page = (window.location.hash || "#home").slice(1);
    if (page === "dev-help") page = "development";
    var active = null;
    document.querySelectorAll(".nav-item[data-page]").forEach(function (link) {
      if (link.getAttribute("data-page") === page) active = link.querySelector(".nav-label");
    });
    var title = active ? active.textContent : translations[activeLanguage].home;
    document.getElementById("breadcrumb").textContent = title;
  }

  function updateConnectionLabel() {
    var text = translations[activeLanguage];
    document.getElementById("connection-label").textContent = connectionOnline ? text.online : (connectionKnown ? text.offline : text.connecting);
    document.getElementById("connection-dialog-state").textContent = document.getElementById("connection-label").textContent;
  }

  function closeMobileMenu() {
    shell.classList.remove("sidebar-open");
    document.getElementById("menu-button").setAttribute("aria-expanded", "false");
  }

  var connectionKnown = false;
  var connectionOnline = false;
  var dot = document.getElementById("connection-dot");

  function setConnection(isOnline) {
    connectionKnown = true;
    connectionOnline = isOnline;
    dot.classList.toggle("online", isOnline);
    dot.classList.toggle("offline", !isOnline);
    updateConnectionLabel();
  }

  function displayValue(id, value, fallback) {
    document.getElementById(id).textContent = value || fallback || "—";
  }

  function formatStorageBytes(value) {
    if (typeof value !== "number" || !isFinite(value) || value < 0) return "##";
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
    if (!storage || storage.mountpoint !== "/" || storage.backing_device_confirmed !== false) {
      displayValue("root-storage-used", "##");
      displayValue("root-storage-total", "##");
      displayValue("root-storage-available", "##");
      displayValue("root-storage-mount", "##");
      return;
    }
    displayValue("root-storage-used", formatStorageBytes(storage.used_bytes), "##");
    displayValue("root-storage-total", formatStorageBytes(storage.total_bytes), "##");
    displayValue("root-storage-available", formatStorageBytes(storage.available_bytes), "##");
    displayValue("root-storage-mount", storage.mountpoint, "##");
  }

  function refreshSystem() {
    fetch("/api/system", { cache: "no-store", headers: { "Accept": "application/json" } })
      .then(function (response) {
        if (!response.ok) throw new Error("status");
        return response.json();
      })
      .then(function (data) {
        var system = data.system || {};
        var runtime = data.runtime || {};
        setConnection(data.manager_id === "x4-manager");
        displayValue("core-version", data.version);
        displayValue("api-version", data.api_version);
        displayValue("installer-version", data.installer_version);
        displayValue("history-core-version", data.version);
        var releaseDate = document.getElementById("history-core-date");
        releaseDate.dateTime = data.core_published_on || "";
        releaseDate.textContent = data.core_published_on || "";
        document.getElementById("history-core-publication").hidden = !data.core_published_on;
        displayValue("history-api-version", data.api_version);
        displayValue("history-installer-version", data.installer_version);
        displayValue("history-source-commit", data.core_commit, translations[activeLanguage].sourceRevisionUnavailable);
        document.querySelectorAll(".card-version").forEach(function (button) {
          button.textContent = data.version ? "v" + data.version : "—";
        });
        updateCardLabels();
        displayValue("os-name", system.os_name, translations[activeLanguage].systemError);
        displayValue("os-version", system.os_version_id);
        displayValue("architecture", system.architecture);
        displayValue("board-name", system.device_tree_model, translations[activeLanguage].unknown);
        displayValue("sys-os-name", system.os_name);
        displayValue("sys-os-version", system.os_version_id);
        displayValue("sys-codename", system.os_codename);
        displayValue("sys-architecture", system.architecture);
        displayValue("sys-kernel", system.kernel);
        updateRootStorage(system.root_filesystem);
        displayValue("python-version", runtime.python);
        displayValue("footer-system", [system.os_name, system.os_version_id].filter(Boolean).join(" · "));
      })
      .catch(function () {
        setConnection(false);
        document.getElementById("os-name").textContent = translations[activeLanguage].systemError;
      });
  }

  function reportText(value, labels) {
    return labels.statusLabels[value] || value || labels.unknown;
  }

  function addReportRow(list, label, value) {
    var row = document.createElement("div");
    var term = document.createElement("dt");
    var description = document.createElement("dd");
    term.textContent = label;
    description.textContent = value || "—";
    row.appendChild(term);
    row.appendChild(description);
    list.appendChild(row);
  }

  function updateServicePill(id, service, labels) {
    var pill = document.getElementById(id);
    if (!pill) return;
    pill.classList.remove("status-neutral", "status-good", "status-bad");
    if (!service) {
      pill.textContent = translations[activeLanguage].notChecked;
      pill.classList.add("status-neutral");
      return;
    }
    var state = service.active_state || service.load_state || "unknown";
    pill.textContent = labels.serviceStates[state] || state;
    pill.classList.add(state === "active" ? "status-good" : state === "failed" ? "status-bad" : "status-neutral");
  }

  function refreshReport() {
    var labels = translations[activeLanguage];
    var status = document.getElementById("report-status");
    var model = document.getElementById("report-model").value;
    var url = "/api/report" + (model ? "?model=" + encodeURIComponent(model) : "");
    status.textContent = labels.reportLoading;
    document.getElementById("run-report").disabled = true;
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
            var item = document.createElement("li");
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
            line.textContent = key.replace(/_/g, " ") + ": " + (service.active_state || service.load_state || labels.unknown);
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
            var item = document.createElement("li");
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
        document.getElementById("run-report").disabled = false;
      });
  }

  var orderViews = ["home", "system", "equipment", "development"];
  var moduleOrderKey = "x4-manager-module-order";
  var cardOrderPrefix = "x4-manager-card-order-";
  var selectedOrderView = "home";

  function readOrder(key, defaults) {
    var saved = getPreference(key);
    if (!saved) return defaults.slice();
    try {
      var parsed = JSON.parse(saved);
      if (!Array.isArray(parsed)) return defaults.slice();
      var valid = parsed.filter(function (item, index) { return defaults.indexOf(item) !== -1 && parsed.indexOf(item) === index; });
      defaults.forEach(function (item) { if (valid.indexOf(item) === -1) valid.push(item); });
      return valid;
    } catch (_error) { return defaults.slice(); }
  }

  function moduleIds() {
    return Array.prototype.map.call(document.querySelectorAll('#main-nav .nav-item[data-page]:not([data-page="home"])'), function (item) {
      return item.getAttribute("data-page");
    });
  }

  function applyModuleOrder(order) {
    var nav = document.getElementById("main-nav");
    var items = {};
    nav.querySelectorAll(".nav-module").forEach(function (item) { items[item.dataset.module] = item; });
    order.forEach(function (id) { if (items[id]) nav.appendChild(items[id]); });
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

  function applyCardOrder(view, order) {
    var grid = document.querySelector('.page[data-view="' + view + '"] .card-grid');
    if (!grid) return;
    var items = {};
    grid.querySelectorAll(".card").forEach(function (card) { items[card.getAttribute("data-order-id")] = card; });
    var fragment = document.createDocumentFragment();
    var group = [];
    function addColumns() {
      if (!group.length) return;
      var row = document.createElement("div");
      row.className = "card-columns";
      var size = Math.ceil(group.length / 2);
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

  function createOrderRow(id, label, values, onChange, index) {
    var item = document.createElement("li");
    item.className = "order-item";

    item.dataset.orderId = id;
    var handle = document.createElement("span");
    handle.className = "order-handle";
    handle.draggable = true;
    handle.setAttribute("aria-hidden", "true");
    for (var dot = 0; dot < 9; dot += 1) handle.appendChild(document.createElement("i"));
    var name = document.createElement("span");
    name.className = "order-name";
    name.textContent = label;
    var controls = document.createElement("span");
    controls.className = "order-controls";
    [["↑", -1, "reorderUp"], ["↓", 1, "reorderDown"]].forEach(function (entry) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = "order-move";
      button.textContent = entry[0];
      button.setAttribute("aria-label", translations[activeLanguage][entry[2]]);
      button.title = translations[activeLanguage][entry[2]];
      button.addEventListener("click", function () {
        var next = reorderValues(values, index, index + entry[1]);
        onChange(next);
      });
      controls.appendChild(button);
    });
    item.append(handle, name, controls);
    item.addEventListener("dragstart", function (event) {
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", id);
      item.classList.add("is-dragging");
    });
    item.addEventListener("dragend", function () { item.classList.remove("is-dragging"); });
    item.addEventListener("dragover", function (event) { event.preventDefault(); });
    item.addEventListener("drop", function (event) {
      event.preventDefault();
      var draggedId = event.dataTransfer.getData("text/plain");
      var from = values.indexOf(draggedId);
      if (from < 0) return;
      var to = values.indexOf(id);
      var next = reorderValues(values, from, to);
      onChange(next);
    });
    return item;
  }

  function renderOrderSettings() {
    var moduleList = document.getElementById("module-order-list");
    var cardList = document.getElementById("card-order-list");
    var pageSelect = document.getElementById("card-order-page");
    if (!moduleList || !cardList || !pageSelect) return;
    var labels = translations[activeLanguage];
    var modules = readOrder(moduleOrderKey, moduleIds());
    applyModuleOrder(modules);
    moduleList.replaceChildren();
    modules.forEach(function (id, index) {
      moduleList.appendChild(createOrderRow(id, orderLabel(id), modules, function (next) {
        setPreference(moduleOrderKey, JSON.stringify(next));
        renderOrderSettings();
      }, index));
    });
    if (!pageSelect.options.length) {
      orderViews.forEach(function (view) {
        var option = document.createElement("option");
        option.value = view;
        pageSelect.appendChild(option);
      });
      pageSelect.addEventListener("change", function () {
        selectedOrderView = this.value;
        renderOrderSettings();
      });
    }
    var viewLabels = { home: labels.home, system: labels.system, equipment: labels.equipment, development: labels.development };
    Array.prototype.forEach.call(pageSelect.options, function (option) { option.textContent = viewLabels[option.value] || option.value; });
    pageSelect.value = selectedOrderView;
    var ids = cardIds(selectedOrderView);
    var cards = readOrder(cardOrderPrefix + selectedOrderView, ids);

    cardList.replaceChildren();
    cards.forEach(function (id, index) {
      var card = document.querySelector('.page[data-view="' + selectedOrderView + '"] [data-order-id="' + id + '"]');
      var heading = card && card.querySelector("h2");
      cardList.appendChild(createOrderRow(id, heading ? heading.textContent : id, cards, function (next) {
        setPreference(cardOrderPrefix + selectedOrderView, JSON.stringify(next));
        applyCardOrder(selectedOrderView, next);
        renderOrderSettings();
      }, index));
    });
  }

  function initializeModuleHandles() {
    var nav = document.getElementById("main-nav");
    nav.querySelectorAll(".nav-module").forEach(function (row) {
      var handle = row.querySelector(".order-handle");
      handle.addEventListener("dragstart", function (event) {
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", row.dataset.module);
        row.classList.add("is-dragging");
      });
      handle.addEventListener("dragend", function () { row.classList.remove("is-dragging"); });
      row.addEventListener("dragover", function (event) {
        if (shell.classList.contains("menu-editing")) event.preventDefault();
      });
      row.addEventListener("drop", function (event) {
        if (!shell.classList.contains("menu-editing")) return;
        event.preventDefault();
        var values = readOrder(moduleOrderKey, moduleIds());
        var from = values.indexOf(event.dataTransfer.getData("text/plain"));
        if (from < 0) return;
        var next = reorderValues(values, from, values.indexOf(row.dataset.module));
        setPreference(moduleOrderKey, JSON.stringify(next));
        renderOrderSettings();
      });
    });
  }

  function initializeOrdering() {
    orderViews.forEach(function (view) {
      applyCardOrder(view, readOrder(cardOrderPrefix + view, cardIds(view)));
    });
    renderOrderSettings();
  }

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
      var labels = translations[activeLanguage];
      var selected = currentSelection();
      if (!selected.length) {
        status.textContent = labels.nothingSelected;
        return;
      }
      setPreference(key, JSON.stringify(selected));
      downloadButton.disabled = true;
      status.textContent = labels.downloadInProgress;
      var bundle = {
        format: "x4-manager-diagnostic-selection-v1",
        created_at: new Date().toISOString(),
        selected: selected,
        included: {},
        not_included: ["klipper_log", "moonraker_log", "screen_log", "printer_configuration"],
        note: "Generated locally in the browser. The report is downloaded and is not uploaded or transmitted."
      };
      var tasks = [];
      if (selected.indexOf("system") !== -1) {
        tasks.push(fetch("/api/system", { cache: "no-store", headers: { "Accept": "application/json" } })
          .then(function (response) { if (!response.ok) throw new Error("system"); return response.json(); })
          .then(function (data) { bundle.included.system = data; }));
      }
      if (selected.indexOf("manager") !== -1 || selected.indexOf("services") !== -1) {
        var model = document.getElementById("report-model").value;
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
        downloadButton.disabled = false;
      });
    });
  }

  var versionDialog = document.getElementById("version-dialog");
  function openVersions() {
    if (typeof versionDialog.showModal === "function") versionDialog.showModal();
    else versionDialog.setAttribute("open", "");
  }
  document.getElementById("versions-button").addEventListener("click", openVersions);
  document.getElementById("version-dialog-close").addEventListener("click", function () {
    if (typeof versionDialog.close === "function") versionDialog.close();
    else versionDialog.removeAttribute("open");
  });
  versionDialog.addEventListener("click", function (event) {
    if (event.target === versionDialog && typeof versionDialog.close === "function") versionDialog.close();
  });

  var connectionDialog = document.getElementById("connection-dialog");
  document.getElementById("connection-button").addEventListener("click", function () {
    connectionDialog.showModal();
  });
  document.getElementById("connection-dialog-close").addEventListener("click", function () {
    connectionDialog.close();
  });
  document.getElementById("theme-button").addEventListener("click", toggleTheme);
  document.getElementById("settings-theme-button").addEventListener("click", toggleTheme);
  document.getElementById("run-report").addEventListener("click", refreshReport);
  document.getElementById("collapse-button").addEventListener("click", function () {
    applySidebarState(!shell.classList.contains("sidebar-collapsed"), true);
  });
  document.getElementById("menu-button").addEventListener("click", function () {
    var open = shell.classList.toggle("sidebar-open");
    this.setAttribute("aria-expanded", open ? "true" : "false");
    if (open) document.querySelector(".nav-item.active").focus();
  });
  document.getElementById("sidebar").addEventListener("click", function (event) {
    if (event.target.closest(".nav-item") && shell.classList.contains("sidebar-open")) {
      closeMobileMenu();
      document.getElementById("menu-button").focus();
    }
  });
  document.getElementById("sidebar-backdrop").addEventListener("click", closeMobileMenu);
  document.querySelectorAll("[data-language]").forEach(function (button) {
    button.addEventListener("click", function () { applyLanguage(this.getAttribute("data-language")); });
  });
  window.addEventListener("hashchange", routePage);
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && shell.classList.contains("sidebar-open")) {
      closeMobileMenu();
      document.getElementById("menu-button").focus();
    }
  });

  initializeCards();
  initializeOrdering();
  initializeModuleHandles();
  initializeDataSelection();
  applyTheme(getPreference("x4-theme") || "dark");
  applySidebarState(getPreference("x4-sidebar-collapsed") === "true", false);
  applyLanguage(activeLanguage);
  routePage();
  refreshSystem();
  window.setInterval(refreshSystem, 30000);
}());
