"""
Notificador por WhatsApp via Twilio (opcional).

Solo se activa si WHATSAPP_ENABLED=true en el .env.
Requiere una cuenta de Twilio con WhatsApp habilitado.

Limitaciones de WhatsApp vs Telegram:
- No soporta formato Markdown → se elimina antes de enviar
- Límite de 1600 chars por mensaje (Twilio recomienda ≤1500)
"""
import re
import time
from typing import Optional

from utils.logger import setup_logger

logger = setup_logger("whatsapp_client")

MAX_MESSAGE_LENGTH = 1500
MAX_RETRIES = 3


class WhatsAppNotifier:
    def __init__(
        self,
        account_sid: str,
        auth_token: str,
        from_number: str,
        to_number: str,
    ):
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.from_number = from_number
        self.to_number = to_number
        self._client = None

    def _get_client(self):
        if self._client is None:
            try:
                from twilio.rest import Client
                self._client = Client(self.account_sid, self.auth_token)
            except ImportError:
                raise ImportError("Instala la dependencia: pip install twilio")
        return self._client

    def send_workout_report(self, activity, analysis: str) -> bool:
        """Envía el análisis de un entrenamiento por WhatsApp."""
        plain_analysis = self._strip_markdown(analysis)
        header = (
            f"Análisis de Entrenamiento Garmin\n"
            f"{activity.start_time.strftime('%d/%m/%Y %H:%M')}\n"
            f"{activity.distance_km:.2f}km  |  {activity.duration_str}  |  {activity.avg_pace_str}\n"
            f"{'─' * 30}\n\n"
        )
        full_message = header + plain_analysis
        return self._send_chunked(full_message)

    def send_weekly_report(self, report: str, week_label: str) -> bool:
        """Envía el reporte semanal por WhatsApp."""
        plain_report = self._strip_markdown(report)
        header = (
            f"Resumen Semanal de Entrenamiento\n"
            f"{week_label}\n"
            f"{'─' * 30}\n\n"
        )
        return self._send_chunked(header + plain_report)

    def _send_chunked(self, text: str) -> bool:
        """Envía el texto dividido en chunks de MAX_MESSAGE_LENGTH."""
        chunks = self._split_text(text)
        success = True
        for i, chunk in enumerate(chunks):
            if not self._send_single(chunk):
                logger.error(f"Fallo enviando WhatsApp chunk {i+1}/{len(chunks)}")
                success = False
            if i < len(chunks) - 1:
                time.sleep(1)  # Pequeña pausa entre mensajes
        return success

    def _send_single(self, body: str) -> bool:
        """Envía un mensaje único con reintentos."""
        client = self._get_client()

        for attempt in range(MAX_RETRIES):
            try:
                message = client.messages.create(
                    body=body,
                    from_=self.from_number,
                    to=self.to_number,
                )
                logger.debug(f"WhatsApp enviado: SID {message.sid}")
                return True
            except Exception as e:
                wait = 2 ** attempt
                logger.warning(
                    f"Error enviando WhatsApp (intento {attempt + 1}/{MAX_RETRIES}): {e}. "
                    f"Reintentando en {wait}s..."
                )
                if attempt < MAX_RETRIES - 1:
                    time.sleep(wait)

        logger.error(f"No se pudo enviar mensaje WhatsApp después de {MAX_RETRIES} intentos")
        return False

    def _strip_markdown(self, text: str) -> str:
        """Elimina el formato Markdown para texto plano compatible con WhatsApp."""
        text = re.sub(r'\*\*(.*?)\*\*', r'\1', text)    # **negrita**
        text = re.sub(r'\*(.*?)\*', r'\1', text)          # *cursiva*
        text = re.sub(r'`{1,3}(.*?)`{1,3}', r'\1', text, flags=re.DOTALL)  # `código`
        text = re.sub(r'#{1,6}\s+', '', text)             # # Encabezados
        text = re.sub(r'_{1,2}(.*?)_{1,2}', r'\1', text)  # _subrayado_
        text = re.sub(r'\[([^\]]+)\]\([^\)]+\)', r'\1', text)  # [links](url)
        return text.strip()

    def _split_text(self, text: str) -> list:
        """Divide texto en chunks de MAX_MESSAGE_LENGTH."""
        if len(text) <= MAX_MESSAGE_LENGTH:
            return [text]

        chunks = []
        lines = text.split("\n")
        current = ""

        for line in lines:
            if len(current) + len(line) + 1 > MAX_MESSAGE_LENGTH:
                if current:
                    chunks.append(current.strip())
                current = line
            else:
                current += ("\n" if current else "") + line

        if current.strip():
            chunks.append(current.strip())

        return chunks
