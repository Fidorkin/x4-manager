# X4 Manager

## Fresh installation on an X4 printer

A clean-install CLI is provided in `scripts/install_printer.py`. It supports Debian 12 (Bookworm) or newer with Python 3.11+, systemd, and the printer's non-root `mks` account. From a trusted checkout pinned to the exact commit shown by X4 Admin, run `sudo python3 scripts/install_printer.py --commit <commit-sha> --confirm`.

The installer refuses to overwrite `/opt/x4-manager`, an existing `x4-manager.service`, or a busy TCP port 8081. It installs the app under `/opt/x4-manager`, creates a Python virtual environment and systemd service, and serves the LAN app on port 8081. It does not configure Nginx, change Klipper/Moonraker, flash firmware, or modify printer configuration. Authentication is disabled by default; keep port 8081 on a trusted LAN and never forward it to the public internet. This installer is for a clean install only; the separate `scripts/install_manager.py` workflow is for upgrading an already-installed Manager.

Management, diagnostics and updates for Artillery 3D printers.

## Public API client (development)

The printer source snapshot (v0.4.0) is imported. The public API client is not yet connected to its routes or UI.
`modules/public_api.py` is a standard-library, read-only client for the public X4 API. It supports health, models, model-specific release manifests, shops and announcements. It rejects incompatible or malformed update metadata, and does not follow API redirects. The client must be called only in online mode.

No files are downloaded or installed, no telemetry is transmitted, and no printer settings are changed. A metadata check is not a hardware compatibility or file integrity check.

Run unit tests with `python3 -m unittest discover -s tests -v`.

## Imported printer baseline

The source snapshot preserves the current application, templates, diagnostics and authentication code. Runtime config, secret keys, password hashes, virtual environment, printer configuration and service files are not included. The uploaded snapshot calls init_auth(app); a fresh installation needs local config/auth.json and config/secret.key (generated locally, never committed). This baseline is not a standalone installer. Do not expose it directly to the internet. The local printer installation has not been modified.

## Manager 0.5.0

The LAN application defaults to offline with no login. Existing authentication code is retained; set the service environment X4_AUTH_ENABLED=1 to enable it (requires local credentials). Use only on a trusted LAN behind the existing reverse proxy; do not expose to the internet. This release adds read-only settings, updates, shops and announcements pages, and a mobile dropdown. Settings are persisted locally in ignored config/network.json. Manual selection of X4 Pro or X4 Plus is NOT hardware detection. The online switch permits only explicit public API queries from Manager; it does not change networking or other services and cannot cancel an already-running request. No telemetry, firmware flashing, file downloads, automatic installation or printer settings changes. Run tests in the existing Flask/psutil environment with X4_AUTH_ENABLED=0. Existing service config and runtime credentials are not modified by source updates.

## Manager 0.6.0

The Hardware page reads USB serial devices from Linux sysfs and matches the primary MCU against the active Moonraker configuration. It records an explicitly confirmed local passport in config/hardware.json. Host model and optional device-tree serial, primary USB VID/PID/serial, manually selected model and confirmation timestamp are saved. A missing host serial permits MCU-only matching and never proves host identity. A changed or missing MCU, changed host/model or unavailable configuration is reported; no automatic re-binding or write to Klipper takes place. Axis limits are displayed as configuration evidence only. Serial numbers stay local; no new API transmission. No eMMC identity, firmware compatibility, board revision or physical printer identification is inferred from this passport. The confirm action requires Klipper ready, a matching configured USB by-id device and explicit confirmation of the current observation. Do not use matching identifiers as authorization to flash firmware or apply a printer configuration. X4 Pro has not yet been hardware-tested.

## Manager 0.7.0

The Configuration page discovers the active Klipper config directory from local Moonraker, lists regular .cfg files (including subdirectories), opens them in a text editor, lists macro sections in the opened document and supports separate local drafts, saved diff, and downloading a text copy. Live CFG files are opened read-only; there is no apply, restart, syntax validation, G-code execution, upload to cloud, or automatic firmware action. Drafts are stored under ignored config/drafts, limited to 100 files and 256 KiB per document; source list is bounded to 400 files. Symlinked files/directories, hidden paths and traversal are excluded. UTF-8 only; editing in a browser may normalize line endings. The draft base hash and revision detect external changes and concurrent edits. A stale draft must be manually downloaded/discarded before editing again. Drafts may contain private configuration data; never publish them without review. The hardware passport remains separate and does not attest physical compatibility. Use the existing trusted LAN only.

