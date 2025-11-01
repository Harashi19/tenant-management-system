from cryptography.fernet import Fernet
from django.conf import settings
import base64
import hashlib


class DocumentEncryption:
    """Handles encryption/decryption of sensitive documents"""

    @staticmethod
    def get_cipher():
        """Get cipher from settings or environment"""
        # Generate key: from cryptography.fernet import Fernet; print(Fernet.generate_key())
        key = settings.ENCRYPTION_KEY.encode() if hasattr(settings, 'ENCRYPTION_KEY') else Fernet.generate_key()
        return Fernet(key)

    @staticmethod
    def encrypt_file(file_content):
        """Encrypt file content"""
        cipher = DocumentEncryption.get_cipher()
        encrypted = cipher.encrypt(file_content)
        return encrypted

    @staticmethod
    def decrypt_file(encrypted_content):
        """Decrypt file content"""
        cipher = DocumentEncryption.get_cipher()
        try:
            decrypted = cipher.decrypt(encrypted_content)
            return decrypted
        except Exception as e:
            return None

    @staticmethod
    def hash_file(file_content):
        """Create hash of file for integrity check"""
        return hashlib.sha256(file_content).hexdigest()

    @staticmethod
    def verify_file_integrity(file_content, file_hash):
        """Verify file hasn't been tampered with"""
        return DocumentEncryption.hash_file(file_content) == file_hash