#!/usr/bin/env python3
"""
Garmin Training Analyzer
========================
Analiza automáticamente tus entrenamientos de Garmin Connect con Claude AI
y envía reportes detallados por Telegram (y opcionalmente WhatsApp).

El bot de Telegram es interactivo: puedes controlarlo desde tu teléfono.

Comandos disponibles desde Telegram:
  /start     → Bienvenida
  /ayuda     → Lista de comandos
  /analizar  → Verifica Garmin ahora y analiza entrenamientos nuevos
  /semana    → Genera el reporte semanal al instante
  /estado    → Estado del sistema y estadísticas
  /ultima    → Resumen del último entrenamiento registrado

Uso desde terminal:
    python main.py                    # Modo normal (bot interactivo + scheduler)
    python main.py --weekly-now       # Genera el reporte semanal ahora y sale
    python main.py --check-now        # Verifica Garmin ahora y sale
    python setup.py                   # Configuración inicial interactiva

Requisitos:
    - Archivo .env configurado (copia .env.example y completa los valores)
    - Python 3.10+
    - Dependencias: pip install -r requirements.txt
"""
import argparse
import sys

from config.settings import AppConfig
from utils.logger import setup_logger

logger = setup_logger("main")


def build_dependencies(cfg: AppConfig) -> dict:
    """Inicializa y retorna todas las dependencias del sistema."""
    from garmin.client import GarminClient
    from garmin.data_extractor import DataExtractor
    from analysis.claude_client import CoachAnalyzer
    from notifications.telegram_bot import TelegramNotifier
    from notifications.whatsapp_client import WhatsAppNotifier
    from storage.state_manager import StateManager

    garmin_client = GarminClient(cfg.garmin_email, cfg.garmin_password, cfg.garmin_token_store)
    data_extractor = DataExtractor()
    coach_analyzer = CoachAnalyzer(cfg.anthropic_api_key, cfg.claude_model)
    telegram_notifier = TelegramNotifier(cfg.telegram_bot_token, cfg.telegram_chat_id)
    state_manager = StateManager(cfg.state_file_path)

    whatsapp_notifier = None
    if cfg.whatsapp_enabled:
        if not all([cfg.twilio_account_sid, cfg.twilio_auth_token, cfg.twilio_from, cfg.twilio_to]):
            logger.warning("WhatsApp habilitado pero faltan credenciales de Twilio. Desactivando.")
        else:
            whatsapp_notifier = WhatsAppNotifier(
                cfg.twilio_account_sid,
                cfg.twilio_auth_token,
                cfg.twilio_from,
                cfg.twilio_to,
            )
            logger.info("WhatsApp habilitado via Twilio")

    return dict(
        garmin_client=garmin_client,
        data_extractor=data_extractor,
        state_manager=state_manager,
        coach_analyzer=coach_analyzer,
        telegram_notifier=telegram_notifier,
        whatsapp_notifier=whatsapp_notifier,
        cfg=cfg,
    )


def verify_connections(deps: dict) -> None:
    """Verifica conectividad con Garmin y Telegram. Sale si alguna falla."""
    logger.info("Verificando conexión con Garmin Connect...")
    try:
        deps["garmin_client"].test_connection()
    except ConnectionError as e:
        logger.error(f"Error conectando a Garmin: {e}")
        logger.error(
            "Verifica GARMIN_EMAIL y GARMIN_PASSWORD en tu .env. "
            "Si el problema persiste, borra ~/.garminconnect/ y vuelve a intentar."
        )
        sys.exit(1)

    logger.info("Verificando conexión con Telegram...")
    try:
        deps["telegram_notifier"].test_connection()
    except ConnectionError as e:
        logger.error(f"Error conectando a Telegram: {e}")
        logger.error("Verifica TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID en tu .env.")
        sys.exit(1)


def _import_apple_health(archivo: str, deps: dict) -> None:
    """
    Importa el historial de Apple Health desde export.xml o export.zip.
    Analiza cada entrenamiento no procesado con Claude y envía los reportes.
    """
    from pathlib import Path
    from apple_health.xml_parser import AppleHealthXMLParser

    path = Path(archivo)
    if not path.exists():
        logger.error(f"Archivo no encontrado: {archivo}")
        return

    logger.info(f"Importando Apple Health desde: {archivo}")
    deps["telegram_notifier"].send_error_notification(
        f"📥 Iniciando importación de Apple Health\nArchivo: {path.name}"
    )

    parser = AppleHealthXMLParser(str(path))
    actividades = parser.get_activities(limit=50)  # Máximo 50 para no saturar

    if not actividades:
        logger.info("No se encontraron actividades deportivas en el archivo")
        deps["telegram_notifier"]._send_raw(
            "ℹ️ No se encontraron entrenamientos deportivos en el archivo de Apple Health."
        )
        return

    logger.info(f"Encontradas {len(actividades)} actividades para procesar")
    deps["telegram_notifier"]._send_raw(
        f"🍎 Apple Health: encontrados *{len(actividades)} entrenamientos*\n"
        f"Analizando cada uno con IA... (puede tardar varios minutos)"
    )

    state_manager = deps["state_manager"]
    coach_analyzer = deps["coach_analyzer"]
    telegram_notifier = deps["telegram_notifier"]
    whatsapp_notifier = deps.get("whatsapp_notifier")
    cfg = deps["cfg"]

    procesadas = 0
    saltadas = 0

    for activity in reversed(actividades):  # Procesar de más antiguo a más reciente
        if state_manager.is_processed(activity.activity_id):
            saltadas += 1
            continue

        try:
            analysis = coach_analyzer.analyze_workout(activity)
            telegram_notifier.send_workout_report(activity, analysis)

            if cfg.whatsapp_enabled and whatsapp_notifier:
                whatsapp_notifier.send_workout_report(activity, analysis)

            state_manager.mark_processed(activity.activity_id, activity)
            state_manager.store_activity_for_week(activity)
            procesadas += 1

            import time
            time.sleep(2)  # Pausa entre actividades para no saturar la API

        except Exception as e:
            logger.error(f"Error procesando {activity.activity_id}: {e}", exc_info=True)

    telegram_notifier._send_raw(
        f"✅ *Importación Apple Health completada*\n\n"
        f"• Analizadas: {procesadas}\n"
        f"• Ya existían: {saltadas}\n\n"
        f"Usa /semana para ver el resumen semanal actualizado."
    )
    logger.info(f"Importación completada: {procesadas} nuevas, {saltadas} saltadas")


