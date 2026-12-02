# NexoPro — Red profesional y bolsa de empleo

Proyecto Final de Bases de Datos (Uninorte). Aplicación web + API REST sobre **PostgreSQL 16**, desplegada con
**Docker Compose** en dos contenedores (`app` y `db`). La lógica de negocio vive dentro de la base de datos
(funciones, procedimientos con transacciones, vistas y triggers) y la aplicación la consume.

## Cómo levantarlo
Requisito: Docker Desktop abierto. Nada más (no hay que instalar Python ni PostgreSQL).

```bash
docker compose up --build
```
La primera vez PostgreSQL tarda ~30 s creando tablas y datos. Luego abre:

| Qué | URL |
|---|---|
| Aplicación web | http://localhost:5000 |
| Estado de la API y la base | http://localhost:5000/api/health |

Cuentas demo (contraseña **demo123**):

| Rol | Correo |
|---|---|
| Candidato | `valentina@demo.com` |
| Empresa · TechCaribe | `talento@techcaribe.com` |
| Empresa · DataNorte | `talento@datanorte.com` |
| Empresa · Nube Andina | `talento@nubeandina.com` |

Apagar: `docker compose down` · Reiniciar la base desde cero: `docker compose down -v` y volver a subir.

> ¿Ya tenías el volumen creado? Ejecuta `sql/07_empresa_panel.sql` una vez. La app también
> aplica esa migración automáticamente al primer request (`asegurar_esquema_empresa`).

> La interfaz usa Tailwind y tipografías desde internet (CDN): conviene tener conexión al exponer.

## Arquitectura
```
Navegador ──HTTP──▶ [ app : Flask + Gunicorn :5000 ] ──red nexopro_net──▶ [ db : PostgreSQL :5432 ]
                                                                              └─ volumen postgres_data
```
- El cliente **solo habla con `app`**; el puerto 5432 no se publica.
- `app` se conecta a la base con el nombre de servicio `db` como host.
- Al crear `db`, PostgreSQL ejecuta solo los scripts de `sql/` en orden alfabético.
- El volumen `postgres_data` conserva los datos aunque se recree el contenedor.

## Estructura
```
├── Dockerfile             Railway / despliegue (conecta a Supabase vía DATABASE_URL)
├── docker-compose.yml
├── app/
│   ├── Dockerfile
│   ├── requirements.txt
│   └── src/            app.py (web + API) · db.py (conexión) · templates/ (interfaz)
├── sql/
│   ├── 01_schema.sql      16 tablas normalizadas (3FN)
│   ├── 02_functions.sql   3 funciones
│   ├── 03_procedures.sql  3 procedimientos almacenados
│   ├── 04_views.sql       3 vistas
│   ├── 05_triggers.sql    4 triggers
│   ├── 06_seed.sql        datos de prueba (40 usuarios, 15 empresas, 25 ofertas…)
│   └── 07_empresa_panel.sql  modo empresa (rol, panel, cuentas demo; idempotente)
├── scripts/init_db.py     carga los .sql en una base externa (p. ej. Supabase)
└── docs/diagrama_er.png   diagrama entidad-relación
```

## Modo empresa
Las cuentas de empresa tienen un flujo propio, separado del de candidatos:

- **Panel** (`/empresa/panel`): KPIs, embudo de selección, ofertas y postulaciones recientes.
- **Mis ofertas** (`/empresa/panel/ofertas`): publicar, pausar/reactivar y entrar a cada vacante.
- **Candidatos por oferta** (`/empresa/panel/ofertas/<id>`): compatibilidad, perfil completo y acciones
  para mover la postulación a `En revisión`, `Entrevista`, `Aceptada` o `Rechazada`, con nota interna.
- **Perfil corporativo** (`/empresa/panel/perfil`): datos públicos de la empresa y persona de contacto.
- **Página pública** (`/empresa/<id>`): perfil tipo LinkedIn con ofertas activas y equipo.

El login y el registro distinguen **candidato** y **empresa**. Las cuentas de empresa no pueden
postularse ni crear conexiones; su trabajo se hace desde el panel.

