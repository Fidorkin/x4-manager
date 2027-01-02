# X4 Manager

This is the rebuilt X4 Manager. The active project is maintained in `main`. The previous application remains available in Git history at `462c212`.

## Онлайн-установщик 0.59.0-dev (комплект для испытаний)

Для Artillery X4 Pro / Plus, вход в PuTTY под пользователем `mks`:

```sh
s=$(curl -4fsSL https://raw.githubusercontent.com/Fidorkin/x4-manager/main/install.sh) && bash -c "$s"
```

Эта команда устанавливает или обновляет Manager. Загрузчик проверяет установщик и каталог компонентов, скачивает только необходимые пакеты. При неизвестном состоянии принтера, печати или паузе изменение файлов и загрузка пакетов блокируются. В OFFLINE сетевых запросов из установленного Manager нет. При первой установке и переходе со старой интеграции сначала используется действующее разрешение sudo или однократная авторизация известным заводским значением для локального mks на X4. Если заводской пароль изменён, штатный sudo запросит пароль непосредственно в PuTTY. Без терминала или при отказе авторизации установка остановится. Персональный пароль вводится только в sudo, Manager его не читает и не сохраняет. Для будущих других профилей принтера заводская авторизация X4 по умолчанию отключена. Проверка обновлений доступна в настройках Manager, восстановление незавершённой транзакции — через независимый установщик. Контрольные суммы защищают от повреждения при передаче, а доверие к источнику основано на HTTPS и репозитории проекта.

[Полный комплект для испытаний](artifacts/x4-manager-test-kit-0.59.0-dev.zip) · [SHA-256](artifacts/x4-manager-test-kit-0.59.0-dev.zip.sha256) · [Архитектура и ограничения](docs/architecture/online-installer.md). Физические проверки Debian 10, sudo/systemd/UFW и печати ещё не выполнены. Не использовать как подтверждённый стабильный выпуск.

В 0.59.0-dev модуль «Макросы» переименован в `klipper_config` (`x4.module.klipper-config`, 0.4.0). Для перехода повторите команду установки через PuTTY: она атомарно переносит прежний модуль и сохраняет карточки, пользовательские данные и резервные копии.

В 0.58.0-dev «Резервное копирование klipper_config» (x4.extension.klipper-config_backup 0.1.0) содержит обе операции; «Файлы klipper_config» (x4.extension.klipper-config_files 0.3.0) оставлена пустой. Пути хранения, файлы и правила резервирования сохранены.

В 0.57.1-dev карточка «Файлы klipper_config» 0.2.1 с двумя отдельными блоками и подписанными путями хранения создаёт локальные датированные копии настроек в backups/klipper_config/ и переносит автоматические printer-YYYYMMDD_HHMMSS.cfg в printer-cfg/. Копирует символические ссылки как ссылки; при конфликте имени сравнивает SHA-256, не перезаписывает копии. Операции только в простое принтера, без интернет-запросов и перезапуска Klipper. Предварительный расчёт места и специальное восстановление после отключения питания отложены. Физические проверки не проводились.

В 0.56.1-dev код общей карточки файлов изменён на `x4.extension.klipper-config_files`. Для перехода со старого выпуска повторите команду установки через PuTTY: прежний валидатор каталога не поддерживает подчёркивания. Сохранённые данные, раскладка и название папки сохраняются.

В 0.52.16-dev выбор принтера — функция ядра в модальном окне. При каждом входе проверяются сохранённый выбор и признаки платы, Klipper, кинематики и Z; окно предлагается при отсутствии подтверждённого совпадения. Пользователь подтверждает модель явно, может закрыть окно без изменения, а неверный/непроверенный выбор не разрешает системные действия. Карточка «Принтер» оставлена пустой.

