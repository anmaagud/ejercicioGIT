"""
Parser del archivo export.xml de Apple Health.

El usuario puede exportar todos sus datos desde la app Salud del iPhone:
  Salud → Perfil (esquina superior derecha) → Exportar todos los datos de salud

Genera un archivo ZIP que contiene export.xml con todos los entrenamientos,
frecuencia cardíaca, y demás datos de salud.

Uso:
  from apple_health.xml_parser import AppleHealthXMLParser
  parser = AppleHealthXMLParser("export.xml")  # o "export.zip"
  actividades = parser.get_activities(since_date=date(2026, 1, 1))
"""
import zipfile
from datetime import datetime, date
from pathlib import Path
from typing import Optional
from xml.etree import ElementTree as ET

from apple_health.data_extractor import _dict_to_activity, TIPO_ACTIVIDAD
from garmin.data_extractor import ActivityData
from utils.logger import setup_logger

logger = setup_logger("apple_xml_parser")

# Tipos de actividad a incluir en el análisis (excluye "Stand", pasos, etc.)
WORKOUT_TYPES_DEPORTIVOS = {
    "HKWorkoutActivityTypeRunning",
    "HKWorkoutActivityTypeCycling",
    "HKWorkoutActivityTypeSwimming",
    "HKWorkoutActivityTypeWalking",
    "HKWorkoutActivityTypeHiking",
    "HKWorkoutActivityTypeTraditionalStrengthTraining",
    "HKWorkoutActivityTypeFunctionalStrengthTraining",
    "HKWorkoutActivityTypeYoga",
    "HKWorkoutActivityTypeElliptical",
    "HKWorkoutActivityTypeRowing",
    "HKWorkoutActivityTypeCrossTraining",
    "HKWorkoutActivityTypeHighIntensityIntervalTraining",
    "HKWorkoutActivityTypePilates",
}


