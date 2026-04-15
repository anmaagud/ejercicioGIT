"""
Bot de Telegram interactivo.

Responsabilidades:
1. PROACTIVO: Envía reportes automáticos después de cada entrenamiento y el resumen semanal
2. INTERACTIVO: Responde a comandos del usuario desde el teléfono
3. APPLE HEALTH: Recibe datos de entrenamientos enviados por el iOS Shortcut

Comandos disponibles:
  /start     → Bienvenida y resumen de capacidades
  /ayuda     → Lista de todos los comandos
  /analizar  → Verifica Garmin ahora y analiza nuevas actividades
  /semana    → Genera el reporte semanal al instante
  /estado    → Estadísticas del sistema y última actividad
  /ultima    → Reenvía el análisis de la última actividad procesada

Integración Apple Health (iPhone):
  El iOS Shortcut envía mensajes con el prefijo 🍎ENTRENAMIENTO_APPLE:{json}
  El bot los detecta, analiza el entrenamiento y responde con el reporte.

Arquitectura:
  - BackgroundScheduler corre en hilo separado (jobs periódicos)
  - Application.run_polling() es el loop principal (recibe comandos)
  - Handlers async usan run_in_executor() para llamar código sync sin bloquear
"""
import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, date
from typing import Optional

from utils.logger import setup_logger

logger = setup_logger("telegram_bot")

MAX_MESSAGE_LENGTH = 4000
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

BIENVENIDA = """🏃 *Garmin Training Analyzer*

Soy tu entrenador personal de running con IA. Analizo automáticamente tus entrenamientos de Garmin Connect y Apple Health, y te envío análisis detallados aquí.

*Comandos disponibles:*
/analizar — Verificar ahora si hay entrenamientos nuevos en Garmin
/semana   — Generar resumen semanal ahora
/estado   — Ver estadísticas del sistema
/ultima   — Ver análisis del último entrenamiento
/ayuda    — Mostrar esta lista

*Fuentes de datos:*
⌚ Garmin Connect — automático cada 30 min
🍎 Apple Health — vía iOS Shortcut (al terminar cada entrenamiento)

El reporte semanal incluye entrenamientos de ambas fuentes cada domingo a las 08:00"""

AYUDA = """*Comandos del Bot:*

🔍 /analizar — Busca nuevas actividades en Garmin y analiza las que no hayan sido procesadas

📊 /semana — Genera el reporte semanal completo con análisis, tendencias y recomendaciones

📈 /estado — Muestra el estado actual: última actividad, estadísticas de la semana y configuración

🔄 /ultima — Reenvía el análisis de tu último entrenamiento registrado

❓ /ayuda — Muestra esta lista de comandos

*Integración Apple Health (iPhone):*
🍎 Configura el iOS Shortcut para que al terminar un entrenamiento en Apple Watch o Apple Fitness, envíe automáticamente los datos a este bot para analizarlos.

_El análisis automático de Garmin ocurre cada 30 minutos. El reporte semanal llega cada domingo a las 08:00_"""


