# -*- coding: utf-8 -*-
"""密碼雜湊：PBKDF2-SHA256 加鹽；相容舊版未加鹽 sha256（登入成功後升級）。"""
import hashlib
import hmac
import secrets

ITERATIONS = 200_000
PREFIX = "pbkdf2_sha256"


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS)
    return f"{PREFIX}${ITERATIONS}${salt}${dk.hex()}"


def is_legacy_hash(stored: str) -> bool:
    return not stored.startswith(PREFIX + "$")


def verify_password(password: str, stored: str) -> bool:
    if is_legacy_hash(stored):
        return hmac.compare_digest(hashlib.sha256(password.encode()).hexdigest(), stored)
    try:
        _, iters, salt, digest = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iters))
        return hmac.compare_digest(dk.hex(), digest)
    except (ValueError, TypeError):
        return False
