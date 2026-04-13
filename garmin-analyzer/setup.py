#!/usr/bin/env python3
"""
Asistente de configuración inicial de Garmin Training Analyzer.

Pasos:
1. Credenciales de Garmin Connect (valida autenticación)
2. API Key de Anthropic/Claude (valida con llamada de prueba)
3. Token y Chat ID de Telegram Bot (valida enviando mensaje de prueba)
4. WhatsApp / Twilio (opcional)
5. Preferencias del scheduler (zona horaria, frecuencia, día del reporte)
6. Escribe el archivo .env

Uso: python setup.py
"""
import os
import sys
from pathlib import Path

# Zonas horarias comunes para países hispanohablantes
TIMEZONES_SUGERIDAS = [
    "America/Bogota",       # Colombia
    "America/Mexico_City",  # México
    "America/Lima",         # Perú
    "America/Caracas",      # Venezuela
    "America/Santiago",     # Chile
    "America/Argentina/Buenos_Aires",  # Argentina
    "America/Montevideo",   # Uruguay
    "America/La_Paz",       # Bolivia
    "America/Guayaquil",    # Ecuador
    "Europe/Madrid",        # España
    "America/New_York",     # EE.UU. Este
    "America/Los_Angeles",  # EE.UU. Oeste
]


def print_banner():
    print("\n" + "=" * 55)
    print("  GARMIN TRAINING ANALYZER — Configuración Inicial")
    print("=" * 55)
    print("  Análisis de entrenamientos con IA + Notificaciones")
    print("=" * 55 + "\n")


def ask(prompt: str, default: str = "", secret: bool = False) -> str:
    """Solicita entrada al usuario con valor por defecto."""
    import getpass
    display = f"{prompt}"
    if default:
        display += f" [{default}]"
    display += ": "

    if secret:
        value = getpass.getpass(display)
    else:
        value = input(display).strip()

    return value if value else default


def ask_yes_no(prompt: str, default: bool = False) -> bool:
    """Solicita sí/no al usuario."""
    default_str = "S/n" if default else "s/N"
    response = input(f"{prompt} [{default_str}]: ").strip().lower()
    if not response:
        return default
    return response in ("s", "si", "sí", "y", "yes")


def validate_garmin(email: str, password: str) -> bool:
    """Prueba autenticación con Garmin Connect."""
    print("\n  Verificando credenciales de Garmin Connect...")
    try:
        from garminconnect import Garmin
        client = Garmin(email, password)
        client.login()
        name = client.get_full_name()
        print(f"  ✅ Garmin OK - Usuario: {name}")
        return True
    except ImportError:
        print("  ⚠️  garminconnect no instalado. Ejecuta: pip install -r requirements.txt")
        return False
    except Exception as e:
        print(f"  ❌ Error Garmin: {e}")
        return False


def validate_anthropic(api_key: str, model: str) -> bool:
    """Prueba la API key de Anthropic con una llamada mínima."""
    print("\n  Verificando API Key de Anthropic...")
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=api_key)
        response = client.messages.create(
            model=model,
            max_tokens=20,
            messages=[{"role": "user", "content": "Di solo: OK"}]
        )
        print(f"  ✅ Claude API OK - Modelo: {model}")
        return True
    except ImportError:
        print("  ⚠️  anthropic no instalado. Ejecuta: pip install -r requirements.txt")
        return False
    except Exception as e:
        print(f"  ❌ Error Claude API: {e}")
        return False


def get_telegram_chat_id(bot_token: str) -> str:
    """
    Obtiene el chat_id enviando instrucciones al usuario.
    El usuario debe enviar un mensaje al bot primero.
    """
    print("\n  Para obtener tu Chat ID:")
    print("  1. Abre Telegram y busca tu bot (por su @nombre)")
    print("  2. Envíale cualquier mensaje (por ejemplo: 'hola')")
    print("  3. Luego ingresa el Chat ID aquí")
    print("\n  Puedes encontrar tu Chat ID en:")
    print(f"  https://api.telegram.org/bot{bot_token}/getUpdates")
    print("  (Busca el campo 'id' dentro de 'chat')\n")
    return ask("  Chat ID de Telegram").strip()