В 0.52.14-dev eMMC показывает счётчик ошибок ext4, ошибки конкретного устройства в доступном журнале ядра и точные размеры резерва. При отсутствии growpart максимальное расширение остаётся заблокированным; установите cloud-guest-utils отдельно. В 0.52.15-dev запрет создания кэша APT убран; доступно только восстановление прежней собственной настройки, если она применялась. Очистка отложена. Таймеры APT, списки пакетов и другие файлы не меняются. Для нового помощника повторите установку через PuTTY.

В 0.52.13-dev исправлено повторное создание системных ссылок при переносе порта: существующий каталог Link и правильные ссылки сохраняются, недостающие добавляются. При конфликте файл пользователя не заменяется; после устранения конфликта повторный запуск завершает миграцию.

В 0.52.12-dev Manager открывается по TCP-порту **8888**. На существующей установке запустите обычную команду PuTTY: установщик проверит порт, перенесёт принадлежащее Manager правило UFW и проверит запуск. При конфликте или ошибке прежний доступ на 8088 сохраняется или восстанавливается. Через веб-обновление системный помощник не заменяется.

В 0.52.11-dev Z используется только совместно с распознанной платой, готовым Klipper и Cartesian. Подтверждение модели сохраняется вручную; совпадение признаков не является доказательством физической модели. Из-за обновления привилегированного помощника необходим штатный запуск через PuTTY. Неизвестные данные ограничивают системные действия, а не диагностику.

В 0.52.10-dev переключатели модулей повторно проверяют журнал незавершённого обновления внутри блокировки рабочего каталога. Добавлены испытания выборочного обновления при обрыве сети, печати, паузе, неизвестном состоянии и сбое питания.

В 0.52.9-dev переключатели модулей проверяют сохранённое состояние без перезагрузки на каждое действие, журнал отделён чертой, eMMC разделена по вкладкам. Доступны два режима планирования, новый путь записи sfdisk пока заблокирован до проверки на устройстве.

В 0.52.8-dev меню языков PuTTY вертикальное, индикатор показывает текущий этап и скорость загрузки, а проверенный архив установщика не отображается как повторное скачивание. Проверки SHA-256 и ограничения при печати сохранены.

В 0.52.7-dev карточка «Режим работы» снята с использования, а «Настройки интерфейса» оставлены неактивными до завершения разработки; файлы и данные сохранены. Модель платы перенесена в «Система → Операционная система». Изменён встроенный помощник: для первого перехода используйте обычную команду PuTTY.

В 0.52.6-dev исправлены индикация проверки при задержке запуска системного установщика и дата последней онлайн-проверки. Полоса общего прогресса меняется только при смене этапа или фактических показателей работы.

В 0.52.5-dev в eMMC добавлены проверенная неразмеченная область, процент рядом с занятым объёмом, сохранение вкладки и даты проверки, модальные предупреждения и индивидуальный выбор файлов. Для нового read-only метода системного помощника необходим штатный запуск через PuTTY; отсутствие подтверждённой таблицы отображается как «—».

В 0.52.4-dev закреплён стабильный ID карточки порядка модулей. В 0.52.3-dev унифицировано положение версий и звёздочек, сохраняется порядок и сворачивание карточек, включая настройки; переключатель ONLINE/OFFLINE показывает промежуточное состояние. Настройки интерфейса сохраняются в браузере.

В 0.52.2-dev защищены обязательные карточки, исправлена обработка отключённых метаданных предыдущих версий, проверка показывает общий прогресс, OFFLINE блокирует проверку, журнал операций имеет прокрутку и очистку без удаления состояния восстановления. Для обновления системного помощника необходим обычный запуск PuTTY.

В 0.52.1-dev исправлена видимость размера Manager в открытом мобильном меню.

В 0.52.0-dev под версиями в боковом меню показан фактический размер всей рабочей папки Manager, включая загрузки, временные файлы и резервные копии. Расчёт выполняется локально, без перехода по символическим ссылкам и на другие файловые системы; при ошибке показывается «—».

