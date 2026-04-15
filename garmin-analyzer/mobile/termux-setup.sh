#!/data/data/com.termux/files/usr/bin/bash
# =============================================================================
#  GARMIN TRAINING ANALYZER — Instalación en Android (Termux)
# =============================================================================
#
#  Instrucciones:
#  1. Instala Termux desde F-Droid: https://f-droid.org/packages/com.termux/
#  2. Abre Termux y pega este comando:
#       curl -sL https://raw.githubusercontent.com/anmaagud/ejercicioGIT/main/garmin-analyzer/mobile/termux-setup.sh | bash
#     O copia este archivo al teléfono y ejecuta: bash termux-setup.sh
#
# =============================================================================

set -e

REPO_URL="https://github.com/anmaagud/ejercicioGIT"
INSTALL_DIR="$HOME/garmin-analyzer"
BRANCH="claude/garmin-training-analyzer-keJLh"

# ── Colores para output ───────────────────────────────────────────────────────
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
BOLD='\033[1m'
NC='\033[0m' # Sin color

echo ""
echo -e "${BOLD}${BLUE}=================================================${NC}"
echo -e "${BOLD}${BLUE}  Garmin Training Analyzer — Instalación Termux${NC}"
echo -e "${BOLD}${BLUE}=================================================${NC}"
echo ""

# ── Paso 1: Actualizar paquetes de Termux ────────────────────────────────────
echo -e "${YELLOW}[1/6] Actualizando paquetes de Termux...${NC}"
pkg update -y -q 2>/dev/null || true
pkg upgrade -y -q 2>/dev/null || true

# ── Paso 2: Instalar dependencias del sistema ────────────────────────────────
echo -e "${YELLOW}[2/6] Instalando Python, Git y librerías del sistema...${NC}"
pkg install -y python git libffi openssl rust 2>/dev/null || {
    echo -e "${RED}Error instalando paquetes. Asegúrate de tener conexión a Internet.${NC}"
    exit 1
}

# Herramienta para mantener el proceso corriendo en segundo plano
pkg install -y termux-api 2>/dev/null || true

# ── Paso 3: Clonar o actualizar el repositorio ───────────────────────────────
echo -e "${YELLOW}[3/6] Descargando el proyecto...${NC}"
if [ -d "$INSTALL_DIR" ]; then
    echo "  Directorio existente encontrado, actualizando..."
    cd "$INSTALL_DIR"
    git pull origin "$BRANCH" --rebase 2>/dev/null || git fetch origin "$BRANCH"
else
    git clone --branch "$BRANCH" --single-branch --depth 1 \
        "$REPO_URL" "$HOME/ejercicioGIT" 2>/dev/null || {
        echo -e "${RED}Error clonando el repositorio. Verifica la URL y la conexión.${NC}"
        exit 1
    }
    cp -r "$HOME/ejercicioGIT/garmin-analyzer" "$INSTALL_DIR"
fi
cd "$INSTALL_DIR"

# ── Paso 4: Instalar dependencias Python ────────────────────────────────────
echo -e "${YELLOW}[4/6] Instalando dependencias Python (puede tardar 3-5 minutos)...${NC}"
pip install --quiet --upgrade pip 2>/dev/null || true
pip install --quiet -r requirements.txt || {
    echo -e "${RED}Error instalando dependencias Python.${NC}"
    echo "Intenta manualmente: pip install -r requirements.txt"
    exit 1
}

# ── Paso 5: Crear scripts de control ─────────────────────────────────────────
echo -e "${YELLOW}[5/6] Creando scripts de control...${NC}"

# Script de inicio
cat > "$INSTALL_DIR/iniciar.sh" << 'SCRIPT'
#!/data/data/com.termux/files/usr/bin/bash
cd "$(dirname "$0")"

if [ -f ".pid" ] && kill -0 "$(cat .pid)" 2>/dev/null; then
    echo "El analizador ya está corriendo (PID: $(cat .pid))"
    exit 0
fi

# Mantener la pantalla encendida mientras corre
termux-wake-lock 2>/dev/null || true

echo "Iniciando Garmin Training Analyzer..."
nohup python main.py > logs/output.log 2>&1 &
echo $! > .pid

echo ""
echo "✅ Bot iniciado en segundo plano (PID: $(cat .pid))"
echo "📱 Envía /ayuda a tu bot de Telegram para empezar"
echo ""
echo "Para ver los logs en tiempo real:"
echo "  tail -f logs/output.log"
echo ""
echo "Para detener:"
echo "  bash detener.sh"
SCRIPT

