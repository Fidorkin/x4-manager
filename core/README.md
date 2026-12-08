# X4 Manager core

This directory contains the first core components for the rebuilt Manager. The legacy application is preserved in the separate `oldx4` branch and is not imported by the new core. Core source syntax targets Python 3.7 so Debian 10 can be included in the compatibility work; the code still needs execution and printer validation on each supported target.

The first components are a read-only host report and a conservative installer preview. The preview lists candidate modes from observed state; it does not execute them. They are intended for review on a development machine before any installer actions are implemented. They do not update Linux, install packages, start/stop services, flash firmware, or edit printer files.

`api_server.py` is the first local runtime endpoint. It uses only Python's standard library, binds to `127.0.0.1`, and serves `GET /api/system` with core/API version and Python version. It has no printer-control routes. A service unit template exists, but nothing installs, enables, or starts it yet. The diagnostic archive includes the source, but remains non-installable.

`systemd/x4-manager.service` is a template for an unprivileged service with filesystem and address-family restrictions. `DynamicUser=yes` asks systemd for a temporary service identity rather than creating a permanent account. Before install/update/recovery/reinstall, the read-only preflight checks local account files and the NSS lookup configuration; a persistent `x4-manager` user/group or an unknown account provider blocks these modes. `service_unit.py` only compares a unit file with the exact bundled template; it never installs, reloads, enables, or starts the service. The template and service still need validation on each printer/Linux combination.

Run on Linux with the standard library:

```sh
python3 core/host_report.py
python3 core/host_report.py --json
python3 core/host_report.py --confirm-model x4-plus
python3 core/adapter_registry.py
```

The report treats the device-tree board name as an observation, not proof of the physical printer model or board revision. Manager presence checks cover only `/opt/x4-manager`, `/var/lib/x4-manager`, and `x4-manager.service`; a missing marker does not prove that no installation exists elsewhere. Partial or unknown results list the directory, service, path-match, and API findings and require a human diagnosis.

Installer readiness checks compare the running Python version with `minimum_python` in the bundled `build_info.json` and block core install/update/recovery/reinstall candidates when it is below the declared minimum or the metadata is missing/invalid. They also read the installed systemd version and require version 232 or newer for modes that install or replace the service template; removal does not depend on that template version or the temporary service identity. These checks are preflight signals, not proof that all dependencies or printer functions work on the detected system.

The installer preview now includes an inert ordered plan for each suggested mode: clean install, update, core recovery, full reinstall, and removal. Update, recovery, reinstall, and removal show explicit confirmations before changes. Before data backup, the plan stops only `x4-manager.service`; a failed backup prevents deletion and requires restoring that Manager service. Full reinstall stages and validates the release before deleting the current installation, keeps its verified backup outside Manager-owned paths, and does not restore it automatically. Removal offers a backup and requires a separate final confirmation. The plans describe intended steps only; no install, update, recovery, or removal operation is executable yet.

When a root-owned ownership manifest is complete and valid, the report and all backup-mode plans list every declared Manager-owned path and its observed state. Missing or invalid manifests, or manifests with missing declared paths, block backup-dependent modes. Removal and full reinstall show this exact scope and the separate backup destination.

`manager_backup.py` has a read-only planning mode by default. Its explicit `--create` mode creates only a Manager backup archive, after revalidating the manifest, confirming root execution, checking that the Manager service is inactive, checking free space, rejecting special files and mounted filesystems inside the backup tree, and preserving symbolic links as links without following them. Before publishing the archive it reads it back and checks the member paths/types, entry count, and metadata, then writes an adjacent SHA-256 file. The installer does not call this writer yet, and the diagnostic-only bundle deliberately excludes it so the bundle cannot write a backup onto a printer.

`ownership_manifest_writer.py` also plans read-only by default. Its explicit `--write` mode can create only `/var/lib/x4-manager/ownership.json`, and only when the standard app/data roots and service unit are present, protected, root-owned, and match the loaded systemd unit. It refuses to overwrite a manifest and validates the new record after writing. It does not install files or start, stop, or modify services. The installer does not call it yet, and the diagnostic-only bundle excludes it.

The Manager health check makes one bounded GET request to `http://127.0.0.1:8081/api/system`, accepts only a local HTTP 200 response with a JSON version field, and does not follow redirects. An unavailable endpoint is uncertainty, not proof that the installation is corrupt.

`compatibility_matrix.json` records the X4/Linux validation goals. `compatibility.py` reports planned, unknown, blocked, or evidence-backed verified status. Verification records require unique test IDs, UTC timestamps, a full 40-character core commit, and passed results, alongside exact OS/version/architecture matches. It never treats a planned target as supported. The matrix ships locally with the core; it does not fetch adapter code from the internet.

`bundle_validator.py` checks a diagnostic archive and its adjacent SHA-256 sidecar without extracting or executing members. It rejects unsafe paths, non-regular members, duplicate paths, oversized archives, mismatched source checksums, and missing implemented adapter code/descriptors. Its checksum checks detect corruption and inconsistency; they are not a digital signature or publisher authentication.

`adapter_registry.py` validates the local adapter manifest, descriptor hashes, IDs, API version, paths, capability/notes field shapes, and duplicate JSON keys. It only reads JSON metadata and never imports or executes adapter code. Current printer descriptors are planning records; they do not implement printer actions. The hashes detect accidental mismatch inside the bundle; they do not authenticate a downloaded core package.

`adapter_runtime.py` selects matching printer and Linux descriptors from the local registry using the manually confirmed model and normalized Linux release. An adapter is usable only when its code is in the core allowlist and its declared capabilities exactly match the implementation. The Debian-family runtime adapter reads the systemd version and selected systemd unit status. The X4 Pro adapter reads Klipper and Moonraker service states for the Debian 10 target; the X4 Plus adapter reads Klipper, Moonraker, and Makerbase screen-client service states. Service names are provisional observations that must be confirmed on each printer/Linux combination. These probes are read-only and do not establish compatibility. The installer preview separates suggested candidate modes from readiness gates. It lists blocked checks and always returns an empty executable-mode list; partial or uncertain Manager states and unknown Linux adapters remain diagnostic-only.

The printer adapters add read-only probes after the model is manually confirmed. X4 Pro probes `klipper.service` and `moonraker.service`; X4 Plus also probes `makerbase-client.service`. Names must be validated on each printer/Linux target. Probe results are observations, not compatibility evidence.

`ownership_manifest.py` defines a read-only ownership inventory contract for future backup/reinstall/removal work. It accepts only a root-owned, non-group/world-writable manifest, rejects duplicate JSON keys, requires the standard Manager roots and service, rejects paths outside the Manager namespace, and detects symlink or type changes without following links. The backup root is `/var/backups/x4-manager`, outside the owned-path allowlist, so removing Manager data cannot remove the saved backup. The installer does not call either the manifest writer or backup writer yet; missing or invalid ownership data blocks destructive modes. The manifest module itself performs no file changes.
