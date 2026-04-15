"""
Extrae y normaliza datos de entrenamientos de Apple Health.

Soporta dos fuentes:
1. JSON enviado por el iOS Shortcut vía Telegram (tiempo real, automático)
2. XML exportado desde la app Salud de iPhone (importación histórica)

Los datos se convierten al mismo formato ActivityData que usa Garmin,
por lo que el pipeline de análisis con Claude es idéntico para ambas fuentes.

Marcador de mensaje Telegram para el Shortcut:
  🍎ENTRENAMIENTO_APPLE:{...json...}
"""
import json
import re
from datetime import datetime
from typing import Optional

from garmin.data_extractor import ActivityData, HeartRateZones
from utils.formatters import metros_a_km, ms_a_ritmo_str, segundos_a_hms
from utils.logger import setup_logger

logger = setup_logger("apple_health")

# Prefijo que el iOS Shortcut antepone al JSON en el mensaje de Telegram
APPLE_HEALTH_MARKER = "🍎ENTRENAMIENTO_APPLE:"

# Mapeo de tipos de actividad de Apple Health → nombre legible
TIPO_ACTIVIDAD = {
    "HKWorkoutActivityTypeRunning": "running",
    "HKWorkoutActivityTypeCycling": "cycling",
    "HKWorkoutActivityTypeSwimming": "swimming",
    "HKWorkoutActivityTypeWalking": "walking",
    "HKWorkoutActivityTypeHiking": "hiking",
    "HKWorkoutActivityTypeTraditionalStrengthTraining": "strength_training",
    "HKWorkoutActivityTypeFunctionalStrengthTraining": "strength_training",
    "HKWorkoutActivityTypeYoga": "yoga",
    "HKWorkoutActivityTypeElliptical": "elliptical",
    "HKWorkoutActivityTypeRowing": "rowing",
    "HKWorkoutActivityTypeCrossTraining": "cross_training",
    "HKWorkoutActivityTypeHighIntensityIntervalTraining": "hiit",
    "HKWorkoutActivityTypePilates": "pilates",
    "HKWorkoutActivityTypeDance": "dance",
    "HKWorkoutActivityTypeSoccer": "soccer",
    "HKWorkoutActivityTypeBasketball": "basketball",
    "HKWorkoutActivityTypeTennis": "tennis",
    # Fallback: si viene directamente como string corto
    "running": "running",
    "cycling": "cycling",
    "swimming": "swimming",
    "walking": "walking",
    "hiking": "hiking",
}

NOMBRE_ACTIVIDAD_ES = {
    "running": "Carrera",
    "cycling": "Ciclismo",
    "swimming": "Natación",
    "walking": "Caminata",
    "hiking": "Senderismo",
    "strength_training": "Entrenamiento de fuerza",
    "yoga": "Yoga",
    "elliptical": "Elíptica",
    "rowing": "Remo",
    "cross_training": "Entrenamiento cruzado",
    "hiit": "HIIT",
    "pilates": "Pilates",
    "default": "Entrenamiento",
}


def is_apple_health_message(text: str) -> bool:
    """Retorna True si el mensaje de Telegram contiene datos de Apple Health."""
    return bool(text and text.strip().startswith(APPLE_HEALTH_MARKER))


def extract_from_telegram_message(text: str) -> ActivityData:
    """
    Parsea un mensaje de Telegram enviado por el iOS Shortcut y retorna ActivityData.

    Formato esperado del mensaje:
      🍎ENTRENAMIENTO_APPLE:{"type":"HKWorkoutActivityTypeRunning","start":"2026-04-15 07:30:00","duration_min":45.5,...}
    """
    json_str = text.strip()[len(APPLE_HEALTH_MARKER):]

    try:
        data = json.loads(json_str)
    except json.JSONDecodeError as e:
        raise ValueError(f"JSON inválido en mensaje de Apple Health: {e}\nContenido: {json_str[:200]}")

    return _dict_to_activity(data)


