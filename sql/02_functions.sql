-- NexoPro · Proyecto Final Bases de Datos (PostgreSQL)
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
