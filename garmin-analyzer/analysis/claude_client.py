"""
Cliente de Claude AI con prompt caching habilitado.

El SYSTEM_PROMPT es largo y estático → se marca con cache_control para evitar
re-tokenizarlo en cada llamada, reduciendo latencia y costo.
"""
import time
from typing import Optional

import anthropic

from analysis.coach_prompts import SYSTEM_PROMPT, build_workout_analysis_prompt, build_weekly_report_prompt
from garmin.data_extractor import ActivityData
from utils.logger import setup_logger

logger = setup_logger("claude_client")

MAX_RETRIES = 3
RETRY_DELAYS = [2, 4, 8]


class CoachAnalyzer:
    def __init__(self, api_key: str, model: str):
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model

    def analyze_workout(self, activity: ActivityData) -> str:
        """
        Analiza un entrenamiento y retorna el reporte en formato Markdown.
        El system prompt está cacheado para reducir costo y latencia.
        """
        user_message = build_workout_analysis_prompt(activity)

        logger.info(
            f"Analizando entrenamiento {activity.activity_id}: "
            f"{activity.activity_type} {activity.distance_km}km"
        )

        response = self._call_with_retry(
            user_message=user_message,
            max_tokens=2000
        )
        return response

    def generate_weekly_report(self, activities: list, previous_weeks: list) -> str:
        """
        Genera el reporte semanal y retorna el texto en formato Markdown.
        """
        user_message = build_weekly_report_prompt(activities, previous_weeks)

        logger.info(
            f"Generando reporte semanal: {len(activities)} actividades, "
            f"{sum(a.distance_km for a in activities):.1f}km totales"
        )

        response = self._call_with_retry(
            user_message=user_message,
            max_tokens=3000
        )
        return response

    def _call_with_retry(self, user_message: str, max_tokens: int) -> str:
        """
        Llama a la API de Claude con reintentos y backoff exponencial.
        Usa prompt caching en el system prompt.
        """
        last_error = None

        for attempt, delay in enumerate(RETRY_DELAYS + [None]):
            try:
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=max_tokens,
                    system=[
                        {
                            "type": "text",
                            "text": SYSTEM_PROMPT,
                            "cache_control": {"type": "ephemeral"},
                        }
                    ],
                    messages=[
                        {
                            "role": "user",
                            "content": user_message,
                        }
                    ],
                )

                self._log_usage(response.usage)
                return response.content[0].text

            except anthropic.RateLimitError as e:
                logger.warning(f"Rate limit de Claude (intento {attempt + 1}): {e}")
                retry_after = int(e.response.headers.get("retry-after", 60)) if hasattr(e, 'response') else 60
                logger.info(f"Esperando {retry_after}s antes de reintentar...")
                time.sleep(retry_after)
                last_error = e

            except anthropic.APIConnectionError as e:
                logger.warning(f"Error de conexión con Claude (intento {attempt + 1}): {e}")
                if delay is not None:
                    time.sleep(delay)
                last_error = e

            except anthropic.APIStatusError as e:
                logger.error(f"Error de API Claude {e.status_code}: {e.message}")
                if e.status_code >= 500 and delay is not None:
                    time.sleep(delay)
                    last_error = e
                else:
                    raise

            except Exception as e:
                logger.error(f"Error inesperado llamando a Claude: {e}")
                raise

        raise RuntimeError(
            f"No se pudo obtener respuesta de Claude después de {MAX_RETRIES} intentos. "
            f"Último error: {last_error}"
        )

    def _log_usage(self, usage) -> None:
        """Registra el uso de tokens para monitoreo de costos."""
        input_tokens = getattr(usage, 'input_tokens', 0)
        output_tokens = getattr(usage, 'output_tokens', 0)
        cache_read = getattr(usage, 'cache_read_input_tokens', 0)
        cache_create = getattr(usage, 'cache_creation_input_tokens', 0)

        logger.info(
            f"Claude tokens — entrada: {input_tokens} "
            f"(cache_hit: {cache_read}, cache_create: {cache_create}), "
            f"salida: {output_tokens}"
        )
