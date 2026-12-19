"""Public verification keys embedded into the verified runtime and root helper.

Provision the public key only after the administrator has configured the
matching private signing key in Workers. Empty means cleanup is unavailable.
Never put private keys in source, the Manager runtime or the root helper.
"""
TRUSTED_KEYS = {}
