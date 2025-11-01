import pyotp
import qrcode
from io import BytesIO
import base64
from django.conf import settings


class TwoFactorAuth:
    """Handles two-factor authentication"""

    @staticmethod
    def generate_secret():
        """Generate new TOTP secret"""
        return pyotp.random_base32()

    @staticmethod
    def get_totp(secret):
        """Get TOTP instance for a secret"""
        return pyotp.TOTP(secret)

    @staticmethod
    def verify_token(secret, token):
        """Verify TOTP token"""
        try:
            totp = pyotp.TOTP(secret)
            # Allow 30 second window for clock skew
            return totp.verify(token, valid_window=1)
        except:
            return False

    @staticmethod
    def get_qr_code(username, secret):
        """Generate QR code for scanning"""
        totp = pyotp.TOTP(secret)
        uri = totp.provisioning_uri(
            name=username,
            issuer_name=settings.SITE_NAME or 'Rental Management System'
        )

        qr = qrcode.QRCode(version=1, box_size=10, border=5)
        qr.add_data(uri)
        qr.make(fit=True)

        img = qr.make_image(fill_color="black", back_color="white")
        img_byte_arr = BytesIO()
        img.save(img_byte_arr, format='PNG')
        img_byte_arr.seek(0)

        img_base64 = base64.b64encode(img_byte_arr.getvalue()).decode()
        return f"data:image/png;base64,{img_base64}", uri
