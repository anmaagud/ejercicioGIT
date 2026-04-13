"""
Definición de los jobs del scheduler y pipeline de procesamiento.

Jobs configurados:
1. check_for_new_activities — cada N minutos (default: 30)
   Detecta nuevas actividades en Garmin y envía análisis

2. send_weekly_report — domingos a las 08:00
   Genera y envía el resumen semanal de entrenamientos

Diseño:
- Jobs con max_instances=1 para evitar ejecuciones paralelas
- try/except en nivel de job (el scheduler nunca crashea)
- try/except por actividad individual (un error no bloquea las demás)
- threading.Lock adicional como segunda capa de protección
"""
import threading
import time
from datetime import date

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from utils.logger import setup_logger

logger = setup_logger("scheduler")

_check_lock = threading.Lock()


def check_for_new_activities(
    garmin_client,
    data_extractor,
    state_manager,
    coach_analyzer,
    telegram_notifier,
    whatsapp_notifier,
    cfg,
) -> None:
    """
    Pipeline de detección y análisis de nuevas actividades:
    1. Obtiene las últimas N actividades de Garmin
    2. Filtra las que no han sido procesadas
    3. Extrae y normaliza datos
    4. Analiza con Claude como entrenador profesional
    5. Envía reporte por Telegram (y WhatsApp si está habilitado)
    6. Marca como procesada en el estado
    7. Almacena en caché semanal para el reporte del domingo
    """
    if not _check_lock.acquire(blocking=False):
        logger.info("check_for_new_activities ya está en ejecución, saltando ciclo")
        return

    try:
        logger.info("Verificando nuevas actividades en Garmin Connect...")
        raw_activities = garmin_client.get_recent_activities(limit=10)

        if not raw_activities:
            logger.debug("Sin actividades recientes en Garmin")
            return

        # Ordenar de más antigua a más nueva para procesar en orden cronológico
        raw_activities_sorted = sorted(
            raw_activities,
            key=lambda x: x.get("startTimeLocal", x.get("startTimeGMT", "")),
        )

        new_count = 0
        for raw in raw_activities_sorted:
            activity_id = str(raw.get("activityId", ""))
            if not activity_id:
                continue

            if state_manager.is_processed(activity_id):
                continue

            try:
                # Obtener zonas de FC (llamada adicional a la API)
                hr_zones_raw = garmin_client.get_heart_rate_zones(activity_id)

                # Extraer y normalizar datos
                activity = data_extractor.extract(raw, hr_zones_raw)

                # Analizar con Claude AI
                analysis = coach_analyzer.analyze_workout(activity)

                # Enviar por Telegram
                sent = telegram_notifier.send_workout_report(activity, analysis)

                # Enviar por WhatsApp si está habilitado
                if cfg.whatsapp_enabled and whatsapp_notifier:
                    whatsapp_notifier.send_workout_report(activity, analysis)

                # Registrar en estado
                state_manager.mark_processed(activity_id, activity)
                state_manager.store_activity_for_week(activity)

                new_count += 1
                logger.info(
                    f"Actividad {activity_id} procesada: {activity.activity_type} "
                    f"{activity.distance_km:.2f}km | Telegram: {'OK' if sent else 'FALLO'}"
                )

                # Pequeña pausa entre actividades para no saturar las APIs
                if new_count > 0:
                    time.sleep(2)

            except Exception as e:
                logger.error(
                    f"Error procesando actividad {activity_id}: {e}",
                    exc_info=True
                )
                telegram_notifier.send_error_notification(
                    f"Error al analizar actividad {activity_id}\n"
                    f"Tipo: {type(e).__name__}\n"
                    f"Detalle: {str(e)[:200]}"
                )

        if new_count > 0:
            logger.info(f"Ciclo completado. Nuevas actividades analizadas: {new_count}")
        else:
            logger.debug("Sin actividades nuevas en este ciclo")

    except Exception as e:
        logger.error(f"Error crítico en check_for_new_activities: {e}", exc_info=True)
        try:
            telegram_notifier.send_error_notification(
                f"Error crítico verificando actividades\n"
                f"Tipo: {type(e).__name__}"
            )
        except Exception:
            pass
    finally:
        _check_lock.release()


