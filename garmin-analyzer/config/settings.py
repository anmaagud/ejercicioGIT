"""
Configuración centralizada de la aplicación.
Carga variables de entorno desde .env (desarrollo local) o del entorno del proceso
(Railway, Docker, etc.). Las variables del proceso tienen prioridad sobre .env.
"""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# override=False: las variables ya inyectadas por Railway/Docker no se sobreescriben
load_dotenv(override=False)


@dataclass(frozen=True)
class AppConfig:
    # Garmin Connect
    garmin_email: str
    garmin_password: str
    garmin_token_store: Path  # Dónde guardar los tokens OAuth de Garmin

    # Claude AI
    anthropic_api_key: str
    claude_model: str

    # Telegram
    telegram_bot_token: str
    telegram_chat_id: str

    # WhatsApp / Twilio (opcional)
    whatsapp_enabled: bool
    twilio_account_sid: str
    twilio_auth_token: str
    twilio_from: str
    twilio_to: str

    # Scheduler
    check_interval_minutes: int
    weekly_report_day: str
    weekly_report_hour: int
    weekly_report_minute: int
    timezone: str

    # Storage
    state_file_path: Path

    @classmethod
    def from_env(cls) -> "AppConfig":
        required = [
            "GARMIN_EMAIL",
            "GARMIN_PASSWORD",
            "ANTHROPIC_API_KEY",
            "TELEGRAM_BOT_TOKEN",
            "TELEGRAM_CHAT_ID",
        ]
        missing = [k for k in required if not os.getenv(k)]
        if missing:
            raise EnvironmentError(
                f"Variables de entorno requeridas no encontradas: {', '.join(missing)}\n"
                f"Copia .env.example a .env y completa los valores."
            )

        whatsapp_enabled = os.getenv("WHATSAPP_ENABLED", "false").lower() == "true"

        # En Railway/Docker los tokens van en el volumen persistente (./data/garmin_tokens).
        # En local van en ~/.garminconnect/ por defecto.
        default_token_store = str(Path.home() / ".garminconnect")
        garmin_token_store = Path(os.getenv("GARMIN_TOKEN_STORE", default_token_store))

        return cls(
            garmin_email=os.environ["GARMIN_EMAIL"],
            garmin_password=os.environ["GARMIN_PASSWORD"],
            garmin_token_store=garmin_token_store,
            anthropic_api_key=os.environ["ANTHROPIC_API_KEY"],
            claude_model=os.getenv("CLAUDE_MODEL", "claude-sonnet-4-6"),
            telegram_bot_token=os.environ["TELEGRAM_BOT_TOKEN"],
            telegram_chat_id=os.environ["TELEGRAM_CHAT_ID"],
            whatsapp_enabled=whatsapp_enabled,
            twilio_account_sid=os.getenv("TWILIO_ACCOUNT_SID", ""),
            twilio_auth_token=os.getenv("TWILIO_AUTH_TOKEN", ""),
            twilio_from=os.getenv("TWILIO_FROM_NUMBER", ""),
            twilio_to=os.getenv("TWILIO_TO_NUMBER", ""),
            check_interval_minutes=int(os.getenv("CHECK_INTERVAL_MINUTES", "30")),
            weekly_report_day=os.getenv("WEEKLY_REPORT_DAY", "sun"),
            weekly_report_hour=int(os.getenv("WEEKLY_REPORT_HOUR", "8")),
            weekly_report_minute=int(os.getenv("WEEKLY_REPORT_MINUTE", "0")),
            timezone=os.getenv("TIMEZONE", "America/Bogota"),
            state_file_path=Path(os.getenv("STATE_FILE_PATH", "./data/state.json")),
        )
