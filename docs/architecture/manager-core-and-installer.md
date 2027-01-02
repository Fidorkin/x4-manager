# X4 Manager: core and universal installer

## Purpose

Build a printer-side X4 Manager whose core can keep running across Linux releases found on supported printers. The initial hardware targets are Artillery Sidewinder X4 Pro and X4 Plus. Other printer models and manufacturers may be added through model adapters later.

This document records the project architecture and current boundaries. Current work is limited to X4 Manager core and the printer installation path. The CLI has gated Manager lifecycle paths plus a printer-software check and recovery limited to the supported factory archive targets. The target compatibility remains unverified pending printer installation. Linux upgrades, firmware flashing, and printer configuration changes are outside this scope.

## Branches and releases

- Develop and test changes on `development`. Promote changes to `main` after owner approval.
- Keep all published component versions in GitHub Releases. The legacy application remains in Git history at `462c212`.
- New core work uses its own package area; legacy routes, services, and files are not imported as part of this foundation.
- Reuse existing code only after checking that it fits the new interfaces and safety boundaries.
- The presentation demo stays separate from the printer-side Manager and is not used as a source of hardware state.

## Core architecture

- The core owns the local Manager UI/API, environment detection, compatibility decisions, installation orchestration, diagnostics, and lifecycle of Manager-owned files and services.
- Printer-model adapters describe observable hardware and model-specific integration points. Initial adapters target X4 Pro and X4 Plus; the design must allow more manufacturers later.
- Linux/runtime adapters provide the compatibility layer needed by the core on supported Linux releases. Every adapter required for an offline installation is shipped in the core package; installation must not need internet access to fetch one.
- The bundled adapter registry validates local descriptors and their hashes without loading executable adapter code. The runtime can select only code explicitly allowlisted by the core, and descriptor capabilities must match implementation capabilities. A descriptor is not evidence that an adapter is implemented or tested.
- Linux and Klipper upgrades are separate extensions with their own update sequence and checks. The core installer does not contain Linux or eMMC images and does not perform those upgrades itself.
- The same installation engine should be callable from PuTTY and from the Manager UI; the interface may differ, but detection and decisions must be shared.
- Core code should remain compatible with the oldest planned printer runtime, Python 3.7 on Debian 10. Syntax compatibility is only a prerequisite; every printer/Linux combination still requires runtime and printer validation.

Update, recovery, full reinstall, and removal use an ownership manifest generated during installation. It enumerates Manager-owned paths and services, including the dedicated Nginx proxy file, remains root-owned and protected from unprivileged writes, and constrains backup/destructive operations to Manager namespaces. Backups live at `/var/backups/x4-manager`, outside that scope, so a reinstall/removal cannot erase its own backup. If the manifest is absent, invalid, incomplete, or points through symlinks, backup-dependent/destructive operations stay blocked for manual diagnosis. The core contains a separate, explicit backup writer that is not called by the installer. It checks the archive after writing and creates a SHA-256 sidecar; normal reporting remains read-only.

## Universal installer decisions

The installer first observes the printer model, Linux release, architecture, Manager files/services, and basic health. Based on those observations it can present candidate modes such as clean install, recovery, full reinstall, or removal. Candidate modes are recommendations only; separate readiness gates show whether the printer model is confirmed, printer and Linux adapters are implemented, and exact compatibility evidence exists. Readiness is evaluated per mode: install/update/recovery use printer and compatibility checks, while removal does not require printer compatibility evidence but does require a recognized Manager installation, verified Manager-owned scope, backup choice, and explicit confirmation. Full reinstall requires a backup and a verified Manager-owned scope. No mode is executable in the read-only preview. A recognized installation with an unhealthy service may list core recovery as a candidate; unknown or partial state remains diagnostic-only.

For unknown or partially installed states, the first behavior is diagnostic-only: explain what was detected and what needs attention, without automatically changing files. A clean install must not overwrite an existing Manager installation silently.

The read-only installer preview carries an ordered plan for each candidate mode; `manager_installer_cli.py` executes the guarded core install, core recovery, full reinstall, removal, and the separate printer-software check and recovery paths. Every write/removal requires explicit confirmation. Recovery/reinstall stop only `x4-manager.service` before backup; if backup fails, the existing installation remains and is restarted if it had been active. Full reinstall stages and validates the target release before moving the old installation, keeps its verified backup outside Manager-owned paths, then installs a fresh core with empty Manager data. It does not restore the backup automatically and modules/extensions are not in the package. Removal offers a backup by default, shows the verified ownership scope, and deletes only Manager-owned paths and integrations. Unknown or partial states remain diagnostic-only.

