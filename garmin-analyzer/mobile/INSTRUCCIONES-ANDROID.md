# Correr Garmin Training Analyzer en Android

## Qué necesitas

| App | Dónde descargar | Para qué |
|-----|----------------|----------|
| **Termux** | [F-Droid](https://f-droid.org/packages/com.termux/) | Terminal Linux en Android |
| **Termux:Boot** *(opcional)* | [F-Droid](https://f-droid.org/packages/com.termux.boot/) | Auto-inicio al encender |

> ⚠️ **Importante**: Descarga Termux desde **F-Droid**, NO desde Google Play Store
> (la versión de Play Store está desactualizada y no recibe actualizaciones).

---

## Instalación (una sola vez)

### Paso 1 — Instalar Termux
1. Abre el link de F-Droid desde tu teléfono
2. Descarga e instala el APK de Termux
3. Abre Termux

### Paso 2 — Ejecutar el instalador
Pega este comando en Termux y presiona Enter:

```bash
curl -sL https://raw.githubusercontent.com/anmaagud/ejercicioGIT/claude/garmin-training-analyzer-keJLh/garmin-analyzer/mobile/termux-setup.sh | bash
```

El instalador hará todo automáticamente:
- Instala Python y dependencias
- Descarga el proyecto
- Te guía por la configuración (Garmin, Claude, Telegram)
- Crea los scripts de control

**La instalación tarda ~5 minutos** (principalmente descargando librerías Python).

### Paso 3 — Configurar credenciales
El instalador abrirá el asistente de configuración donde ingresas:
- Email y contraseña de Garmin Connect
- API Key de Anthropic (Claude)
- Token del bot de Telegram + tu Chat ID

---

## Uso diario

### Desde Termux (terminal)
```bash
cd ~/garmin-analyzer

bash iniciar.sh     # ▶️ Iniciar el bot
bash detener.sh     # ⏹️ Detener el bot
bash estado.sh      # 📊 Ver estado y logs
bash reiniciar.sh   # 🔄 Reiniciar
```

### Desde Telegram (¡sin abrir Termux!)
Una vez el bot esté corriendo, contrólalo desde cualquier chat con tu bot:

| Comando | Acción |
|---------|--------|
| `/analizar` | Verifica Garmin ahora mismo |
| `/semana` | Genera el reporte semanal |
| `/estado` | Muestra estadísticas del sistema |
| `/ultima` | Resumen del último entrenamiento |
| `/ayuda` | Lista de todos los comandos |

---

## Inicio automático al encender el teléfono

1. Instala **Termux:Boot** desde F-Droid
2. Ábrelo una vez (para dar permisos)
3. Listo — el bot se iniciará solo cuando enciendas el teléfono

El script de auto-inicio ya está configurado en `~/.termux/boot/garmin-analyzer.sh`

---

## Mantener el bot corriendo en segundo plano

Android puede cerrar procesos en segundo plano para ahorrar batería.
Para evitarlo:

1. **Notificación de Termux activa**: El script `iniciar.sh` usa `termux-wake-lock` para mantener el proceso vivo
2. **Batería sin optimización**: Ve a Ajustes → Aplicaciones → Termux → Batería → Sin restricciones
3. **No cierres Termux con el gesto de barrer**: Mínimiza con el botón de inicio

---

## Solución de problemas

### El bot no inicia
```bash
cd ~/garmin-analyzer
python main.py  # Ver errores directamente
```

### Error de autenticación Garmin
```bash
rm -rf ~/.garminconnect/
python main.py  # Re-autenticará desde cero
```

### Actualizar el proyecto
```bash
cd ~/garmin-analyzer
git pull origin claude/garmin-training-analyzer-keJLh
pip install -r requirements.txt
bash reiniciar.sh
```

### Ver logs en tiempo real
```bash
tail -f ~/garmin-analyzer/logs/output.log
```

---

## ¿Y en iPhone (iOS)?

En iPhone **no es posible** correr Python de fondo de forma práctica:
- Apple restringe severamente los procesos en segundo plano
- No hay equivalente a Termux en iOS
- La única app similar (Pythonista, $9.99) no permite background tasks reales

**La solución para iPhone**: El bot corre en un computador (o servidor) y tú
lo controlas desde tu iPhone usando los comandos de Telegram (`/analizar`, `/semana`, etc.).
Funciona exactamente igual desde el teléfono — solo que el procesamiento ocurre en otro lado.
