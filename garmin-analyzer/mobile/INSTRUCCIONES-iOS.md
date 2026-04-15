# Integración con Apple Health en iPhone

El bot recibe datos de tus entrenamientos de Apple Watch / Apple Fitness
directamente en Telegram gracias a un **Atajo de iOS** (Shortcuts).

## Cómo funciona

```
Apple Watch termina entrenamiento
        ↓
iPhone detecta fin del entrenamiento (Automatización)
        ↓
Atajo lee los datos desde la app Salud
        ↓
Atajo envía los datos al bot de Telegram
        ↓
Bot analiza con IA y te responde con el reporte
```

---

## Paso 1 — Crear el Atajo en tu iPhone

Abre la app **Atajos** (viene preinstalada en iOS).

### 1.1 Crear el Atajo base

1. Toca **+** (esquina superior derecha)
2. Nómbralo: `Garmin Analyzer - Apple Health`
3. Agrega las siguientes acciones en este orden:

---

#### Acción 1: Buscar Entrenamientos
> **Acción**: *Buscar entrenamientos*
- Ordenar por: **Fecha de inicio**
- Orden: **Más reciente primero**
- Límite: **1**

📌 *Guarda el resultado en una variable llamada* `Entrenamiento`

---

#### Acción 2: Obtener detalles del entrenamiento
> **Acción**: *Obtener detalles de Entrenamiento*

Necesitas obtener los siguientes campos (una acción por campo o usando un Diccionario):
- **Tipo de actividad** → variable `TipoActividad`
- **Fecha de inicio** → variable `FechaInicio`  
- **Fecha de fin** → variable `FechaFin`
- **Duración** (en minutos) → variable `Duracion`
- **Distancia** (en km) → variable `Distancia`
- **Calorías activas** → variable `Calorias`

---

#### Acción 3: Buscar muestras de Frecuencia Cardíaca
> **Acción**: *Buscar muestras de salud*
- Tipo: **Frecuencia cardíaca**
- Filtro fecha ≥ `FechaInicio`
- Filtro fecha ≤ `FechaFin`
- Ordenar por: **Fecha de inicio**
- Límite: **300**

📌 *Guarda en variable* `MuestrasFC`

---

#### Acción 4: Calcular promedio de FC
> **Acción**: *Calcular estadísticas*
- Entrada: `MuestrasFC` → campo **Valor**
- Estadística: **Promedio**

📌 *Guarda en variable* `FCPromedio`

#### Acción 5: Calcular máximo de FC
> **Acción**: *Calcular estadísticas*
- Entrada: `MuestrasFC` → campo **Valor**  
- Estadística: **Máximo**

📌 *Guarda en variable* `FCMaxima`

---

#### Acción 6: Formatear la fecha de inicio como texto
> **Acción**: *Formatear fecha*
- Fecha: `FechaInicio`
- Formato: **Personalizado**
- Formato personalizado: `yyyy-MM-dd HH:mm:ss`

📌 *Guarda en variable* `FechaTexto`

---

#### Acción 7: Crear el diccionario JSON
> **Acción**: *Diccionario*

Crea un diccionario con estas claves y valores:

| Clave | Valor |
|-------|-------|
| `source` | `apple_health` (texto fijo) |
| `type` | `TipoActividad` |
| `start` | `FechaTexto` |
| `duration_min` | `Duracion` |
| `distance_km` | `Distancia` |
| `calories` | `Calorias` |
| `avg_hr` | `FCPromedio` |
| `max_hr` | `FCMaxima` |

📌 *Guarda en variable* `DatosJSON`

---

#### Acción 8: Convertir diccionario a texto JSON
> **Acción**: *Obtener texto de* `DatosJSON`

📌 *Guarda en variable* `TextoJSON`

---

#### Acción 9: Crear el mensaje para Telegram
> **Acción**: *Combinar texto*
- Texto 1: `🍎ENTRENAMIENTO_APPLE:`  (sin espacio al final)
- Texto 2: `TextoJSON`
- Separador: Sin separador

