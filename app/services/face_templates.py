import os
import json
from cryptography.fernet import Fernet
def get_face_fernet():
    key = os.environ.get("FACE_TEMPLATE_ENCRYPTION_KEY")

    if not key:
        raise RuntimeError(
            "FACE_TEMPLATE_ENCRYPTION_KEY environment "
            "variable is not set."
        )

    return Fernet(key.encode())


def encrypt_embedding(embedding):
    """
    Encrypt a numeric face embedding before database storage.
    """
    serialized = json.dumps(
        [float(value) for value in embedding]
    ).encode("utf-8")

    return get_face_fernet().encrypt(serialized)


def decrypt_embedding(encrypted_embedding):
    """
    Decrypt a stored face embedding.
    """
    decrypted = get_face_fernet().decrypt(
        encrypted_embedding
    )

    values = json.loads(decrypted.decode("utf-8"))

    return values