## Manager 0.8.0

The Updates page supports explicit small-package staging; the Local packages page lists staged data, rechecks SHA-256, and deletes local copies even offline. The server re-fetches the published release for the locally selected model before downloading; browser-supplied URLs are never accepted. HTTPS only, GitHub release asset redirects restricted to known asset hosts, raw GitHub for pinned CFG/macros, no eMMC download yet. Limits: 8 MiB per package, 128 MiB total, 100 items and 512 MiB free-space reserve; short download timeout, one staging/verification operation at a time. Temporary data is cleaned on failure and next staging operation. All files remain in ignored config/packages, never extracted, installed or executed. Verification checks bytes against administrator-supplied manifest hash and size, not signatures, physical compatibility or current publication after staging. No public package is seeded; live download testing requires an explicitly published test package. The web request is synchronous, intended for small packages; slow network or worker timeout can interrupt it. Larger assets and eMMC require a separate transfer flow. No Klipper changes.

## Manager 0.9.0

Adds preliminary CFG structure/include inspection of current files or an overlay of saved drafts, without running Klipper or evaluating templates. It reports missing includes, cycles, unsupported include paths, duplicate-section warnings and common X4 sections. It does not implement Klipper's parser, validate values, Jinja, G-code, wiring or safety; unsupported layouts may be reported and warnings are not proof of errors. A successful inspection is never permission to apply a configuration. The Firmware page lists registered MCU versions and USB devices; the Display page reports service states and visible DRM/framebuffer information. Neither page writes firmware, changes interfaces, controls services or identifies physical display models. All checks are local and read-only. Real device and package download testing still required.

## Standalone presentation demo