📌 *Guarda en variable* `MensajeTelegram`

---

#### Acción 10: Enviar a Telegram
> **Acción**: *Obtener contenido de URL*

Configura así:
- **URL**: `https://api.telegram.org/bot<TU_TOKEN>/sendMessage`
  - Reemplaza `<TU_TOKEN>` por tu token del bot (el que pusiste en .env)
- **Método**: `POST`
- **Cuerpo de la solicitud**: `JSON`
- **Campos JSON**:
  - `chat_id` → `<TU_CHAT_ID>` (el número de tu chat_id)
  - `text` → `MensajeTelegram`

> ⚠️ Ejemplo de URL completa:
> `https://api.telegram.org/bot123456:ABC-DEF.../sendMessage`

---

### 1.2 Guardar el Atajo
Toca **Listo** para guardar.

---

## Paso 2 — Crear la Automatización (se dispara sola)

Para que se ejecute automáticamente al terminar cada entrenamiento:

1. En la app Atajos, ve a la pestaña **Automatización**
2. Toca **+** → **Nueva automatización personal**
3. Busca y selecciona: **Entrenamiento de Apple Watch**
4. Elige: **Termina** (o "Inicia o termina")
5. Tipo de entrenamiento: **Cualquier entrenamiento** (o elige solo "Correr")
6. Toca **Siguiente**
7. Agrega la acción: **Ejecutar atajo** → selecciona `Garmin Analyzer - Apple Health`
8. **Desactiva** "Preguntar antes de ejecutar" (para que sea automático)
9. Toca **Listo**

---

## Paso 3 — Probar manualmente

Para probar sin hacer un entrenamiento real:
1. Ve a la app **Atajos**
2. Busca `Garmin Analyzer - Apple Health`
3. Tócalo para ejecutarlo manualmente
4. En segundos deberías recibir el análisis en Telegram

---

## Importar historial completo de Apple Health

Si quieres analizar todos tus entrenamientos históricos:

### Exportar desde el iPhone
1. Abre la app **Salud**
2. Toca tu foto de perfil (esquina superior derecha)
3. Desplázate hasta abajo → **Exportar todos los datos de salud**
4. Toca **Exportar** y espera (puede tardar varios minutos)
5. Guarda o comparte el ZIP resultante (`export_YYYY-MM-DD.zip`)

### Importar en el sistema
Copia el ZIP a la carpeta del proyecto y ejecuta:
```bash
python main.py --import-apple-health export.zip
```

El sistema analizará hasta 50 entrenamientos y te enviará cada análisis por Telegram.

---

## Datos que el Atajo envía

| Campo | Descripción |
|-------|-------------|
| `type` | Tipo de entrenamiento (Running, Cycling, etc.) |
| `start` | Fecha y hora de inicio |
| `duration_min` | Duración en minutos |
| `distance_km` | Distancia en kilómetros |
| `calories` | Calorías activas quemadas |
| `avg_hr` | Frecuencia cardíaca promedio |
| `max_hr` | Frecuencia cardíaca máxima |

---

## Solución de problemas

**El atajo no encuentra entrenamientos**
- Verifica que la app Salud tenga permisos para la app de Atajos
- Ve a: Ajustes → Privacidad → Salud → Atajos → activar todos los permisos

**Error al enviar a Telegram**
- Verifica el token del bot (cópialo exactamente desde @BotFather)
- Verifica el chat_id (puedes buscarlo en `https://api.telegram.org/bot<TOKEN>/getUpdates`)

**La automatización pide confirmación**
- En la automatización, asegúrate de desactivar "Preguntar antes de ejecutar"

**No recibo datos de FC**
- El Apple Watch debe estar puesto durante el entrenamiento
- Los datos de FC pueden tardar unos minutos en sincronizarse con el iPhone
