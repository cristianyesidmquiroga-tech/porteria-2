FROM python:3.12.16-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=America/Bogota

WORKDIR /app

# libglib es requerida por opencv-python-headless (deteccion facial de la foto).
RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 tzdata curl \
    && rm -rf /var/lib/apt/lists/*

COPY requisitos/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# La carpeta de fotos se crea aqui aunque vaya montada: si no existe en la
# imagen, Docker crea el punto de montaje como root y appuser no puede escribir
# en el, asi que toda subida de foto de perfil falla.
RUN chmod +x docker/entrypoint.sh \
    && useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/datos/fotos_perfil /app/app/static/uploads/profiles \
                /app/app/respaldos_mensuales \
    && chown -R appuser:appuser /app

# No correr como root: limita el impacto de una ejecucion de codigo arbitrario.
USER appuser

EXPOSE 5000

ENTRYPOINT ["./docker/entrypoint.sh"]
