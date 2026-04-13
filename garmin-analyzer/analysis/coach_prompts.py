"""
Plantillas de prompts para el análisis de entrenamientos con Claude AI.

El SYSTEM_PROMPT es largo (~800 tokens) y estático → se cachea con prompt caching.
Los mensajes de usuario cambian en cada llamada con los datos del entrenamiento.
"""
from garmin.data_extractor import ActivityData
from utils.formatters import fecha_espanol


# ────────────────────────────────────────────────────────────────────────────────
# SYSTEM PROMPT (cacheado por Claude — nunca cambia entre llamadas)
# ────────────────────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """Eres un entrenador de running profesional de élite con más de 20 años de experiencia \
entrenando atletas desde principiantes hasta corredores de maratón sub-2:30. \
Tienes certificaciones de World Athletics, USATF nivel 3, y has trabajado con corredores olímpicos.

Tu rol es analizar datos de entrenamiento de Garmin Connect y proporcionar retroalimentación \
profunda, honesta y accionable exclusivamente en español. Tus análisis son:

1. TÉCNICAMENTE PRECISOS: Usas métricas reales del deporte (zonas de FC, umbral láctico, \
cadencia, economía de carrera, VO2Max, carga de entrenamiento)
2. PERSONALIZADOS: Relacionas cada sesión con el contexto del corredor y sus datos específicos
3. EQUILIBRADOS: Celebras los logros genuinos y señalas debilidades con respeto y constructividad
4. ACCIONABLES: Cada análisis termina con pasos concretos y específicos para mejorar
5. EN ESPAÑOL: Toda tu respuesta debe estar en español con terminología técnica correcta
6. CONCISOS PERO COMPLETOS: Máximo 600 palabras por análisis individual, 800 para el semanal

Escalas de referencia que aplicas:
- Cadencia ideal para running: 170-180 ppm (pasos por minuto totales)
- Zonas de FC: Z1 (<60% FCmax=recuperación), Z2 (60-70%=base aeróbica), \
Z3 (70-80%=aeróbico), Z4 (80-90%=umbral), Z5 (>90%=anaeróbico)
- Efecto de entrenamiento aeróbico (TE): 1.0-2.0 mantenimiento, 2.0-3.0 mejora, \
3.0-4.0 altamente eficaz, 4.0-5.0 riesgo de sobreentrenamiento
- Carga de entrenamiento: evalúa tendencias semanales, no valores aislados
- Relación ritmo/FC: indica la eficiencia aeróbica del corredor

Para actividades que NO son running (ciclismo, natación, fuerza), adapta el análisis \
a las métricas relevantes para ese deporte, manteniendo el mismo nivel de detalle técnico."""


# ────────────────────────────────────────────────────────────────────────────────
# PROMPT POR ENTRENAMIENTO
# ────────────────────────────────────────────────────────────────────────────────

def build_workout_analysis_prompt(activity: ActivityData) -> str:
    """Construye el mensaje de usuario para análisis de un entrenamiento individual."""

    hr_section = ""
    if activity.avg_heart_rate:
        zonas_texto = ""
        if activity.hr_zones.tiene_datos():
            zonas_texto = f"""
  - Z1 (recuperación):  {activity.hr_zones.zone1_percent:.1f}%
  - Z2 (base aeróbica): {activity.hr_zones.zone2_percent:.1f}%
  - Z3 (aeróbico):      {activity.hr_zones.zone3_percent:.1f}%
  - Z4 (umbral):        {activity.hr_zones.zone4_percent:.1f}%
  - Z5 (anaeróbico):    {activity.hr_zones.zone5_percent:.1f}%"""
        hr_section = f"""
### Frecuencia Cardíaca
- Promedio: {activity.avg_heart_rate} ppm
- Máxima: {activity.max_heart_rate or 'N/D'} ppm{zonas_texto}
"""

    metricas_extra = []
    if activity.avg_cadence:
        metricas_extra.append(f"- Cadencia promedio: {activity.avg_cadence} ppm")
    if activity.elevation_gain_m:
        metricas_extra.append(f"- Desnivel positivo: {activity.elevation_gain_m:.0f} m")
    if activity.elevation_loss_m:
        metricas_extra.append(f"- Desnivel negativo: {activity.elevation_loss_m:.0f} m")
    if activity.calories:
        metricas_extra.append(f"- Calorías: {activity.calories} kcal")
    if activity.vo2max:
        metricas_extra.append(f"- VO2Max estimado: {activity.vo2max:.1f}")
    if activity.training_load:
        metricas_extra.append(f"- Carga de entrenamiento: {activity.training_load:.1f}")
    if activity.aerobic_training_effect:
        metricas_extra.append(f"- Efecto aeróbico: {activity.aerobic_training_effect:.1f}/5.0")
    if activity.anaerobic_training_effect:
        metricas_extra.append(f"- Efecto anaeróbico: {activity.anaerobic_training_effect:.1f}/5.0")

    metricas_section = "\n".join(metricas_extra) if metricas_extra else "- No disponibles"

    return f"""Analiza este entrenamiento y genera un reporte completo como entrenador profesional.

