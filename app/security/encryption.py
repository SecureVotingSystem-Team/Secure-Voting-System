import os

from cryptography.fernet import Fernet


VOTE_ENCRYPTION_KEY = os.environ.get(
    "VOTE_ENCRYPTION_KEY"
)


if not VOTE_ENCRYPTION_KEY:

    raise RuntimeError(
        "VOTE_ENCRYPTION_KEY environment variable is not set."
    )


fernet = Fernet(
    VOTE_ENCRYPTION_KEY.encode()
)


def encrypt_vote_choice(candidate_id):

    plaintext = str(candidate_id).encode()

    encrypted = fernet.encrypt(
        plaintext
    )

    return encrypted


def decrypt_vote_choice(encrypted_value):

    decrypted = fernet.decrypt(
        encrypted_value
    )

    return int(
        decrypted.decode()
    )