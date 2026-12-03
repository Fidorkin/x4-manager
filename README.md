# X4 Manager

Management, diagnostics and updates for Artillery 3D printers.

## Public API client (development)

The printer source snapshot (v0.4.0) is imported. The public API client is not yet connected to its routes or UI.
`modules/public_api.py` is a standard-library, read-only client for the public X4 API. It supports health, models, model-specific release manifests, shops and announcements. It rejects incompatible or malformed update metadata, and does not follow API redirects. The client must be called only in online mode.

No files are downloaded or installed, no telemetry is transmitted, and no printer settings are changed. A metadata check is not a hardware compatibility or file integrity check.

Run unit tests with `python3 -m unittest discover -s tests -v`.

## Imported printer baseline

The source snapshot preserves the current application, templates, diagnostics and authentication code. Runtime config, secret keys, password hashes, virtual environment, printer configuration and service files are not included. The uploaded snapshot calls init_auth(app); a fresh installation needs local config/auth.json and config/secret.key (generated locally, never committed). This baseline is not a standalone installer. Do not expose it directly to the internet. The local printer installation has not been modified.