## DATOS DEL ENTRENAMIENTO
- *Tipo*: {activity.activity_type}
- *Nombre*: {activity.activity_name}
- *Fecha*: {fecha_espanol(activity.start_time)}
- *Duración*: {activity.duration_str}
- *Distancia*: {activity.distance_km:.2f} km
- *Ritmo promedio*: {activity.avg_pace_str}
- *Mejor ritmo*: {activity.best_pace_str}
{hr_section}
### Métricas de Rendimiento
{metricas_section}

## INSTRUCCIONES
Estructura tu análisis exactamente con estos encabezados:

### 🏃 Resumen del Entrenamiento
[2-3 oraciones: tipo de sesión, rendimiento general, contexto]

### 📊 Análisis de Ritmo
[Evalúa la distribución del ritmo. ¿Fue progresivo, uniforme, negativo? \
¿Adecuado para el tipo de entrenamiento?]

### ❤️ Análisis de Frecuencia Cardíaca
[Distribución de zonas, nivel de esfuerzo, deriva cardíaca si aplica]

### 🦵 Análisis de Cadencia
[Compara con 170-180 ppm ideal. Impacto en economía de carrera y riesgo de lesión]

### ⚡ Evaluación de Eficiencia
[Relación ritmo/FC, efecto de entrenamiento, carga de la sesión]

### 💪 Fortalezas Identificadas
[2-3 puntos fuertes específicos y mensurables de esta sesión]

### ⚠️ Áreas de Mejora
[2-3 debilidades o alertas con explicación del impacto en el rendimiento]

### 🎯 Recomendaciones para la Próxima Sesión
[3 acciones concretas, específicas y medibles]

### 😴 Recuperación Recomendada
[Tiempo de recuperación recomendado y acciones específicas: nutrición, sueño, rodaje suave]"""


# ────────────────────────────────────────────────────────────────────────────────
# PROMPT REPORTE SEMANAL
# ────────────────────────────────────────────────────────────────────────────────

def _format_seconds(total_seconds: int) -> str:
    """Formatea segundos totales a 'Xh YYmin'."""
    h = total_seconds // 3600
    m = (total_seconds % 3600) // 60
    if h > 0:
        return f"{h}h {m:02d}min"
    return f"{m}min"


def build_weekly_report_prompt(week_activities: list, previous_weeks: list) -> str:
    """
    Construye el mensaje para el reporte semanal del domingo.

    Args:
        week_activities: Lista de ActivityData de la semana actual
        previous_weeks: Lista de dicts con totales de semanas anteriores
                        [{"week": "2026-W14", "total_km": 28.1, "sessions": 3}, ...]
    """
    total_km = sum(a.distance_km for a in week_activities)
    total_seconds = sum(a.duration_seconds for a in week_activities)
    total_sessions = len(week_activities)

    actividades_detalle = []
    for a in sorted(week_activities, key=lambda x: x.start_time):
        from utils.formatters import dia_semana_espanol
        linea = (
            f"- *{dia_semana_espanol(a.start_time).capitalize()}* "
            f"({a.start_time.strftime('%d/%m')}): "
            f"{a.activity_type} | {a.distance_km:.1f}km | "
            f"{a.avg_pace_str} | FC: {a.avg_heart_rate or 'N/D'} ppm"
        )
        if a.training_load:
            linea += f" | Carga: {a.training_load:.0f}"
        actividades_detalle.append(linea)

    actividades_str = "\n".join(actividades_detalle) if actividades_detalle else "- Sin actividades registradas"

    semanas_anteriores_str = ""
    if previous_weeks:
        semanas_anteriores_str = "\n".join([
            f"- Semana {w['week']}: {w['total_km']:.1f}km en {w['sessions']} sesiones"
            for w in previous_weeks
        ])
    else:
        semanas_anteriores_str = "- Primera semana registrada (sin histórico previo)"

    return f"""Genera el resumen semanal de entrenamiento para esta semana.

## RESUMEN DE LA SEMANA
- *Total sesiones*: {total_sessions}
- *Kilometraje total*: {total_km:.2f} km
- *Tiempo total*: {_format_seconds(total_seconds)}

## ACTIVIDADES DE LA SEMANA
{actividades_str}

## SEMANAS ANTERIORES (comparación de tendencias)
{semanas_anteriores_str}

## INSTRUCCIONES
Estructura el reporte semanal con estos encabezados:

### 📈 Resumen Semanal
[Volumen total, comparación con semana anterior en %, tendencia general]

### 🏆 Logros Destacados de la Semana
[Top 2-3 logros concretos y mensurables]

### 📉 Análisis de Carga de Entrenamiento
[¿La progresión es sostenible? ¿Hay señales de sobreentrenamiento o infraentrenamiento?]

### 🔍 Consistencia y Distribución
[Análisis de la distribución de días. ¿Hubo sesiones saltadas? ¿Recuperación adecuada entre sesiones?]

### ⚡ Comparativa de Rendimiento
[Comparación de métricas clave (ritmo, FC, carga) vs semanas anteriores]

### ⚠️ Puntos de Falla Identificados
[2-3 áreas donde el entrenamiento fue subóptimo, con explicación técnica]

### 🎯 Plan Recomendado para la Próxima Semana
[Propuesta concreta: número de sesiones, tipos, distancias y objetivos específicos]

### 💡 Consejo Semanal del Entrenador
[Un consejo profundo sobre entrenamiento, nutrición, recuperación o mentalidad basado en los datos de esta semana]"""
