"""Encryption at rest for loan files (envelope encryption).

Each application gets its own random 256-bit data key (DEK). The DEK encrypts the sensitive
columns (``file_json``, ``draft_md``, ``documents_json``, ``review_json``, ``officer_metrics_json``)
with AES-256-GCM, and is itself
wrapped by a key-encryption key (KEK) from a :class:`KeyProvider`. The default provider reads
``CREDSBANKING_KEY``; a KMS adapter only has to implement ``wrap`` / ``unwrap``.

Rotating the KEK re-wraps the small DEKs and leaves the data untouched.

Formats (all base64 is standard, with padding):

* wrapped DEK, stored in ``applications.dek``: ``v1:<key id>:<b64(nonce || AESGCM(KEK, DEK))>``
* encrypted field: ``enc:v1:<b64(nonce || AESGCM(DEK, plaintext))>``

Associated data binds every ciphertext to its place: ``credsbanking-dek:<ref>`` for a wrapped
DEK and ``<ref>:<column>`` for a field. A ciphertext copied to another row or column won't decrypt.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import os
from typing import Optional, Protocol

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

FIELD_PREFIX = "enc:v1:"
ENCRYPTED_COLUMNS = ("file_json", "draft_md", "documents_json", "review_json", "officer_metrics_json")


class KeyError_(Exception):
    """A key is missing, malformed or wrong. (Named so it doesn't shadow the builtin.)"""


def generate_key() -> str:
    return base64.b64encode(AESGCM.generate_key(bit_length=256)).decode()


def _decode_key(text: str) -> bytes:
    try:
        raw = base64.b64decode(text.strip(), validate=True)
    except (binascii.Error, ValueError):
        raw = b""
    if len(raw) != 32:
        raise KeyError_("A Credsbanking key must be 32 random bytes in base64 (make one with "
                        "`credsbanking keys generate`).")
    return raw


def key_id(key: bytes) -> str:
    return hashlib.sha256(b"credsbanking-kek:" + key).hexdigest()[:12]


class KeyProvider(Protocol):
    def current_id(self) -> Optional[str]: ...
    def wrap(self, dek: bytes, ref: str) -> str: ...
    def unwrap(self, wrapped: str, ref: str) -> bytes: ...


class EnvKeyProvider:
    """KEK from ``CREDSBANKING_KEY``. Retired keys stay readable through ``CREDSBANKING_OLD_KEYS``
    (comma-separated) until ``credsbanking keys rotate`` has re-wrapped every DEK."""

    def __init__(self, key: Optional[str] = None, old_keys: Optional[list[str]] = None):
        key = key if key is not None else os.environ.get("CREDSBANKING_KEY", "")
        if old_keys is None:
            old_keys = [k for k in os.environ.get("CREDSBANKING_OLD_KEYS", "").split(",") if k.strip()]
        self._current = _decode_key(key) if key.strip() else None
        self._keys = {}
        for k in ([key] if self._current else []) + old_keys:
            raw = _decode_key(k)
            self._keys[key_id(raw)] = raw

    def current_id(self) -> Optional[str]:
        return key_id(self._current) if self._current else None

    def wrap(self, dek: bytes, ref: str) -> str:
        if not self._current:
            raise KeyError_("CREDSBANKING_KEY is not set, so new data can't be encrypted.")
        nonce = os.urandom(12)
        ct = AESGCM(self._current).encrypt(nonce, dek, b"credsbanking-dek:" + ref.encode())
        return f"v1:{key_id(self._current)}:{base64.b64encode(nonce + ct).decode()}"

    def unwrap(self, wrapped: str, ref: str) -> bytes:
        try:
            version, kid, blob = wrapped.split(":", 2)
        except ValueError:
            raise KeyError_(f"{ref}: the stored data key is malformed.") from None
        if version != "v1":
            raise KeyError_(f"{ref}: unknown data-key format {version!r}.")
        kek = self._keys.get(kid)
        if kek is None:
            raise KeyError_(f"{ref} is encrypted with key {kid}, which is not in CREDSBANKING_KEY or "
                            "CREDSBANKING_OLD_KEYS.")
        raw = base64.b64decode(blob)
        try:
            return AESGCM(kek).decrypt(raw[:12], raw[12:], b"credsbanking-dek:" + ref.encode())
        except InvalidTag:
            raise KeyError_(f"{ref}: the data key does not match this application (wrong key or tampered "
                            "row).") from None


_provider: Optional[KeyProvider] = None


def provider() -> KeyProvider:
    """The active provider: one set with :func:`set_provider`, else a fresh ``EnvKeyProvider``."""
    return _provider or EnvKeyProvider()


def set_provider(p: Optional[KeyProvider]) -> None:
    """Plug in a KMS adapter (or ``None`` to go back to the environment)."""
    global _provider
    _provider = p


def enabled() -> bool:
    return provider().current_id() is not None


def new_dek() -> bytes:
    return AESGCM.generate_key(bit_length=256)


def encrypt_field(dek: bytes, ref: str, column: str, value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    nonce = os.urandom(12)
    ct = AESGCM(dek).encrypt(nonce, value.encode("utf-8"), f"{ref}:{column}".encode())
    return FIELD_PREFIX + base64.b64encode(nonce + ct).decode()


def is_encrypted(value: Optional[str]) -> bool:
    return isinstance(value, str) and value.startswith(FIELD_PREFIX)


def decrypt_field(dek: bytes, ref: str, column: str, value: str) -> str:
    raw = base64.b64decode(value[len(FIELD_PREFIX):])
    try:
        return AESGCM(dek).decrypt(raw[:12], raw[12:], f"{ref}:{column}".encode()).decode("utf-8")
    except InvalidTag:
        raise KeyError_(f"{ref}: {column} does not decrypt (moved from another row or tampered).") from None


def seal_row(row: dict, ref: str, prov: Optional[KeyProvider] = None) -> dict:
    """Encrypt the sensitive columns of ``row`` in place and set its wrapped ``dek``."""
    prov = prov or provider()
    dek = new_dek()
    for col in ENCRYPTED_COLUMNS:
        if col in row and not is_encrypted(row[col]):
            row[col] = encrypt_field(dek, ref, col, row[col])
    row["dek"] = prov.wrap(dek, ref)
    return row


def open_row(row: dict, prov: Optional[KeyProvider] = None) -> dict:
    """Decrypt the sensitive columns of a stored row in place (plain rows pass through)."""
    if not any(is_encrypted(row.get(c)) for c in ENCRYPTED_COLUMNS):
        return row
    if not row.get("dek"):
        raise KeyError_(f"{row.get('ref')}: encrypted columns but no data key stored.")
    prov = prov or provider()
    dek = prov.unwrap(row["dek"], row["ref"])
    for col in ENCRYPTED_COLUMNS:
        if is_encrypted(row.get(col)):
            row[col] = decrypt_field(dek, row["ref"], col, row[col])
    return row