def validate_telegram(bot_token: str, chat_id: str) -> bool:
    """Valida el bot enviando un mensaje de prueba."""
    print("\n  Verificando conexión con Telegram...")
    try:
        import asyncio
        from telegram import Bot
        bot = Bot(token=bot_token)

        async def send_test():
            await bot.send_message(
                chat_id=chat_id,
                text=(
                    "✅ *Garmin Training Analyzer configurado correctamente*\n\n"
                    "Pronto recibirás análisis detallados de tus entrenamientos 🏃"
                ),
                parse_mode="Markdown"
            )

        asyncio.run(send_test())
        print("  ✅ Telegram OK - Mensaje de prueba enviado")
        return True
    except ImportError:
        print("  ⚠️  python-telegram-bot no instalado. Ejecuta: pip install -r requirements.txt")
        return False
    except Exception as e:
        print(f"  ❌ Error Telegram: {e}")
        return False


def select_timezone() -> str:
    """Muestra lista de zonas horarias sugeridas para elegir."""
    print("\n  Zonas horarias disponibles:")
    for i, tz in enumerate(TIMEZONES_SUGERIDAS, 1):
        print(f"    {i:2}. {tz}")
    print()

    while True:
        choice = ask("  Elige un número o escribe la zona horaria", "1")
        try:
            idx = int(choice) - 1
            if 0 <= idx < len(TIMEZONES_SUGERIDAS):
                return TIMEZONES_SUGERIDAS[idx]
        except ValueError:
            return choice
        print("  Selección inválida, intenta de nuevo")


def write_env_file(config: dict) -> None:
    """Escribe el archivo .env con la configuración proporcionada."""
    env_content = f"""# Generado por setup.py — Garmin Training Analyzer

# ── Garmin ──────────────────────────────────────────────────────────────────
GARMIN_EMAIL={config['garmin_email']}
GARMIN_PASSWORD={config['garmin_password']}

# ── Claude AI ────────────────────────────────────────────────────────────────
ANTHROPIC_API_KEY={config['anthropic_api_key']}
CLAUDE_MODEL={config['claude_model']}

# ── Telegram ──────────────────────────────────────────────────────────────────
TELEGRAM_BOT_TOKEN={config['telegram_bot_token']}
TELEGRAM_CHAT_ID={config['telegram_chat_id']}

# ── WhatsApp / Twilio (opcional) ──────────────────────────────────────────────
WHATSAPP_ENABLED={str(config['whatsapp_enabled']).lower()}
TWILIO_ACCOUNT_SID={config.get('twilio_account_sid', '')}
TWILIO_AUTH_TOKEN={config.get('twilio_auth_token', '')}
TWILIO_FROM_NUMBER={config.get('twilio_from', '')}
TWILIO_TO_NUMBER={config.get('twilio_to', '')}

# ── Scheduler ─────────────────────────────────────────────────────────────────
CHECK_INTERVAL_MINUTES={config['check_interval_minutes']}
WEEKLY_REPORT_DAY={config['weekly_report_day']}
WEEKLY_REPORT_HOUR={config['weekly_report_hour']}
WEEKLY_REPORT_MINUTE={config['weekly_report_minute']}
TIMEZONE={config['timezone']}

# ── Storage ───────────────────────────────────────────────────────────────────
STATE_FILE_PATH=./data/state.json
"""
    env_path = Path(".env")
    with open(env_path, "w") as f:
        f.write(env_content)

    # Permisos restrictivos para el .env (contiene contraseñas)
    env_path.chmod(0o600)
    print(f"\n  ✅ Archivo .env creado en {env_path.absolute()}")


