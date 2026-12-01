-- ============================================================================
-- RedPro - Lógica Programable en PostgreSQL
-- Funciones, Procedimientos Almacenados, Vistas y Triggers
-- ============================================================================

-- ============================================================================
-- 1. FUNCIONES (Mínimo 2 requeridas -> 3 definidas)
-- ============================================================================

-- Función 1: Porcentaje de compatibilidad entre un usuario y una oferta (0..100)
CREATE OR REPLACE FUNCTION fn_compatibilidad_oferta(p_usuario_id INT, p_oferta_id INT)
RETURNS INT
LANGUAGE plpgsql
STABLE
AS $$
DECLARE
    v_total_req INT;
    v_cumple    INT;
BEGIN
    SELECT COUNT(*) INTO v_total_req
    FROM oferta_habilidad
    WHERE oferta_id = p_oferta_id;

    IF v_total_req = 0 THEN
        RETURN 0;
    END IF;

    SELECT COUNT(*) INTO v_cumple
    FROM oferta_habilidad oh
    JOIN usuario_habilidad uh
      ON uh.habilidad_id = oh.habilidad_id
     AND uh.usuario_id = p_usuario_id
    WHERE oh.oferta_id = p_oferta_id;

    RETURN ROUND((v_cumple::NUMERIC * 100) / v_total_req)::INT;
END;
$$;

-- Función 2: Cantidad de contactos en común entre dos usuarios
CREATE OR REPLACE FUNCTION fn_conexiones_comunes(p_usuario_a INT, p_usuario_b INT)
RETURNS INT
LANGUAGE sql
STABLE
AS $$
    WITH vecinos_a AS (
        SELECT CASE WHEN usuario_a_id = p_usuario_a THEN usuario_b_id ELSE usuario_a_id END AS uid
        FROM conexiones
        WHERE usuario_a_id = p_usuario_a OR usuario_b_id = p_usuario_a
    ),
    vecinos_b AS (
        SELECT CASE WHEN usuario_a_id = p_usuario_b THEN usuario_b_id ELSE usuario_a_id END AS uid
        FROM conexiones
        WHERE usuario_a_id = p_usuario_b OR usuario_b_id = p_usuario_b
    )
    SELECT COUNT(*)::INT
    FROM vecinos_a a
    JOIN vecinos_b b ON a.uid = b.uid
    WHERE a.uid <> p_usuario_a AND a.uid <> p_usuario_b;
$$;

-- Función 3: Grado de separación (camino más corto en red de conexiones) con CTE recursivo
CREATE OR REPLACE FUNCTION fn_grado_conexion(p_origen INT, p_destino INT)
RETURNS INT
LANGUAGE sql
STABLE
AS $$
    WITH RECURSIVE bfs AS (
        SELECT p_origen AS uid, 0 AS grado, ARRAY[p_origen] AS camino
        UNION ALL
        SELECT
            CASE WHEN c.usuario_a_id = b.uid THEN c.usuario_b_id ELSE c.usuario_a_id END AS uid,
            b.grado + 1,
            b.camino || CASE WHEN c.usuario_a_id = b.uid THEN c.usuario_b_id ELSE c.usuario_a_id END
        FROM bfs b
        JOIN conexiones c
          ON c.usuario_a_id = b.uid OR c.usuario_b_id = b.uid
        WHERE b.grado < 6
          AND NOT (CASE WHEN c.usuario_a_id = b.uid THEN c.usuario_b_id ELSE c.usuario_a_id END = ANY(b.camino))
    )
    SELECT COALESCE(MIN(grado), -1)
    FROM bfs
    WHERE uid = p_destino;
$$;

-- ============================================================================
-- 2. VISTAS (Mínimo 2 requeridas -> 3 definidas combinando múltiples tablas)
-- ============================================================================

-- Vista 1: Ofertas completas con datos de empresa y habilidades requeridas
CREATE OR REPLACE VIEW vw_ofertas_completas AS
SELECT
    o.id,
    o.titulo,
    o.descripcion,
    o.modalidad,
    o.salario,
    o.ciudad AS ciudad_oferta,
    o.fecha,
    o.total_postulados,
    e.id AS empresa_id,
    e.nombre AS empresa,
    e.sector,
    e.tamano,
    e.ciudad AS ciudad_empresa,
    e.descripcion AS empresa_desc,
    COUNT(DISTINCT oh.habilidad_id)::INT AS total_requisitos,
    COALESCE(
        ARRAY_AGG(DISTINCT h.nombre ORDER BY h.nombre) FILTER (WHERE h.nombre IS NOT NULL),
        ARRAY[]::VARCHAR[]
    ) AS habilidades_requeridas
FROM ofertas o
JOIN empresas e ON e.id = o.empresa_id
LEFT JOIN oferta_habilidad oh ON oh.oferta_id = o.id
LEFT JOIN habilidades h ON h.id = oh.habilidad_id
GROUP BY o.id, e.id;

