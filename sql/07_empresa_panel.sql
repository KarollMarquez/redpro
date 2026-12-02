-- ============================================================================
-- NexoPro · Modo empresa (migración idempotente)
-- Se puede ejecutar sobre una base existente sin borrar datos.
-- ============================================================================

-- Cuenta de empresa dentro de usuarios
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS rol VARCHAR(20) NOT NULL DEFAULT 'candidato';
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS empresa_id INTEGER;
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS cargo_empresa VARCHAR(100) DEFAULT '';

-- Perfil corporativo
ALTER TABLE empresas ADD COLUMN IF NOT EXISTS sitio_web VARCHAR(200) DEFAULT '';
ALTER TABLE empresas ADD COLUMN IF NOT EXISTS fundada VARCHAR(20) DEFAULT '';

-- Gestión de ofertas y proceso de selección
ALTER TABLE ofertas ADD COLUMN IF NOT EXISTS activa BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE postulaciones ADD COLUMN IF NOT EXISTS nota_empresa TEXT DEFAULT '';

-- Llave foránea de la cuenta de empresa (si no existe)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_usuarios_empresa'
    ) THEN
        ALTER TABLE usuarios
            ADD CONSTRAINT fk_usuarios_empresa
            FOREIGN KEY (empresa_id) REFERENCES empresas(id) ON DELETE SET NULL;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_ofertas_activa  ON ofertas(activa);
CREATE INDEX IF NOT EXISTS idx_usuarios_empresa ON usuarios(empresa_id);

-- Vista de ofertas con estado de publicación
-- Se recrea porque las bases antiguas tienen la vista sin la columna `activa`
-- y PostgreSQL no permite cambiar el orden de columnas con CREATE OR REPLACE.
DROP VIEW IF EXISTS vw_ofertas_completas CASCADE;
CREATE VIEW vw_ofertas_completas AS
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

-- Cuentas demo de empresa (contraseña: demo123)
-- Se insertan sin id fijo para no chocar con usuarios existentes; si el correo
-- ya existe se actualiza a cuenta de empresa para poder probar el panel.
INSERT INTO usuarios (nombre, email, clave, titular, ciudad, bio, experiencia, rol, empresa_id, cargo_empresa)
SELECT v.nombre, v.email, v.clave, v.titular, v.ciudad, v.bio, 0, 'empresa', v.empresa_id, v.cargo
FROM (VALUES
    ('TechCaribe Talento', 'talento@techcaribe.com',
     'scrypt:32768:8:1$9kSfhxcZQk7Sf49u$95e6fe0658bcefd2e6babc1d82192c343ccff98b3b04ca938196f48ee1b7a2f2ff8ce54bbbcb65b8efbb46b6811bf9851308ba94ba4a696e1bb1942adbf77397',
     'Líder de Talento', 'Barranquilla', 'Equipo de talento de TechCaribe.', 1, 'Líder de Talento'),
    ('DataNorte Talento', 'talento@datanorte.com',
     'scrypt:32768:8:1$9kSfhxcZQk7Sf49u$95e6fe0658bcefd2e6babc1d82192c343ccff98b3b04ca938196f48ee1b7a2f2ff8ce54bbbcb65b8efbb46b6811bf9851308ba94ba4a696e1bb1942adbf77397',
     'Reclutamiento y cultura', 'Bogotá', 'Equipo de talento de DataNorte.', 2, 'Reclutadora'),
    ('Nube Andina Talento', 'talento@nubeandina.com',
     'scrypt:32768:8:1$9kSfhxcZQk7Sf49u$95e6fe0658bcefd2e6babc1d82192c343ccff98b3b04ca938196f48ee1b7a2f2ff8ce54bbbcb65b8efbb46b6811bf9851308ba94ba4a696e1bb1942adbf77397',
     'People Partner', 'Bogotá', 'Equipo de talento de Nube Andina.', 5, 'People Partner')
) AS v(nombre, email, clave, titular, ciudad, bio, empresa_id, cargo)
JOIN empresas e ON e.id = v.empresa_id
ON CONFLICT (email) DO UPDATE
SET rol = 'empresa',
    empresa_id = EXCLUDED.empresa_id,
    cargo_empresa = EXCLUDED.cargo_empresa;

SELECT setval(pg_get_serial_sequence('usuarios', 'id'), COALESCE((SELECT MAX(id) FROM usuarios), 1));
