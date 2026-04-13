"""
Extrae y normaliza los datos de una actividad Garmin crudos (dict)
hacia un ActivityData dataclass con unidades legibles.

Conversiones principales:
- Distancia: metros → km
- Velocidad: m/s → ritmo min:ss/km
- Tiempo: segundos → HH:MM:SS
- Zonas FC: segundos en zona → porcentaje del total
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from utils.formatters import metros_a_km, ms_a_ritmo_str, segundos_a_hms
from utils.logger import setup_logger

logger = setup_logger("data_extractor")


@dataclass
class HeartRateZones:
    """Distribución de tiempo en zonas de frecuencia cardíaca (en %)."""
    zone1_percent: float = 0.0   # Recuperación (< 60% FCmax)
    zone2_percent: float = 0.0   # Base aeróbica (60-70%)
    zone3_percent: float = 0.0   # Aeróbico (70-80%)
    zone4_percent: float = 0.0   # Umbral (80-90%)
    zone5_percent: float = 0.0   # Anaeróbico (> 90%)

    def tiene_datos(self) -> bool:
        total = (self.zone1_percent + self.zone2_percent + self.zone3_percent
                 + self.zone4_percent + self.zone5_percent)
        return total > 0


@dataclass
class ActivityData:
    """Datos normalizados de una actividad de entrenamiento."""
    activity_id: str
    activity_type: str             # "running", "cycling", "trail_running", etc.
    activity_name: str
    start_time: datetime
    duration_seconds: int
    duration_str: str              # "1:23:45"
    distance_km: float
    avg_pace_str: str              # "5:23/km"
    best_pace_str: str             # "4:45/km"
    avg_heart_rate: Optional[int]
    max_heart_rate: Optional[int]
    hr_zones: HeartRateZones
    avg_cadence: Optional[int]     # pasos por minuto
    elevation_gain_m: Optional[float]
    elevation_loss_m: Optional[float]
    calories: Optional[int]
    vo2max: Optional[float]
    training_load: Optional[float]
    aerobic_training_effect: Optional[float]    # 0.0–5.0
    anaerobic_training_effect: Optional[float]  # 0.0–5.0
    avg_speed_kmh: Optional[float]


class DataExtractor:
    """Convierte un dict crudo de la API de Garmin en un ActivityData."""

    def extract(self, raw: dict, hr_zones_raw: Optional[dict] = None) -> ActivityData:
        """
        Extrae y normaliza los campos de una actividad.
        hr_zones_raw es la respuesta de get_activity_hr_in_timezones (opcional).
        """
        try:
            activity_id = str(raw.get("activityId", ""))
            activity_type = self._extract_activity_type(raw)
            activity_name = raw.get("activityName", f"Entrenamiento {activity_id}")

            start_time_str = raw.get("startTimeLocal") or raw.get("startTimeGMT", "")
            start_time = self._parse_datetime(start_time_str)

            duration_seconds = int(raw.get("duration", 0) or raw.get("elapsedDuration", 0) or 0)
            duration_str = segundos_a_hms(duration_seconds)

            distance_m = raw.get("distance", 0) or 0
            distance_km = metros_a_km(float(distance_m))

            avg_speed = raw.get("averageSpeed") or 0
            best_speed = raw.get("maxSpeed") or 0
            avg_pace_str = ms_a_ritmo_str(float(avg_speed))
            best_pace_str = ms_a_ritmo_str(float(best_speed))

            avg_hr = self._safe_int(raw.get("averageHR"))
            max_hr = self._safe_int(raw.get("maxHR"))

            cadence = self._safe_int(
                raw.get("averageRunningCadenceInStepsPerMinute")
                or raw.get("averageBikingCadenceInRevPerMinute")
                or raw.get("averageSwimCadenceInStrokesPerMinute")
            )

            elevation_gain = self._safe_float(raw.get("elevationGain"))
            elevation_loss = self._safe_float(raw.get("elevationLoss"))
            calories = self._safe_int(raw.get("calories"))
            vo2max = self._safe_float(raw.get("vO2MaxValue"))
            training_load = self._safe_float(raw.get("activityTrainingLoad"))
            aerobic_effect = self._safe_float(raw.get("aerobicTrainingEffect"))
            anaerobic_effect = self._safe_float(raw.get("anaerobicTrainingEffect"))

            avg_speed_kmh = round(float(avg_speed) * 3.6, 2) if avg_speed else None

            hr_zones = self._extract_hr_zones(hr_zones_raw)

            logger.debug(
                f"Actividad extraída: {activity_id} | {activity_type} | "
                f"{distance_km}km | {avg_pace_str}"
            )

            return ActivityData(
                activity_id=activity_id,
                activity_type=activity_type,
                activity_name=activity_name,
                start_time=start_time,
                duration_seconds=duration_seconds,
                duration_str=duration_str,
                distance_km=distance_km,
                avg_pace_str=avg_pace_str,
                best_pace_str=best_pace_str,
                avg_heart_rate=avg_hr,
                max_heart_rate=max_hr,
                hr_zones=hr_zones,
                avg_cadence=cadence,
                elevation_gain_m=elevation_gain,
                elevation_loss_m=elevation_loss,
                calories=calories,
                vo2max=vo2max,
                training_load=training_load,
                aerobic_training_effect=aerobic_effect,
                anaerobic_training_effect=anaerobic_effect,
                avg_speed_kmh=avg_speed_kmh,
            )

        except Exception as e:
            logger.error(f"Error extrayendo datos de actividad {raw.get('activityId')}: {e}")
            raise

    def _extract_activity_type(self, raw: dict) -> str:
        """Extrae el tipo de actividad en minúsculas."""
        type_data = raw.get("activityType", {})
        if isinstance(type_data, dict):
            return type_data.get("typeKey", "unknown").lower()
        return str(type_data).lower() if type_data else "unknown"

    def _parse_datetime(self, dt_str: str) -> datetime:
        """Parsea una cadena de fecha/hora de Garmin."""
        if not dt_str:
            return datetime.now()
        formats = [
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%dT%H:%M:%S.%f",
            "%Y-%m-%dT%H:%M:%S",
        ]
        for fmt in formats:
            try:
                return datetime.strptime(dt_str, fmt)
            except ValueError:
                continue
        logger.warning(f"No se pudo parsear la fecha: {dt_str}, usando ahora")
        return datetime.now()

    def _extract_hr_zones(self, hr_zones_raw: Optional[dict]) -> HeartRateZones:
        """
        Extrae zonas de FC desde la respuesta de get_activity_hr_in_timezones.
        La API devuelve una lista de zonas con el tiempo en cada una (en segundos).
        """
        if not hr_zones_raw:
            return HeartRateZones()

        try:
            zones_list = None
            if isinstance(hr_zones_raw, list):
                zones_list = hr_zones_raw
            elif isinstance(hr_zones_raw, dict):
                zones_list = hr_zones_raw.get("heartRateZones") or hr_zones_raw.get("zones")

            if not zones_list:
                return HeartRateZones()

            total_seconds = sum(z.get("secsInZone", 0) for z in zones_list)
            if total_seconds == 0:
                return HeartRateZones()

            def zone_pct(idx: int) -> float:
                if idx < len(zones_list):
                    return round(zones_list[idx].get("secsInZone", 0) / total_seconds * 100, 1)
                return 0.0

            return HeartRateZones(
                zone1_percent=zone_pct(0),
                zone2_percent=zone_pct(1),
                zone3_percent=zone_pct(2),
                zone4_percent=zone_pct(3),
                zone5_percent=zone_pct(4),
            )
        except Exception as e:
            logger.debug(f"Error extrayendo zonas FC: {e}")
            return HeartRateZones()

    @staticmethod
    def _safe_int(value) -> Optional[int]:
        try:
            return int(value) if value is not None else None
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _safe_float(value) -> Optional[float]:
        try:
            return float(value) if value is not None else None
        except (ValueError, TypeError):
            return None
