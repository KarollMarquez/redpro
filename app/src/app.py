"""NexoPro: red profesional sobre PostgreSQL + Flask (Web + API REST CRUD).
Ejecutar: python init_db.py && python app.py (o mediante docker-compose)
"""
import os
import re
import time
import secrets
from collections import deque
from datetime import datetime, timezone
from functools import wraps

from dotenv import load_dotenv
from flask import Flask, render_template, request, redirect, session, flash, abort, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

from db import q, q1, x, x_ret, healthcheck

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "cambia-esta-clave-larga-y-secreta")
app.config.update(SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_HTTPONLY=True)

# ---------- consultas SQL de referencia (se muestran en la app) ----------
S = {
    "sugeridos": """SELECT p.id, p.nombre, p.titular,
       fn_conexiones_comunes(%(u)s, p.id) AS comunes,
       COUNT(DISTINCT uh2.habilidad_id)::INT AS compartidas,
       (fn_conexiones_comunes(%(u)s, p.id) * 2 + COUNT(DISTINCT uh2.habilidad_id))::INT AS score
FROM usuarios p
LEFT JOIN usuario_habilidad uh1 ON uh1.usuario_id = %(u)s
LEFT JOIN usuario_habilidad uh2 ON uh2.usuario_id = p.id AND uh2.habilidad_id = uh1.habilidad_id
WHERE p.id <> %(u)s
  AND NOT EXISTS (
      SELECT 1 FROM conexiones c
      WHERE (c.usuario_a_id = LEAST(%(u)s, p.id) AND c.usuario_b_id = GREATEST(%(u)s, p.id))
  )
GROUP BY p.id
HAVING fn_conexiones_comunes(%(u)s, p.id) + COUNT(DISTINCT uh2.habilidad_id) > 0
ORDER BY score DESC
LIMIT 6""",
    "similares": """SELECT p.id, p.nombre, p.titular,
       COUNT(h.id)::INT AS n,
       ARRAY_AGG(h.nombre ORDER BY h.nombre) AS hab
FROM usuario_habilidad uh1
JOIN usuario_habilidad uh2 ON uh1.habilidad_id = uh2.habilidad_id
JOIN usuarios p ON p.id = uh2.usuario_id
JOIN habilidades h ON h.id = uh1.habilidad_id
WHERE uh1.usuario_id = %(u)s AND p.id <> %(u)s
GROUP BY p.id
ORDER BY n DESC
LIMIT 6""",
    "comunes": """WITH va AS (
    SELECT CASE WHEN usuario_a_id = %(u)s THEN usuario_b_id ELSE usuario_a_id END AS uid
    FROM conexiones WHERE usuario_a_id = %(u)s OR usuario_b_id = %(u)s
), vb AS (
    SELECT CASE WHEN usuario_a_id = %(o)s THEN usuario_b_id ELSE usuario_a_id END AS uid
    FROM conexiones WHERE usuario_a_id = %(o)s OR usuario_b_id = %(o)s
)
SELECT p.id, p.nombre, p.titular
FROM va JOIN vb ON va.uid = vb.uid
JOIN usuarios p ON p.id = va.uid
WHERE p.id <> %(u)s AND p.id <> %(o)s""",
    "empleos": """SELECT v.id, v.titulo, v.descripcion, v.empresa_id, v.empresa,
       v.sector, v.ciudad_oferta AS ciudad, v.modalidad, v.salario,
       v.fecha::TEXT AS fecha, v.total_requisitos AS req,
       fn_compatibilidad_oferta(%(u)s, v.id) AS pct,
       (SELECT COUNT(*)::INT FROM oferta_habilidad oh
        JOIN usuario_habilidad uh ON uh.habilidad_id = oh.habilidad_id AND uh.usuario_id = %(u)s
        WHERE oh.oferta_id = v.id) AS cumple,
       (SELECT COUNT(DISTINCT el.usuario_id)::INT FROM experiencia_laboral el
        JOIN conexiones c ON (c.usuario_a_id = LEAST(%(u)s, el.usuario_id)
                           AND c.usuario_b_id = GREATEST(%(u)s, el.usuario_id))
        WHERE el.empresa_id = v.empresa_id) AS conocidos,
       (SELECT COUNT(*)::INT FROM postulaciones p
        WHERE p.usuario_id = %(u)s AND p.oferta_id = v.id) AS postulado
FROM vw_ofertas_completas v""",
    "hab_oferta": """SELECT h.id, h.nombre, uh.nivel, (uh.usuario_id IS NOT NULL) AS tengo
FROM oferta_habilidad oh
JOIN habilidades h ON h.id = oh.habilidad_id
LEFT JOIN usuario_habilidad uh ON uh.habilidad_id = h.id AND uh.usuario_id = %(u)s
WHERE oh.oferta_id = %(o)s
ORDER BY tengo DESC, h.nombre""",
    "proyectos_rel": """SELECT p2.id, p2.nombre,
       COUNT(DISTINCT pt2.habilidad_id)::INT AS tecnologias,
       COUNT(DISTINCT pp2.usuario_id)::INT AS miembros
FROM proyectos p2
LEFT JOIN proyecto_tecnologia pt1 ON pt1.proyecto_id = %(p)s
LEFT JOIN proyecto_tecnologia pt2 ON pt2.proyecto_id = p2.id AND pt2.habilidad_id = pt1.habilidad_id
LEFT JOIN participacion_proyecto pp1 ON pp1.proyecto_id = %(p)s
LEFT JOIN participacion_proyecto pp2 ON pp2.proyecto_id = p2.id AND pp2.usuario_id = pp1.usuario_id
WHERE p2.id <> %(p)s
GROUP BY p2.id
HAVING COUNT(DISTINCT pt2.habilidad_id) + COUNT(DISTINCT pp2.usuario_id) > 0""",
    "influyentes": """SELECT id, nombre, titular, total_conexiones AS conexiones
FROM usuarios
ORDER BY total_conexiones DESC, nombre
LIMIT 5""",
    "demanda": """SELECT h.nombre,
       COUNT(DISTINCT oh.oferta_id)::INT AS ofertas,
       COUNT(DISTINCT uh.usuario_id)::INT AS profesionales
FROM habilidades h
JOIN oferta_habilidad oh ON oh.habilidad_id = h.id
LEFT JOIN usuario_habilidad uh ON uh.habilidad_id = h.id
GROUP BY h.id
ORDER BY ofertas DESC, profesionales DESC
LIMIT 8""",
    "ruta": """SELECT fn_grado_conexion(%(u)s, %(d)s) AS grado_separacion; -- CTE Recursivo en PostgreSQL""",
    "grafo": """SELECT 'Usuario' AS tipo, id, nombre, titular AS detalle FROM usuarios
UNION ALL
SELECT 'Empresa', id, nombre, sector FROM empresas;""",
    "colaboradores": """SELECT u.id, u.nombre, COUNT(DISTINCT pt.habilidad_id)::INT AS coincidencias
FROM proyecto_tecnologia pt
JOIN usuario_habilidad uh ON uh.habilidad_id = pt.habilidad_id
JOIN usuarios u ON u.id = uh.usuario_id
WHERE pt.proyecto_id = %(p)s
  AND NOT EXISTS (
      SELECT 1 FROM participacion_proyecto pp WHERE pp.proyecto_id = %(p)s AND pp.usuario_id = u.id
  )
GROUP BY u.id
ORDER BY coincidencias DESC, u.nombre
LIMIT 3""",
    "comunidades": """SELECT c.nombre, c.descripcion,
       ARRAY_AGG(DISTINCT u.nombre) AS miembros
FROM comunidades c
JOIN usuario_comunidad uc ON uc.comunidad_id = c.id
JOIN usuarios u ON u.id = uc.usuario_id
GROUP BY c.id""",
}