def send_weekly_report(
    state_manager,
    coach_analyzer,
    telegram_notifier,
    whatsapp_notifier,
    cfg,
) -> None:
    """
    Pipeline del reporte semanal (domingos 08:00):
    1. Obtiene IDs de actividades de la semana actual
    2. Reconstruye los datos desde el estado
    3. Obtiene totales de semanas anteriores para tendencias
    4. Genera reporte con Claude
    5. Envía por Telegram y WhatsApp
    6. Marca como enviado
    """
    try:
        iso_week = date.today().strftime("%G-W%V")
        logger.info(f"Generando reporte semanal para {iso_week}...")

        # Evitar reenvío si ya fue enviado
        if state_manager.is_weekly_report_sent(iso_week):
            logger.info(f"Reporte semanal {iso_week} ya fue enviado, saltando")
            return

        activity_ids = state_manager.get_weekly_activities(iso_week)

        if not activity_ids:
            logger.info("Sin actividades esta semana, enviando mensaje de cero entrenamientos")
            telegram_notifier.send_no_workouts_this_week()
            state_manager.mark_weekly_report_sent(iso_week)
            return

        # Reconstruir ActivityData desde los metadatos del estado
        # (evita re-llamar a Garmin para actividades ya procesadas)
        activities_data = _reconstruct_activities_from_state(
            activity_ids, state_manager
        )

        if not activities_data:
            logger.warning("No se pudieron reconstruir las actividades de la semana")
            return

        # Obtener tendencias de semanas anteriores
        previous_weeks = state_manager.get_last_n_weeks_totals(4)

        # Generar análisis semanal
        report = coach_analyzer.generate_weekly_report(activities_data, previous_weeks)

        # Enviar
        week_label = f"Semana del {date.today().strftime('%d/%m/%Y')}"
        sent = telegram_notifier.send_weekly_report(report, week_label)

        if cfg.whatsapp_enabled and whatsapp_notifier:
            whatsapp_notifier.send_weekly_report(report, week_label)

        state_manager.mark_weekly_report_sent(iso_week)
        logger.info(
            f"Reporte semanal {iso_week} enviado. "
            f"Actividades: {len(activities_data)}, "
            f"Telegram: {'OK' if sent else 'FALLO'}"
        )

    except Exception as e:
        logger.error(f"Error generando reporte semanal: {e}", exc_info=True)
        try:
            telegram_notifier.send_error_notification(
                f"Error generando reporte semanal\n"
                f"Tipo: {type(e).__name__}"
            )
        except Exception:
            pass


def _reconstruct_activities_from_state(activity_ids: list, state_manager) -> list:
    """
    Reconstruye objetos ActivityData simplificados desde los metadatos del estado.
    Necesario para el reporte semanal sin re-llamar a Garmin.
    """
    from datetime import datetime
    from garmin.data_extractor import ActivityData, HeartRateZones

    activities = []
    for aid in activity_ids:
        meta = state_manager.get_processed_activity(aid)
        if not meta:
            continue
        try:
            dt_str = meta.get("date", "")
            try:
                start_time = datetime.strptime(dt_str, "%Y-%m-%d")
            except ValueError:
                start_time = datetime.now()

            activity = ActivityData(
                activity_id=aid,
                activity_type=meta.get("activity_type", "unknown"),
                activity_name=meta.get("activity_name", f"Actividad {aid}"),
                start_time=start_time,
                duration_seconds=meta.get("duration_seconds", 0),
                duration_str=meta.get("duration_str", ""),
                distance_km=meta.get("distance_km", 0.0),
                avg_pace_str=meta.get("avg_pace_str", "N/D"),
                best_pace_str=meta.get("best_pace_str", "N/D"),
                avg_heart_rate=meta.get("avg_heart_rate"),
                max_heart_rate=None,
                hr_zones=HeartRateZones(),
                avg_cadence=None,
                elevation_gain_m=None,
                elevation_loss_m=None,
                calories=None,
                vo2max=None,
                training_load=meta.get("training_load"),
                aerobic_training_effect=None,
                anaerobic_training_effect=None,
                avg_speed_kmh=None,
            )
            activities.append(activity)
        except Exception as e:
            logger.warning(f"No se pudo reconstruir actividad {aid}: {e}")

    return activities