-- Vista 2: Resumen de perfiles profesionales (usuario + empresa actual + habilidades)
CREATE OR REPLACE VIEW vw_perfiles_resumen AS
SELECT
    u.id,
    u.nombre,
    u.email,
    u.titular,
    u.ciudad,
    u.bio,
    u.experiencia,
    u.total_conexiones,
    COUNT(DISTINCT uh.habilidad_id)::INT AS total_habilidades,
    COUNT(DISTINCT post.oferta_id)::INT AS total_postulaciones,
    COUNT(DISTINCT pp.proyecto_id)::INT AS total_proyectos
FROM usuarios u
LEFT JOIN usuario_habilidad uh ON uh.usuario_id = u.id
LEFT JOIN postulaciones post ON post.usuario_id = u.id
LEFT JOIN participacion_proyecto pp ON pp.usuario_id = u.id
GROUP BY u.id;

-- Vista 3: Feed de publicaciones enriquecido con datos del autor
CREATE OR REPLACE VIEW vw_feed_publicaciones AS
SELECT
    p.id,
    p.texto,
    p.tipo,
    p.fecha,
    u.id AS autor_id,
    u.nombre AS autor,
    u.titular,
    u.ciudad AS ciudad_autor
FROM publicaciones p
JOIN usuarios u ON u.id = p.usuario_id;

-- ============================================================================
-- 3. TRIGGERS (Mínimo 2 requeridos -> 4 definidos con propósito justificado)
-- ============================================================================

-- Trigger 1: Normalización de email y marca de actualización automática en usuarios
CREATE OR REPLACE FUNCTION trg_fn_usuario_normalizar()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.email := LOWER(TRIM(NEW.email));
    NEW.actualizado_en := NOW();
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_usuario_normalizar
BEFORE INSERT OR UPDATE ON usuarios
FOR EACH ROW
EXECUTE FUNCTION trg_fn_usuario_normalizar();

-- Trigger 2: Auditoría automática de postulaciones (INSERT / UPDATE / DELETE)
CREATE OR REPLACE FUNCTION trg_fn_auditoria_postulaciones()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        INSERT INTO auditoria_eventos (tabla_afectada, accion, usuario_id, detalle)
        VALUES ('postulaciones', 'INSERT', NEW.usuario_id,
                format('Usuario %s se postuló a la oferta %s (estado: %s)', NEW.usuario_id, NEW.oferta_id, NEW.estado));
        RETURN NEW;
    ELSIF TG_OP = 'UPDATE' THEN
        INSERT INTO auditoria_eventos (tabla_afectada, accion, usuario_id, detalle)
        VALUES ('postulaciones', 'UPDATE', NEW.usuario_id,
                format('Postulación usuario %s -> oferta %s cambió de %s a %s', NEW.usuario_id, NEW.oferta_id, OLD.estado, NEW.estado));
        RETURN NEW;
    ELSIF TG_OP = 'DELETE' THEN
        INSERT INTO auditoria_eventos (tabla_afectada, accion, usuario_id, detalle)
        VALUES ('postulaciones', 'DELETE', OLD.usuario_id,
                format('Usuario %s retiró postulación de la oferta %s', OLD.usuario_id, OLD.oferta_id));
        RETURN OLD;
    END IF;
    RETURN NULL;
END;
$$;

CREATE TRIGGER trg_auditoria_postulaciones
AFTER INSERT OR UPDATE OR DELETE ON postulaciones
FOR EACH ROW
EXECUTE FUNCTION trg_fn_auditoria_postulaciones();

-- Trigger 3: Actualización automática del contador de postulados en ofertas
CREATE OR REPLACE FUNCTION trg_fn_contador_postulados()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        UPDATE ofertas SET total_postulados = total_postulados + 1 WHERE id = NEW.oferta_id;
        RETURN NEW;
    ELSIF TG_OP = 'DELETE' THEN
        UPDATE ofertas SET total_postulados = GREATEST(0, total_postulados - 1) WHERE id = OLD.oferta_id;
        RETURN OLD;
    END IF;
    RETURN NULL;
END;
$$;

CREATE TRIGGER trg_actualizar_contador_postulados
AFTER INSERT OR DELETE ON postulaciones
FOR EACH ROW
EXECUTE FUNCTION trg_fn_contador_postulados();

-- Trigger 4: Actualización automática del contador de conexiones en ambos usuarios
CREATE OR REPLACE FUNCTION trg_fn_contador_conexiones()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        UPDATE usuarios SET total_conexiones = total_conexiones + 1
        WHERE id IN (NEW.usuario_a_id, NEW.usuario_b_id);
        RETURN NEW;
    ELSIF TG_OP = 'DELETE' THEN
        UPDATE usuarios SET total_conexiones = GREATEST(0, total_conexiones - 1)
        WHERE id IN (OLD.usuario_a_id, OLD.usuario_b_id);
        RETURN OLD;
    END IF;
    RETURN NULL;