В 0.51.0-dev карточка «Обновление и восстановление» объединяет компоненты, модули и вложенные расширения в одном списке. Проверка совмещает целостность и версии; отключённые позиции пропускаются. Выбор обновлений и обязательных зависимостей подтверждается до запуска, а восстановление использует текущий совместимый пакет. Корзина, резервные копии, режим работы и перенос настроек интерфейса — отдельные карточки. Удаление расширений из списка не предусмотрено. После перехода с прежней версии требуется один запуск PuTTY для замены защищённого системного помощника. Проверка на физическом принтере ещё не выполнена.

В 0.50.1-dev диагностика XRDP явно показывает защиту журнала при перезагрузке: красная строка — защита не настроена или требует проверки, зелёная — настроена. Кнопка исправления доступна только при подтверждённой возможности ремонта; повторная проверка не считает защиту восстановленной, если она не настроена.

В 0.50.0-dev обновление через PuTTY проверяет и обновляет системный помощник при необходимости; веб-обновление не применяет комплект с несовместимым помощником. Новые локальные индикаторы печати, порта Klipper и адреса Fluidd не зависят от ONLINE. Восстановление XRDP проверяет постоянную настройку журнала, не останавливая уже работающую службу.

В 0.49.0-dev PuTTY показывает выбор языка (10 секунд, стрелки отменяют таймер), реальные этапы, количество скачанных байтов и скорость, результат, длительность и проверенный локальный URL. Язык сохраняется после успешной установки; без TTY используется английский. Для удаления из PuTTY после установки этой версии: `python3 ~/x4-manager/uninstaller/uninstall.py --remove-manager --installer-files --backups --confirm` (включает все три цели). Прежняя команда системного помощника остаётся доступной. Настройки: одна карточка «Обновление и восстановление» с вкладками обновления, модулей, корзины, копий и настроек; альтернативные версии отдельно от текущего каталога. Избранные карточки отображаются на главной как обычные функциональные карточки.

С 0.48.6-dev `installer/` отвечает за установку, обновление и восстановление; `uninstaller/` остаётся отдельным. В `installer/` код разложен по назначению: bootstrap, downloader, verification, installation, update, migration, printer_safety, system, state, backup, recovery и legacy. Загруженные пакеты лежат только в `download/`, распаковка и кандидаты — в `temp/`, резервные копии — в `backups/`. Системные каталоги Linux не переносятся.

Переход с 0.48.5-dev: один раз запустить ту же команду PuTTY в режиме ONLINE — она обновит автономный системный помощник до протокола 2. Старый каталог релизов schema 1 сохраняется для старого помощника, новый использует `releases/current_v2.json`. Прежний `updater/` сохраняется в резервной копии транзакции; общий режим связи и личные данные сохраняются. При последующих обновлениях используется интерфейс Manager.

В 0.48.1-dev исправлены пять прежних ошибок: безопасный перенос известной версии 0.3.0-dev, фоновые проверки ONLINE/OFFLINE, устаревшие проверки интерфейса. Тест авторизации также обновлён под независимый загрузчик. При переносе непроверенного старого файла установка останавливается, исходная версия не изменяется. С 0.48.0-dev требуются только три новых пакета: ядро, API и установщик.

В 0.48.5-dev завершена группировка локального API: в корне только запуск, HTTP-маршруты, управление карточками, очистка/расширение/политика eMMC и пакеты/репозитории XRDP находятся в профильных папках. Контракты HTTP и пользовательские данные не изменены.

Следующие разделы описывают **исторические** комплекты и сценарии.

## Комплект для испытаний 0.18.31-dev

В [архиве для испытаний](artifacts/x4-manager-test-kit-0.18.31-dev.zip) находятся 21 ZIP, каталог и контрольные суммы. Сверьте [SHA-256 внешнего архива](artifacts/x4-manager-test-kit-0.18.31-dev.zip.sha256), затем распакуйте `x4.manager-0.18.31-dev.zip` в отдельную папку вне `/home/mks/x4-manager`.

На рабочем X4 Plus начните с одной команды предварительной проверки от `mks`, без `sudo`.