The presentation-only demo is maintained in the separate [`Fidorkin/x4-manager-demo`](https://github.com/Fidorkin/x4-manager-demo) repository and deployed at <https://x4-manager-demo.fidorkin.workers.dev/>. It has its own source snapshot, build and deployment; this Manager repository does not import, build or test the demo. Treat the demo as a visual reference only; its hardware readings and actions are simulated.

## Manager 0.10.0

Verified packages in configs/macros categories can be inspected offline, as UTF-8 CFG or ZIP containing only CFG files. ZIP members are read in memory, never extracted; paths, duplicate names, symlinks, encryption, compression types, file count (80), per-file size (256 KiB) and total expanded size (2 MiB) are checked. The package bytes are rehashed before use. Users select one member and an existing target CFG, review contents and diff, then explicitly import it as a separate draft. Existing drafts are not overwritten and changed live files invalidate previews. No automatic creation of new CFG files, apply, restart, hardware compatibility or signature check; the local model must match, and offline import cannot verify current release publication. The public demo shows the new controls disabled. Printer testing remains pending.

## Manager 0.11.0

Read-only configuration preflight checks the saved hardware passport, existing nonstale drafts included in the proposed CFG tree, structural findings, Klipper ready/Idle, print state, virtual SD, pause state, Moonraker queue and every enumerated heater. Heater target and power must be zero and observed temperature must be at most 50 C. Unknown/missing observations block the preliminary check, including an unavailable host serial. Long configured idle timeouts may keep Klipper in Ready for a long time. No changes are made to that timeout or printer state. This is only a point-in-time inspection; it neither prevents external commands nor validates the actual configuration or electrical compatibility. The apply control is intentionally disabled, even with no findings. The public demo displays placeholders only. All new Python tests await execution on the printer.

## Manager 0.12.0

The configuration change plan records hashes of all accessible CFG files and saved draft revisions, the manually selected model and the saved passport hash. It takes two bounded scans around include-tree inspection, serializes Manager draft writes, detects missing or stale draft sources, and lists old/new hashes and sizes. Recheck and ZIP export recompute the token; changed observations require a new plan. ZIP contains only changed draft files and manifest.json, never modifies live configuration. Export requires a selected model, saved passport, no structural findings and all changed files included. This is not a hardware compatibility, runtime readiness, or Klipper validation check. External writes are not prevented; there is no apply authorization. No automatic import of plan archives. Limits: 8 MiB total source CFG text and 2 MiB changed draft data. The demo displays placeholders and disables export. Python tests pending execution.

## Manager 0.13.0

The local configuration plan journal saves up to 40 explicitly registered, currently exportable plans in ignored config/config-history. It records manifest hashes and the most recent on-demand read-only comparison, never draft contents. Comparison distinguishes original, proposed, partially matching and unexpected files, including added or removed files. The stored root, selected model and saved passport hash must still match. A match proves only observed file hashes, not that Klipper loaded them or that the hardware is safe. External changes may occur during or after observation. This is a local plan journal, not a record of actual installation; no live writes, automatic restart or installation. Records may be deleted without touching CFG or drafts. Demo shows placeholders; Python tests remain pending.

## Manager 0.14.0

The developer can build a source-only release ZIP with `python3 scripts/build_manager_bundle.py --ref <trusted-commit> --output release-output` from a trusted checkout. It includes committed application/UI/test files only, not runtime config, venv, credentials or demo. The script prints the ZIP hash and size for publication through Admin as category `other`, filename `x4-manager-VERSION.zip`, exact model and version. The local package inspector rechecks outer SHA-256, model, archive paths/types/limits, manifest file hashes, newer numeric version and Python/JSON syntax without extracting or executing source. The commit field is metadata, not authenticated provenance. Tests are included but never executed by the inspector. No signing, installation, service changes or automatic execution. No release asset published yet. A trusted release process and tested installer are still required. Demo controls are disabled. Python tests pending execution.

## Manager 0.15.0

An experimental, explicit CLI installer for the existing /opt/x4-manager LAN installation (not a fresh OS installer). From a separately trusted checkout, use scripts/install_manager.py check or install with independently trusted bundle SHA-256, expected version and commit; install additionally requires --confirm and sudo. Never execute it from a downloaded untrusted package. It requires the existing x4-manager.service with WorkingDirectory=/opt/x4-manager, non-root service account, auth disabled and healthy localhost /api/system. Tests run under the service account in a separate temporary tree before switching code. The source-only switch stops only x4-manager, preserves config/venv/profiles/firmware and service configuration, and checks the new version through localhost. On failure it attempts recovery of previous source components and checks service health; interrupted transactions require explicit recover from the trusted external checkout. No automatic boot recovery; multi-component rename is not globally atomic. No web privilege escalation or install endpoint, no Klipper or OS changes. The installer remains untested on the actual device; do not use until printer testing. No signed release or published asset yet.

## Manager 0.16.0

The MCU page can inspect a previously staged firmware-category ZIP with exactly `manifest.json` and `firmware.bin` (primary MCU only). Schema 1 fields: kind `x4-primary-mcu`, model, version, mcu_type, board_revision, bootloader, usb_vid, usb_pid, klipper_version, image_sha256, image_size. Archive and image hashes, sizes and member types are checked. Observable selected model, saved hardware identity, Klipper state/version, MCU type and USB ID are compared. Physical PCB revision and bootloader remain unknown even if observed fields match; manifest declarations are not evidence of physical compatibility. No real board values have been assumed, no firmware assets created or published, no binary execution, USB reconfiguration or flashing. Signature and release-currentness are not verified offline. Demo controls disabled. New tests pending execution.

## Manager 0.17.0

The Display page inspects staged `interfaces` ZIP packages for the existing Makerbase Client or KlipperScreen service. Schema 1 manifest: kind `x4-display-interface`, model, version, service, architecture, os_id, os_version, host_board, screen_model, resolution, files (relative `payload/` names mapped to size and SHA-256). ZIP paths, member types, duplicate/colliding names, bounds and individual hashes are checked without extraction. The selected model, saved hardware identity, Linux architecture/distribution/version, host board and service availability are compared. Physical screen type/resolution, touch input, dependencies and signature remain unverified; framebuffer dimensions do not prove physical panel identity. Limits: 120 archive members, 4 MiB expanded total and 2 MiB per payload file. No real interface asset published, no service changes or installation. Demo controls disabled. New tests pending execution.

## Manager 0.18.0

The Updates page adds read-only system update status for Linux packages, Klipper, Moonraker and Fluidd. It uses local Moonraker GET /machine/update/status?refresh=false and printer/server info; never forces network refresh, runs apt or invokes update endpoints. Cached version differences are not proof of newer releases or current internet availability. Dirty/invalid repositories and reported warnings/anomalies require review; missing fields remain unknown. Linux package list is bounded to 100 display entries. Manager offline mode does not control Moonraker's own independent background refresh settings. No update actions or new sudo permissions. Demo shows placeholders; Python tests pending execution.

## Manager 0.19.0

Settings now contains voluntary usage statistics and independent manual bug reports, matching Admin API 0.3.0. Default off; enabling creates a random UUID locally, not a hardware identifier. A separate manual click sends model, Manager version, UUID and consent to /v1/heartbeat only when online and enabled. Confirmed submissions are limited locally to one UTC day; recorded:false is not interpreted as successful recording. No timer or background sender. Reports send only explicitly entered text (5–2000 UTF-16 units), model, version and consent, without UUID or auto-attached logs/configuration. Disabling local consent stops future statistics but does not erase existing server records. API feature switches remain controlled by Admin; no switches were changed. Requests use fixed HTTPS destinations and no redirects; timeouts have unknown delivery and reports may duplicate if retried. Demo is inert. Python tests pending execution.

## Manager 0.20.0

Built-in offline Help (`/help`) provides ten Russian/English topics with local navigation and distinguishes read-only/draft capabilities from disabled installation features. Help appears in desktop/mobile menus and the public demo. No printer changes or new permissions. Three tests cover rendering, translations and local links; Python tests pending execution.

## Manager 0.21.0

Integration fixes: diagnostics now reports the actual Manager version; archive readers handle malformed DEFLATE data as a controlled error where applicable. GitHub Actions checks Python unit tests, application JavaScript syntax and source package creation. The presentation demo is built independently in its own repository. on Python 3.11 / Node 22. CI does not deploy to printers or publish releases. User-facing instructions are frozen until hardware testing is complete. Beta is not declared ready until test results are reviewed.

## Manager 0.23.0

The configuration plan UI can rehearse a currently exportable plan using private temporary directories only. It reads and hashes the live CFG snapshot without writing it, then tests replacement of all proposed files on copies and an intentionally injected failure after the first replacement on a separate copy. Both complete expected file sets are checked by hashes, and the original plan token is rechecked afterward. This is not a live installer, a Klipper parse, a crash/power-loss recovery implementation or proof of hardware compatibility. No service changes, motion or heating. Real apply remains disabled. User-facing instructions remain frozen until device testing.

## Manager 0.24.0

The CFG rehearsal adds a private lab transaction with an fsynced journal, original/proposed content and per-file atomic replacement. Recovery reads persisted state, verifies hashes, rejects unexpected edits and can repeat a partially interrupted restoration. A committed transaction is verified rather than reversed. CI exercises abrupt child process termination using os._exit after a replacement. The lab is created only under a private temporary directory; there is no live apply entry point or automatic boot recovery. Power-loss behavior on actual eMMC, metadata preservation, concurrent writers, and Klipper coordination remain unverified. Instructions remain frozen until device testing.

## Manager 0.25.0

The configuration page reads loaded Klipper startup configuration, state, pending SAVE_CONFIG flag and warning count. The fingerprint is derived from the configfile.config parameter map, not source-file bytes, and never proves plan application. Moonraker state is sampled before and after the observation; inconsistent or missing data blocks a positive result. A pure simulated restart state machine checks preflight, witnessed startup/disconnection, failure, timeout and expected fixture fingerprint. No live restart sender, no write route, no automatic recovery on actual hardware. Official references: https://www.klipper3d.org/Status_Reference.html and https://moonraker.readthedocs.io/en/latest/external_api/printer/. Instructions remain frozen until device testing.

## Manager 0.27.0

The Hardware page includes a read-only possible eMMC transfer assessment. It compares the saved passport, manually selected model, observed USB serial identities and the loaded configured by-id path, including when Klipper is not ready. An absent MCU can also mean a disconnected cable, power loss or fault. Every detected serial USB device is listed as an observation, never as an automatically selected board. Required review steps link to model settings, hardware, configuration, firmware, display and maintenance. No physical model detection, transfer confirmation, determination that flashing is required, automatic profile selection, live configuration write or restart. The existing explicit passport confirmation remains unchanged. User instructions remain frozen until device testing.

## Manager 0.29.0

The Packages page adds a read-only configuration catalog for X4 Pro and X4 Plus. Local records are grouped by model and declared stock/mod edition, with unclassified legacy packages. The existing Admin API has no edition field; the explicit filename convention is `<model>-<stock|mod>-<cfg|macros>-<package-version>.zip` (or `.cfg`), matching model, category and version metadata. Package and release versions are shown separately. Classification is not proof of factory origin. Local size status is not a new SHA-256 verification; inspect uses the existing verified draft-import mechanism. Online catalog reads one published release page only on explicit request, requires online mode and the selected model, and rechecks settings afterward. No new firmware, factory CFGs, MOD archives or Admin schema changes were published. No installation. User instructions remain frozen.

## Manager 0.30.0

The configuration catalog supports optional `edition` metadata from X4 Admin 0.9.0 / API 0.4.0. Valid explicit declarations (`stock`, `mod`, `unclassified`) take precedence over the legacy filename convention; absent/null fields remain backward compatible. Invalid declarations and declarations on other package categories are rejected. The catalog displays how the edition was determined, without claiming verified origin or compatibility. No real configuration archives are published and no installation is enabled.

## Manager 0.31.0

Adds configuration bundles with manifest schema 1 (`x4-config-bundle`), model, edition, category, independent package version and a size/SHA-256 map covering every CFG. `scripts/build_config_bundle.py` builds deterministic ZIPs from explicitly selected files in a trusted developer source directory, prints metadata for Admin, refuses overwrite and validates the produced archive. Inspection verifies the outer package hash through the existing import flow, then checks the manifest, all internal files and matching metadata. Legacy ZIP/CFG packages remain supported and are visibly marked as lacking a manifest. No live config changes or new installation privileges. A manifest is not a digital signature, proof of origin, a Klipper parse, or hardware approval. No real factory or MOD configuration was included, downloaded or published. Instructions remain frozen until device testing.

## Manager 0.32.0

Manual exact release/package status checks use API 0.5.0 and respect the selected model and online mode. Each local package stores the last 12 observations, with timestamps and sticky revocation until package deletion. Missing/disabled/unavailable API results are not revocations, and listed status is not installation approval. The existing CFG draft import flow refuses known revoked packages; inspection remains possible, and existing drafts are not modified. Corrupt status history blocks new imports. No automatic checks, live CFG writes, deletion, or installation. This is local observation history, not a cryptographically authenticated revocation list. Production API 0.5.0 deployment remains unverified.

## Manager 0.33.0

Updates now labels the numerical version relation of explicitly named Manager bundles only. Other categories are not ordered against unrelated installed components. A local versions panel lists staged CFG/macro candidates for the selected model and compares every file in an explicitly selected verified package against disk paths, rechecking observed hashes and model/root. The comparison never claims a full installed version or loaded configuration, even when every file matches; package versions of CFG/macros/MCU/display remain unknown. System version observations remain in the existing Moonraker section. No online requests in the local comparison, no installation, no printer changes. User instructions remain frozen.

## Manager 0.34.0 — pre-device integration checks

Expanded the printer-side read-only smoke script to 31 observations (including model/eMMC, catalog, package distribution records, component inventory and loaded Klipper observation). Added all-page Flask template and locale checks, route method checks, and Chromium tests for 13 demo pages in two languages, mobile navigation and disabled hardware actions. Local package metadata now requires a valid release version; corrected numeric zero rendering and the package chooser label. No new installation capability or device changes. Production Cloudflare deployment and real X4 Plus test results are still required. Instructions remain frozen until device testing.

## Manager 0.35.0

User-requested visual phase 1: a Fluidd-inspired shared light/dark color palette, persistent local browser theme, compact card spacing and non-stretching grid items. No printer/API state changes; the theme toggle works in the public preview too. Menu restructuring, independent masonry columns, nine-dot rearrangement and the online mode redesign are separate follow-up phases. Instructions remain frozen.

## Manager 0.36.0

Dashboard and Diagnostics use independent flex columns (one stacked column on narrow screens). Nine-dot handles support pointer drag/drop across and within columns, with a drop marker, keyboard alternative, per-page localStorage preferences and reset. Visual preferences work in the public demo without enabling device controls. Existing data IDs and device logic are preserved. Other forms and lists are unchanged; no printer changes.

## Manager 0.37.0

User-requested navigation: collapsible desktop rail with icons, active page label and stored local preference; mobile overlay drawer with backdrop, Escape and inert background. Native select retained for no-script fallback. Theme, languages and existing routes remain unchanged; no printer changes.

## Manager 0.38.0

The global header shows the saved ONLINE/OFFLINE mode in green/red and prompts before a change. The demo displays no data and performs no settings requests. The mode is not internet connectivity; OFFLINE blocks new Manager requests, not Linux networking or an already-started request. Partial model/mode updates are serialized via a local file lock and compare the expected previous field, preserving the other setting. The existing settings page now changes model only; online controls react to the saved mode. No automatic statistics, downloads or other remote operations on mode switching. Statistics consent in the warning is a separate follow-up. No printer installation.

## Manager 0.39.0

The ONLINE confirmation is a local modal with optional statistics consent initialized from the saved server preference (default off). Confirm saves explicit consent before enabling online mode, under feedback and network settings locks with stale-state checks; cancelling changes nothing. OFFLINE preserves consent. No heartbeat/report is sent automatically, no server-side telemetry switch is modified. Consent and network mode still use separate files; if mode persistence fails after consent was saved, the API reports a partial outcome and the UI reloads both states. Demo never reads or writes real settings. Unit tests use temporary storage and browser tests mock local API responses. No printer installation.

## Manager 0.40.0

The existing movable dashboard and diagnostics cards can now collapse independently via a separate disclosure button. Their live-data nodes stay mounted; nine-dot handles remain available. Collapsed state is stored per page in the browser independently of column order, and Reset restores the default layout and expands all cards. The demo supports the same visual controls without enabling device actions. No printer/API changes.

## Manager 0.41.0

Each explicit package download offers separate optional reporting consent, including indefinite retention disclosure. Only newly staged SHA-256-verified packages are reported, not cached packages, local imports or verification actions. A random installation UUID is reused from local feedback state; event UUID is generated once. No automatic retries or background reporting. A failed report does not undo a successful download. The server switch remains disabled until deployment and testing. No printer installation.

### 0.41.1
Manual heartbeat and error-report delivery now hold the network settings lock during the online check and request, preventing a concurrent mode/model change from overtaking delivery. Mode changes may wait for an in-flight request. No new telemetry or automatic sending.

### Manager 0.42.0
Contribute menu and local landing page. Optional X4_CONTRIBUTE_URL environment variable must be an HTTPS origin; default unset. User opens the portal manually in a new browser tab, without sending printer identifiers or automatic network requests to the portal. Browser access is independent of Manager's offline mode.

### Manager 0.42.1
Offline language pack validation helper accepts the Admin exported partial JSON dictionary, rejects duplicate or unknown keys and invalid values, and merges with English fallback. Eight provisional additional languages. No installation, activation or network retrieval yet.

### Manager 0.42.2
Validated partial language dictionaries can be stored atomically under config/languages and listed or read with current English fallback. Invalid replacements preserve the previous file. No HTTP import or activation UI yet.

### Manager 0.42.3
Local language API lists installed dictionaries and reads merged translations. Explicit confirmed same-origin JSON POST imports a partial dictionary. No automatic download or UI activation yet. Corrected unknown-key test fixture.

### Manager 0.43.0
Manual JSON import on Contribute page and installed language selector. Browser preference persists; unavailable additional language falls back to Russian. English fallback for untranslated strings. No automatic download. Demo has no additional language API.


## Removing X4 Manager

The sidebar removal action requires typing the full confirmation phrase. It removes only `/opt/x4-manager`, `x4-manager.service`, the optional `x4-presence.service` / timer when they match this project, and the Manager-owned uninstall helper. Klipper, Moonraker, Nginx, firmware, printer configuration, operating-system packages, and the `mks` account are left untouched. If an update is active or an installed service does not match the known Manager unit, removal stops without deleting the installation.
