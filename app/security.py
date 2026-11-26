import hashlib
import hmac
import os

from cryptography.fernet import Fernet, InvalidToken

from app.config import CREDENTIAL_ENCRYPTION_KEY

_ITERATIONS = 200_000
_fernet: Fernet | None = None


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        _ITERATIONS,
    )
    return f"pbkdf2_sha256${_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt_hex, digest_hex = stored.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False

        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            int(iterations),
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _get_fernet() -> Fernet:
    global _fernet

    if _fernet is None:
        if not CREDENTIAL_ENCRYPTION_KEY:
            raise RuntimeError("CREDENTIAL_ENCRYPTION_KEY ist nicht konfiguriert.")

        _fernet = Fernet(CREDENTIAL_ENCRYPTION_KEY.encode())

    return _fernet


def encrypt_secret(value: str | None) -> str | None:
    if not value:
        return None

    return _get_fernet().encrypt(value.encode()).decode()


def decrypt_secret(value: str | None) -> str | None:
    if not value:
        return None

    try:
        return _get_fernet().decrypt(value.encode()).decode()
    except (InvalidToken, ValueError) as exc:
        raise RuntimeError(
            "Gespeicherte Zugangsdaten konnten nicht entschlüsselt werden. "
            "Bitte Zugangsdaten erneut hinterlegen."
        ) from exc
