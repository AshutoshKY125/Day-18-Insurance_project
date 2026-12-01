"""Password hashing with Argon2id (via pwdlib).

Hashing is not encryption. Encryption can be reversed with a key, hashing cannot. We
never need the original password back: at login we hash the attempt and compare.

Argon2id won the Password Hashing Competition (2015) and is OWASP's first choice. It is
deliberately slow and memory-hungry, so an attacker with a stolen database can only test
a few guesses per second per GPU instead of billions (as with plain SHA-256).
"""

from pwdlib import PasswordHash

# recommended() = Argon2id with pwdlib's current recommended cost parameters.
_hasher = PasswordHash.recommended()

# Hash of a random throw-away password, computed once. Used to spend the same time when a
# login email does not exist (see verify_password_or_dummy).
_DUMMY_HASH = _hasher.hash("dummy-password-for-timing-equalisation")


def hash_password(plain: str) -> str:
    """Return an encoded hash like ``$argon2id$v=19$m=65536,t=3,p=4$<salt>$<hash>``.

    The string contains the algorithm, its cost parameters and a random salt, so it is
    self-describing and the same password hashed twice gives different strings.
    """
    return _hasher.hash(plain)


def verify_password(plain: str, encoded_hash: str) -> bool:
    return _hasher.verify(plain, encoded_hash)


def verify_password_or_dummy(plain: str, encoded_hash: str | None) -> bool:
    """Verify against the real hash, or burn equal time on a dummy hash if there is none.

    Without this, "unknown email" would answer in about 1 ms and "wrong password" in about
    50 ms, and an attacker could use that difference to discover which emails have accounts
    (user enumeration).
    """
    if encoded_hash is None:
        _hasher.verify(plain, _DUMMY_HASH)
        return False
    return _hasher.verify(plain, encoded_hash)
