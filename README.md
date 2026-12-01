# RedPro

Red profesional construida con **Flask** y **PostgreSQL** (arquitectura en contenedores con Docker + API REST CRUD + lógica programable en base de datos).

Incluye feed de publicaciones, perfiles profesionales y de empresa, ofertas con compatibilidad por habilidades, postulaciones, proyectos, red de contactos con grados de separación y exploración visual del grafo.

---

## 1. Arquitectura en contenedores (Docker + docker-compose)

El proyecto cuenta con dos contenedores comunicados mediante la red `redpro_net`:
- **`db` (`postgres:16-alpine`)**: ejecuta automáticamente al iniciar los scripts de `./sql/`:
  1. [sql/01_schema.sql](sql/01_schema.sql): modelo relacional normalizado (3FN, 16 tablas).
  2. [sql/02_programable.sql](sql/02_programable.sql): 3 funciones, 3 procedimientos almacenados con transacciones, 3 vistas y 4 triggers.
  3. [sql/03_seed.sql](sql/03_seed.sql): datos de prueba representativos (usuario demo: `valentina@demo.com` / `demo123`).
- **`app` (`Dockerfile`)**: servidor web Flask + Gunicorn + API REST `/api/v1/...`.

### Levantar el proyecto con Docker

```powershell
docker compose up --build
```

Luego abre en tu navegador: `http://localhost:5000`  
Para verificar salud del servicio y BD: `http://localhost:5000/api/health`

*(Si modificas los archivos de `sql/` y quieres recrear la BD desde cero en Docker, ejecuta `docker compose down -v` y vuelve a correr `docker compose up --build`).*

---

## 2. Despliegue en la nube (Railway + Supabase)

1. Crea un proyecto gratuito en **Supabase** y copia su cadena de conexión PostgreSQL (`DATABASE_URL`).
2. En el **SQL Editor** de Supabase (o ejecutando `python init_db.py` localmente con `DATABASE_URL` apuntando a Supabase), ejecuta en orden:
   - `sql/01_schema.sql`
   - `sql/02_programable.sql`
   - `sql/03_seed.sql`
3. En **Railway**, selecciona **Deploy from GitHub Repo** (usará el `Dockerfile` automáticamente).
4. Configura las variables de entorno en Railway:
   - `DATABASE_URL`: cadena de conexión de Supabase (`postgresql://...`)
   - `SECRET_KEY`: clave aleatoria generada con `python -c "import secrets; print(secrets.token_urlsafe(32))"`

---

## 3. API REST CRUD (`/api/v1`)

- `GET /api/health` — Estado de la API y conexión a PostgreSQL
- `GET /api/v1/usuarios` — Listar perfiles (desde vista `vw_perfiles_resumen`, filtros `?ciudad=` y `?q=`)
- `GET /api/v1/usuarios/<id>` — Detalle de usuario y habilidades
- `POST /api/v1/usuarios` — Crear usuario (dispara trigger `trg_usuario_normalizar`)
- `PUT /api/v1/usuarios/<id>` — Actualizar usuario
- `DELETE /api/v1/usuarios/<id>` — Eliminar usuario
- `GET /api/v1/ofertas` — Listar ofertas (desde vista `vw_ofertas_completas`; `?usuario_id=` calcula `fn_compatibilidad_oferta`)
- `GET /api/v1/ofertas/<id>` — Detalle de oferta
- `POST /api/v1/ofertas` — Crear oferta y requisitos (`CALL sp_crear_oferta_con_requisitos`)
- `PUT /api/v1/ofertas/<id>` — Actualizar oferta
- `DELETE /api/v1/ofertas/<id>` — Eliminar oferta
- `GET /api/v1/postulaciones` — Listar postulaciones (`?usuario_id=` / `?oferta_id=`)
- `POST /api/v1/postulaciones` — Postular (`CALL sp_postular_oferta` + triggers de auditoría y conteo)
- `PATCH /api/v1/postulaciones/<usuario_id>/<oferta_id>` — Actualizar estado de postulación
- `DELETE /api/v1/postulaciones/<usuario_id>/<oferta_id>` — Retirar postulación
- `POST /api/v1/conexiones` — Conectar usuarios (`CALL sp_conectar_usuarios`)
- `DELETE /api/v1/conexiones/<usuario_a>/<usuario_b>` — Eliminar conexión
- `GET /api/v1/red/distancia?origen=1&destino=5` — Grado de separación (`fn_grado_conexion`) y contactos en común (`fn_conexiones_comunes`)
- `GET /api/v1/auditoria` — Últimos eventos registrados por triggers en `auditoria_eventos`
