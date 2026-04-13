"""
Funciones de conversión y formateo de unidades para datos de Garmin.
Garmin devuelve: distancia en metros, velocidad en m/s, tiempo en segundos.
"""
from datetime import datetime


DIAS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES_ES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"
]


def metros_a_km(metros: float) -> float:
    """Convierte metros a kilómetros redondeando a 2 decimales."""
    if not metros:
        return 0.0
    return round(metros / 1000, 2)


def ms_a_ritmo_str(velocidad_ms: float) -> str:
    """
    Convierte velocidad en m/s a ritmo en formato 'M:SS/km'.
    Retorna 'N/D' si la velocidad es 0 o None.
    """
    if not velocidad_ms or velocidad_ms <= 0:
        return "N/D"
    segs_por_km = 1000 / velocidad_ms
    minutos = int(segs_por_km // 60)
    segundos = int(segs_por_km % 60)
    return f"{minutos}:{segundos:02d}/km"


def segundos_a_hms(segundos: int) -> str:
    """
    Convierte segundos totales a formato legible.
    - < 1 hora: 'MM:SS'
    - >= 1 hora: 'H:MM:SS'
    """
    if not segundos:
        return "0:00"
    h = int(segundos // 3600)
    m = int((segundos % 3600) // 60)
    s = int(segundos % 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def fecha_espanol(dt: datetime) -> str:
    """
    Retorna fecha en formato español extendido.
    Ejemplo: 'lunes 13 de abril de 2026 a las 07:30'
    """
    return (
        f"{DIAS_ES[dt.weekday()]} {dt.day} de "
        f"{MESES_ES[dt.month - 1]} de {dt.year} "
        f"a las {dt.strftime('%H:%M')}"
    )


def dia_semana_espanol(dt: datetime) -> str:
    """Retorna solo el día de la semana en español. Ejemplo: 'lunes'"""
    return DIAS_ES[dt.weekday()]