def run_backfill(
    garmin_client,
    data_extractor,
    state_manager,
    coach_analyzer,
    telegram_notifier,
    whatsapp_notifier,
    cfg,
    limit: int = 50,
) -> None:
    """
    Procesa actividades recientes que no hayan sido analizadas.
    Se ejecuta al inicio para recuperar actividades si el bot estuvo inactivo.
    """
    logger.info(f"Iniciando backfill: verificando las últimas {limit} actividades...")
    check_for_new_activities(
        garmin_client=garmin_client,
        data_extractor=data_extractor,
        state_manager=state_manager,
        coach_analyzer=coach_analyzer,
        telegram_notifier=telegram_notifier,
        whatsapp_notifier=whatsapp_notifier,
        cfg=cfg,
    )


def create_scheduler(jobs_config: dict, cfg) -> BlockingScheduler:
    """
    Crea y configura el scheduler con ambos jobs registrados.

    Args:
        jobs_config: Dict con todas las dependencias inicializadas
        cfg: AppConfig con la configuración del scheduler
    """
    scheduler = BlockingScheduler(timezone=cfg.timezone)

    scheduler.add_job(
        func=check_for_new_activities,
        trigger=IntervalTrigger(minutes=cfg.check_interval_minutes),
        kwargs=jobs_config,
        id="check_activities",
        name="Verificar nuevas actividades Garmin",
        max_instances=1,
        misfire_grace_time=120,
    )

    weekly_kwargs = {
        k: v for k, v in jobs_config.items()
        if k in ("state_manager", "coach_analyzer",
                  "telegram_notifier", "whatsapp_notifier", "cfg")
    }

    scheduler.add_job(
        func=send_weekly_report,
        trigger=CronTrigger(
            day_of_week=cfg.weekly_report_day,
            hour=cfg.weekly_report_hour,
            minute=cfg.weekly_report_minute,
            timezone=cfg.timezone,
        ),
        kwargs=weekly_kwargs,
        id="weekly_report",
        name="Reporte semanal de entrenamiento",
        max_instances=1,
        misfire_grace_time=3600,  # 1 hora de gracia si el bot estaba apagado
    )

    return scheduler


def create_background_scheduler(jobs_config: dict, cfg) -> BackgroundScheduler:
    """
    Crea un BackgroundScheduler (corre en hilo separado).
    Usado cuando el Telegram bot polling es el loop principal.
    """
    scheduler = BackgroundScheduler(timezone=cfg.timezone)

    scheduler.add_job(
        func=check_for_new_activities,
        trigger=IntervalTrigger(minutes=cfg.check_interval_minutes),
        kwargs=jobs_config,
        id="check_activities",
        name="Verificar nuevas actividades Garmin",
        max_instances=1,
        misfire_grace_time=120,
    )

    weekly_kwargs = {
        k: v for k, v in jobs_config.items()
        if k in ("state_manager", "coach_analyzer",
                  "telegram_notifier", "whatsapp_notifier", "cfg")
    }

    scheduler.add_job(
        func=send_weekly_report,
        trigger=CronTrigger(
            day_of_week=cfg.weekly_report_day,
            hour=cfg.weekly_report_hour,
            minute=cfg.weekly_report_minute,
            timezone=cfg.timezone,
        ),
        kwargs=weekly_kwargs,
        id="weekly_report",
        name="Reporte semanal de entrenamiento",
        max_instances=1,
        misfire_grace_time=3600,
    )

    return scheduler