def main():
    parser = argparse.ArgumentParser(
        description="Garmin Training Analyzer — Bot interactivo de entrenamiento"
    )
    parser.add_argument(
        "--weekly-now",
        action="store_true",
        help="Genera y envía el reporte semanal ahora mismo, luego sale"
    )
    parser.add_argument(
        "--check-now",
        action="store_true",
        help="Verifica Garmin ahora y analiza actividades nuevas, luego sale"
    )
    parser.add_argument(
        "--import-apple-health",
        metavar="ARCHIVO",
        help="Importa el historial de Apple Health desde export.xml o export.zip"
    )
    args = parser.parse_args()

    logger.info("=" * 55)
    logger.info("  Garmin Training Analyzer — Bot Interactivo")
    logger.info("=" * 55)

    # Cargar configuración
    try:
        cfg = AppConfig.from_env()
        logger.info(
            f"Configuración: modelo={cfg.claude_model} | "
            f"timezone={cfg.timezone} | "
            f"intervalo={cfg.check_interval_minutes}min"
        )
    except EnvironmentError as e:
        logger.error(f"Error de configuración:\n{e}")
        logger.error("Ejecuta 'python setup.py' para configurar el sistema.")
        sys.exit(1)

    # Asegurar directorio de datos
    cfg.state_file_path.parent.mkdir(parents=True, exist_ok=True)

    # Inicializar dependencias
    logger.info("Inicializando componentes...")
    deps = build_dependencies(cfg)

    # Verificar conexiones
    verify_connections(deps)

    from scheduler.jobs import run_backfill, send_weekly_report, check_for_new_activities

    # ── Modo --import-apple-health ──────────────────────────────────────────
    if args.import_apple_health:
        _import_apple_health(args.import_apple_health, deps)
        return

    # ── Modo --weekly-now ───────────────────────────────────────────────────
    if args.weekly_now:
        logger.info("Generando reporte semanal ahora...")
        send_weekly_report(
            state_manager=deps["state_manager"],
            coach_analyzer=deps["coach_analyzer"],
            telegram_notifier=deps["telegram_notifier"],
            whatsapp_notifier=deps.get("whatsapp_notifier"),
            cfg=cfg,
        )
        logger.info("Reporte semanal enviado. Saliendo.")
        return

    # ── Modo --check-now ────────────────────────────────────────────────────
    if args.check_now:
        logger.info("Verificando Garmin ahora...")
        check_for_new_activities(**deps)
        logger.info("Verificación completada. Saliendo.")
        return

    # ── Modo normal: backfill + bot interactivo + scheduler ─────────────────

    # Backfill: analiza actividades pendientes antes de iniciar el bot
    logger.info("Verificando actividades pendientes (backfill)...")
    run_backfill(**deps, limit=20)

    # Activar modo interactivo en el bot (inyecta deps para los comandos)
    deps["telegram_notifier"].setup_interactive_mode(deps)

    # Construir la Application de Telegram (con handlers de comandos)
    app = deps["telegram_notifier"].build_application()

    # Crear el scheduler en background (corre en hilo separado)
    from scheduler.jobs import create_background_scheduler
    scheduler = create_background_scheduler(deps, cfg)
    scheduler.start()

    logger.info(
        f"Sistema iniciado:\n"
        f"  • Bot interactivo activo (Telegram)\n"
        f"  • Verificación automática cada {cfg.check_interval_minutes} minutos\n"
        f"  • Reporte semanal: {cfg.weekly_report_day} a las "
        f"{cfg.weekly_report_hour:02d}:{cfg.weekly_report_minute:02d} ({cfg.timezone})\n"
        f"  • Comandos: /ayuda en Telegram\n"
        f"  • Presiona Ctrl+C para detener"
    )

    try:
        # run_polling() bloquea aquí hasta Ctrl+C — es el loop principal
        app.run_polling(
            allowed_updates=["message"],
            drop_pending_updates=True,  # Ignora mensajes enviados mientras el bot estaba apagado
        )
    except KeyboardInterrupt:
        logger.info("Bot detenido por el usuario (Ctrl+C)")
    except Exception as e:
        logger.error(f"Error inesperado en el bot: {e}", exc_info=True)
    finally:
        scheduler.shutdown(wait=False)
        logger.info("Scheduler detenido")


if __name__ == "__main__":
    main()