class AppleHealthXMLParser:
    def __init__(self, path: str):
        """
        path puede ser:
        - Ruta al archivo export.xml directamente
        - Ruta al archivo export.zip (se extrae automáticamente)
        """
        self.path = Path(path)
        self._tree = None
        self._hr_records: Optional[list] = None  # Caché de registros de FC

    def _load_tree(self) -> ET.Element:
        if self._tree is not None:
            return self._tree

        if self.path.suffix.lower() == ".zip":
            logger.info(f"Extrayendo export.xml de {self.path}...")
            with zipfile.ZipFile(self.path, "r") as zf:
                xml_files = [f for f in zf.namelist() if f.endswith("export.xml")]
                if not xml_files:
                    raise FileNotFoundError("No se encontró export.xml dentro del ZIP")
                with zf.open(xml_files[0]) as f:
                    self._tree = ET.parse(f).getroot()
        else:
            logger.info(f"Cargando {self.path}...")
            self._tree = ET.parse(str(self.path)).getroot()

        logger.info("Archivo de Apple Health cargado correctamente")
        return self._tree

    def get_activities(
        self,
        since_date: Optional[date] = None,
        only_types: Optional[set] = None,
        limit: Optional[int] = None,
    ) -> list:
        """
        Extrae y retorna lista de ActivityData desde el XML.

        Args:
            since_date: Solo actividades a partir de esta fecha
            only_types: Filtrar por tipos específicos (HK codes). None = todos los deportivos
            limit: Máximo de actividades a retornar (None = todas)
        """
        root = self._load_tree()
        tipos_validos = only_types or WORKOUT_TYPES_DEPORTIVOS

        # Pre-cargar registros de FC para búsqueda eficiente
        self._load_hr_records(root)

        actividades = []
        for workout_el in root.findall("Workout"):
            tipo = workout_el.get("workoutActivityType", "")
            if tipo not in tipos_validos:
                continue

            start_str = workout_el.get("startDate", "")
            start_dt = self._parse_xml_date(start_str)

            if since_date and start_dt.date() < since_date:
                continue

            try:
                activity = self._parse_workout_element(workout_el, start_dt)
                actividades.append(activity)
            except Exception as e:
                logger.warning(f"Error parseando workout {start_str}: {e}")
                continue

        # Ordenar por fecha, más reciente primero
        actividades.sort(key=lambda a: a.start_time, reverse=True)

        if limit:
            actividades = actividades[:limit]

        logger.info(
            f"Extraídas {len(actividades)} actividades de Apple Health"
            + (f" desde {since_date}" if since_date else "")
        )
        return actividades

    def _parse_workout_element(self, el: ET.Element, start_dt: datetime) -> ActivityData:
        """Convierte un elemento <Workout> del XML a ActivityData."""
        tipo_hk = el.get("workoutActivityType", "")
        duration_min = float(el.get("duration", 0) or 0)
        end_str = el.get("endDate", "")
        end_dt = self._parse_xml_date(end_str) if end_str else start_dt

        # Distancia
        distance_km = 0.0
        dist_val = el.get("totalDistance")
        dist_unit = el.get("totalDistanceUnit", "km").lower()
        if dist_val:
            dist_f = float(dist_val)
            if "mile" in dist_unit or dist_unit == "mi":
                distance_km = round(dist_f * 1.60934, 2)
            elif "meter" in dist_unit:
                distance_km = round(dist_f / 1000, 2)
            else:
                distance_km = round(dist_f, 2)

        # Calorías
        calories = None
        cal_val = el.get("totalEnergyBurned")
        if cal_val:
            calories = int(float(cal_val))

        # FC desde WorkoutStatistics (disponible en Apple Watch exports)
        avg_hr, max_hr = self._get_hr_from_statistics(el)

        # Si no hay HR en statistics, buscar en los Records generales
        if avg_hr is None:
            avg_hr, max_hr = self._get_hr_from_records(start_dt, end_dt)

        data = {
            "type": tipo_hk,
            "start": start_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "duration_min": duration_min,
            "distance_km": distance_km,
            "calories": calories,
            "avg_hr": avg_hr,
            "max_hr": max_hr,
        }

        return _dict_to_activity(data)

    def _get_hr_from_statistics(self, workout_el: ET.Element):
        """Extrae FC de los sub-elementos WorkoutStatistics."""
        avg_hr = max_hr = None
        for stats in workout_el.findall("WorkoutStatistics"):
            if stats.get("type") == "HKQuantityTypeIdentifierHeartRate":
                avg_str = stats.get("average")
                max_str = stats.get("maximum")
                if avg_str:
                    try:
                        avg_hr = int(float(avg_str))
                    except ValueError:
                        pass
                if max_str:
                    try:
                        max_hr = int(float(max_str))
                    except ValueError:
                        pass
                break
        return avg_hr, max_hr

    def _load_hr_records(self, root: ET.Element) -> None:
        """Pre-carga todos los registros de FC en memoria para búsqueda eficiente."""
        if self._hr_records is not None:
            return

        logger.debug("Pre-cargando registros de frecuencia cardíaca...")
        self._hr_records = []
        for record in root.findall("Record[@type='HKQuantityTypeIdentifierHeartRate']"):
            date_str = record.get("startDate", "")
            value_str = record.get("value", "")
            if date_str and value_str:
                try:
                    dt = self._parse_xml_date(date_str)
                    val = int(float(value_str))
                    self._hr_records.append((dt, val))
                except (ValueError, TypeError):
                    pass

        logger.debug(f"FC records cargados: {len(self._hr_records)}")

    def _get_hr_from_records(self, start: datetime, end: datetime):
        """Calcula FC promedio y máxima a partir de Records en la ventana temporal."""
        if not self._hr_records:
            return None, None

        values = [v for dt, v in self._hr_records if start <= dt <= end]
        if not values:
            return None, None

        return int(sum(values) / len(values)), max(values)

    @staticmethod
    def _parse_xml_date(dt_str: str) -> datetime:
        """Parsea formato de fecha del XML de Apple Health: '2026-04-15 07:30:00 -0500'"""
        if not dt_str:
            return datetime.now()
        # Quitar el offset de timezone para parseo simple
        clean = dt_str.strip()
        # Formato: "2026-04-15 07:30:00 +0000" o "2026-04-15 07:30:00"
        # Intentar con timezone primero
        try:
            return datetime.strptime(clean, "%Y-%m-%d %H:%M:%S %z").replace(tzinfo=None)
        except ValueError:
            pass
        try:
            return datetime.strptime(clean[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return datetime.now()