# Script de detención
cat > "$INSTALL_DIR/detener.sh" << 'SCRIPT'
#!/data/data/com.termux/files/usr/bin/bash
cd "$(dirname "$0")"

if [ -f ".pid" ]; then
    PID=$(cat .pid)
    if kill -0 "$PID" 2>/dev/null; then
        kill "$PID"
        rm -f .pid
        termux-wake-unlock 2>/dev/null || true
        echo "✅ Bot detenido (PID: $PID)"
    else
        rm -f .pid
        echo "El bot no estaba corriendo"
    fi
else
    echo "No se encontró proceso activo"
fi
SCRIPT

# Script de estado
cat > "$INSTALL_DIR/estado.sh" << 'SCRIPT'
#!/data/data/com.termux/files/usr/bin/bash
cd "$(dirname "$0")"

if [ -f ".pid" ] && kill -0 "$(cat .pid)" 2>/dev/null; then
    echo "✅ Bot ACTIVO (PID: $(cat .pid))"
    echo ""
    echo "Últimas 20 líneas del log:"
    echo "─────────────────────────────────"
    tail -20 logs/output.log 2>/dev/null || echo "(sin logs aún)"
else
    echo "⛔ Bot DETENIDO"
    [ -f ".pid" ] && rm -f .pid
fi
SCRIPT

# Script de reinicio
cat > "$INSTALL_DIR/reiniciar.sh" << 'SCRIPT'
#!/data/data/com.termux/files/usr/bin/bash
cd "$(dirname "$0")"
bash detener.sh
sleep 2
bash iniciar.sh
SCRIPT

chmod +x "$INSTALL_DIR/iniciar.sh" \
         "$INSTALL_DIR/detener.sh" \
         "$INSTALL_DIR/estado.sh" \
         "$INSTALL_DIR/reiniciar.sh"

# Script de inicio automático con Termux:Boot (opcional)
mkdir -p "$HOME/.termux/boot"
cat > "$HOME/.termux/boot/garmin-analyzer.sh" << BOOTSCRIPT
#!/data/data/com.termux/files/usr/bin/bash
# Auto-inicio cuando el teléfono enciende (requiere Termux:Boot instalado)
sleep 30  # Esperar a que la red esté disponible
cd "$INSTALL_DIR"
bash iniciar.sh
BOOTSCRIPT
chmod +x "$HOME/.termux/boot/garmin-analyzer.sh"

# ── Paso 6: Configuración inicial ────────────────────────────────────────────
echo -e "${YELLOW}[6/6] Configuración inicial...${NC}"
echo ""

if [ -f "$INSTALL_DIR/.env" ]; then
    echo -e "${GREEN}✅ Archivo .env encontrado. Saltando configuración.${NC}"
    echo "   Para reconfigurar: cd $INSTALL_DIR && python setup.py"
else
    echo -e "${BLUE}Iniciando asistente de configuración...${NC}"
    echo "(Necesitarás: email/contraseña de Garmin, API key de Anthropic, token de Telegram)"
    echo ""
    cd "$INSTALL_DIR"
    python setup.py
fi

# ── Resumen final ─────────────────────────────────────────────────────────────
echo ""
echo -e "${BOLD}${GREEN}=================================================${NC}"
echo -e "${BOLD}${GREEN}  ✅ Instalación completada en: $INSTALL_DIR${NC}"
echo -e "${BOLD}${GREEN}=================================================${NC}"
echo ""
echo -e "${BOLD}Comandos disponibles:${NC}"
echo "  cd $INSTALL_DIR"
echo "  bash iniciar.sh    → Iniciar el bot"
echo "  bash detener.sh    → Detener el bot"
echo "  bash estado.sh     → Ver estado y logs"
echo "  bash reiniciar.sh  → Reiniciar"
echo ""
echo -e "${BOLD}Comandos desde Telegram (en tu teléfono):${NC}"
echo "  /analizar  → Verificar Garmin ahora"
echo "  /semana    → Reporte semanal"
echo "  /estado    → Estado del sistema"
echo "  /ayuda     → Todos los comandos"
echo ""
echo -e "${YELLOW}Para inicio automático al encender el teléfono:${NC}"
echo "  Instala 'Termux:Boot' desde F-Droid"
echo "  (ya está configurado en ~/.termux/boot/)"
echo ""
echo -e "${BOLD}¿Iniciar ahora?${NC}"
read -p "[S/n]: " RESPUESTA
if [[ "$RESPUESTA" != "n" && "$RESPUESTA" != "N" ]]; then
    cd "$INSTALL_DIR"
    bash iniciar.sh
fi
