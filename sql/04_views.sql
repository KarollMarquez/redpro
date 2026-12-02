-- NexoPro · Proyecto Final Bases de Datos (PostgreSQL)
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
    o.activa,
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
