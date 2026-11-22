from __future__ import annotations

from pathlib import Path

# Names that suggest passwords or keys. Deliberately broad: a false alarm costs you one
# click (open the file yourself), a leak costs more.
SENSITIVE_PARTS = ("password", "passwd", "secret", "credential", "token", "private_key",
                   "privatekey", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "apikey",
                   "api_key", "wallet", "seedphrase", "seed_phrase", "recovery_key")
SENSITIVE_EXTENSIONS = frozenset({".pem", ".key", ".pfx", ".p12", ".kdbx", ".kdb", ".ppk",
                                  ".keystore", ".jks", ".gpg", ".asc", ".pgp", ".env"})
SENSITIVE_NAMES = frozenset({"known_hosts", "authorized_keys", ".netrc", "_netrc", "netrc"})


def is_sensitive_name(name: str) -> bool:
    lower = name.lower()
    return (lower.startswith(".env") or lower in SENSITIVE_NAMES
            or Path(lower).suffix in SENSITIVE_EXTENSIONS
            or any(part in lower for part in SENSITIVE_PARTS))


def read_problems(config, path: Path) -> list[str]:
    """Reasons I won't display this file's contents. Empty means it is fine to show."""
    if not path.is_file():
        return [f"'{path.name}' isn't a file, so there are no contents to show."]
    if is_sensitive_name(path.name):
        return [f"'{path.name}' looks like it may hold passwords or keys, so I won't display "
                "it. You can open it yourself."]
    if path.suffix.lower() not in config.readable_extensions:
        allowed = ", ".join(sorted(config.readable_extensions))
        return [f"I can only show text files ({allowed}), not '{path.name}'."]
    return []