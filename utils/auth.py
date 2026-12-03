# -*- coding: utf-8 -*-
"""비밀번호 해싱 (PBKDF2-HMAC-SHA256, 표준 라이브러리만 사용).

Streamlit Cloud에서 별도 C 확장 없이 바로 동작하도록 표준 라이브러리만 쓴다.
"""
import binascii
import hashlib
import os
from typing import Optional, Tuple

_ITERATIONS = 200_000


def hash_password(password: str, salt_hex: Optional[str] = None) -> Tuple[str, str]:
    """(salt_hex, hash_hex)를 돌려준다."""
    salt = binascii.unhexlify(salt_hex) if salt_hex else os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", (password or "").encode("utf-8"), salt, _ITERATIONS)
    return binascii.hexlify(salt).decode(), binascii.hexlify(dk).decode()


def verify_password(password: str, salt_hex: str, hash_hex: str) -> bool:
    _, dk_hex = hash_password(password, salt_hex)
    return dk_hex == hash_hex
