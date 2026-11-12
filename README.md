# SERROT ERP

Sistema de gestión de importaciones y pagos. Django 5 + PostgreSQL + Bootstrap 5.

## Quick start

```bash
# 1. Clonar y crear venv
python -m venv venv
source venv/bin/activate    # Linux/Mac
# venv\Scripts\activate     # Windows

# 2. Instalar dependencias
pip install -r requirements.txt

# 3. Variables de entorno
cp .env.example .env
# Editar SECRET_KEY en .env

# 4. Crear y aplicar migraciones
python manage.py makemigrations core
python manage.py migrate

# 5. Crear roles y superusuario
python manage.py create_roles
python manage.py createsuperuser

# 6. Correr servidor
python manage.py runserver
```

Abrir http://127.0.0.1:8000/login/

## Estructura

- `config/` — settings (base/dev/prod), URLs
- `core/models/` — 18 modelos de dominio (ver `docs/02-MODELOS.md`)
- `core/services/` — lógica de pagos, créditos, caja, Excel y tracking
- `core/tracking/` — adapters Terminal49, Maersk y simulador
- `core/exports/` — exportaciones Excel y PDF
- `core/management/commands/` — roles, consistencia, tracking y backup
- `core/signals/` — automatizaciones reactivas
- `core/forms/` — formularios (PagoCatalogoForm es el crítico)
- `core/views/` — orquestadores
- `templates/` — UI (Bootstrap 5 + Design System custom)
- `static/css/design_system.css` — tokens + componentes

## Tests

```bash
python manage.py test core
```

## Roles

5 roles: ADMIN, OPERADOR, GESTOR_ADUANAL, CONTADOR, LOGISTICA.
Ver matriz completa en `core/models/usuarios.py` y decoradores en `core/decorators.py`.

## Próximas fases

- **FASE 4:** Bulk actions, duplicar y recordatorios.
- **FASE 5:** Hardening de producción, Sentry y API pública.

## Implementación

| Componente | Estado |
|---|---|
| Importación Excel Lamex/BRF, pagos históricos sin movimientos de caja y reimportación segura | Implementado |
| Tracking Terminal49 (CMA CGM, Hapag-Lloyd y Crowley), webhook firmado y simulador | Implementado |
| Wizard de pagos, logística y finanzas | Implementado |
| Créditos, órdenes, manifiestos e incidencias | Implementado |
| Exportaciones Excel y PDF | Implementado (PDF requiere dependencias nativas de WeasyPrint) |
| Comandos de administración y pruebas | Implementado |

Para usar Terminal49 configura `TERMINAL49_API_TOKEN` y
`TERMINAL49_WEBHOOK_SECRET` en el entorno de ejecución, y define los datos SMTP
si necesitas notificaciones de arribo. El webhook está disponible en
`/webhooks/tracking/`; en producción exige una firma HMAC válida. Nunca guardes
claves reales en `.env.example` ni en Git. Las navieras CMA CGM, Hapag-Lloyd y
Crowley usan Terminal49; el resto conserva el adapter o simulador configurado.
El estado y la última consulta se muestran en el detalle del contenedor; los
roles autorizados también pueden solicitar una sincronización manual desde esa
pantalla. El resultado abre un modal con diferencias antes/después, estado de
las solicitudes nuevas y JSON de respuesta. El Admin presenta ese JSON en una
sección de solo lectura.