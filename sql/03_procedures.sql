-- NexoPro · Proyecto Final Bases de Datos (PostgreSQL)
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
