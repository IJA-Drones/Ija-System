import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

# Adicione isso aqui para garantir que o config.py leia o .env antes de definir a classe
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

class Config:
    APP_RELEASE_VERSION = Path(BASE_DIR, "version.txt").read_text(encoding="utf-8").strip()
    APP_RELEASE_SHA = os.getenv("APP_RELEASE_SHA", "")
    PORTAL_CHATBOT_WEB_SEARCH_ENABLED = os.getenv("PORTAL_CHATBOT_WEB_SEARCH_ENABLED", "1").strip().lower() in {"1", "true", "yes", "on"}
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
    OPENAI_LARVASCAN_MODEL = os.getenv("OPENAI_LARVASCAN_MODEL", "gpt-6.1-terra")
    OPENAI_LARVASCAN_VIDEO_MODEL = os.getenv("OPENAI_LARVASCAN_VIDEO_MODEL", "gpt-6.2-sol")
    OPENAI_LARVASCAN_SECOND_LOOK_ENABLED = os.getenv(
        "OPENAI_LARVASCAN_SECOND_LOOK_ENABLED", "0",
    ).strip().lower() in {"1", "true", "yes", "on"}
    AZUL_HELP_DAILY_LIMIT = int(os.getenv("AZUL_HELP_DAILY_LIMIT", "500"))
    AZUL_VOICE_ENABLED = os.getenv("AZUL_VOICE_ENABLED", "1").strip().lower() in {"1", "true", "yes", "on"}
    AZUL_VOICE_MODEL = os.getenv("AZUL_VOICE_MODEL", "gpt-realtime-2.1-mini")
    AZUL_VOICE = os.getenv("AZUL_VOICE", "marin")
    AZUL_VOICE_PROFILE = os.getenv("AZUL_VOICE_PROFILE", "jet")
    AZUL_CONVERSATION_ENABLED = os.getenv("AZUL_CONVERSATION_ENABLED", "1").strip().lower() in {"1", "true", "yes", "on"}
    AZUL_TRANSCRIBE_MODEL = os.getenv("AZUL_TRANSCRIBE_MODEL", "gpt-transcribe")
    AZUL_TRANSCRIBE_DAILY_LIMIT = int(os.getenv("AZUL_TRANSCRIBE_DAILY_LIMIT", "200"))
    PORTAL_AZUL_TRANSCRIBE_DAILY_LIMIT = int(os.getenv("PORTAL_AZUL_TRANSCRIBE_DAILY_LIMIT", "100"))
    AZUL_VOICE_DAILY_LIMIT = int(os.getenv("AZUL_VOICE_DAILY_LIMIT", "200"))
    AZUL_VOICE_PER_MINUTE = int(os.getenv("AZUL_VOICE_PER_MINUTE", "6"))
    PORTAL_AZUL_VOICE_ENABLED = os.getenv("PORTAL_AZUL_VOICE_ENABLED", "1").strip().lower() in {"1", "true", "yes", "on"}
    PORTAL_AZUL_VOICE_DAILY_LIMIT = int(os.getenv("PORTAL_AZUL_VOICE_DAILY_LIMIT", "100"))
    OPENAI_TALENT_MODEL = os.getenv("OPENAI_TALENT_MODEL", "")
    OPENAI_CHAT_MODEL = os.getenv("OPENAI_CHAT_MODEL", "gpt-6-luna")
    PORTAL_CHATBOT_DAILY_LIMIT = int(os.getenv("PORTAL_CHATBOT_DAILY_LIMIT", "500"))
    # Gera uma chave secreta aleatória ou usa uma fixa
    SECRET_KEY = (
        os.environ.get("SECRET_KEY")
        or os.environ.get("FLASK_SECRET_KEY")
        or ("dev-" + secrets.token_hex(32))
    )
    uri = os.environ.get('DATABASE_URL')
    Maps_KEY_FRONT = os.getenv("KEY_API_GOOGLE_MAPS")
    OPEN_METEO_API_KEY = os.getenv("OPEN_METEO_API_KEY", "")

    REDGPS_BASE_URL = os.getenv("REDGPS_BASE_URL", "https://api.service24gps.com/api/v1")
    REDGPS_API_KEY = os.getenv("REDGPS_API_KEY", "")
    REDGPS_USERNAME = os.getenv("REDGPS_USERNAME", "")
    REDGPS_PASSWORD = os.getenv("REDGPS_PASSWORD", "")
    REDGPS_SYNC_ENABLED = os.getenv("REDGPS_SYNC_ENABLED", "false").lower() in {"1", "true", "yes", "on"}
    REDGPS_POLL_INTERVAL_SECONDS = max(60, int(os.getenv("REDGPS_POLL_INTERVAL_SECONDS", "60")))
    REDGPS_HISTORY_TIMEZONE = os.getenv("REDGPS_HISTORY_TIMEZONE", "America/Sao_Paulo")
    REDGPS_HISTORY_SYNC_INTERVAL_SECONDS = max(60, int(os.getenv("REDGPS_HISTORY_SYNC_INTERVAL_SECONDS", "300")))

    # Dropbox Configs
    DROPBOX_APP_KEY = os.environ.get('DROPBOX_APP_KEY')
    DROPBOX_APP_SECRET = os.environ.get('DROPBOX_APP_SECRET')
    DROPBOX_REFRESH_TOKEN = os.environ.get('DROPBOX_REFRESH_TOKEN')
    SKYBOX_WEBDAV_URL = os.environ.get("SKYBOX_WEBDAV_URL")
    SKYBOX_USERNAME = os.environ.get("SKYBOX_USERNAME")
    SKYBOX_APP_PASSWORD = os.environ.get("SKYBOX_APP_PASSWORD")
    # Set a stable ID only when workers really share the same persistent disk.
    FILE_RECOVERY_LOCAL_NODE_ID = os.getenv("FILE_RECOVERY_LOCAL_NODE_ID", "")
    REPORT_SMTP_HOST = os.getenv("REPORT_SMTP_HOST", "")
    REPORT_SMTP_PORT = int(os.getenv("REPORT_SMTP_PORT", "587"))
    REPORT_SMTP_FROM = os.getenv("REPORT_SMTP_FROM", "")
    REPORT_SMTP_USERNAME = os.getenv("REPORT_SMTP_USERNAME", "")
    REPORT_SMTP_PASSWORD = os.getenv("REPORT_SMTP_PASSWORD", "")
    # Push web (VAPID) e FCM (conta de serviço Firebase em JSON). Vazios = push desligado.
    # URL pública usada em links de e-mail/push (vazio = origem da requisição ou domínio de produção).
    PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "")
    # Convite público do TestFlight (https://testflight.apple.com/join/...). Vazio = só instalação pelo Safari.
    TESTFLIGHT_URL = os.getenv("TESTFLIGHT_URL", "")
    VAPID_PUBLIC_KEY = os.getenv("VAPID_PUBLIC_KEY", "")
    VAPID_PRIVATE_KEY = os.getenv("VAPID_PRIVATE_KEY", "")
    VAPID_CLAIMS_EMAIL = os.getenv("VAPID_CLAIMS_EMAIL", "")
    FCM_SERVICE_ACCOUNT_JSON = os.getenv("FCM_SERVICE_ACCOUNT_JSON", "")
    # WhatsApp via Kapso (API compatível com a Meta Cloud API).
    KAPSO_API_KEY = os.getenv("KAPSO_API_KEY", "")
    KAPSO_PHONE_NUMBER_ID = os.getenv("KAPSO_PHONE_NUMBER_ID", "")
    KAPSO_WEBHOOK_SECRET = os.getenv("KAPSO_WEBHOOK_SECRET", "")
    # Telegram (Bot API): token do @BotFather e um segredo longo usado na URL do webhook.
    TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET", "")
    TELEGRAM_BOT_USERNAME = os.getenv("TELEGRAM_BOT_USERNAME", "ija_vigilancia_bot")
    SKYBOX_BASE_DIR = os.environ.get("SKYBOX_BASE_DIR", "dados ordens de serviço")
    CORREIOS_API_TOKEN = os.environ.get("CORREIOS_API_TOKEN")
    CORREIOS_CEP_TOKEN = os.environ.get("CORREIOS_CEP_TOKEN")
    CORREIOS_CEP_BASE_URL = os.environ.get("CORREIOS_CEP_BASE_URL", "https://api.correios.com.br/cep")
    INFODENGUE_GEOCODE = os.environ.get("INFODENGUE_GEOCODE", "3550308")
    INFODENGUE_CITY = os.environ.get("INFODENGUE_CITY", "São Paulo")
    # Município usado na POC encerrada; mantém a geografia de backend, sem exposição pública.
    PORTAL_EXCLUDED_MUNICIPALITIES = ("2610905",)
    if INFODENGUE_GEOCODE in PORTAL_EXCLUDED_MUNICIPALITIES:
        INFODENGUE_GEOCODE, INFODENGUE_CITY = "3550308", "São Paulo"
    INFODENGUE_DISEASE = os.environ.get("INFODENGUE_DISEASE", "dengue")
    INFODENGUE_LOOKBACK_WEEKS = os.environ.get("INFODENGUE_LOOKBACK_WEEKS", "8")
    # Retirada apenas da interface, em todos os perfis. Estrutura e dados preservados.
    VIGILANCIA_UI_ENABLED = False
    VIGILANCIA_PREVIEW_ENABLED = os.getenv("VIGILANCIA_PREVIEW_ENABLED", "0").strip().lower() in {"1", "true", "yes", "on"}
    VIGILANCIA_IMPORT_ENABLED = os.getenv("VIGILANCIA_IMPORT_ENABLED", "0").strip().lower() in {"1", "true", "yes", "on"}
    SINAN_ENABLED = os.getenv("SINAN_ENABLED", "1").strip().lower() in {"1", "true", "yes", "on"}
    ACOES_PUBLICAS_ENABLED = os.getenv("ACOES_PUBLICAS_ENABLED", "0").strip().lower() in {"1", "true", "yes", "on"}
    SINAN_IMPORT_ENABLED = os.getenv("SINAN_IMPORT_ENABLED", "1").strip().lower() in {"1", "true", "yes", "on"}
    SINAN_STORAGE_BACKEND = os.getenv("SINAN_STORAGE_BACKEND", "database").strip().lower()
    # Legacy SQLite path, preserved for transfer or explicit local use.
    SINAN_STORAGE_PATH = os.getenv("SINAN_STORAGE_PATH", "")
    # Relação explícita Prefeitura.id -> IBGE; nunca inferida por nome/endereço.
    VIGILANCIA_MUNICIPIOS_IBGE = os.getenv("VIGILANCIA_MUNICIPIOS_IBGE", "{}")
    # Activation is explicit per environment; neutral profiles retain legacy rules.
    CENTRAL_TI_ENABLED = os.getenv("CENTRAL_TI_ENABLED", "0").strip().lower() in {"1", "true", "yes", "on"}

    CENTRAL_TI_ENFORCE_PERMISSIONS = os.getenv("CENTRAL_TI_ENFORCE_PERMISSIONS", "0").strip().lower() in {"1", "true", "yes", "on"}
    # Enable only after installing the individual permissions migration.
    CENTRAL_TI_USER_PERMISSIONS_ENABLED = os.getenv("CENTRAL_TI_USER_PERMISSIONS_ENABLED", "0").strip().lower() in {"1", "true", "yes", "on"}

    # Nova variável (sem restrição de site) apenas para o Geocode do Python
    Maps_KEY_BACK = os.getenv("GOOGLE_MAPS_KEY_BACK")
    
    # Caminho do Banco de Dados

    KEY_API_GOOGLE_MAPS = os.getenv("KEY_API_GOOGLE_MAPS")
    
    if uri and uri.startswith("postgres://"):
        uri = uri.replace("postgres://", "postgresql://", 1)

    SQLALCHEMY_TRACK_MODIFICATIONS = False

    LOGIN_PROTECTION_ENABLED = os.getenv("LOGIN_PROTECTION_ENABLED", "1").lower() in {"1", "true", "yes", "on"}
    LOGIN_MAX_FAILURES = int(os.getenv("LOGIN_MAX_FAILURES", "5"))
    LOGIN_IP_MAX_FAILURES = int(os.getenv("LOGIN_IP_MAX_FAILURES", "50"))
    LOGIN_FAILURE_WINDOW_MINUTES = int(os.getenv("LOGIN_FAILURE_WINDOW_MINUTES", "15"))
    LOGIN_LOCKOUT_MINUTES = int(os.getenv("LOGIN_LOCKOUT_MINUTES", "15"))
    LOGIN_TRUSTED_PROXY_CIDRS = os.getenv("LOGIN_TRUSTED_PROXY_CIDRS", "")

    # configuração sqlalchemy
    SQLALCHEMY_DATABASE_URI = uri
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
    }

    USER_PRESENCE_UPDATE_INTERVAL_SECONDS = os.getenv(
        "USER_PRESENCE_UPDATE_INTERVAL_SECONDS",
        "300",
    )
    # Opt-in rollout: no migration or database-backed configuration is required.
    SECURITY_CONTROLS_ENABLED = os.getenv("SECURITY_CONTROLS_ENABLED", "0").strip().lower() in {"1", "true", "yes", "on"}
    CSRF_PROTECTION_ENABLED = os.getenv("CSRF_PROTECTION_ENABLED", "0").strip().lower() in {"1", "true", "yes", "on"}
    SESSION_IDLE_TIMEOUT_MINUTES = os.getenv("SESSION_IDLE_TIMEOUT_MINUTES", "120")
    # Short timeout for local/manual tests only; rejected outside DEBUG/TESTING.
    SESSION_IDLE_TIMEOUT_SECONDS = os.getenv("SESSION_IDLE_TIMEOUT_SECONDS")
    # An absolute limit is optional; inactivity is the only limit by default.
    SESSION_MAX_LIFETIME_HOURS = os.getenv("SESSION_MAX_LIFETIME_HOURS", "0")
    PASSWORD_MIN_LENGTH = os.getenv("PASSWORD_MIN_LENGTH", "9")
    PASSWORD_REQUIRE_UPPERCASE = os.getenv("PASSWORD_REQUIRE_UPPERCASE", "1").strip().lower() in {"1", "true", "yes", "on"}
    PASSWORD_REQUIRE_LOWERCASE = os.getenv("PASSWORD_REQUIRE_LOWERCASE", "1").strip().lower() in {"1", "true", "yes", "on"}
    PASSWORD_REQUIRE_DIGIT = os.getenv("PASSWORD_REQUIRE_DIGIT", "1").strip().lower() in {"1", "true", "yes", "on"}
    PASSWORD_REQUIRE_SYMBOL = os.getenv("PASSWORD_REQUIRE_SYMBOL", "1").strip().lower() in {"1", "true", "yes", "on"}
    CSS_BUNDLE_AUTO_BUILD = os.getenv("CSS_BUNDLE_AUTO_BUILD", "0").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    AUDIT_RETENTION_MAX_RECORDS = int(os.getenv("AUDIT_RETENTION_MAX_RECORDS", "0"))
    EDIT_LEASE_SECONDS = int(os.getenv("EDIT_LEASE_SECONDS", "300"))
    # Mount persistent storage here to preserve pending uploads across deployments.
    VIDEO_UPLOAD_TEMP_DIR = os.getenv("VIDEO_UPLOAD_TEMP_DIR", "")
    # Zero means no application-imposed size/pixel ceiling.
    ORTHOMOSAIC_MAX_UPLOAD_MB = int(os.getenv('ORTHOMOSAIC_MAX_UPLOAD_MB', '0'))
    ORTHOMOSAIC_MAX_PIXELS = int(os.getenv('ORTHOMOSAIC_MAX_PIXELS', '0'))
    ORTHOMOSAIC_BACKGROUND_ENABLED = os.getenv('ORTHOMOSAIC_BACKGROUND_ENABLED', '1') == '1'
    ORTHOMOSAIC_TEMP_DIR = os.getenv('ORTHOMOSAIC_TEMP_DIR', '')
    ORTHOMOSAIC_REMOTE_SOURCE_MIN_MB = int(os.getenv('ORTHOMOSAIC_REMOTE_SOURCE_MIN_MB', '512'))
    ORTHOMOSAIC_PROCESS_MAX_WORK_MB = int(os.getenv('ORTHOMOSAIC_PROCESS_MAX_WORK_MB', '12288'))

    AUDIT_SKYBOX_ENABLED = os.getenv("AUDIT_SKYBOX_ENABLED", "1").lower() in {"1", "true", "yes", "on"}
    AUDIT_SKYBOX_NAMESPACE = os.getenv("AUDIT_SKYBOX_NAMESPACE", "")
    AUDIT_SKYBOX_INTERVAL_SECONDS = int(os.getenv("AUDIT_SKYBOX_INTERVAL_SECONDS", "60"))
    AUDIT_SKYBOX_BATCH_MAX_RECORDS = int(os.getenv("AUDIT_SKYBOX_BATCH_MAX_RECORDS", "1000"))
    AUDIT_SKYBOX_BATCH_MAX_WAIT_SECONDS = int(os.getenv("AUDIT_SKYBOX_BATCH_MAX_WAIT_SECONDS", "300"))
    AUDIT_SYSLOG_ENABLED = os.getenv('AUDIT_SYSLOG_ENABLED', '0').lower() in {'1', 'true', 'yes', 'on'}
    AUDIT_SYSLOG_HOST = os.getenv('AUDIT_SYSLOG_HOST', '')
    AUDIT_SYSLOG_PORT = int(os.getenv('AUDIT_SYSLOG_PORT', '6514'))
    AUDIT_SYSLOG_TRANSPORT = os.getenv('AUDIT_SYSLOG_TRANSPORT', 'tls')
    AUDIT_SYSLOG_CA_FILE = os.getenv('AUDIT_SYSLOG_CA_FILE', '')
    AUDIT_SYSLOG_CERT_FILE = os.getenv('AUDIT_SYSLOG_CERT_FILE', '')
    AUDIT_SYSLOG_KEY_FILE = os.getenv('AUDIT_SYSLOG_KEY_FILE', '')
    AUDIT_SYSLOG_INTERVAL_SECONDS = int(os.getenv('AUDIT_SYSLOG_INTERVAL_SECONDS', '5'))
    
    SQLALCHEMY_TRACK_MODIFICATIONS = False