END;
$$;

CREATE TRIGGER trg_actualizar_contador_conexiones
AFTER INSERT OR DELETE ON conexiones
FOR EACH ROW
EXECUTE FUNCTION trg_fn_contador_conexiones();

-- ============================================================================
-- 4. PROCEDIMIENTOS ALMACENADOS CON TRANSACCIONES (Mínimo 2 -> 3 definidos)
-- ============================================================================

-- Procedimiento 1: Postular a una oferta con validación e inserción atómica
CREATE OR REPLACE PROCEDURE sp_postular_oferta(
    p_usuario_id INT,
    p_oferta_id  INT,
    p_estado     VARCHAR DEFAULT 'Enviada'
)
LANGUAGE plpgsql
AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM usuarios WHERE id = p_usuario_id) THEN
        RAISE EXCEPTION 'El usuario % no existe.', p_usuario_id;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM ofertas WHERE id = p_oferta_id) THEN
        RAISE EXCEPTION 'La oferta % no existe.', p_oferta_id;
    END IF;

    INSERT INTO postulaciones (usuario_id, oferta_id, estado)
    VALUES (p_usuario_id, p_oferta_id, COALESCE(NULLIF(TRIM(p_estado), ''), 'Enviada'))
    ON CONFLICT (usuario_id, oferta_id) DO NOTHING;
EXCEPTION
    WHEN OTHERS THEN
        RAISE;
END;
$$;

-- Procedimiento 2: Conectar dos usuarios manteniendo orden canónico y auditoría
CREATE OR REPLACE PROCEDURE sp_conectar_usuarios(
    p_usuario_a INT,
    p_usuario_b INT
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_menor INT;
    v_mayor INT;
BEGIN
    IF p_usuario_a = p_usuario_b THEN
        RAISE EXCEPTION 'Un usuario no puede conectarse consigo mismo.';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM usuarios WHERE id = p_usuario_a)
       OR NOT EXISTS (SELECT 1 FROM usuarios WHERE id = p_usuario_b) THEN
        RAISE EXCEPTION 'Uno o ambos usuarios no existen.';
    END IF;

    v_menor := LEAST(p_usuario_a, p_usuario_b);
    v_mayor := GREATEST(p_usuario_a, p_usuario_b);

    INSERT INTO conexiones (usuario_a_id, usuario_b_id)
    VALUES (v_menor, v_mayor)
    ON CONFLICT (usuario_a_id, usuario_b_id) DO NOTHING;

    INSERT INTO auditoria_eventos (tabla_afectada, accion, usuario_id, detalle)
    VALUES ('conexiones', 'CONNECT', p_usuario_a,
            format('Conexión establecida entre usuarios %s y %s', v_menor, v_mayor));
EXCEPTION
    WHEN OTHERS THEN
        RAISE;
END;
$$;

-- Procedimiento 3: Crear oferta y asociar sus habilidades requeridas atómicamente
CREATE OR REPLACE PROCEDURE sp_crear_oferta_con_requisitos(
    IN  p_empresa_id  INT,
    IN  p_titulo      VARCHAR,
    IN  p_descripcion TEXT,
    IN  p_modalidad   VARCHAR,
    IN  p_salario     VARCHAR,
    IN  p_ciudad      VARCHAR,
    IN  p_habilidades INT[],
    OUT p_oferta_id   INT
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_hab_id INT;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM empresas WHERE id = p_empresa_id) THEN
        RAISE EXCEPTION 'La empresa % no existe.', p_empresa_id;
    END IF;

    INSERT INTO ofertas (empresa_id, titulo, descripcion, modalidad, salario, ciudad)
    VALUES (
        p_empresa_id,
        TRIM(p_titulo),
        COALESCE(p_descripcion, ''),
        COALESCE(NULLIF(TRIM(p_modalidad), ''), 'Hibrido'),
        COALESCE(TRIM(p_salario), ''),
        COALESCE(TRIM(p_ciudad), '')
    )
    RETURNING id INTO p_oferta_id;

    IF p_habilidades IS NOT NULL THEN
        FOREACH v_hab_id IN ARRAY p_habilidades LOOP
            INSERT INTO oferta_habilidad (oferta_id, habilidad_id)
            VALUES (p_oferta_id, v_hab_id)
            ON CONFLICT DO NOTHING;
        END LOOP;
    END IF;

    INSERT INTO auditoria_eventos (tabla_afectada, accion, usuario_id, detalle)
    VALUES ('ofertas', 'INSERT', NULL,
            format('Nueva oferta %s (%s) creada para empresa %s', p_oferta_id, TRIM(p_titulo), p_empresa_id));
EXCEPTION
    WHEN OTHERS THEN
        RAISE;
END;
$$;