def _dict_to_activity(data: dict) -> ActivityData:
    """Convierte un dict de Apple Health a ActivityData normalizado."""

    # Tipo de actividad
    raw_type = data.get("type", "unknown")
    activity_type = TIPO_ACTIVIDAD.get(raw_type, raw_type.lower().replace("hkworkoutactivitytype", ""))
    activity_name = NOMBRE_ACTIVIDAD_ES.get(activity_type, NOMBRE_ACTIVIDAD_ES["default"])

    # Fecha/hora de inicio
    start_time = _parse_date(data.get("start") or data.get("startDate") or "")

    # Duración
    duration_min = _safe_float(data.get("duration_min") or data.get("duration"))
    duration_sec = int(duration_min * 60) if duration_min else 0
    duration_str = segundos_a_hms(duration_sec)

    # Distancia — puede venir en km o millas
    distance_km = 0.0
    if "distance_km" in data:
        distance_km = _safe_float(data["distance_km"]) or 0.0
    elif "distance_mi" in data:
        distance_km = round((_safe_float(data["distance_mi"]) or 0.0) * 1.60934, 2)
    elif "distance_m" in data:
        distance_km = metros_a_km(_safe_float(data["distance_m"]) or 0.0)
    elif "distance" in data:
        # Intentar adivinar la unidad por el valor (>100 probablemente metros)
        dist = _safe_float(data["distance"]) or 0.0
        unit = str(data.get("distanceUnit", "")).lower()
        if "mile" in unit or "mi" in unit:
            distance_km = round(dist * 1.60934, 2)
        elif "meter" in unit or dist > 100:
            distance_km = metros_a_km(dist)
        else:
            distance_km = dist  # Asumir km

    # Ritmo — calculado desde distancia y duración si no viene explícito
    avg_pace_str = "N/D"
    if "avg_pace_str" in data:
        avg_pace_str = data["avg_pace_str"]
    elif distance_km > 0 and duration_sec > 0:
        speed_ms = (distance_km * 1000) / duration_sec
        avg_pace_str = ms_a_ritmo_str(speed_ms)

    # Frecuencia cardíaca
    avg_hr = _safe_int(data.get("avg_hr") or data.get("averageHeartRate"))
    max_hr = _safe_int(data.get("max_hr") or data.get("maxHeartRate"))

    # Calorías
    calories = _safe_int(data.get("calories") or data.get("activeCalories") or data.get("totalEnergyBurned"))

    # Cadencia
    cadence = _safe_int(data.get("cadence") or data.get("avg_cadence") or data.get("stepCadence"))

    # VO2Max (si está disponible)
    vo2max = _safe_float(data.get("vo2max") or data.get("vo2Max"))

    # ID único: usamos timestamp para identificar la actividad
    activity_id = f"apple_{start_time.strftime('%Y%m%d%H%M%S')}"

    logger.info(
        f"Apple Health actividad extraída: {activity_id} | {activity_type} | "
        f"{distance_km:.2f}km | {avg_pace_str}"
    )

    return ActivityData(
        activity_id=activity_id,
        activity_type=activity_type,
        activity_name=activity_name,
        start_time=start_time,
        duration_seconds=duration_sec,
        duration_str=duration_str,
        distance_km=distance_km,
        avg_pace_str=avg_pace_str,
        best_pace_str=data.get("best_pace_str", "N/D"),
        avg_heart_rate=avg_hr,
        max_heart_rate=max_hr,
        hr_zones=HeartRateZones(),  # No disponible vía Shortcut
        avg_cadence=cadence,
        elevation_gain_m=_safe_float(data.get("elevation_gain") or data.get("elevationAscended")),
        elevation_loss_m=_safe_float(data.get("elevation_loss") or data.get("elevationDescended")),
        calories=calories,
        vo2max=vo2max,
        training_load=None,
        aerobic_training_effect=None,
        anaerobic_training_effect=None,
        avg_speed_kmh=round(distance_km / (duration_sec / 3600), 2) if duration_sec > 0 and distance_km > 0 else None,
    )


def _parse_date(dt_str: str) -> datetime:
    """Parsea formatos de fecha de Apple Health y Shortcuts."""
    if not dt_str:
        return datetime.now()

    formats = [
        "%Y-%m-%d %H:%M:%S %z",   # "2026-04-15 07:30:00 -0500" (XML export)
        "%Y-%m-%d %H:%M:%S",       # "2026-04-15 07:30:00" (Shortcut)
        "%Y-%m-%dT%H:%M:%S%z",     # ISO 8601 con timezone
        "%Y-%m-%dT%H:%M:%S",       # ISO 8601 sin timezone
        "%d/%m/%Y %H:%M",          # formato europeo
        "%m/%d/%Y %H:%M",          # formato americano
        "%Y-%m-%d",                # solo fecha
    ]

    # Eliminar timezone con nombre textual si existe (ej: "GMT+5")
    dt_str_clean = re.sub(r'\s+[A-Z]{2,4}([+-]\d+)?$', '', dt_str.strip())

    for fmt in formats:
        try:
            return datetime.strptime(dt_str_clean, fmt).replace(tzinfo=None)
        except ValueError:
            continue

    logger.warning(f"No se pudo parsear fecha Apple Health: '{dt_str}', usando ahora")
    return datetime.now()


def _safe_int(value) -> Optional[int]:
    try:
        return int(float(value)) if value is not None else None
    except (ValueError, TypeError):
        return None


def _safe_float(value) -> Optional[float]:
    try:
        return float(value) if value is not None else None
    except (ValueError, TypeError):
        return None