- Чистая установка в отсутствующую или пустую рабочую папку: `python3 -B installer/clean.py --check`.
- Переход с работающей службы `x4-manager-home.service`: `python3 -B installer/activate.py --check`.

После успешной проверки используйте соответствующий сценарий в [инструкции по установке, переключению и удалению](docs/architecture/portable-development.md). В X4 Admin готовые команды находятся на главной странице в карточках «Установка через PuTTY» и «Удаление через PuTTY».

Пройдены 93 локальных теста и проверены 21 ZIP. Совместимость с физическими принтерами предстоит подтвердить. Команды для предыдущего комплекта ниже относятся к прежнему процессу выпуска.


## Current stage

The repository contains the rebuilt Manager core, read-only host/API diagnostics, a guarded PuTTY installer, and lifecycle actions for core recovery, full reinstall, and complete removal. A clean install is offered as a controlled development test when the exact printer/Linux target is planned but unverified. Recovery replaces only the core and preserves Manager data; full reinstall backs up the current Manager and installs a fresh core with empty Manager data; removal deletes only the validated Manager-owned paths, systemd unit/link, and dedicated Nginx proxy. These actions require root, package/source validation, fresh preflight, and typed confirmations. The kit contains no modules/extensions, Linux/eMMC images, firmware, or printer configuration. Compatibility remains unverified until the package is tested on the printer.

The preview reads Linux metadata, architecture, kernel, device-tree model text, the standard Manager application/data directories, systemd service, and known autostart link, a bounded local Manager health endpoint, and the existing Nginx service/include path needed for the LAN web interface. It lists candidate installer modes only when the observed state is recognizable. A known installation with a failed service/API may offer core recovery; partial or unknown states show which directory, service, path-match, or API observations led to the result and require manual diagnosis.

The compatibility preview uses an offline matrix for the planned X4 Pro and X4 Plus test combinations. Use `--confirm-model x4-pro` or `--confirm-model x4-plus` only when the physical printer model has been confirmed manually. Planned combinations remain unverified and cannot be treated as compatible.

For a clean, manually confirmed X4 printer on an exact Linux target listed as planned but not yet verified, the preview can show a separate `test_install` candidate. The PuTTY test-install CLI requires confirmation of the detected Linux release and architecture, acceptance of unverified compatibility, a typed target phrase, and a final install phrase. It does not mark the combination compatible or write test evidence. Unsupported/unplanned targets and partial or unknown installation states remain blocked for manual diagnosis.

The adapter catalog is included with the core and checked locally. The resolver can match the manually confirmed printer model and Linux release to bundled descriptors, then requires an allowlisted implementation whose capabilities match its descriptor. The Debian-family adapter has a read-only systemd status implementation. The X4 Pro adapter can read Klipper and Moonraker service states on its Debian 10 target; the X4 Plus adapter also probes the Makerbase screen-client service. These names are provisional observations and must be confirmed on each printer/Linux combination. No printer-specific changes are made and target compatibility remains unverified.

The read-only installer preview stays diagnostic-only for partial/uncertain states and unsupported adapters. Executable paths are limited to the gated development core install, core recovery, full reinstall, and full removal. The payload remains marked `installation_supported: false` for general installations; supported compatibility is not claimed before printer validation. Manager updates, Linux upgrades, firmware changes, and printer-configuration edits are not implemented. Modules/extensions and Linux/eMMC images are postponed until the core is installed on a printer.

## Development commands

Run the local read-only report on a Linux development host:

```sh
python3 core/host_report.py
python3 core/host_report.py --json
python3 core/host_report.py --confirm-model x4-plus
python3 core/adapter_registry.py
python3 core/installer_cli.py
python3 core/installer_cli.py --model x4-plus
python3 core/service_unit.py --json
```

Build an offline diagnostic archive for read-only support:

```sh
python3 scripts/build_diagnostic_bundle.py
python3 core/bundle_validator.py dist/ARCHIVE_NAME.tar.gz
```

