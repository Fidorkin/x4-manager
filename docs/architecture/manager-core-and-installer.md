# X4 Manager: core and universal installer

## Purpose

Build a printer-side X4 Manager whose core can keep running across Linux releases found on supported printers. The initial hardware targets are Artillery Sidewinder X4 Pro and X4 Plus. Other printer models and manufacturers may be added through model adapters later.

This document records the project architecture and current boundaries. Current work is limited to X4 Manager core and the printer installation path. The only implemented write path is a gated development test installation of the core on a clean, planned-but-unverified X4 Pro/Plus target. It does not authorize or implement Linux upgrades, firmware flashing, or printer configuration changes.

## Keep the existing Manager separate

- The `oldx4` branch preserves the legacy application.
- The `main` branch is the new Manager; its code lives separately from the legacy implementation.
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

The read-only installer preview also carries an ordered plan for each candidate mode. Update, recovery, reinstall, and removal require explicit confirmation. For a consistent snapshot, the future flow stops only `x4-manager.service` before backup; if backup fails, it must retain the existing installation and restart that service. Full reinstall stages and validates the target release before deleting anything. When the ownership manifest is valid, full reinstall and removal show every declared owned path with its kind and current observation, plus the backup destination outside the owned scope. Full reinstall keeps the backup outside the owned scope, removes only Manager-owned files/services, and installs the selected release fresh; it does not restore the backup automatically. Removal offers a backup by default and shows its verified owned scope before final confirmation. These plans are guidance for the future installer interface and are not executable instructions in this stage.

A separate `test_install` path is available only for a clean standard state, a manually confirmed X4 printer, an exact Linux combination already listed as planned, and a selected offline adapter. It omits the verified-compatibility gate but requires confirmation of the detected Linux release and architecture, acceptance of the unverified risk, a typed target phrase, and a final install phrase. It installs only the core and its local service/proxy. This path is not a compatibility approval and does not write evidence or change the matrix status. Unknown/partial states, unsupported or unplanned combinations, and unconfirmed printer models remain diagnostic-only.

Full reinstall means: create a backup, remove the Manager-owned installation, then install it again. The backup covers Manager data/settings/modules/extensions. It must not include full Linux/eMMC images. Uninstall/reinstall must preserve printer operation by leaving Linux, Klipper, Moonraker, firmware, printer configuration, and unrelated services alone.

Removing an extension does not undo changes that extension already applied to the operating system or printer. Safe rollback is not part of this initial scope.

## Offline package boundary

At this stage, the core package contains only the Manager core runtime and offline adapters. Modules and extensions are postponed until the core is installed on a printer. Linux and eMMC images are excluded; their handling remains a later, separate project stage.

The core package builder creates the offline core payload; a separate test-install kit builder bundles that payload with matching PuTTY installer source and instructions. The payload is marked `installation_supported: false` for general installations. Only the gated development test path can install it on a planned, unverified target. Package validation checks paths, types, checksums, metadata, adapter descriptors, and implementation files before staging. SHA-256 detects corruption and inconsistency; it does not authenticate the publisher. The kit contains no modules/extensions or Linux/eMMC images.

## Validation plan

The compatibility matrix may mark an exact target verified only when its record includes a unique test ID, UTC test time, full core commit hash, a passed result, and matching OS ID/version and architecture. Evidence must include the same source commit as the packaged core; passing another revision does not verify a newer core. Printer testing still needs to cover the Manager and relevant printer functions; an OS boot or screen result alone is not Manager compatibility evidence. Read-only printer probes currently cover Klipper and Moonraker on X4 Pro (Debian 10 target) and additionally the Makerbase screen client on X4 Plus. These service names remain provisional and must be confirmed on each target combination.

1. Keep the X4 Pro factory Linux 10 state as a reference target after the factory-image boot issue is resolved.
2. In parallel, continue checking the existing X4 Plus installation on Linux 12.
3. Once the Linux-update extension is ready, restore the Plus to its factory Linux 10 baseline and validate the staged path 10 → 11 → 12, then 13 if that path is available and supported.
4. Preserve a recoverable eMMC copy of the known-good Plus Linux 12 state before replacing it with factory Linux 10. Record the observed result after every stage so failures can be tied to a specific transition.
5. At each stage, check that the printer boots and that Manager, Klipper, Moonraker, the stock screen, and the web interface remain usable.

The X4 Pro factory image's current boot failure is unresolved; this plan does not assume its cause or treat it as a Manager defect.

## First implementation stage

Keep read-only environment detection and installer preview available for all modes. The development test-install path performs fresh preflight, validates that the running installer source matches the payload, then stages and activates only the Manager core, its service, and dedicated Nginx proxy. It checks API health and records the owned scope. Unknown/partial states remain non-mutating. Update, recovery, reinstall, and removal remain future work; Linux upgrades remain outside the core installer.