def main():
    print_banner()
    print("Este asistente te guiará por la configuración inicial.\n")

    config = {}

    # ── 1. Garmin ────────────────────────────────────────────────────────────
    print("━━━ PASO 1: Garmin Connect ━━━")
    while True:
        config['garmin_email'] = ask("Email de Garmin Connect")
        config['garmin_password'] = ask("Contraseña de Garmin Connect", secret=True)
        if validate_garmin(config['garmin_email'], config['garmin_password']):
            break
        if not ask_yes_no("¿Intentar de nuevo?", default=True):
            print("Puedes corregir las credenciales en el .env más tarde.")
            break

    # ── 2. Claude AI ─────────────────────────────────────────────────────────
    print("\n━━━ PASO 2: Claude AI (Anthropic) ━━━")
    print("  Obtén tu API key en: https://console.anthropic.com/")
    config['anthropic_api_key'] = ask("Anthropic API Key", secret=True)

    print("\n  Modelos disponibles:")
    print("    1. claude-sonnet-4-6  (recomendado: balance costo/calidad)")
    print("    2. claude-opus-4-6    (mayor calidad, más costoso)")
    print("    3. claude-haiku-4-5-20251001   (más económico)")
    model_choice = ask("  Elige modelo (1-3)", "1")
    model_map = {
        "1": "claude-sonnet-4-6",
        "2": "claude-opus-4-6",
        "3": "claude-haiku-4-5-20251001",
    }
    config['claude_model'] = model_map.get(model_choice, "claude-sonnet-4-6")

    while True:
        if validate_anthropic(config['anthropic_api_key'], config['claude_model']):
            break
        if not ask_yes_no("¿Intentar con otra API key?", default=True):
            break
        config['anthropic_api_key'] = ask("Anthropic API Key", secret=True)

    # ── 3. Telegram ──────────────────────────────────────────────────────────
    print("\n━━━ PASO 3: Telegram Bot ━━━")
    print("  Si no tienes un bot, créalo con @BotFather en Telegram.")
    config['telegram_bot_token'] = ask("Token del Bot de Telegram", secret=True)
    config['telegram_chat_id'] = get_telegram_chat_id(config['telegram_bot_token'])

    while True:
        if validate_telegram(config['telegram_bot_token'], config['telegram_chat_id']):
            break
        if not ask_yes_no("¿Intentar de nuevo?", default=True):
            break
        config['telegram_bot_token'] = ask("Token del Bot de Telegram", secret=True)
        config['telegram_chat_id'] = get_telegram_chat_id(config['telegram_bot_token'])

    # ── 4. WhatsApp (opcional) ───────────────────────────────────────────────
    print("\n━━━ PASO 4: WhatsApp via Twilio (opcional) ━━━")
    config['whatsapp_enabled'] = ask_yes_no("¿Habilitar notificaciones por WhatsApp?", default=False)

    if config['whatsapp_enabled']:
        print("  Necesitas una cuenta de Twilio con WhatsApp habilitado.")
        print("  Más info: https://www.twilio.com/whatsapp")
        config['twilio_account_sid'] = ask("  Twilio Account SID")
        config['twilio_auth_token'] = ask("  Twilio Auth Token", secret=True)
        config['twilio_from'] = ask("  Número Twilio (ej: whatsapp:+14155238886)")
        config['twilio_to'] = ask("  Tu número WhatsApp (ej: whatsapp:+57300000000)")

    # ── 5. Preferencias del scheduler ────────────────────────────────────────
    print("\n━━━ PASO 5: Preferencias del Scheduler ━━━")
    interval = ask("Verificar Garmin cada cuántos minutos", "30")
    config['check_interval_minutes'] = int(interval) if interval.isdigit() else 30

    print("\n  Zona horaria para el reporte semanal:")
    config['timezone'] = select_timezone()

    config['weekly_report_day'] = "sun"
    config['weekly_report_hour'] = 8
    config['weekly_report_minute'] = 0
    print(f"\n  Reporte semanal: domingos a las 08:00 ({config['timezone']})")
    if ask_yes_no("¿Cambiar hora del reporte semanal?", default=False):
        hour = ask("  Hora (0-23)", "8")
        config['weekly_report_hour'] = int(hour) if hour.isdigit() else 8

    # ── 6. Escribir .env ─────────────────────────────────────────────────────
    print("\n━━━ PASO 6: Guardando Configuración ━━━")
    write_env_file(config)

    print("\n" + "=" * 55)
    print("  ✅ CONFIGURACIÓN COMPLETADA")
    print("=" * 55)
    print("\n  Para iniciar el sistema:")
    print("    python main.py")
    print("\n  Para iniciar con backfill de actividades recientes:")
    print("    python main.py --backfill")
    print("\n  Para enviar el reporte semanal ahora (prueba):")
    print("    python main.py --weekly-report-now")
    print()


if __name__ == "__main__":
    main()