Replace `ARCHIVE_NAME.tar.gz` with the name printed by the build command. The validator checks the archive's adjacent SHA-256 file, member paths and types, source checksums, the approved UI shell assets, the LAN proxy template, and that each implemented adapter has its descriptor and code included. It reads the archive without extracting or executing it. The archive includes the UI shell, read-only host report and API source, service-unit and Nginx templates, local adapter code/descriptors, compatibility plan, and SHA-256 file list. It excludes the manifest and backup writers and Linux/eMMC images and is explicitly marked as unable to install or write to the printer.

Build and validate the separate offline core payload:

```sh
python3 scripts/build_core_package.py
python3 core/core_package_validator.py dist/CORE_PACKAGE_NAME.tar.gz
```

Replace `CORE_PACKAGE_NAME.tar.gz` with the filename printed by the builder. The archive carries the current core source and bundled adapters. Its metadata remains `installation_supported: false` for general installation. The separate test-install kit below is limited to a gated development install on a planned, unverified target. SHA-256 detects transfer corruption but does not authenticate the publisher. Linux and eMMC images are excluded.

The PuTTY-friendly `installer_cli.py` remains read-only. `manager_installer_cli.py` is the interactive entry point for the gated clean test install and validated lifecycle actions. A report does not prove a physical printer model or board revision, and a test install does not establish compatibility.

## PuTTY core test-install kit

Build the payload and one-file transfer kit from a clean checkout on the development computer:

```sh
python3 scripts/build_test_install_kit.py
```

The builder writes the kit and its adjacent `.sha256` sidecar under `dist/`. Transfer both files to the printer. In PuTTY, change to the download directory, verify the sidecar with `sha256sum -c <kit>.tar.gz.sha256`, extract the kit as the normal `mks` user, then follow `INSTALL-PUTTY.txt` inside it. The kit includes matching installer source and the validated core payload.

The installer repeats host and package checks, asks for the physical printer model, Linux release, architecture, and explicit acceptance of unverified compatibility. It requires a final typed phrase before any write or removal. Recovery and reinstall create and verify a backup first; removal offers one by default. If a clean install succeeds, open `http://<printer-ip>:8888/` from the same LAN. None of these paths has yet been run on a printer and they do not represent a generally supported release.

## Project direction

The first printer targets are Artillery Sidewinder X4 Pro and X4 Plus. Linux 10, 11, 12, and possibly 13 are the planned test range. Support status will be established through testing on the printers after the Manager reaches a complete, reviewable state.

## Printer software recovery

The guarded PuTTY installer includes a separate factory-software recovery for manually confirmed X4 Pro and X4 Plus printers running Debian base release 10. It downloads the model-matched Klipper/Moonraker/Fluidd user-space archive only when selected, checks the pinned size and SHA-256, backs up the complete `/home/mks` tree, and overlays the archived Klipper, Moonraker, Fluidd, configuration, log, and G-code roots. Files absent from the archive and files outside the selected roots remain. It does not flash Linux/eMMC or printer firmware. The archive is about 410 MB for Pro and 421 MB for Plus; it is removed from the cache after the operation, while the verified backup remains under `/var/backups/x4-printer-stack`. This mode is not yet validated on a physical printer.

Factory archives are mirrored in the X4 Manager repository's [factory software release](https://github.com/Fidorkin/x4-manager/releases/tag/factory-printer-software-2026-12-09). The installer pins that release URL, archive size, and SHA-256. The release includes the original upstream MIT license notice and a `SHA256SUMS` file. The archives are preserved byte-for-byte from the source release at `https://github.com/grumat/artillery-x4-pro_config/releases/download/User_Profiles/`.
The adjacent check mode compares the model-matched factory archive with the selected software and Fluidd-visible file trees. It reports missing, extra, content-changed, type, permission, and owner differences, plus Klipper/Moonraker service states. It downloads the archive temporarily and deletes it afterward; no printer files or services are changed. Differences are informational: user G-code, logs, and custom files can legitimately differ from the factory archive. The separate restore mode remains available if you choose to return the selected software trees to factory files.
