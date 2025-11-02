from cryptography.fernet import Fernet, InvalidToken
#print(Fernet.generate_key().decode())
from django.conf import settings
import hashlib
import base64

class DocumentEncryption:
    """Handles encryption/decryption of sensitive documents"""

    @staticmethod
    def get_cipher():
        """Get cipher from settings; fail if missing or invalid"""
        key = getattr(settings, 'ENCRYPTION_KEY', None)
        if not key:
            raise ValueError("ENCRYPTION_KEY is not set in Django settings.")
        if isinstance(key, str):
            key = key.encode()
        # Validate: Must be 32 bytes after base64 decode and 44 chars as base64 string
        try:
            raw = base64.urlsafe_b64decode(key)
            if len(raw) != 32:
                raise ValueError
        except Exception:
            raise ValueError("ENCRYPTION_KEY must be a 32-byte url-safe base64-encoded string. Generate with Fernet.generate_key().")
        return Fernet(key)

    @staticmethod
    def encrypt_file(file_content):
        """Encrypt file content"""
        cipher = DocumentEncryption.get_cipher()
        return cipher.encrypt(file_content)

    @staticmethod
    def decrypt_file(encrypted_content):
        cipher = DocumentEncryption.get_cipher()
        try:
            return cipher.decrypt(encrypted_content)
        except InvalidToken:
            return None

    @staticmethod
    def hash_file(file_content):
        return hashlib.sha256(file_content).hexdigest()

    @staticmethod
    def verify_file_integrity(file_content, file_hash):
        return DocumentEncryption.hash_file(file_content) == file_hash
