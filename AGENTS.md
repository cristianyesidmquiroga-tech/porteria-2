# Reglas del repositorio

Sistema web de control de acceso de un centro de formación, hecho con Flask, PostgreSQL y Docker: carnet digital con código de barras, portería con escáner, pases, asistencia a clase, mensajería y administración por roles. El mismo sistema existe como API en Spring Boot (`spring`) y frontend en React (`react`).

## Comandos

- Instalar: `pip install -r requisitos/requirements-dev.txt` (Python 3.12).
- Probar todo: `python -m pytest tests -v --maxfail=1` y `node --test tests/js/*.test.mjs` (obligatorio antes de cada commit). Sin variables usa SQLite en memoria; el CI corre lo mismo contra PostgreSQL 16 con `SECRET_KEY`, `DATABASE_URL`, `COOKIES_SEGURAS=false`, `EJECUTAR_TAREAS=false` y `MIGRACIONES_DATABASE_URL` para la prueba de migraciones.
- Correr en local: `python scripts/create_admin.py` y luego `python -m app.wsgi` (escucha en `127.0.0.1:5000`).
- Migraciones: `flask --app app.wsgi db upgrade`.
- Entregar: `node ~/repos/herramientas/skills/git/entregar.js "tipo: descripción" --probar "python -m pytest tests -v --maxfail=1"`.

## Reglas

- Todo en español: commits, PR, issues y textos de la interfaz.
- Una funcionalidad por rama y por PR, con su issue; commits `tipo: descripción`.
- Nada de force, reset --hard, amend ni rebase sobre lo publicado; se corrige con `git revert`.
- Sin atribución a herramientas de IA en commits, PRs ni archivos. `CLAUDE.md` y `.claude/` nunca se suben.
- Archivos de código de máximo 700 líneas y casi sin comentarios.
- Todo lo nuevo entra con sus pruebas; una tarea solo se cierra con las pruebas en verde y su salida pegada en el PR.
- El `.env` real no se sube; cada variable nueva va documentada en `config/.env.example`.
- Dependencias con versión fija en `requisitos/requirements.txt`; las de pruebas y manuales van en `requisitos/requirements-dev.txt`. Actualizarlas solo con aprobación.
- Los datos personales (documento, correo, fotos, ingresos) se tratan según la Ley 1581 de 2012: lo mínimo necesario, nunca en logs ni en dumps que queden sueltos.

## Reglas del sistema

- `SECRET_KEY` y `DATABASE_URL` son obligatorias: si faltan, la app no arranca. Nada de valores por defecto.
- Gunicorn corre con un solo worker a propósito, porque el planificador (APScheduler) vive dentro del proceso. No se sube el número de workers sin sacar antes las tareas a su propio contenedor.
- Todo cambio de modelo trae su migración en `migrations/versions/` y se aplica siguiendo `docs/RUNBOOK_MIGRACIONES.md`.
- Los permisos se validan en el servidor. Cada vista nueva se prueba con todos los perfiles en `tests/vistas/` y cada permiso en `tests/roles/`.
- Las fotos de perfil se recodifican, se guardan fuera de carpetas públicas y solo se entregan con permiso.
- El desafío anti-bot es propio (prueba de trabajo); no se agregan servicios de terceros para eso.
- CSRF en todos los formularios y límites de peticiones en las rutas sensibles.
- Un cambio de comportamiento que exista también en `spring` y `react` se avisa para mantener los tres iguales.

## Estructura

- `app/wsgi.py`: punto de entrada; crea la app con `create_app()`.
- `config/`: clase `Config` (`config.py`) y `.env.example` con cada variable explicada.
- `app/__init__.py`: fábrica de la app, extensiones y registro de blueprints.
- `app/models/`: modelos SQLAlchemy (usuarios, accesos, movimientos, entidades, fichas, asistencia, mensajes).
- `app/routes/`: blueprints por área.
  - `auth/`: login, registro, verificación de correo, recuperación, desafío anti-bot y cierre de sesión.
  - `porteria/`: panel, escáner, pases, reportes e historial por persona.
  - `usuarios/`: perfil, fotos y su revisión, fichas, asistencia, comunicados, mensajes, ayuda, tutorial y administración de usuarios.
  - `coordinacion/`, `equipos/` y `main/`: ambientes, equipos personales, inicio y política de privacidad.
- `app/utils/`: cálculo y consultas del historial por persona (`asistencia.py`, `historial.py`), código de barras, carnet, captcha, correo, fotos e imágenes, límites de peticiones, respaldos y tareas programadas.
- `app/templates/`: vistas Jinja2 por área, con `base.html`, `partials/` y páginas de error.
- `app/static/`: `css/` y `js/` divididos por vista, fuentes, imágenes y librerías en `vendor/`.
- `migrations/`: Flask-Migrate (Alembic) con sus versiones.
- `scripts/`: crear el administrador, probar el correo, generar carnets y exportar los manuales a PDF.
- `docker/`: `Dockerfile` (con su `Dockerfile.dockerignore`), `docker-compose.yml` y `entrypoint.sh` (migra, crea el admin y arranca gunicorn).
- `tests/`: `modulos/` por módulo, `roles/` por perfil y `vistas/` por vista; `conftest.py` arma la app de pruebas.
- `docs/`: estructura del proyecto, despliegue y operación, runbook de migraciones y manuales de usuario.
