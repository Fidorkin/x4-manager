# X4 Manager

This is the rebuilt X4 Manager. The previous application is preserved in the `oldx4` branch; the new core is developed on `main`.

## Current stage

The repository currently contains the architecture baseline, a responsive Russian/English read-only UI shell with local module/card ordering and diagnostic selection controls, a read-only host report, loopback-only system and report APIs, a LAN-only Nginx proxy template, and a non-executing installer preview. The API reports core/API versions, Python runtime, Linux release, architecture, kernel, device-tree model, and root filesystem capacity as observations; the device-tree string does not confirm the physical printer model. The proxy template listens on port 8088 and allows only local/private IPv4 ranges, but it is not installed or activated. A hardened systemd unit is present as a template, not installed or started. Core source syntax targets the Python 3.7 runtime available on Debian 10, with standard-library-only core tools. This is a source-level compatibility target; it does not mean the Manager has been run or verified on Python 3.7 or on a printer. It is not yet a complete Manager or printer installer and is not ready for printer testing.

The preview reads Linux metadata, architecture, kernel, device-tree model text, the standard Manager application/data directories, systemd service, and known autostart link, a bounded local Manager health endpoint, and the existing Nginx service/include path needed for the LAN web interface. It lists candidate installer modes only when the observed state is recognizable. A known installation with a failed service/API may offer core recovery; partial or unknown states show which directory, service, path-match, or API observations led to the result and require manual diagnosis.

The compatibility preview uses an offline matrix for the planned X4 Pro and X4 Plus test combinations. Use `--confirm-model x4-pro` or `--confirm-model x4-plus` only when the physical printer model has been confirmed manually. Planned combinations remain unverified and cannot be treated as compatible.

For a clean, manually confirmed X4 printer on an exact Linux target listed as planned but not yet verified, the preview can also show a separate test-install candidate. It requires separate later confirmation of the detected Linux release and architecture, plus acceptance of the unverified status. It does not mark the combination compatible, write test evidence, or offer any executable install action. Unsupported/unplanned targets and partial or unknown installation states remain blocked for manual diagnosis.

The adapter catalog is included with the core and checked locally. The resolver can match the manually confirmed printer model and Linux release to bundled descriptors, then requires an allowlisted implementation whose capabilities match its descriptor. The Debian-family adapter has a read-only systemd status implementation. The X4 Pro adapter can read Klipper and Moonraker service states on its Debian 10 target; the X4 Plus adapter also probes the Makerbase screen-client service. These names are provisional observations and must be confirmed on each printer/Linux combination. No printer-specific changes are made and target compatibility remains unverified.

The installer preview stays diagnostic-only when the Manager state is partial or uncertain, or when no implemented offline Linux adapter matches the host. It separates candidate modes from readiness gates: a candidate is not an executable operation, and this stage exposes no executable modes. The report lists readiness and an ordered, non-executable plan per suggested mode. Install, update, and core recovery require model/compatibility checks; any mode that creates a backup requires a complete, validated, root-owned ownership manifest. Removal requires a recognized Manager installation and does not depend on printer compatibility evidence. Full reinstall and removal also show the exact declared Manager-owned paths before deletion. Change modes require explicit confirmation. Full reinstall requires a verified backup and a validated release staged before deletion; removal offers a backup and requires a separate final confirmation. Planned backups live at `/var/backups/x4-manager`, outside the Manager-owned scope. `ownership_manifest.py` only reads and validates the ownership manifest. A separate, explicit manifest utility can create only the ownership record, and a backup utility can create an archive; the installer invokes neither. Install/update/recovery/removal, service changes, printer configuration, firmware, and Linux upgrades are not executable in this stage. Linux and Klipper update flows are planned as separate extensions. Linux/eMMC images are excluded from the core package.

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

Build an offline diagnostic archive (not an installer):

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

Replace `CORE_PACKAGE_NAME.tar.gz` with the filename printed by the builder. This archive carries the full current core source and bundled adapters, but metadata explicitly marks it as **not an installer**. It has no installation actions and must not be run on a printer. Its SHA-256 files detect transfer corruption; they do not authenticate the publisher. Linux and eMMC images are not included. The separate installer package will be enabled only after a complete mode executor is implemented and reviewed.

The PuTTY-friendly `installer_cli.py` provides an interactive, read-only diagnosis, mode selection, and plan preview. It does not install or remove the Manager; its executor is not implemented. The report does not prove a physical printer model or board revision. Do not treat its output as a compatibility or safety approval.

## Project direction

The first printer targets are Artillery Sidewinder X4 Pro and X4 Plus. Linux 10, 11, 12, and possibly 13 are the planned test range. Support status will be established through testing on the printers after the Manager reaches a complete, reviewable state.
