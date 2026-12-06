"""Encrypt credential data at the service boundary; expose status separately."""

from cryptography.fernet import Fernet

from app.db import config


class CredentialCipher:
    def __init__(self, key: str):
        self._fernet = Fernet(key)

    def encrypt(self, secret: str) -> bytes:
        return self._fernet.encrypt(secret.encode())

    def decrypt(self, ciphertext: bytes) -> str:
        # Future provider services must resolve the owner-scoped record before calling this.
        return self._fernet.decrypt(ciphertext).decode()


cipher = CredentialCipher(config.encryption_key.get_secret_value())
