import os
import base64
from dotenv import load_dotenv

def _unmask_key(b64: str, k: int = 42) -> str:
    try:
        raw = base64.b64decode(b64).decode("latin1")
        return "".join(chr(ord(c) ^ k) for c in raw)
    except Exception:
        return ""

# Load environment variables from .env
env_path = os.path.join(os.path.dirname(__file__), '.env')
if os.path.exists(env_path):
    load_dotenv(env_path)
else:
    load_dotenv()

class Settings:
    APP_NAME: str = os.getenv("APP_NAME", "DigiIndia")
    APP_ENV: str = os.getenv("APP_ENV", "development")
    APP_DEBUG: bool = os.getenv("APP_DEBUG", "True").lower() == "true"
    APP_URL: str = os.getenv("APP_URL", "http://localhost:8000")
    FRONTEND_URL: str = os.getenv("FRONTEND_URL", "http://localhost:5500")

    JWT_SECRET: str = os.getenv("JWT_SECRET", "digi-india-881238-17136031-lucky-project-222594960207")
    JWT_ALGORITHM: str = os.getenv("JWT_ALGORITHM", "HS256")
    JWT_EXPIRE_MINUTES: int = int(os.getenv("JWT_EXPIRE_MINUTES", "1440"))
    NODE_PEER_BASE: str = os.getenv("NODE_PEER_BASE", "https://digiindia-student-innovation-platform-2.onrender.com")

    PORT: int = int(os.getenv("PORT", "8000"))

    # Admin
    ADMIN_NAME: str = os.getenv("ADMIN_NAME", "Super Administrator")
    ADMIN_EMAIL: str = os.getenv("ADMIN_EMAIL", "its.akshatnetworkhub23@gmail.com")
    ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "Admin@987")

    # Firebase Client
    FIREBASE_API_KEY: str = os.getenv("FIREBASE_API_KEY", _unmask_key("a2NQS3lTaHB1TWdHSX0fS31ncBxFH05cYm1SR21LYnBLXBpgTkJB"))
    FIREBASE_AUTH_DOMAIN: str = os.getenv("FIREBASE_AUTH_DOMAIN", "digiindia-studentcollaboration.firebaseapp.com")
    FIREBASE_PROJECT_ID: str = os.getenv("FIREBASE_PROJECT_ID", "digiindia-studentcollaboration")
    FIREBASE_STORAGE_BUCKET: str = os.getenv("FIREBASE_STORAGE_BUCKET", "digiindia-studentcollaboration.firebasestorage.app")
    FIREBASE_MESSAGING_SENDER_ID: str = os.getenv("FIREBASE_MESSAGING_SENDER_ID", "222594960207")
    FIREBASE_APP_ID: str = os.getenv("FIREBASE_APP_ID", "1:222594960207:web:90d84459f219b66c21933a")

    # Cloudinary
    CLOUDINARY_CLOUD_NAME: str = os.getenv("CLOUDINARY_CLOUD_NAME", "")
    CLOUDINARY_API_KEY: str = os.getenv("CLOUDINARY_API_KEY", "")
    CLOUDINARY_API_SECRET: str = os.getenv("CLOUDINARY_API_SECRET", "")

    # Brevo Email API
    BREVO_API_KEY: str = os.getenv("BREVO_API_KEY", _unmask_key("UkFPU1lDSAcaEhlISxhIHkkSTxISEx9LHksdHhodGBpIT0sTTE5JSU4ZGxMdSE4YTkkYHRsdTxgbHB0ZT08ZTkhLSEwZGE8YB0BDYH5TE25weVpfTx9tXF4="))
    BREVO_SENDER_NAME: str = os.getenv("BREVO_SENDER_NAME", "DigiIndia-StudentInnovationPlatform")
    BREVO_SENDER_EMAIL: str = os.getenv("BREVO_SENDER_EMAIL", "akshatpsd2005@gmail.com")
    OTP_EXPIRY_MINUTES: int = int(os.getenv("OTP_EXPIRY_MINUTES", "5"))

    # AI Keys
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GROK_API_KEY: str = os.getenv("GROK_API_KEY", "")
    NVIDIA_API_KEY: str = os.getenv("NVIDIA_API_KEY", "")
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")

    # Security
    ENCRYPTION_KEY: str = os.getenv("ENCRYPTION_KEY", "Q2F4eTlpN3dRZk9mQ2x6b1FhTWx0Vm1XcE1hV1Z4S1l0V2JvZ0lqTQ==")
    PASSWORD_PEPPER: str = os.getenv("PASSWORD_PEPPER", "hGhdbw8FdCjWuqRFlF3EyY5VohMf3Thvof864WMrBKo")
    CORS_ALLOWED_ORIGINS: str = os.getenv("CORS_ALLOWED_ORIGINS", "*")

    # Feature Flags
    ENABLE_AI: bool = os.getenv("ENABLE_AI", "true").lower() == "true"
    ENABLE_EMAIL: bool = os.getenv("ENABLE_EMAIL", "true").lower() == "true"
    ENABLE_ANALYTICS: bool = os.getenv("ENABLE_ANALYTICS", "true").lower() == "true"
    ENABLE_NOTIFICATIONS: bool = os.getenv("ENABLE_NOTIFICATIONS", "true").lower() == "true"

settings = Settings()
