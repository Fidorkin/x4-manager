# X4 Manager

This is the rebuilt X4 Manager. Use `main` for the current version and `development` for changes under test. The previous application remains available in Git history at `462c212`.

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

The installer repeats host and package checks, asks for the physical printer model, Linux release, architecture, and explicit acceptance of unverified compatibility. It requires a final typed phrase before any write or removal. Recovery and reinstall create and verify a backup first; removal offers one by default. If a clean install succeeds, open `http://<printer-ip>:8088/` from the same LAN. None of these paths has yet been run on a printer and they do not represent a generally supported release.

### Installation in /home/mks/x4-manager

Use the single-directory commands in the kit's `INSTALL-PUTTY.txt`. Run the home installer
as `mks` without `sudo`. It validates the core payload, stages it alongside the downloaded
and extracted kit, and installs the core in `/home/mks/x4-manager/app`.
Start the web interface manually and open the printer's local IPv4 address on port 8088.
Use `start --host PRINTER_IP` to select an address or `start --loopback` for an SSH tunnel.
Pass `install --autostart` to register a systemd unit via sudo. It runs as `mks` and
keeps the app in the same workspace across printer restarts. On an existing installation,
run the new kit's `home_install.py enable-autostart` after stopping the foreground process.
For manual use, omit `--autostart` and run `start` in PuTTY. If the previous system installation is running on port 8088, use its original
installer to remove it or run the home instance with `start --port 8089` and open that port instead. Both paths remain available for their respective installation layouts.

### Printer data and statistics

In the PuTTY installer, choose **Сбор данных и статистика** for a one-time JSON snapshot. The menu offers Linux and visible hardware, live Klipper/Moonraker status, print-history totals, or a combined report. The host section works even when Klipper and Moonraker are stopped. Print totals cover jobs tracked by Moonraker's history, with durations in seconds and filament in millimetres. Missing or inaccessible API data is marked unavailable.

Run the same collector from the extracted kit without sudo. Save the output locally with shell redirection if needed:

```sh
python3 core/manager_installer_cli.py --collect-data all --model x4-plus > printer-data.json
```

Omit `--model` if the physical model is unknown. The collector reads Linux and the local Moonraker API. It does not collect source log or config files, upload reports, or start a background service.

## Project direction

The first printer targets are Artillery Sidewinder X4 Pro and X4 Plus. Linux 10, 11, 12, and possibly 13 are the planned test range. Support status will be established through testing on the printers after the Manager reaches a complete, reviewable state.

## Printer software recovery

The guarded PuTTY installer includes a separate factory-software recovery for manually confirmed X4 Pro and X4 Plus printers running Debian base release 10. It downloads the model-matched Klipper/Moonraker/Fluidd user-space archive only when selected, checks the pinned size and SHA-256, backs up the complete `/home/mks` tree, and overlays the archived Klipper, Moonraker, Fluidd, configuration, log, and G-code roots. Files absent from the archive and files outside the selected roots remain. It does not flash Linux/eMMC or printer firmware. The archive is about 410 MB for Pro and 421 MB for Plus; it is removed from the cache after the operation, while the verified backup remains under `/var/backups/x4-printer-stack`. This mode is not yet validated on a physical printer.

Factory archives are mirrored in the X4 Manager repository's [factory software release](https://github.com/Fidorkin/x4-manager/releases/tag/factory-printer-software-2026-12-09). The installer pins that release URL, archive size, and SHA-256. The release includes the original upstream MIT license notice and a `SHA256SUMS` file. The archives are preserved byte-for-byte from the source release at `https://github.com/grumat/artillery-x4-pro_config/releases/download/User_Profiles/`.
The adjacent check mode compares the model-matched factory archive with the selected software and Fluidd-visible file trees. It reports missing, extra, content-changed, type, permission, and owner differences, plus Klipper/Moonraker service states. It downloads the archive temporarily and deletes it afterward; no printer files or services are changed. Differences are informational: user G-code, logs, and custom files can legitimately differ from the factory archive. The separate restore mode remains available if you choose to return the selected software trees to factory files.