# ---------- algoritmos sobre grafo relacional ----------
LETRA = {"Usuario": "u", "Empresa": "e", "Proyecto": "p", "Oferta": "o"}


def camino(u, tipo, destino):
    """Ruta más corta entre usuario u y destino ('u' o 'e') usando BFS sobre tablas relacionales."""
    target_key = (tipo, destino)
    start_key = ("u", u)
    if start_key == target_key:
        usr = q1("SELECT nombre FROM usuarios WHERE id = %s", (u,))
        return [{"t": "u", "n": usr["nombre"], "rel": None}] if usr else None

    adj = {}
    def add_edge(a, b, rel):
        adj.setdefault(a, []).append((b, rel))
        adj.setdefault(b, []).append((a, rel))

    for r in q("SELECT usuario_a_id, usuario_b_id FROM conexiones"):
        add_edge(("u", r["usuario_a_id"]), ("u", r["usuario_b_id"]), "CONECTA_CON")
    for r in q("SELECT usuario_id, empresa_id FROM experiencia_laboral"):
        add_edge(("u", r["usuario_id"]), ("e", r["empresa_id"]), "TRABAJA_EN")
    for r in q("SELECT usuario_id, proyecto_id FROM participacion_proyecto"):
        add_edge(("u", r["usuario_id"]), ("p", r["proyecto_id"]), "PARTICIPA_EN")
    for r in q("SELECT id, empresa_id FROM ofertas"):
        add_edge(("e", r["empresa_id"]), ("o", r["id"]), "PUBLICA")
    for r in q("SELECT usuario_id, oferta_id FROM postulaciones"):
        add_edge(("u", r["usuario_id"]), ("o", r["oferta_id"]), "POSTULA_A")

    cola = deque([(start_key, [(start_key, None)])])
    visitados = {start_key}
    ruta_encontrada = None

    while cola:
        actual, path = cola.popleft()
        if len(path) > 10:
            continue
        for nxt, rel in adj.get(actual, []):
            if nxt in visitados:
                continue
            nuevo_path = path + [(nxt, rel)]
            if nxt == target_key:
                ruta_encontrada = nuevo_path
                break
            visitados.add(nxt)
            cola.append((nxt, nuevo_path))
        if ruta_encontrada:
            break

    if not ruta_encontrada:
        return None

    nombres = {
        **{("u", r["id"]): r["nombre"] for r in q("SELECT id, nombre FROM usuarios")},
        **{("e", r["id"]): r["nombre"] for r in q("SELECT id, nombre FROM empresas")},
        **{("p", r["id"]): r["nombre"] for r in q("SELECT id, nombre FROM proyectos")},
        **{("o", r["id"]): r["titulo"] for r in q("SELECT id, titulo FROM ofertas")},
    }
    return [{"t": k[0], "n": nombres.get(k, str(k[1])), "rel": rel} for k, rel in ruta_encontrada]