class TelegramNotifier:
    """
    Notificador Telegram con soporte para envíos proactivos y comandos interactivos.
    En modo 'simple' (solo envíos), funciona igual que antes.
    En modo 'interactivo', se integra con Application para recibir comandos.
    """

    def __init__(self, bot_token: str, chat_id: str):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self._bot = None
        self._executor = ThreadPoolExecutor(max_workers=2)
        # Dependencias inyectadas cuando se activa el modo interactivo
        self._deps: Optional[dict] = None

    def _get_bot(self):
        if self._bot is None:
            try:
                from telegram import Bot
                self._bot = Bot(token=self.bot_token)
            except ImportError:
                raise ImportError("Instala: pip install python-telegram-bot")
        return self._bot

    # ── Envíos proactivos ────────────────────────────────────────────────────

    def test_connection(self) -> None:
        msg = (
            "✅ *Garmin Training Analyzer iniciado*\n\n"
            "El bot está activo y monitoreando tus entrenamientos.\n"
            "Escribe /ayuda para ver los comandos disponibles."
        )
        if not self._send_raw(msg):
            raise ConnectionError(
                "No se pudo conectar con Telegram. "
                "Verifica TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID."
            )
        logger.info("Conexión con Telegram verificada")

    def send_workout_report(self, activity, analysis: str) -> bool:
        emoji = ACTIVITY_EMOJIS.get(activity.activity_type, ACTIVITY_EMOJIS["default"])
        header = (
            f"{emoji} *Nuevo Entrenamiento Analizado*\n"
            f"📅 {activity.start_time.strftime('%d/%m/%Y %H:%M')}\n"
            f"📍 {activity.distance_km:.2f} km  ·  {activity.duration_str}  ·  {activity.avg_pace_str}"
        )
        if activity.avg_heart_rate:
            header += f"\n❤️ FC: {activity.avg_heart_rate} ppm"
        header += f"\n{'─' * 32}\n\n"
        return self._send_long_message(header + analysis)

    def send_weekly_report(self, report: str, week_label: str) -> bool:
        header = (
            f"📊 *Resumen Semanal de Entrenamiento*\n"
            f"🗓️ {week_label}\n"
            f"{'─' * 32}\n\n"
        )
        return self._send_long_message(header + report)

    def send_error_notification(self, error_context: str) -> None:
        msg = f"⚠️ *Error en Garmin Analyzer*\n\n{error_context}\n\n_Revisa los logs para más detalles._"
        self._send_raw(msg)

    def send_no_workouts_this_week(self) -> None:
        msg = (
            "📊 *Resumen Semanal*\n\n"
            "Esta semana no se registraron entrenamientos en Garmin.\n\n"
            "💡 ¡La próxima semana es una nueva oportunidad!"
        )
        self._send_raw(msg)

    # ── Modo interactivo: comandos desde el teléfono ─────────────────────────

    def setup_interactive_mode(self, deps: dict) -> None:
        """
        Activa el modo interactivo inyectando las dependencias necesarias
        para que los comandos puedan usar garmin_client, coach_analyzer, etc.
        """
        self._deps = deps
        logger.info("Modo interactivo de Telegram activado")

    def build_application(self):
        """Construye la Application de python-telegram-bot con todos los handlers."""
        try:
            from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters
        except ImportError:
            raise ImportError("Instala: pip install python-telegram-bot")

        app = ApplicationBuilder().token(self.bot_token).build()
        self._bot = app.bot  # Reutilizar el mismo bot para envíos proactivos

        app.add_handler(CommandHandler("start", self._cmd_start))
        app.add_handler(CommandHandler("ayuda", self._cmd_ayuda))
        app.add_handler(CommandHandler("analizar", self._cmd_analizar))
        app.add_handler(CommandHandler("semana", self._cmd_semana))
        app.add_handler(CommandHandler("estado", self._cmd_estado))
        app.add_handler(CommandHandler("ultima", self._cmd_ultima))

        # Handler para datos de Apple Health enviados por el iOS Shortcut
        app.add_handler(MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            self._handle_apple_health_message
        ))

        return app

    # ── Handlers de comandos (async) ─────────────────────────────────────────

    async def _cmd_start(self, update, context) -> None:
        if not self._is_authorized(update):
            return
        await update.message.reply_text(BIENVENIDA, parse_mode="Markdown")

    async def _cmd_ayuda(self, update, context) -> None:
        if not self._is_authorized(update):
            return
        await update.message.reply_text(AYUDA, parse_mode="Markdown")

    async def _cmd_analizar(self, update, context) -> None:
        """Verifica Garmin ahora y analiza actividades nuevas."""
        if not self._is_authorized(update):
            return
        if not self._deps:
            await update.message.reply_text("⚠️ El sistema aún no está completamente inicializado.")
            return

        await update.message.reply_text("🔍 Verificando Garmin Connect ahora...")

        loop = asyncio.get_event_loop()
        try:
            new_count = await loop.run_in_executor(
                self._executor,
                self._run_check_activities
            )
            if new_count == 0:
                await update.message.reply_text(
                    "✅ No hay entrenamientos nuevos pendientes de analizar.\n\n"
                    "_El sistema verifica automáticamente cada 30 minutos._",
                    parse_mode="Markdown"
                )
            # Si hay nuevos, los reportes ya se enviaron dentro de _run_check_activities
        except Exception as e:
            logger.error(f"Error en /analizar: {e}", exc_info=True)
            await update.message.reply_text(f"❌ Error al verificar Garmin: {type(e).__name__}")

    async def _cmd_semana(self, update, context) -> None:
        """Genera el reporte semanal al instante."""
        if not self._is_authorized(update):
            return
        if not self._deps:
            await update.message.reply_text("⚠️ El sistema aún no está completamente inicializado.")
            return

        await update.message.reply_text("📊 Generando reporte semanal...")

        loop = asyncio.get_event_loop()
        try:
            await loop.run_in_executor(self._executor, self._run_weekly_report)
        except Exception as e:
            logger.error(f"Error en /semana: {e}", exc_info=True)
            await update.message.reply_text(f"❌ Error al generar reporte semanal: {type(e).__name__}")

    async def _cmd_estado(self, update, context) -> None:
        """Muestra el estado del sistema."""
        if not self._is_authorized(update):
            return
        if not self._deps:
            await update.message.reply_text("⚠️ El sistema aún no está completamente inicializado.")
            return

        loop = asyncio.get_event_loop()
        estado_msg = await loop.run_in_executor(self._executor, self._build_estado_message)
        await update.message.reply_text(estado_msg, parse_mode="Markdown")

    async def _cmd_ultima(self, update, context) -> None:
        """Reenvía el análisis de la última actividad procesada."""
        if not self._is_authorized(update):
            return
        if not self._deps:
            await update.message.reply_text("⚠️ El sistema aún no está completamente inicializado.")
            return

        loop = asyncio.get_event_loop()
        await loop.run_in_executor(self._executor, self._reenviar_ultima_actividad)

    async def _handle_apple_health_message(self, update, context) -> None:
        """
        Recibe datos de entrenamiento enviados por el iOS Shortcut de Apple Health.
        El mensaje debe comenzar con el marcador 🍎ENTRENAMIENTO_APPLE:{json}
        """
        if not self._is_authorized(update):
            return

        text = update.message.text or ""

        from apple_health.data_extractor import is_apple_health_message
        if not is_apple_health_message(text):
            # Mensaje de texto normal, no es de Apple Health — ignorar
            return

        await update.message.reply_text("🍎 Entrenamiento de Apple Health recibido. Analizando...")

        if not self._deps:
            await update.message.reply_text("⚠️ El sistema aún no está completamente inicializado.")
            return

        loop = asyncio.get_event_loop()
        try:
            await loop.run_in_executor(
                self._executor,
                self._process_apple_health_data,
                text,
            )
        except Exception as e:
            logger.error(f"Error procesando Apple Health data: {e}", exc_info=True)
            await update.message.reply_text(
                f"❌ Error analizando el entrenamiento de Apple Health.\n"
                f"Tipo: {type(e).__name__}\n"
                f"Detalle: {str(e)[:200]}"
            )

    # ── Lógica de los comandos (sync, se ejecutan en ThreadPoolExecutor) ─────

    def _process_apple_health_data(self, text: str) -> None:
        """
        Parsea los datos del iOS Shortcut, analiza con Claude y envía el reporte.
        Se ejecuta en ThreadPoolExecutor (sync).
        """
        from apple_health.data_extractor import extract_from_telegram_message

        deps = self._deps
        state_manager = deps["state_manager"]
        coach_analyzer = deps["coach_analyzer"]

        # Parsear los datos del entrenamiento
        activity = extract_from_telegram_message(text)

        # Verificar si ya fue procesado (idempotencia)
        if state_manager.is_processed(activity.activity_id):
            self._send_raw(
                f"ℹ️ Este entrenamiento ya fue analizado anteriormente.\n"
                f"Usa /ultima para ver el último análisis."
            )
            return

        logger.info(
            f"Procesando Apple Health: {activity.activity_id} | "
            f"{activity.activity_type} | {activity.distance_km:.2f}km"
        )

        # Analizar con Claude
        analysis = coach_analyzer.analyze_workout(activity)

        # Enviar reporte
        self.send_workout_report(activity, analysis)

        # Registrar en estado
        state_manager.mark_processed(activity.activity_id, activity)
        state_manager.store_activity_for_week(activity)

        logger.info(f"Apple Health actividad {activity.activity_id} procesada y enviada")

    def _run_check_activities(self) -> int:
        """Ejecuta el pipeline completo de verificación de actividades."""
        from scheduler.jobs import check_for_new_activities
        deps = self._deps
        # Contamos cuántas nuevas había antes y después
        state = deps["state_manager"]
        processed_before = self._count_processed(state)
        check_for_new_activities(**deps)
        processed_after = self._count_processed(state)
        return processed_after - processed_before

    def _count_processed(self, state_manager) -> int:
        """Cuenta el total de actividades procesadas en el estado."""
        try:
            state = state_manager._read_state()
            return len(state.get("processed_activities", {}))
        except Exception:
            return 0

    def _run_weekly_report(self) -> None:
        """Genera y envía el reporte semanal."""
        from scheduler.jobs import send_weekly_report
        deps = self._deps
        send_weekly_report(
            state_manager=deps["state_manager"],
            coach_analyzer=deps["coach_analyzer"],
            telegram_notifier=self,
            whatsapp_notifier=deps.get("whatsapp_notifier"),
            cfg=deps["cfg"],
        )

    def _build_estado_message(self) -> str:
        """Construye el mensaje de estado del sistema."""
        state_manager = self._deps["state_manager"]
        cfg = self._deps["cfg"]

        try:
            state = state_manager._read_state()
            processed = state.get("processed_activities", {})
            weekly_cache = state.get("weekly_cache", {})

            total_actividades = len(processed)
            iso_week = date.today().strftime("%G-W%V")
            esta_semana = weekly_cache.get(iso_week, {})
            sesiones_semana = esta_semana.get("total_sessions", 0)
            km_semana = esta_semana.get("total_km", 0.0)
            reporte_enviado = esta_semana.get("report_sent", False)

            # Última actividad procesada
            ultima_info = "Ninguna aún"
            if processed:
                ultima_id = max(
                    processed.keys(),
                    key=lambda k: processed[k].get("processed_at", "")
                )
                ultima = processed[ultima_id]
                ultima_info = (
                    f"{ultima.get('activity_type', 'unknown')} | "
                    f"{ultima.get('distance_km', 0):.2f}km | "
                    f"{ultima.get('date', 'N/D')}"
                )

            return (
                f"📈 *Estado del Sistema*\n"
                f"{'─' * 30}\n\n"
                f"*Esta semana ({iso_week}):*\n"
                f"  • Sesiones: {sesiones_semana}\n"
                f"  • Kilometraje: {km_semana:.2f} km\n"
                f"  • Reporte semanal: {'✅ Enviado' if reporte_enviado else '⏳ Pendiente (domingo)'}\n\n"
                f"*Total histórico:*\n"
                f"  • Actividades analizadas: {total_actividades}\n\n"
                f"*Última actividad:*\n"
                f"  • {ultima_info}\n\n"
                f"*Configuración:*\n"
                f"  • Verificación: cada {cfg.check_interval_minutes} min\n"
                f"  • Reporte semanal: {cfg.weekly_report_day} {cfg.weekly_report_hour:02d}:{cfg.weekly_report_minute:02d}\n"
                f"  • Zona horaria: {cfg.timezone}\n"
                f"  • Modelo IA: {cfg.claude_model}"
            )
        except Exception as e:
            return f"⚠️ Error obteniendo estado: {e}"

    def _reenviar_ultima_actividad(self) -> None:
        """Obtiene la última actividad procesada y la re-analiza para reenviarla."""
        state_manager = self._deps["state_manager"]

        try:
            state = state_manager._read_state()
            processed = state.get("processed_activities", {})

            if not processed:
                self._send_raw("📭 Aún no hay actividades analizadas.")
                return

            ultima_id = max(
                processed.keys(),
                key=lambda k: processed[k].get("processed_at", "")
            )
            ultima = processed[ultima_id]

            # Construir mensaje de resumen (sin re-llamar a Claude)
            msg = (
                f"🔄 *Último entrenamiento registrado:*\n\n"
                f"📅 {ultima.get('date', 'N/D')}\n"
                f"🏃 {ultima.get('activity_type', 'N/D')}\n"
                f"📍 {ultima.get('distance_km', 0):.2f} km\n"
                f"⏱️ Ritmo: {ultima.get('avg_pace_str', 'N/D')}\n"
                f"❤️ FC media: {ultima.get('avg_heart_rate') or 'N/D'} ppm\n\n"
                f"_Para un nuevo análisis de actividades recientes, usa /analizar_"
            )
            self._send_raw(msg)

        except Exception as e:
            self._send_raw(f"❌ Error obteniendo última actividad: {e}")

    def _is_authorized(self, update) -> bool:
        """Solo permite mensajes del chat configurado (evita acceso no autorizado)."""
        chat_id = str(update.effective_chat.id)
        if chat_id != str(self.chat_id):
            logger.warning(f"Mensaje rechazado de chat no autorizado: {chat_id}")
            return False
        return True

    # ── Envío de mensajes (bajo nivel) ───────────────────────────────────────

    def _send_long_message(self, text: str) -> bool:
        chunks = self._split_message(text)
        success = True
        for i, chunk in enumerate(chunks):
            if not self._send_raw(chunk):
                logger.error(f"Fallo enviando chunk {i+1}/{len(chunks)}")
                success = False
        return success

    def _send_raw(self, text: str) -> bool:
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
            except RuntimeError:
                # Si ya hay un event loop corriendo (modo interactivo), usar create_task
                try:
                    loop = asyncio.get_event_loop()
                    if loop.is_running():
                        future = asyncio.run_coroutine_threadsafe(
                            bot.send_message(
                                chat_id=self.chat_id,
                                text=text,
                                parse_mode="Markdown",
                                disable_web_page_preview=True,
                            ),
                            loop
                        )
                        future.result(timeout=30)
                        return True
                except Exception as inner_e:
                    logger.warning(f"Error enviando (fallback event loop, intento {attempt+1}): {inner_e}")
            except Exception as e:
                wait = 2 ** attempt
                logger.warning(f"Error Telegram (intento {attempt+1}/{MAX_RETRIES}): {e}")
                if attempt < MAX_RETRIES - 1:
                    time.sleep(wait)

        logger.error(f"No se pudo enviar mensaje a Telegram tras {MAX_RETRIES} intentos")
        return False

    def _split_message(self, text: str) -> list:
        if len(text) <= MAX_MESSAGE_LENGTH:
            return [text]
        chunks, current = [], ""
        for paragraph in text.split("\n\n"):
            if len(current) + len(paragraph) + 2 > MAX_MESSAGE_LENGTH:
                if current:
                    chunks.append(current.strip())
                if len(paragraph) > MAX_MESSAGE_LENGTH:
                    lines, current = paragraph.split("\n"), ""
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