A separate `test_install` path is available only for a clean standard state, a manually confirmed X4 printer, an exact Linux combination already listed as planned, and a selected offline adapter. It omits the verified-compatibility gate but requires confirmation of the detected Linux release and architecture, acceptance of the unverified risk, a typed target phrase, and a final install phrase. It installs only the core and its local service/proxy. This path is not a compatibility approval and does not write evidence or change the matrix status. Unknown/partial states, unsupported or unplanned combinations, and unconfirmed printer models remain diagnostic-only.

Full reinstall means: create a backup, replace the recognized Manager installation, and install a fresh core with empty Manager data. The backup contains only Manager-owned data and files. It must not include full Linux/eMMC images. Uninstall/reinstall must preserve printer operation by leaving Linux, Klipper, Moonraker, firmware, printer configuration, screen software, and unrelated services alone.

Removing an extension does not undo changes that extension already applied to the operating system or printer. Safe rollback is not part of this initial scope.

## Offline package boundary

At this stage, the core package contains only the Manager core runtime and offline adapters. Modules and extensions are postponed until the core is installed on a printer. Linux and eMMC images are excluded; their handling remains a later, separate project stage.

The core package builder creates the offline core payload; the PuTTY kit builder bundles that payload with matching installer source and instructions. The payload is marked `installation_supported: false` for general installations. Gated development install/recovery/reinstall paths can use it on a planned, unverified target after typed confirmation; this is not evidence of compatibility. Package validation checks paths, types, checksums, metadata, adapter descriptors, and implementation files before staging. SHA-256 detects corruption and inconsistency; it does not authenticate the publisher. The kit contains no modules/extensions or Linux/eMMC images.

## Validation plan

The compatibility matrix may mark an exact target verified only when its record includes a unique test ID, UTC test time, full core commit hash, a passed result, and matching OS ID/version and architecture. Evidence must include the same source commit as the packaged core; passing another revision does not verify a newer core. Printer testing still needs to cover the Manager and relevant printer functions; an OS boot or screen result alone is not Manager compatibility evidence. Read-only printer probes currently cover Klipper and Moonraker on X4 Pro (Debian 10 target) and additionally the Makerbase screen client on X4 Plus. These service names remain provisional and must be confirmed on each target combination.

1. Keep the X4 Pro factory Linux 10 state as a reference target after the factory-image boot issue is resolved.
2. In parallel, continue checking the existing X4 Plus installation on Linux 12.
3. Once the Linux-update extension is ready, restore the Plus to its factory Linux 10 baseline and validate the staged path 10 → 11 → 12, then 13 if that path is available and supported.
4. Preserve a recoverable eMMC copy of the known-good Plus Linux 12 state before replacing it with factory Linux 10. Record the observed result after every stage so failures can be tied to a specific transition.
5. At each stage, check that the printer boots and that Manager, Klipper, Moonraker, the stock screen, and the web interface remain usable.

The factory Linux boot issue on X4 Pro has been resolved; the Manager itself still needs its first installation and validation on that printer.

## First implementation stage

Keep read-only environment detection and installer preview available for all modes. The development install performs fresh preflight, validates that installer source matches the payload, stages and activates only the Manager core, service, and dedicated Nginx proxy, checks API health, and records the owned scope. Recovery replaces the core with a verified backup and rollback. Full reinstall makes a verified backup, stages the package, and replaces the Manager with a clean core. Removal makes an optional verified backup and removes only validated Manager-owned paths and integrations. Unknown/partial states remain non-mutating; Linux upgrades remain outside the core installer.

The installer also has a separately gated printer-software recovery path, limited to manually confirmed X4 Pro/Plus on Debian base release 10. It downloads the matching pinned factory user-space archive when selected, verifies its exact size and SHA-256, backs up all of `/home/mks`, and overlays only the known Klipper, Moonraker, Fluidd, configuration, log, and G-code roots. Unrecognized or archive-absent files are preserved. Only Klipper and Moonraker services are stopped/restarted; Linux/eMMC and printer firmware are untouched. The archive is removed from cache after the attempt and the verified backup remains in `/var/backups/x4-printer-stack`. Physical-printer validation is still required before treating this as ready for use.
A separate read-only `printer_stack_check` mode compares the same selected Klipper, Moonraker, Fluidd, configuration, logs, and G-code paths against the pinned model archive. It reports missing, extra, content, type, permission, and owner differences along with service states. It removes its temporary archive and does not change printer files or services. Reported extras may be user data or customizations; only the separately confirmed recovery mode writes files.

### Macro visibility and printer warning (0.55.1-dev)

The saved model alone selects its macro card; the model-active attribute is a separate visibility gate from publication, collapse and ordering. The warning is a direct child of the workspace, outside every module page and sortable grid, so it remains visible across navigation when a supported selected model is unverified or mismatched. A matching selection removes the warning.