def comunidades():
    """Comunidades temáticas o componentes conectados sobre conexiones."""
    nombradas = q("""
        SELECT c.nombre, c.descripcion,
               COALESCE(ARRAY_AGG(DISTINCT u.nombre) FILTER (WHERE u.nombre IS NOT NULL), ARRAY[]::VARCHAR[]) AS miembros,
               COALESCE((ARRAY_AGG(DISTINCT h.nombre) FILTER (WHERE h.nombre IS NOT NULL))[1:4], ARRAY[]::VARCHAR[]) AS habilidades
        FROM comunidades c
        LEFT JOIN usuario_comunidad uc ON uc.comunidad_id = c.id
        LEFT JOIN usuarios u ON u.id = uc.usuario_id
        LEFT JOIN usuario_habilidad uh ON uh.usuario_id = u.id
        LEFT JOIN habilidades h ON h.id = uh.habilidad_id
        GROUP BY c.id
        ORDER BY c.nombre
    """)
    if any(r["miembros"] for r in nombradas):
        return [
            {
                "nombre": r["nombre"],
                "descripcion": r["descripcion"],
                "miembros": r["miembros"],
                "habilidades": r["habilidades"],
            }
            for r in nombradas
        ]

    nom = {r["id"]: r["nombre"] for r in q("SELECT id, nombre FROM usuarios")}
    padre = {i: i for i in nom}

    def raiz(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    for r in q("SELECT usuario_a_id AS a, usuario_b_id AS b FROM conexiones"):
        padre[raiz(r["a"])] = raiz(r["b"])

    grupos = {}
    for i in padre:
        grupos.setdefault(raiz(i), []).append(i)

    out = []
    for ids in grupos.values():
        if len(ids) < 2:
            continue
        h = q(
            """SELECT h.nombre, COUNT(*)::INT AS n
               FROM usuario_habilidad uh
               JOIN habilidades h ON h.id = uh.habilidad_id
               WHERE uh.usuario_id = ANY(%s)
               GROUP BY h.id ORDER BY n DESC LIMIT 3""",
            (ids,),
        )
        out.append({"miembros": [nom[i] for i in ids], "habilidades": [r["nombre"] for r in h]})
    return sorted(out, key=lambda c: -len(c["miembros"]))


def empleos(u):
    r = q(S["empleos"], {"u": u})
    for o in r:
        o["hab"] = q(S["hab_oferta"], {"u": u, "o": o["id"]})
    return sorted(r, key=lambda o: (-o["pct"], -o["conocidos"]))


# ---------- seguridad y validaciones ----------
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
COMUNES = {"12345678", "password", "qwerty123", "contraseña", "abc12345", "demo123"}
INTENTOS = {}


def validar_registro(f):
    e, c = [], f.get("clave", "")
    if len(f.get("nombre", "").strip()) < 2:
        e.append("Escribe tu nombre completo.")
    if not EMAIL.match(f.get("email", "").strip()):
        e.append("El correo no tiene un formato válido.")
    if (
        not (
            8 <= len(c) <= 64
            and re.search(r"[A-Z]", c)
            and re.search(r"[a-z]", c)
            and re.search(r"\d", c)
            and re.search(r"[^A-Za-z0-9]", c)
        )
        or c.lower() in COMUNES
    ):
        e.append(
            "La contraseña debe tener de 8 a 64 caracteres, con mayúscula, minúscula, número y símbolo, y no ser una clave común."
        )
    if c != f.get("clave2", ""):
        e.append("Las contraseñas no coinciden.")
    return e


def bloqueado(email):
    n, t = INTENTOS.get(email, (0, 0))
    if n >= 5 and time.time() - t >= 300:
        INTENTOS.pop(email, None)
        return False
    return n >= 5


def csrf():
    session.setdefault("csrf", secrets.token_hex(16))
    return session["csrf"]


app.jinja_env.globals["csrf"] = csrf


@app.before_request
def verificar_csrf():
    # Los endpoints REST (/api/...) no usan formularios HTML con _csrf
    if request.path.startswith("/api/"):
        return
    if request.method == "POST" and request.form.get("_csrf") != session.get("csrf"):
        abort(400)


# ---------- sesión ----------
def login(f):
    @wraps(f)
    def w(*a, **k):
        if "uid" not in session or not q1("SELECT id FROM usuarios WHERE id = %s", (session["uid"],)):
            session.clear()
            if request.method == "GET" and not request.path.startswith("/api/"):
                session["next"] = request.path
                flash("Inicia sesión para entrar a esta sección.", "ok")
                return redirect("/login")
            return redirect("/")
        return f(*a, **k)

    return w


@app.context_processor
def ctx():
    yo = (
        q1("SELECT id, nombre, titular, ciudad FROM usuarios WHERE id = %s", (session["uid"],))
        if "uid" in session
        else None
    )
    return dict(yo=yo, sql=S, csrf=csrf)


def volver(msg=None, cat="ok"):
    if msg:
        flash(msg, cat)
    return redirect(request.referrer or "/inicio")


@app.route("/")
def entrada():
    if "uid" in session:
        return redirect("/inicio")
    return render_template("landing.html")


@app.route("/para-empresas")
def pagina_empresas():
    return render_template("para_empresas.html")


@app.route("/recursos")
def pagina_recursos():
    return render_template("recursos.html")


@app.route("/login")
def pagina_login():
    if "uid" in session:
        return redirect("/inicio")
    return render_template("auth.html", modo=request.args.get("modo", "ingresar"))


@app.post("/ingresar")
def ingresar():
    email = request.form["email"].strip().lower()
    if bloqueado(email):
        flash("Demasiados intentos fallidos. Espera 5 minutos e inténtalo de nuevo.", "err")
        return redirect("/login")
    u = q1("SELECT id, clave FROM usuarios WHERE email = %s", (email,))
    if u and check_password_hash(u["clave"], request.form["clave"]):
        INTENTOS.pop(email, None)
        destino = session.pop("next", "/inicio")
        session["uid"] = u["id"]
        return redirect(destino)
    INTENTOS[email] = (INTENTOS.get(email, (0, 0))[0] + 1, time.time())
    flash("Correo o contraseña incorrectos.", "err")
    return redirect("/login")


@app.post("/registro")
def registro():
    f = request.form
    email = f["email"].strip().lower()
    errores = validar_registro(f)
    if errores:
        for e in errores:
            flash(e, "err")
        return redirect("/login?modo=registro")
    if q1("SELECT id FROM usuarios WHERE email = %s", (email,)):
        flash("Ese correo ya tiene cuenta. Ingresa con él.", "err")
        return redirect("/login?modo=registro")
    row = x_ret(
        """INSERT INTO usuarios (nombre, email, clave, titular, ciudad)
           VALUES (%s, %s, %s, %s, %s) RETURNING id""",
        (
            f["nombre"].strip()[:80],
            email,
            generate_password_hash(f["clave"]),
            f.get("titular", "").strip()[:120],
            f.get("ciudad", "").strip()[:60],
        ),
    )
    uid = row["id"]
    session["uid"] = uid
    flash("Cuenta creada. Agrega tus habilidades para recibir recomendaciones.", "ok")
    return redirect("/usuario/%d" % uid)


@app.route("/salir")
def salir():
    session.clear()
    return redirect("/")


# ---------- páginas ----------
@app.route("/inicio")
@login
def inicio():
    u = session["uid"]
    stats = q1(
        """SELECT total_conexiones AS contactos,
                  total_habilidades AS habilidades,
                  total_postulaciones AS postulaciones
           FROM vw_perfiles_resumen WHERE id = %s""",
        (u,),
    )
    publicaciones = q(
        """SELECT id, texto, fecha::TEXT AS fecha, tipo, autor_id, autor, titular
           FROM vw_feed_publicaciones
           ORDER BY fecha DESC
           LIMIT 10"""
    )
    return render_template(
        "inicio.html",
        stats=stats,
        sugeridos=q(S["sugeridos"], {"u": u}),
        empleos=empleos(u)[:3],
        publicaciones=publicaciones,
        tc={
            "Pregunta": "bg-amber-100 text-amber-800",
            "Logro": "bg-emerald-100 text-emerald-800",
            "Aprendizaje": "bg-sky-100 text-sky-800",
            "Oportunidad": "bg-violet-100 text-violet-800",
            "Reflexion": "bg-slate-100 text-slate-700",
            "Comunidad": "bg-fuchsia-100 text-fuchsia-800",
            "General": "bg-slate-100 text-slate-700",
        },
    )


@app.post("/publicar")
@login
def publicar():
    texto = request.form.get("texto", "").strip()
    if not texto:
        return volver("Escribe algo antes de publicar.", "err")
    if len(texto) > 1000:
        return volver("La publicación no puede superar 1000 caracteres.", "err")
    x(
        "INSERT INTO publicaciones (usuario_id, texto, fecha) VALUES (%s, %s, %s)",
        (session["uid"], texto, datetime.now(timezone.utc)),
    )
    return volver("Publicación compartida.")


@app.route("/usuario/<int:id>")
@login
def usuario(id):
    p = q1(
        "SELECT id, nombre, titular, ciudad, bio, experiencia, total_conexiones FROM usuarios WHERE id = %s",
        (id,),
    )
    if not p:
        return redirect("/inicio")
    u = session["uid"]
    es_con = bool(
        q1(
            "SELECT 1 AS ok FROM conexiones WHERE usuario_a_id = LEAST(%s, %s) AND usuario_b_id = GREATEST(%s, %s)",
            (u, id, u, id),
        )
    )
    return render_template(
        "perfil.html",
        p=p,
        es_yo=(id == u),
        habs=q(
            """SELECT h.id, h.nombre
               FROM usuario_habilidad uh JOIN habilidades h ON h.id = uh.habilidad_id
               WHERE uh.usuario_id = %s ORDER BY h.nombre""",
            (id,),
        ),
        trabajos=q(
            """SELECT e.id, e.nombre, el.cargo, el.periodo
               FROM experiencia_laboral el JOIN empresas e ON e.id = el.empresa_id
               WHERE el.usuario_id = %s""",
            (id,),
        ),
        proys=q(
            """SELECT p.id, p.nombre, p.estado, pp.rol
               FROM participacion_proyecto pp JOIN proyectos p ON p.id = pp.proyecto_id
               WHERE pp.usuario_id = %s""",
            (id,),
        ),
        n_con=p["total_conexiones"],
        es_con=es_con,
        comunes=q(S["comunes"], {"u": u, "o": id}) if id != u else [],
        contactos=q(
            """SELECT u.id, u.nombre, u.titular
               FROM conexiones c
               JOIN usuarios u ON u.id = CASE WHEN c.usuario_a_id = %s THEN c.usuario_b_id ELSE c.usuario_a_id END
               WHERE c.usuario_a_id = %s OR c.usuario_b_id = %s
               ORDER BY u.nombre LIMIT 6""",
            (id, id, id),
        ),
        empresas=q("SELECT id, nombre FROM empresas ORDER BY nombre"),
        todas=q("SELECT nombre FROM habilidades ORDER BY nombre"),
    )


@app.route("/empresa/<int:id>")
@login
def empresa(id):
    e = q1("SELECT id, nombre, sector, ciudad, tamano, descripcion FROM empresas WHERE id = %s", (id,))
    if not e:
        return redirect("/empleos")
    es_equipo = bool(
        q1("SELECT 1 AS ok FROM experiencia_laboral WHERE usuario_id = %s AND empresa_id = %s", (session["uid"], id))
    )
    return render_template(
        "empresa.html",
        e=e,
        es_equipo=es_equipo,
        ofertas=q("SELECT id, titulo, descripcion FROM ofertas WHERE empresa_id = %s ORDER BY id DESC", (id,)),
        equipo=q(
            """SELECT u.id, u.nombre, u.titular, el.cargo
               FROM experiencia_laboral el JOIN usuarios u ON u.id = el.usuario_id
               WHERE el.empresa_id = %s ORDER BY u.nombre""",
            (id,),
        ),
    )


@app.route("/empleo/<int:id>")
@login
def detalle_empleo(id):
    o = q1(
        """SELECT id, titulo, descripcion, modalidad, salario, fecha::TEXT AS fecha,
                  ciudad_oferta, empresa_id, empresa, sector, tamano,
                  ciudad_empresa AS ciudad, empresa_desc
           FROM vw_ofertas_completas WHERE id = %s""",
        (id,),
    )
    if not o:
        return redirect("/empleos")
    u = session["uid"]
    o["hab"] = q(S["hab_oferta"], {"o": id, "u": u})
    o["cumple"] = sum(1 for h in o["hab"] if h["tengo"])
    o["pct"] = q1("SELECT fn_compatibilidad_oferta(%s, %s) AS pct", (u, id))["pct"]
    o["ruta"] = camino(u, "e", o["empresa_id"])
    o["parecidas"] = q(
        """SELECT o2.id, o2.titulo, e2.nombre AS empresa, COUNT(oh2.habilidad_id)::INT AS en_comun
           FROM oferta_habilidad oh1
           JOIN oferta_habilidad oh2 ON oh1.habilidad_id = oh2.habilidad_id AND oh2.oferta_id <> oh1.oferta_id
           JOIN ofertas o2 ON o2.id = oh2.oferta_id
           JOIN empresas e2 ON e2.id = o2.empresa_id
           WHERE oh1.oferta_id = %s
           GROUP BY o2.id, e2.nombre
           ORDER BY en_comun DESC LIMIT 3""",
        (id,),
    )
    o["postulado"] = bool(
        q1("SELECT 1 AS ok FROM postulaciones WHERE usuario_id = %s AND oferta_id = %s", (u, id))
    )
    o["conexiones"] = q(
        """SELECT DISTINCT u2.id, u2.nombre, u2.titular
           FROM experiencia_laboral el
           JOIN usuarios u2 ON u2.id = el.usuario_id
           JOIN conexiones c ON c.usuario_a_id = LEAST(%s, u2.id) AND c.usuario_b_id = GREATEST(%s, u2.id)
           WHERE el.empresa_id = %s
           ORDER BY u2.nombre""",
        (u, u, o["empresa_id"]),
    )
    return render_template("empleo_detalle.html", o=o)


@app.route("/empleo/<int:id>/candidatos")
@login
def candidatos_empleo(id):
    o = q1(
        """SELECT o.id, o.titulo, e.id AS empresa_id, e.nombre AS empresa
           FROM ofertas o JOIN empresas e ON e.id = o.empresa_id
           WHERE o.id = %s""",
        (id,),
    )
    if not o:
        return redirect("/empleos")
    es_equipo = bool(
        q1(
            "SELECT 1 AS ok FROM experiencia_laboral WHERE usuario_id = %s AND empresa_id = %s",
            (session["uid"], o["empresa_id"]),
        )
    )
    if not es_equipo:
        abort(403)
    return render_template(
        "candidatos.html",
        o=o,
        candidatos=q(
            """SELECT u.id, u.nombre, u.titular,
                      COUNT(DISTINCT uh.habilidad_id)::INT AS coincidencias
               FROM postulaciones p
               JOIN usuarios u ON u.id = p.usuario_id
               LEFT JOIN oferta_habilidad oh ON oh.oferta_id = p.oferta_id
               LEFT JOIN usuario_habilidad uh ON uh.usuario_id = u.id AND uh.habilidad_id = oh.habilidad_id
               WHERE p.oferta_id = %s
               GROUP BY u.id
               ORDER BY coincidencias DESC, u.nombre""",
            (id,),
        ),
    )


@app.route("/proyecto/<int:id>")
@login
def detalle_proyecto(id):
    p = q1("SELECT id, nombre, descripcion, estado FROM proyectos WHERE id = %s", (id,))
    if not p:
        return redirect("/proyectos")
    p["tec"] = q(
        """SELECT h.id, h.nombre
           FROM proyecto_tecnologia pt JOIN habilidades h ON h.id = pt.habilidad_id
           WHERE pt.proyecto_id = %s ORDER BY h.nombre""",
        (id,),
    )
    p["miembros"] = q(
        """SELECT u.id, u.nombre, u.titular, pp.rol
           FROM participacion_proyecto pp JOIN usuarios u ON u.id = pp.usuario_id
           WHERE pp.proyecto_id = %s ORDER BY u.nombre""",
        (id,),
    )
    p["rel"] = q(S["proyectos_rel"], {"p": id})
    return render_template("proyecto_detalle.html", p=p)


@app.route("/red")
@login
def red():
    u, a = session["uid"], request.args
    buscar = a.get("buscar", "").strip()
    otro = a.get("otro", type=int)
    destino = a.get("destino")
    ruta = None
    if destino:
        t, i = destino.split(":")
        ruta = camino(u, t, int(i))

    contactos = q(
        """SELECT p.id, p.nombre, p.titular
           FROM conexiones c
           JOIN usuarios p ON p.id = CASE WHEN c.usuario_a_id = %s THEN c.usuario_b_id ELSE c.usuario_a_id END
           WHERE c.usuario_a_id = %s OR c.usuario_b_id = %s""",
        (u, u, u),
    )
    similares = q(S["similares"], {"u": u})
    for s in similares:
        s["hab"] = ", ".join(s["hab"] or [])
    personas = q("SELECT id, nombre FROM usuarios WHERE id <> %s ORDER BY nombre", (u,))
    empresas = q("SELECT id, nombre FROM empresas ORDER BY nombre")

    resultados = None
    if buscar:
        like = f"%{buscar}%"
        resultados = q(
            """SELECT id, nombre, titular FROM usuarios
               WHERE id <> %s AND (nombre ILIKE %s OR COALESCE(titular, '') ILIKE %s)
               LIMIT 10""",
            (u, like, like),
        )

    return render_template(
        "red.html",
        contactos=contactos,
        similares=similares,
        resultados=resultados,
        buscar=buscar,
        ids_con={c["id"] for c in contactos},
        otro=otro,
        otro_nombre=next((p["nombre"] for p in personas if p["id"] == otro), None) if otro else None,
        comunes=q(S["comunes"], {"u": u, "o": otro}) if otro else None,
        destino=destino,
        ruta=ruta,
        personas=personas,
        empresas=empresas,
    )


@app.route("/empleos")
@login
def pagina_empleos():
    return render_template(
        "empleos.html",
        ofertas=empleos(session["uid"]),
        empresas=q("SELECT id, nombre FROM empresas ORDER BY nombre"),
        habs=q("SELECT id, nombre FROM habilidades ORDER BY nombre"),
    )


@app.route("/proyectos")
@login
def proyectos():
    u = session["uid"]
    ps = q(
        """SELECT p.id, p.nombre, p.descripcion, p.estado,
                  COUNT(DISTINCT pp.usuario_id)::INT AS miembros,
                  COALESCE(MAX(CASE WHEN pp.usuario_id = %s THEN 1 ELSE 0 END), 0) AS soy
           FROM proyectos p
           LEFT JOIN participacion_proyecto pp ON pp.proyecto_id = p.id
           GROUP BY p.id
           ORDER BY p.id""",
        (u,),
    )
    for p in ps:
        p["tec"] = q(
            """SELECT h.nombre FROM proyecto_tecnologia pt
               JOIN habilidades h ON h.id = pt.habilidad_id
               WHERE pt.proyecto_id = %s""",
            (p["id"],),
        )
        p["rel"] = q(S["proyectos_rel"], {"p": p["id"]})
        p["colab"] = q(S["colaboradores"], {"p": p["id"]})
    return render_template("proyectos.html", ps=ps, habs=q("SELECT id, nombre FROM habilidades ORDER BY nombre"))


@app.route("/analitica")
@login
def analitica():
    tot = {
        "usuarios": q1("SELECT COUNT(*)::INT AS c FROM usuarios")["c"],
        "conexiones": q1("SELECT COUNT(*)::INT AS c FROM conexiones")["c"],
        "empresas": q1("SELECT COUNT(*)::INT AS c FROM empresas")["c"],
        "ofertas": q1("SELECT COUNT(*)::INT AS c FROM ofertas")["c"],
        "habilidades": q1("SELECT COUNT(*)::INT AS c FROM habilidades")["c"],
        "proyectos": q1("SELECT COUNT(*)::INT AS c FROM proyectos")["c"],
    }
    extra = {
        "modalidad": q(
            "SELECT COALESCE(modalidad, 'Sin indicar') AS nombre, COUNT(*)::INT AS n FROM ofertas GROUP BY 1 ORDER BY n DESC"
        ),
        "ciudades": q(
            "SELECT COALESCE(ciudad, 'Sin ciudad') AS nombre, COUNT(*)::INT AS n FROM usuarios GROUP BY 1 ORDER BY n DESC LIMIT 6"
        ),
        "estados": q(
            "SELECT COALESCE(estado, 'Activo') AS nombre, COUNT(*)::INT AS n FROM proyectos GROUP BY 1 ORDER BY n DESC"
        ),
        "empresas": q(
            """SELECT e.id, e.nombre,
                      COUNT(DISTINCT o.id)::INT AS ofertas,
                      COUNT(DISTINCT el.usuario_id)::INT AS equipo,
                      COUNT(DISTINCT (post.usuario_id, post.oferta_id))::INT AS postulaciones
               FROM empresas e
               LEFT JOIN ofertas o ON o.empresa_id = e.id
               LEFT JOIN experiencia_laboral el ON el.empresa_id = e.id
               LEFT JOIN postulaciones post ON post.oferta_id = o.id
               GROUP BY e.id
               ORDER BY postulaciones DESC, ofertas DESC
               LIMIT 5"""
        ),
        "puentes": q(
            """SELECT u.id, u.nombre, u.titular,
                      COUNT(DISTINCT uc2.comunidad_id)::INT AS comunidades
               FROM conexiones c
               JOIN usuarios u ON (u.id = c.usuario_a_id OR u.id = c.usuario_b_id)
               JOIN usuarios v ON (v.id = CASE WHEN c.usuario_a_id = u.id THEN c.usuario_b_id ELSE c.usuario_a_id END)
               JOIN usuario_comunidad uc1 ON uc1.usuario_id = u.id
               JOIN usuario_comunidad uc2 ON uc2.usuario_id = v.id
               WHERE uc1.comunidad_id <> uc2.comunidad_id
               GROUP BY u.id
               ORDER BY comunidades DESC, u.nombre
               LIMIT 5"""
        ),
    }
    n, m = tot["usuarios"], tot["conexiones"]
    tot["densidad"] = round(100 * 2 * m / (n * (n - 1)), 1) if n > 1 else 0
    tot["promedio"] = round(2 * m / n, 1) if n else 0
    return render_template(
        "analitica.html",
        infl=q(S["influyentes"]),
        demanda=q(S["demanda"]),
        comu=comunidades(),
        tm=tot["ofertas"],
        tot=tot,
        extra=extra,
    )


@app.route("/grafo")
@login
def pagina_grafo():
    return render_template("grafo.html")


@app.route("/api/grafo")
@login
def api_grafo():
    nodos = q(
        """SELECT 'Usuario' AS tipo, id, nombre, titular AS detalle FROM usuarios
           UNION ALL
           SELECT 'Empresa', id, nombre, sector FROM empresas
           UNION ALL
           SELECT 'Habilidad', id, nombre, NULL FROM habilidades
           UNION ALL
           SELECT 'Proyecto', id, nombre, estado FROM proyectos
           UNION ALL
           SELECT 'Oferta', id, titulo, modalidad FROM ofertas"""
    )
    aristas = q(
        """SELECT 'Usuario' AS ta, usuario_a_id AS ia, 'CONECTA_CON' AS rel, 'Usuario' AS tb, usuario_b_id AS ib FROM conexiones
           UNION ALL
           SELECT 'Usuario', usuario_id, 'TIENE_HABILIDAD', 'Habilidad', habilidad_id FROM usuario_habilidad
           UNION ALL
           SELECT 'Usuario', usuario_id, 'TRABAJA_EN', 'Empresa', empresa_id FROM experiencia_laboral
           UNION ALL
           SELECT 'Empresa', empresa_id, 'PUBLICA', 'Oferta', id FROM ofertas
           UNION ALL
           SELECT 'Oferta', oferta_id, 'REQUIERE', 'Habilidad', habilidad_id FROM oferta_habilidad
           UNION ALL
           SELECT 'Usuario', usuario_id, 'POSTULA_A', 'Oferta', oferta_id FROM postulaciones
           UNION ALL
           SELECT 'Usuario', usuario_id, 'PARTICIPA_EN', 'Proyecto', proyecto_id FROM participacion_proyecto
           UNION ALL
           SELECT 'Proyecto', proyecto_id, 'USA_TECNOLOGIA', 'Habilidad', habilidad_id FROM proyecto_tecnologia"""
    )
    return jsonify(nodos=nodos, aristas=aristas, yo=session["uid"])


@app.route("/api/mired")
@login
def api_mired():
    """Mi red a 2 saltos desde PostgreSQL."""
    u = session["uid"]
    nodos = q(
        """WITH c1 AS (
               SELECT CASE WHEN usuario_a_id = %(u)s THEN usuario_b_id ELSE usuario_a_id END AS id
               FROM conexiones WHERE usuario_a_id = %(u)s OR usuario_b_id = %(u)s
           ),
           c2 AS (
               SELECT DISTINCT CASE WHEN c.usuario_a_id = c1.id THEN c.usuario_b_id ELSE c.usuario_a_id END AS id
               FROM c1
               JOIN conexiones c ON c.usuario_a_id = c1.id OR c.usuario_b_id = c1.id
               WHERE CASE WHEN c.usuario_a_id = c1.id THEN c.usuario_b_id ELSE c.usuario_a_id END <> %(u)s
                 AND CASE WHEN c.usuario_a_id = c1.id THEN c.usuario_b_id ELSE c.usuario_a_id END NOT IN (SELECT id FROM c1)
           ),
           alcance AS (
               SELECT %(u)s AS id, 0 AS grado
               UNION
               SELECT id, 1 FROM c1
               UNION
               SELECT id, 2 FROM c2
           )
           SELECT u.id, u.nombre, u.titular, a.grado, u.total_conexiones AS grado_total,
                  COALESCE((SELECT ARRAY_AGG(h.nombre ORDER BY h.nombre)
                            FROM usuario_habilidad uh JOIN habilidades h ON h.id = uh.habilidad_id
                            WHERE uh.usuario_id = u.id LIMIT 3), ARRAY[]::VARCHAR[]) AS habilidades
           FROM alcance a
           JOIN usuarios u ON u.id = a.id""",
        {"u": u},
    )
    ids = [n["id"] for n in nodos]
    aristas = (
        q(
            "SELECT usuario_a_id AS a, usuario_b_id AS b FROM conexiones WHERE usuario_a_id = ANY(%s) AND usuario_b_id = ANY(%s)",
            (ids, ids),
        )
        if ids
        else []
    )
    return jsonify(nodos=nodos, aristas=aristas, yo=u)


# ---------- acciones web (formularios) ----------
@app.post("/perfil/editar")
@login
def editar():
    f = request.form
    x(
        "UPDATE usuarios SET nombre = %s, titular = %s, ciudad = %s, bio = %s WHERE id = %s",
        (
            f["nombre"].strip()[:80] or "Sin nombre",
            f.get("titular", "").strip()[:120],
            f.get("ciudad", "").strip()[:60],
            f.get("bio", "").strip()[:500],
            session["uid"],
        ),
    )
    return volver("Perfil actualizado.")


@app.post("/perfil/eliminar")
@login
def eliminar():
    x("DELETE FROM usuarios WHERE id = %s", (session["uid"],))
    session.clear()
    flash("Tu cuenta fue eliminada.", "ok")
    return redirect("/")


@app.post("/conectar/<int:id>")
@login
def conectar(id):
    if id != session["uid"]:
        x("CALL sp_conectar_usuarios(%s, %s)", (session["uid"], id))
    return volver("Ahora están conectados.")


@app.post("/desconectar/<int:id>")
@login
def desconectar(id):
    x(
        "DELETE FROM conexiones WHERE usuario_a_id = LEAST(%s, %s) AND usuario_b_id = GREATEST(%s, %s)",
        (session["uid"], id, session["uid"], id),
    )
    return volver("Conexión eliminada.")


@app.post("/habilidad/agregar")
@login
def hab_agregar():
    n = request.form["nombre"].strip()[:40]
    if n:
        h = q1("SELECT id FROM habilidades WHERE LOWER(nombre) = LOWER(%s)", (n,))
        hid = h["id"] if h else x_ret("INSERT INTO habilidades (nombre) VALUES (%s) RETURNING id", (n,))["id"]
        x(
            "INSERT INTO usuario_habilidad (usuario_id, habilidad_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (session["uid"], hid),
        )
    return volver("Habilidad agregada.")


@app.post("/habilidad/quitar/<int:id>")
@login
def hab_quitar(id):
    x("DELETE FROM usuario_habilidad WHERE usuario_id = %s AND habilidad_id = %s", (session["uid"], id))
    return volver()


@app.post("/trabajo/agregar")
@login
def trabajo_agregar():
    f = request.form
    x(
        """INSERT INTO experiencia_laboral (usuario_id, empresa_id, cargo)
           VALUES (%s, %s, %s)
           ON CONFLICT (usuario_id, empresa_id) DO UPDATE SET cargo = EXCLUDED.cargo""",
        (session["uid"], int(f["empresa_id"]), f.get("cargo", "")),
    )
    return volver("Experiencia agregada.")


@app.post("/trabajo/quitar/<int:id>")
@login
def trabajo_quitar(id):
    x("DELETE FROM experiencia_laboral WHERE usuario_id = %s AND empresa_id = %s", (session["uid"], id))
    return volver()


@app.post("/proyecto/crear")
@login
def proyecto_crear():
    f = request.form
    row = x_ret(
        "INSERT INTO proyectos (nombre, descripcion) VALUES (%s, %s) RETURNING id",
        (f["nombre"].strip(), f.get("descripcion", "")),
    )
    pid = row["id"]
    x(
        "INSERT INTO participacion_proyecto (usuario_id, proyecto_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
        (session["uid"], pid),
    )
    for hid in f.getlist("hab"):
        x(
            "INSERT INTO proyecto_tecnologia (proyecto_id, habilidad_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (pid, int(hid)),
        )
    return volver("Proyecto creado.")


@app.post("/proyecto/unirse/<int:id>")
@login
def proyecto_unirse(id):
    x(
        "INSERT INTO participacion_proyecto (usuario_id, proyecto_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
        (session["uid"], id),
    )
    return volver("Te uniste al proyecto.")


@app.post("/oferta/crear")
@login
def oferta_crear():
    f = request.form
    eid = int(f["empresa_id"]) if f.get("empresa_id") else None
    if f.get("empresa_nueva", "").strip():
        eid = x_ret(
            "INSERT INTO empresas (nombre, sector, ciudad) VALUES (%s, %s, %s) RETURNING id",
            (f["empresa_nueva"].strip(), f.get("sector", ""), f.get("ciudad_emp", "")),
        )["id"]
    if not eid:
        return volver("Elige una empresa o escribe el nombre de una nueva.", "err")
    hab_ids = [int(h) for h in f.getlist("hab")]
    x_ret(
        "CALL sp_crear_oferta_con_requisitos(%s, %s, %s, %s, %s, %s, %s, NULL)",
        (eid, f["titulo"], f.get("descripcion", ""), "Hibrido", "", "", hab_ids),
    )
    return volver("Oferta publicada.")


@app.post("/postular/<int:id>")
@login
def postular(id):
    x("CALL sp_postular_oferta(%s, %s)", (session["uid"], id))
    return volver("Postulación enviada.")


# ---------- API REST v1 (CRUD + Lógica Programable PostgreSQL) ----------
@app.get("/api/health")
def api_health():
    try:
        ok = healthcheck()
        return jsonify(status="ok" if ok else "error", database="postgresql"), 200 if ok else 503
    except Exception as exc:
        return jsonify(status="error", detail=str(exc)), 503


# --- Usuarios CRUD ---
@app.get("/api/v1/usuarios")
def api_usuarios_list():
    ciudad = request.args.get("ciudad", "").strip()
    buscar = request.args.get("q", "").strip()
    clauses, params = [], []
    if ciudad:
        clauses.append("ciudad ILIKE %s")
        params.append(ciudad)
    if buscar:
        clauses.append("(nombre ILIKE %s OR titular ILIKE %s)")
        params.extend([f"%{buscar}%", f"%{buscar}%"])
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = q(
        f"""SELECT id, nombre, email, titular, ciudad, experiencia,
                   total_conexiones, total_habilidades, total_postulaciones, total_proyectos
            FROM vw_perfiles_resumen {where} ORDER BY id""",
        tuple(params),
    )
    return jsonify(data=rows, total=len(rows))


@app.get("/api/v1/usuarios/<int:id>")
def api_usuario_get(id):
    row = q1("SELECT * FROM vw_perfiles_resumen WHERE id = %s", (id,))
    if not row:
        return jsonify(error="Usuario no encontrado"), 404
    row["habilidades"] = q(
        """SELECT h.id, h.nombre, uh.nivel
           FROM usuario_habilidad uh JOIN habilidades h ON h.id = uh.habilidad_id
           WHERE uh.usuario_id = %s ORDER BY h.nombre""",
        (id,),
    )
    return jsonify(data=row)


@app.post("/api/v1/usuarios")
def api_usuario_create():
    data = request.get_json(silent=True) or {}
    nombre = (data.get("nombre") or "").strip()
    email = (data.get("email") or "").strip().lower()
    clave = data.get("clave") or ""
    if not nombre or not email or len(clave) < 6:
        return jsonify(error="Se requieren nombre, email válido y clave de al menos 6 caracteres"), 400
    if q1("SELECT id FROM usuarios WHERE email = %s", (email,)):
        return jsonify(error="Ya existe un usuario con ese correo"), 409
    row = x_ret(
        """INSERT INTO usuarios (nombre, email, clave, titular, ciudad, bio, experiencia)
           VALUES (%s, %s, %s, %s, %s, %s, %s)
           RETURNING id, nombre, email, titular, ciudad, experiencia""",
        (
            nombre[:80],
            email[:120],
            generate_password_hash(clave),
            (data.get("titular") or "")[:120],
            (data.get("ciudad") or "")[:60],
            data.get("bio") or "",
            int(data.get("experiencia") or 0),
        ),
    )
    return jsonify(data=row), 201


@app.put("/api/v1/usuarios/<int:id>")
def api_usuario_update(id):
    if not q1("SELECT id FROM usuarios WHERE id = %s", (id,)):
        return jsonify(error="Usuario no encontrado"), 404
    data = request.get_json(silent=True) or {}
    row = x_ret(
        """UPDATE usuarios
           SET nombre = COALESCE(%s, nombre),
               titular = COALESCE(%s, titular),
               ciudad = COALESCE(%s, ciudad),
               bio = COALESCE(%s, bio),
               experiencia = COALESCE(%s, experiencia)
           WHERE id = %s
           RETURNING id, nombre, email, titular, ciudad, bio, experiencia, actualizado_en""",
        (
            data.get("nombre"),
            data.get("titular"),
            data.get("ciudad"),
            data.get("bio"),
            data.get("experiencia"),
            id,
        ),
    )
    return jsonify(data=row)


@app.delete("/api/v1/usuarios/<int:id>")
def api_usuario_delete(id):
    row = x_ret("DELETE FROM usuarios WHERE id = %s RETURNING id", (id,))
    if not row:
        return jsonify(error="Usuario no encontrado"), 404
    return jsonify(deleted=row["id"])


# --- Ofertas CRUD ---
@app.get("/api/v1/ofertas")
def api_ofertas_list():
    uid = request.args.get("usuario_id", type=int)
    if uid:
        rows = q(
            """SELECT v.*, fn_compatibilidad_oferta(%s, v.id) AS compatibilidad_pct
               FROM vw_ofertas_completas v
               ORDER BY compatibilidad_pct DESC, v.id DESC""",
            (uid,),
        )
    else:
        rows = q("SELECT * FROM vw_ofertas_completas ORDER BY id DESC")
    return jsonify(data=rows, total=len(rows))


@app.get("/api/v1/ofertas/<int:id>")
def api_oferta_get(id):
    row = q1("SELECT * FROM vw_ofertas_completas WHERE id = %s", (id,))
    if not row:
        return jsonify(error="Oferta no encontrada"), 404
    return jsonify(data=row)


@app.post("/api/v1/ofertas")
def api_oferta_create():
    data = request.get_json(silent=True) or {}
    empresa_id = data.get("empresa_id")
    titulo = (data.get("titulo") or "").strip()
    if not empresa_id or not titulo:
        return jsonify(error="Se requieren empresa_id y titulo"), 400
    try:
        res = x_ret(
            "CALL sp_crear_oferta_con_requisitos(%s, %s, %s, %s, %s, %s, %s, NULL)",
            (
                int(empresa_id),
                titulo[:120],
                data.get("descripcion") or "",
                data.get("modalidad") or "Hibrido",
                data.get("salario") or "",
                data.get("ciudad") or "",
                [int(h) for h in (data.get("habilidades") or [])],
            ),
        )
        oferta = q1("SELECT * FROM vw_ofertas_completas WHERE id = %s", (res["p_oferta_id"],))
        return jsonify(data=oferta), 201
    except Exception as exc:
        return jsonify(error=_limpio(exc)), 400


@app.put("/api/v1/ofertas/<int:id>")
def api_oferta_update(id):
    if not q1("SELECT id FROM ofertas WHERE id = %s", (id,)):
        return jsonify(error="Oferta no encontrada"), 404
    data = request.get_json(silent=True) or {}
    row = x_ret(
        """UPDATE ofertas
           SET titulo = COALESCE(%s, titulo),
               descripcion = COALESCE(%s, descripcion),
               modalidad = COALESCE(%s, modalidad),
               salario = COALESCE(%s, salario),
               ciudad = COALESCE(%s, ciudad)
           WHERE id = %s
           RETURNING *""",
        (data.get("titulo"), data.get("descripcion"), data.get("modalidad"), data.get("salario"), data.get("ciudad"), id),
    )
    return jsonify(data=row)


@app.delete("/api/v1/ofertas/<int:id>")
def api_oferta_delete(id):
    row = x_ret("DELETE FROM ofertas WHERE id = %s RETURNING id", (id,))
    if not row:
        return jsonify(error="Oferta no encontrada"), 404
    return jsonify(deleted=row["id"])


# --- Postulaciones CRUD (procedimiento + triggers de auditoría y conteo) ---
@app.get("/api/v1/postulaciones")
def api_postulaciones_list():
    uid = request.args.get("usuario_id", type=int)
    oid = request.args.get("oferta_id", type=int)
    clauses, params = [], []
    if uid:
        clauses.append("p.usuario_id = %s")
        params.append(uid)
    if oid:
        clauses.append("p.oferta_id = %s")
        params.append(oid)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = q(
        f"""SELECT p.usuario_id, u.nombre AS usuario, p.oferta_id, o.titulo AS oferta,
                   e.nombre AS empresa, p.estado, p.fecha_postulacion,
                   fn_compatibilidad_oferta(p.usuario_id, p.oferta_id) AS compatibilidad_pct
            FROM postulaciones p
            JOIN usuarios u ON u.id = p.usuario_id
            JOIN ofertas o ON o.id = p.oferta_id
            JOIN empresas e ON e.id = o.empresa_id
            {where}
            ORDER BY p.fecha_postulacion DESC""",
        tuple(params),
    )
    return jsonify(data=rows, total=len(rows))


def _limpio(exc):
    """Quita los detalles internos de PostgreSQL (CONTEXT: ...) de los mensajes de error."""
    return str(exc).split("\nCONTEXT")[0].strip()


@app.post("/api/v1/postulaciones")
def api_postulacion_create():
    data = request.get_json(silent=True) or {}
    uid = data.get("usuario_id")
    oid = data.get("oferta_id")
    if not uid or not oid:
        return jsonify(error="Se requieren usuario_id y oferta_id"), 400
    if q1("SELECT 1 AS ok FROM postulaciones WHERE usuario_id = %s AND oferta_id = %s", (int(uid), int(oid))):
        return jsonify(error="Este usuario ya se postuló a esta oferta"), 409
    try:
        x("CALL sp_postular_oferta(%s, %s, %s)", (int(uid), int(oid), data.get("estado") or "Enviada"))
        row = q1("SELECT * FROM postulaciones WHERE usuario_id = %s AND oferta_id = %s", (int(uid), int(oid)))
        return jsonify(data=row), 201
    except Exception as exc:
        return jsonify(error=_limpio(exc)), 400


@app.patch("/api/v1/postulaciones/<int:usuario_id>/<int:oferta_id>")
def api_postulacion_update(usuario_id, oferta_id):
    data = request.get_json(silent=True) or {}
    estado = (data.get("estado") or "").strip()
    if not estado:
        return jsonify(error="Se requiere el campo estado"), 400
    row = x_ret(
        "UPDATE postulaciones SET estado = %s WHERE usuario_id = %s AND oferta_id = %s RETURNING *",
        (estado[:30], usuario_id, oferta_id),
    )
    if not row:
        return jsonify(error="Postulación no encontrada"), 404
    return jsonify(data=row)


@app.delete("/api/v1/postulaciones/<int:usuario_id>/<int:oferta_id>")
def api_postulacion_delete(usuario_id, oferta_id):
    row = x_ret(
        "DELETE FROM postulaciones WHERE usuario_id = %s AND oferta_id = %s RETURNING usuario_id, oferta_id",
        (usuario_id, oferta_id),
    )
    if not row:
        return jsonify(error="Postulación no encontrada"), 404
    return jsonify(deleted=row)


# --- Conexiones y distancia en red ---
@app.post("/api/v1/conexiones")
def api_conexion_create():
    data = request.get_json(silent=True) or {}
    a, b = data.get("usuario_a_id"), data.get("usuario_b_id")
    if not a or not b:
        return jsonify(error="Se requieren usuario_a_id y usuario_b_id"), 400
    try:
        x("CALL sp_conectar_usuarios(%s, %s)", (int(a), int(b)))
        return jsonify(status="conectados", usuario_a_id=min(int(a), int(b)), usuario_b_id=max(int(a), int(b))), 201
    except Exception as exc:
        return jsonify(error=_limpio(exc)), 400


@app.delete("/api/v1/conexiones/<int:usuario_a>/<int:usuario_b>")
def api_conexion_delete(usuario_a, usuario_b):
    row = x_ret(
        """DELETE FROM conexiones
           WHERE usuario_a_id = LEAST(%s, %s) AND usuario_b_id = GREATEST(%s, %s)
           RETURNING usuario_a_id, usuario_b_id""",
        (usuario_a, usuario_b, usuario_a, usuario_b),
    )
    if not row:
        return jsonify(error="Conexión no encontrada"), 404
    return jsonify(deleted=row)


@app.get("/api/v1/red/distancia")
def api_red_distancia():
    origen = request.args.get("origen", type=int)
    destino = request.args.get("destino", type=int)
    if not origen or not destino:
        return jsonify(error="Se requieren parámetros origen y destino"), 400
    row = q1(
        """SELECT fn_grado_conexion(%s, %s) AS grado_separacion,
                  fn_conexiones_comunes(%s, %s) AS conexiones_comunes""",
        (origen, destino, origen, destino),
    )
    return jsonify(origen=origen, destino=destino, **row)


@app.get("/api/v1/auditoria")
def api_auditoria():
    rows = q("SELECT id, tabla_afectada, accion, usuario_id, detalle, fecha_evento FROM auditoria_eventos ORDER BY id DESC LIMIT 50")
    return jsonify(data=rows, total=len(rows))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)), debug=os.getenv("FLASK_DEBUG", "0") == "1")
