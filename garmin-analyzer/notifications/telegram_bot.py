"""
Notificador por Telegram.

- Envía reportes de entrenamientos y resúmenes semanales
- Divide mensajes largos respetando el límite de 4096 chars de Telegram
- Reintentos automáticos con backoff exponencial
- Usa Markdown para formato enriquecido
"""
import asyncio
import time
from typing import Optional

from utils.logger import setup_logger

logger = setup_logger("telegram_bot")

MAX_MESSAGE_LENGTH = 4000  # Margen seguro bajo el límite de 4096
MAX_RETRIES = 3

ACTIVITY_EMOJIS = {
    "running": "🏃",
    "trail_running": "🏔️",
    "cycling": "🚴",
    "road_biking": "🚴",
    "mountain_biking": "🚵",
    "swimming": "🏊",
    "open_water_swimming": "🏊",
    "strength_training": "💪",
    "walking": "🚶",
    "hiking": "🥾",
    "yoga": "🧘",
    "default": "⌚",
}


class TelegramNotifier:
    def __init__(self, bot_token: str, chat_id: str):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self._bot = None

    def _get_bot(self):
        if self._bot is None:
            try:
                from telegram import Bot
                self._bot = Bot(token=self.bot_token)
            except ImportError:
                raise ImportError("Instala la dependencia: pip install python-telegram-bot")
        return self._bot

    def test_connection(self) -> None:
        """Envía un mensaje de inicio para verificar la conexión."""
        msg = (
            "✅ *Garmin Training Analyzer iniciado*\n\n"
            "El bot está activo y monitoreando tus entrenamientos de Garmin.\n"
            "Recibirás análisis detallados después de cada sesión."
        )
        if not self._send_raw(msg):
            raise ConnectionError(
                "No se pudo enviar mensaje de prueba a Telegram. "
                "Verifica TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID."
            )
        logger.info("Conexión con Telegram verificada correctamente")

    def send_workout_report(self, activity, analysis: str) -> bool:
        """
        Envía el análisis de un entrenamiento.
        activity es una instancia de ActivityData.
        """
        emoji = ACTIVITY_EMOJIS.get(activity.activity_type, ACTIVITY_EMOJIS["default"])
        header = (
            f"{emoji} *Análisis de Entrenamiento*\n"
            f"📅 {activity.start_time.strftime('%d/%m/%Y %H:%M')}\n"
            f"📍 {activity.distance_km:.2f} km  ·  {activity.duration_str}  ·  {activity.avg_pace_str}"
        )
        if activity.avg_heart_rate:
            header += f"\n❤️ FC: {activity.avg_heart_rate} ppm"
        header += f"\n{'─' * 32}\n\n"

        full_message = header + analysis
        return self._send_long_message(full_message)

    def send_weekly_report(self, report: str, week_label: str) -> bool:
        """Envía el reporte semanal del domingo."""
        header = (
            f"📊 *Resumen Semanal de Entrenamiento*\n"
            f"🗓️ {week_label}\n"
            f"{'─' * 32}\n\n"
        )
        return self._send_long_message(header + report)

    def send_error_notification(self, error_context: str) -> None:
        """Envía notificación de error para que el usuario sepa que algo falló."""
        message = (
            f"⚠️ *Error en Garmin Analyzer*\n\n"
            f"{error_context}\n\n"
            f"_Revisa los logs para más detalles._"
        )
        self._send_raw(message)

    def send_no_workouts_this_week(self) -> None:
        """Envía mensaje cuando no hay entrenamientos en la semana."""
        msg = (
            "📊 *Resumen Semanal*\n\n"
            "Esta semana no se registraron entrenamientos en Garmin.\n\n"
            "💡 Recuerda que la consistencia es la clave del progreso. "
            "¡La próxima semana es una nueva oportunidad!"
        )
        self._send_raw(msg)

    def _send_long_message(self, text: str) -> bool:
        """Divide el texto en chunks y los envía secuencialmente."""
        chunks = self._split_message(text)
        success = True
        for i, chunk in enumerate(chunks):
            if not self._send_raw(chunk):
                logger.error(f"Fallo enviando chunk {i+1}/{len(chunks)}")
                success = False
        return success

    def _send_raw(self, text: str) -> bool:
        """Envía un mensaje con reintentos y backoff exponencial."""
        bot = self._get_bot()

        for attempt in range(MAX_RETRIES):
            try:
                asyncio.run(
                    bot.send_message(
                        chat_id=self.chat_id,
                        text=text,
                        parse_mode="Markdown",
                        disable_web_page_preview=True,
                    )
                )
                return True
            except Exception as e:
                wait = 2 ** attempt
                logger.warning(
                    f"Error enviando Telegram (intento {attempt + 1}/{MAX_RETRIES}): {e}. "
                    f"Reintentando en {wait}s..."
                )
                if attempt < MAX_RETRIES - 1:
                    time.sleep(wait)

        logger.error(f"No se pudo enviar mensaje a Telegram después de {MAX_RETRIES} intentos")
        return False

    def _split_message(self, text: str) -> list:
        """
        Divide texto largo en chunks sin romper secciones.
        Intenta dividir por doble salto de línea (entre párrafos/secciones).
        """
        if len(text) <= MAX_MESSAGE_LENGTH:
            return [text]

        chunks = []
        current = ""

        paragraphs = text.split("\n\n")
        for paragraph in paragraphs:
            if len(current) + len(paragraph) + 2 > MAX_MESSAGE_LENGTH:
                if current:
                    chunks.append(current.strip())
                # Si el párrafo individual es demasiado largo, dividirlo por líneas
                if len(paragraph) > MAX_MESSAGE_LENGTH:
                    lines = paragraph.split("\n")
                    current = ""
                    for line in lines:
                        if len(current) + len(line) + 1 > MAX_MESSAGE_LENGTH:
                            if current:
                                chunks.append(current.strip())
                            current = line
                        else:
                            current += ("\n" if current else "") + line
                else:
                    current = paragraph
            else:
                current += ("\n\n" if current else "") + paragraph

        if current.strip():
            chunks.append(current.strip())

        return chunks