## Lógica en la base de datos
| Tipo | Nombre | Qué hace |
|---|---|---|
| Función | `fn_compatibilidad_oferta(usuario, oferta)` | % de habilidades requeridas que el usuario tiene |
| Función | `fn_conexiones_comunes(a, b)` | Contactos que dos usuarios comparten |
| Función | `fn_grado_conexion(origen, destino)` | Grados de separación (CTE recursiva) |
| Procedimiento | `sp_postular_oferta` | Valida y registra una postulación |
| Procedimiento | `sp_conectar_usuarios` | Conecta dos usuarios en orden canónico y audita |
| Procedimiento | `sp_crear_oferta_con_requisitos` | Crea la oferta y sus habilidades de forma atómica |
| Vista | `vw_ofertas_completas` | Oferta + empresa + habilidades requeridas |
| Vista | `vw_perfiles_resumen` | Perfil + conteos de habilidades, postulaciones y proyectos |
| Vista | `vw_feed_publicaciones` | Publicaciones con datos del autor |
| Trigger | `trg_usuario_normalizar` | Normaliza el correo y marca la actualización |
| Trigger | `trg_auditoria_postulaciones` | Registra cada alta, cambio y baja de postulaciones |
| Trigger | `trg_actualizar_contador_postulados` | Mantiene `ofertas.total_postulados` |
| Trigger | `trg_actualizar_contador_conexiones` | Mantiene `usuarios.total_conexiones` |

## API REST (`/api/v1`)
Todas devuelven JSON. Los datos válidos responden `200/201`; errores: `400` regla incumplida, `404` no existe, `409` duplicado.

| Método | Ruta | Lógica de BD que usa |
|---|---|---|
| GET | `/api/health` | Comprueba la conexión |
| GET · POST | `/api/v1/usuarios` | Vista `vw_perfiles_resumen` · trigger de normalización |
| GET · PUT · DELETE | `/api/v1/usuarios/<id>` | CRUD de usuario |
| GET · POST | `/api/v1/ofertas` | `vw_ofertas_completas` + `fn_compatibilidad_oferta` (`?usuario_id=`) · `sp_crear_oferta_con_requisitos` |
| GET · PUT · DELETE | `/api/v1/ofertas/<id>` | CRUD de oferta |
| GET · POST | `/api/v1/postulaciones` | `sp_postular_oferta` + triggers de auditoría y contador |
| PATCH · DELETE | `/api/v1/postulaciones/<usuario_id>/<oferta_id>` | Cambiar estado / retirar |
| POST · DELETE | `/api/v1/conexiones` | `sp_conectar_usuarios` |
| GET | `/api/v1/red/distancia?origen=1&destino=5` | `fn_grado_conexion` + `fn_conexiones_comunes` |
| GET | `/api/v1/auditoria` | Eventos escritos por los triggers |

Ejemplos (PowerShell/terminal):
```bash
curl http://localhost:5000/api/v1/ofertas?usuario_id=1
curl -X POST http://localhost:5000/api/v1/postulaciones -H "Content-Type: application/json" -d '{"usuario_id":1,"oferta_id":3}'
curl "http://localhost:5000/api/v1/red/distancia?origen=1&destino=5"
```

## Despliegue en la nube (Railway + Supabase)

La app no usa un SDK de Supabase; se conecta a **PostgreSQL de Supabase** con `DATABASE_URL` y `psycopg`.

1. Crea un proyecto en **Supabase** y copia la cadena de conexión PostgreSQL (`DATABASE_URL`). Preferible la URI de sesión (puerto 5432), no el pooler de transacción.
2. Carga el esquema en orden. En el **SQL Editor** de Supabase, o con:
   ```powershell
   $env:DATABASE_URL="postgresql://..."
   python scripts/init_db.py
   ```
   Eso ejecuta:
   - `sql/01_schema.sql`
   - `sql/02_functions.sql`
   - `sql/03_procedures.sql`
   - `sql/04_views.sql`
   - `sql/05_triggers.sql`
   - `sql/06_seed.sql`
   - `sql/07_empresa_panel.sql`
3. En **Railway**, **Deploy from GitHub Repo** (usa el `Dockerfile` de la raíz).
4. Variables en Railway:
   - `DATABASE_URL`: URI de Supabase (`postgresql://...`)
   - `SECRET_KEY`: `python -c "import secrets; print(secrets.token_urlsafe(32))"`

Para correr solo la app en local contra Supabase (sin contenedor `db`):

```powershell
$env:DATABASE_URL="postgresql://..."
$env:SECRET_KEY="cambia-esta-clave"
cd app\src
python app.py
```
