# ── Etapa de build ───────────────────────────────────────────────────────────
FROM python:3.11-slim AS builder

WORKDIR /build

# Dependencias del sistema necesarias para compilar paquetes Python
# (cryptography/garth requieren rust+cargo; python-telegram-bot requiere libffi)
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libffi-dev \
    libssl-dev \
    curl \
    && curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --default-toolchain stable \
    && rm -rf /var/lib/apt/lists/*

ENV PATH="/root/.cargo/bin:${PATH}"

COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ── Imagen final (más pequeña) ────────────────────────────────────────────────
FROM python:3.11-slim

WORKDIR /app

# Solo las librerías de runtime necesarias
RUN apt-get update && apt-get install -y --no-install-recommends \
    libffi8 \
    libssl3 \
    && rm -rf /var/lib/apt/lists/*

# Copiar paquetes Python instalados en la etapa de build
COPY --from=builder /install /usr/local

# Copiar el código fuente
COPY . .

# Crear directorios persistentes (se sobreescriben por el volumen de Railway)
RUN mkdir -p data logs

# Usuario no-root por seguridad
RUN useradd -m -u 1000 appuser && chown -R appuser:appuser /app
USER appuser

CMD ["python", "main.py"]
