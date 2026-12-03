# X4 Manager

Management, diagnostics and updates for Artillery 3D printers.

## Public API client (development)

The existing printer installation is not yet imported into this repository.
`modules/public_api.py` is a standard-library, read-only client for the public X4 API. It supports health, models, model-specific release manifests, shops and announcements. It rejects incompatible or malformed update metadata, and does not follow API redirects. The client must be called only in online mode.

No files are downloaded or installed, no telemetry is transmitted, and no printer settings are changed. A metadata check is not a hardware compatibility or file integrity check.

Run unit tests with `python3 -m unittest discover -s tests -v`.
