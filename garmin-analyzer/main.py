#!/usr/bin/env python3
"""
Garmin Training Analyzer
========================
Analiza automáticamente tus entrenamientos de Garmin Connect con Claude AI
y envía reportes detallados por Telegram (y opcionalmente WhatsApp).

Uso:
    python main.py              # Modo normal (scheduler continuo)
    python main.py --backfill   # Solo backfill de actividades pendientes, luego inicia scheduler
    python setup.py             # Configuración inicial interactiva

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


def main():
    parser = argparse.ArgumentParser(
        description="Garmin Training Analyzer - Análisis de entrenamientos con IA"
    )
    parser.add_argument(
        "--backfill",
        action="store_true",
        help="Procesa actividades recientes no analizadas antes de iniciar el scheduler"
    )
    parser.add_argument(
        "--weekly-report-now",
        action="store_true",
        help="Genera y envía el reporte semanal ahora mismo (para pruebas)"
    )
    args = parser.parse_args()

    logger.info("=" * 50)
    logger.info("Iniciando Garmin Training Analyzer")
    logger.info("=" * 50)

    # Cargar configuración (falla rápido si faltan variables de entorno)
    try:
        cfg = AppConfig.from_env()
        logger.info(f"Configuración cargada: modelo={cfg.claude_model}, "
                    f"timezone={cfg.timezone}, "
                    f"intervalo={cfg.check_interval_minutes}min")
    except EnvironmentError as e:
        logger.error(f"Error de configuración:\n{e}")
        logger.error("Ejecuta 'python setup.py' para configurar el sistema.")
        sys.exit(1)

    # Asegurar que el directorio de datos existe
    cfg.state_file_path.parent.mkdir(parents=True, exist_ok=True)

    # Inicializar componentes
    logger.info("Inicializando componentes...")

    from garmin.client import GarminClient
    from garmin.data_extractor import DataExtractor
    from analysis.claude_client import CoachAnalyzer
    from notifications.telegram_bot import TelegramNotifier
    from notifications.whatsapp_client import WhatsAppNotifier
    from storage.state_manager import StateManager
    from scheduler.jobs import create_scheduler, run_backfill, send_weekly_report

    garmin_client = GarminClient(cfg.garmin_email, cfg.garmin_password)
    data_extractor = DataExtractor()
    coach_analyzer = CoachAnalyzer(cfg.anthropic_api_key, cfg.claude_model)
    telegram_notifier = TelegramNotifier(cfg.telegram_bot_token, cfg.telegram_chat_id)
    state_manager = StateManager(cfg.state_file_path)

    whatsapp_notifier = None
    if cfg.whatsapp_enabled:
        if not all([cfg.twilio_account_sid, cfg.twilio_auth_token, cfg.twilio_from, cfg.twilio_to]):
            logger.warning(
                "WhatsApp habilitado pero faltan credenciales de Twilio. "
                "Desactivando WhatsApp."
            )
        else:
            whatsapp_notifier = WhatsAppNotifier(
                cfg.twilio_account_sid,
                cfg.twilio_auth_token,
                cfg.twilio_from,
                cfg.twilio_to,
            )
            logger.info("WhatsApp habilitado via Twilio")

    jobs_config = dict(
        garmin_client=garmin_client,
        data_extractor=data_extractor,
        state_manager=state_manager,
        coach_analyzer=coach_analyzer,
        telegram_notifier=telegram_notifier,
        whatsapp_notifier=whatsapp_notifier,
        cfg=cfg,
    )

    # Verificar conectividad antes de iniciar
    logger.info("Verificando conexión con Garmin Connect...")
    try:
        garmin_client.test_connection()
    except ConnectionError as e:
        logger.error(f"Error conectando a Garmin: {e}")
        logger.error(
            "Verifica GARMIN_EMAIL y GARMIN_PASSWORD en tu .env. "
            "Si el problema persiste, borra ~/.garminconnect/ y vuelve a intentar."
        )
        sys.exit(1)

    logger.info("Verificando conexión con Telegram...")
    try:
        telegram_notifier.test_connection()
    except ConnectionError as e:
        logger.error(f"Error conectando a Telegram: {e}")
        logger.error("Verifica TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID en tu .env.")
        sys.exit(1)

    # Modo especial: solo reporte semanal
    if args.weekly_report_now:
        logger.info("Modo: generando reporte semanal ahora...")
        weekly_kwargs = dict(
            state_manager=state_manager,
            coach_analyzer=coach_analyzer,
            telegram_notifier=telegram_notifier,
            whatsapp_notifier=whatsapp_notifier,
            cfg=cfg,
        )
        send_weekly_report(**weekly_kwargs)
        logger.info("Reporte semanal enviado. Saliendo.")
        return

    # Backfill de actividades pendientes (al inicio o modo --backfill)
    logger.info("Verificando actividades pendientes (backfill)...")
    run_backfill(
        garmin_client=garmin_client,
        data_extractor=data_extractor,
        state_manager=state_manager,
        coach_analyzer=coach_analyzer,
        telegram_notifier=telegram_notifier,
        whatsapp_notifier=whatsapp_notifier,
        cfg=cfg,
        limit=20,
    )

    if args.backfill:
        logger.info("Modo --backfill completado. Iniciando scheduler...")

    # Iniciar scheduler
    scheduler = create_scheduler(jobs_config, cfg)

    logger.info(
        f"Scheduler iniciado:\n"
        f"  - Verificando actividades cada {cfg.check_interval_minutes} minutos\n"
        f"  - Reporte semanal: {cfg.weekly_report_day} a las "
        f"{cfg.weekly_report_hour:02d}:{cfg.weekly_report_minute:02d} ({cfg.timezone})\n"
        f"  - Presiona Ctrl+C para detener"
    )

    try:
        scheduler.start()
    except KeyboardInterrupt:
        logger.info("Scheduler detenido por el usuario (Ctrl+C)")
    except Exception as e:
        logger.error(f"Error inesperado en el scheduler: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
