"""
Gestión del estado persistente de la aplicación.
Registra qué actividades ya fueron procesadas y almacena el caché semanal.

Estructura del archivo state.json:
{
  "schema_version": 1,
  "processed_activities": {
    "12345678": {
      "processed_at": "2026-04-13T10:30:00",
      "activity_type": "running",
      "date": "2026-04-13",
      "distance_km": 10.23,
      "duration_seconds": 3723,
      "avg_pace_str": "6:04/km",
      "avg_heart_rate": 142,
      "training_load": 87.5,
      "iso_week": "2026-W15",
      "analysis_sent": true
    }
  },
  "weekly_cache": {
    "2026-W15": {
      "activities": ["12345678"],
      "total_km": 32.5,
      "total_sessions": 4,
      "report_sent": false
    }
  }
}
"""
import json
import os
import threading
from datetime import datetime, date
from pathlib import Path
from typing import Optional

from utils.logger import setup_logger

logger = setup_logger("state_manager")

SCHEMA_VERSION = 1


class StateManager:
    def __init__(self, state_file_path: Path):
        self.state_file = state_file_path
        self._lock = threading.Lock()
        self._ensure_file_exists()

    def _ensure_file_exists(self) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        if not self.state_file.exists():
            self._write_state({
                "schema_version": SCHEMA_VERSION,
                "processed_activities": {},
                "weekly_cache": {}
            })
            logger.info(f"Archivo de estado creado en {self.state_file}")

    def _read_state(self) -> dict:
        try:
            with open(self.state_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, FileNotFoundError) as e:
            logger.warning(f"Error leyendo estado, reinicializando: {e}")
            return {
                "schema_version": SCHEMA_VERSION,
                "processed_activities": {},
                "weekly_cache": {}
            }

    def _write_state(self, state: dict) -> None:
        """Escritura atómica: escribe a .tmp y luego renombra."""
        tmp_file = self.state_file.with_suffix(".tmp")
        try:
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2, ensure_ascii=False)
            os.replace(tmp_file, self.state_file)
        except Exception as e:
            logger.error(f"Error escribiendo estado: {e}")
            if tmp_file.exists():
                tmp_file.unlink()
            raise

    def is_processed(self, activity_id: str) -> bool:
        """Retorna True si la actividad ya fue procesada."""
        with self._lock:
            state = self._read_state()
            return str(activity_id) in state["processed_activities"]

    def mark_processed(self, activity_id: str, activity_data) -> None:
        """
        Marca una actividad como procesada y guarda sus metadatos.
        activity_data es una instancia de ActivityData.
        """
        with self._lock:
            state = self._read_state()
            iso_week = activity_data.start_time.strftime("%G-W%V")
            state["processed_activities"][str(activity_id)] = {
                "processed_at": datetime.now().isoformat(),
                "activity_type": activity_data.activity_type,
                "activity_name": activity_data.activity_name,
                "date": activity_data.start_time.strftime("%Y-%m-%d"),
                "distance_km": activity_data.distance_km,
                "duration_seconds": activity_data.duration_seconds,
                "avg_pace_str": activity_data.avg_pace_str,
                "avg_heart_rate": activity_data.avg_heart_rate,
                "training_load": activity_data.training_load,
                "iso_week": iso_week,
                "analysis_sent": True,
            }
            self._write_state(state)
            logger.debug(f"Actividad {activity_id} marcada como procesada")

    def store_activity_for_week(self, activity_data) -> None:
        """
        Agrega la actividad al caché semanal para el reporte del domingo.
        activity_data es una instancia de ActivityData.
        """
        with self._lock:
            state = self._read_state()
            iso_week = activity_data.start_time.strftime("%G-W%V")

            if iso_week not in state["weekly_cache"]:
                state["weekly_cache"][iso_week] = {
                    "activities": [],
                    "total_km": 0.0,
                    "total_sessions": 0,
                    "report_sent": False,
                }

            week = state["weekly_cache"][iso_week]
            activity_id = str(activity_data.activity_id)

            if activity_id not in week["activities"]:
                week["activities"].append(activity_id)
                week["total_km"] = round(week["total_km"] + activity_data.distance_km, 2)
                week["total_sessions"] += 1

            self._write_state(state)

    def get_weekly_activities(self, iso_week: str) -> list:
        """
        Retorna la lista de IDs de actividades procesadas en la semana dada.
        """
        with self._lock:
            state = self._read_state()
            week_data = state["weekly_cache"].get(iso_week, {})
            return week_data.get("activities", [])

    def get_processed_activity(self, activity_id: str) -> Optional[dict]:
        """Retorna los metadatos de una actividad procesada, o None si no existe."""
        with self._lock:
            state = self._read_state()
            return state["processed_activities"].get(str(activity_id))

    def get_last_n_weeks_totals(self, n: int) -> list:
        """
        Retorna los totales de las últimas n semanas como lista de dicts.
        Útil para comparación de tendencias en el reporte semanal.
        """
        with self._lock:
            state = self._read_state()
            current_week = date.today().strftime("%G-W%V")
            weeks = sorted(
                [w for w in state["weekly_cache"].keys() if w != current_week],
                reverse=True
            )[:n]

            result = []
            for week in sorted(weeks):
                data = state["weekly_cache"][week]
                result.append({
                    "week": week,
                    "total_km": data.get("total_km", 0.0),
                    "sessions": data.get("total_sessions", 0),
                })
            return result

    def is_weekly_report_sent(self, iso_week: str) -> bool:
        """Retorna True si el reporte semanal ya fue enviado para esa semana."""
        with self._lock:
            state = self._read_state()
            return state["weekly_cache"].get(iso_week, {}).get("report_sent", False)

    def mark_weekly_report_sent(self, iso_week: str) -> None:
        """Marca el reporte semanal como enviado."""
        with self._lock:
            state = self._read_state()
            if iso_week in state["weekly_cache"]:
                state["weekly_cache"][iso_week]["report_sent"] = True
                self._write_state(state)
                logger.info(f"Reporte semanal {iso_week} marcado como enviado")
