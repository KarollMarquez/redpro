-- ============================================================================
-- NexoPro - Esquema Relacional Normalizado (3FN) en PostgreSQL
-- Proyecto Final - Bases de Datos (Curso 2424)
-- ============================================================================

-- Limpieza ordenada para permitir re-ejecución idempotente en desarrollo
DROP TABLE IF EXISTS auditoria_eventos CASCADE;
DROP TABLE IF EXISTS usuario_comunidad CASCADE;
DROP TABLE IF EXISTS postulaciones CASCADE;
DROP TABLE IF EXISTS oferta_habilidad CASCADE;
DROP TABLE IF EXISTS proyecto_tecnologia CASCADE;
DROP TABLE IF EXISTS participacion_proyecto CASCADE;
DROP TABLE IF EXISTS conexiones CASCADE;
DROP TABLE IF EXISTS experiencia_laboral CASCADE;
DROP TABLE IF EXISTS usuario_habilidad CASCADE;
DROP TABLE IF EXISTS publicaciones CASCADE;
DROP TABLE IF EXISTS ofertas CASCADE;
DROP TABLE IF EXISTS proyectos CASCADE;
DROP TABLE IF EXISTS comunidades CASCADE;
DROP TABLE IF EXISTS habilidades CASCADE;
DROP TABLE IF EXISTS empresas CASCADE;
DROP TABLE IF EXISTS usuarios CASCADE;

-- 1. Usuarios (candidatos y cuentas de empresa)
CREATE TABLE usuarios (
    id               SERIAL PRIMARY KEY,
    nombre           VARCHAR(80)  NOT NULL,
    email            VARCHAR(120) NOT NULL UNIQUE,
    clave            VARCHAR(255) NOT NULL,
    titular          VARCHAR(120) DEFAULT '',
    ciudad           VARCHAR(60)  DEFAULT '',
    bio              TEXT         DEFAULT '',
    experiencia      INTEGER      NOT NULL DEFAULT 0 CHECK (experiencia >= 0),
    total_conexiones INTEGER      NOT NULL DEFAULT 0 CHECK (total_conexiones >= 0),
    rol              VARCHAR(20)  NOT NULL DEFAULT 'candidato' CHECK (rol IN ('candidato', 'empresa')),
    empresa_id       INTEGER,
    cargo_empresa    VARCHAR(100) DEFAULT '',
    creado_en        TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    actualizado_en   TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- 2. Empresas (perfil corporativo tipo LinkedIn)
CREATE TABLE empresas (
    id          SERIAL PRIMARY KEY,
    nombre      VARCHAR(100) NOT NULL,
    sector      VARCHAR(80)  DEFAULT '',
    tamano      VARCHAR(30)  DEFAULT '',
    ciudad      VARCHAR(60)  DEFAULT '',
    descripcion TEXT         DEFAULT '',
    sitio_web   VARCHAR(200) DEFAULT '',
    fundada     VARCHAR(20)  DEFAULT '',
    creado_en   TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- 3. Habilidades / Tecnologías
CREATE TABLE habilidades (
    id     SERIAL PRIMARY KEY,
    nombre VARCHAR(60) NOT NULL UNIQUE
);

-- 4. Comunidades
CREATE TABLE comunidades (
    id          SERIAL PRIMARY KEY,
    nombre      VARCHAR(80) NOT NULL UNIQUE,
    descripcion TEXT        DEFAULT ''
);

-- 5. Proyectos
CREATE TABLE proyectos (
    id          SERIAL PRIMARY KEY,
    nombre      VARCHAR(120) NOT NULL,
    descripcion TEXT         DEFAULT '',
    estado      VARCHAR(40)  NOT NULL DEFAULT 'En desarrollo',
    creado_en   TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- 6. Ofertas de empleo
CREATE TABLE ofertas (
    id               SERIAL PRIMARY KEY,
    empresa_id       INTEGER      NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
    titulo           VARCHAR(120) NOT NULL,
    descripcion      TEXT         DEFAULT '',
    modalidad        VARCHAR(40)  DEFAULT 'Hibrido',
    salario          VARCHAR(80)  DEFAULT '',
    ciudad           VARCHAR(60)  DEFAULT '',
    fecha            DATE         NOT NULL DEFAULT CURRENT_DATE,
    total_postulados INTEGER      NOT NULL DEFAULT 0 CHECK (total_postulados >= 0),
    activa           BOOLEAN      NOT NULL DEFAULT TRUE
);

-- 7. Publicaciones del feed
CREATE TABLE publicaciones (
    id         SERIAL PRIMARY KEY,
    usuario_id INTEGER     NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    texto      TEXT        NOT NULL CHECK (char_length(texto) <= 1000),
    tipo       VARCHAR(40) NOT NULL DEFAULT 'General',
    fecha      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 8. Habilidades por usuario (N:M)
CREATE TABLE usuario_habilidad (
    usuario_id   INTEGER     NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    habilidad_id INTEGER     NOT NULL REFERENCES habilidades(id) ON DELETE CASCADE,
    nivel        VARCHAR(30) NOT NULL DEFAULT 'Intermedio',
    PRIMARY KEY (usuario_id, habilidad_id)
);

-- 9. Experiencia laboral (N:M)
CREATE TABLE experiencia_laboral (
    id         SERIAL PRIMARY KEY,
    usuario_id INTEGER     NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    empresa_id INTEGER     NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
    cargo      VARCHAR(100) DEFAULT '',
    periodo    VARCHAR(40)  DEFAULT 'Actual',
    UNIQUE (usuario_id, empresa_id)
);

-- 10. Conexiones entre usuarios (grafo no dirigido normalizado: siempre usuario_a_id < usuario_b_id)
CREATE TABLE conexiones (
    usuario_a_id INTEGER     NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    usuario_b_id INTEGER     NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    creado_en    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (usuario_a_id, usuario_b_id),
    CHECK (usuario_a_id < usuario_b_id)
);

-- 11. Participación en proyectos (N:M)
CREATE TABLE participacion_proyecto (
    usuario_id  INTEGER     NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    proyecto_id INTEGER     NOT NULL REFERENCES proyectos(id) ON DELETE CASCADE,
    rol         VARCHAR(60) NOT NULL DEFAULT 'Colaborador',
    PRIMARY KEY (usuario_id, proyecto_id)
);

-- 12. Tecnologías usadas por proyectos (N:M)
CREATE TABLE proyecto_tecnologia (
    proyecto_id  INTEGER NOT NULL REFERENCES proyectos(id) ON DELETE CASCADE,
    habilidad_id INTEGER NOT NULL REFERENCES habilidades(id) ON DELETE CASCADE,
    PRIMARY KEY (proyecto_id, habilidad_id)
);

-- 13. Habilidades requeridas por ofertas (N:M)
CREATE TABLE oferta_habilidad (
    oferta_id    INTEGER NOT NULL REFERENCES ofertas(id) ON DELETE CASCADE,
    habilidad_id INTEGER NOT NULL REFERENCES habilidades(id) ON DELETE CASCADE,
    PRIMARY KEY (oferta_id, habilidad_id)
);

-- 14. Postulaciones a ofertas (N:M)
CREATE TABLE postulaciones (
    usuario_id        INTEGER     NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    oferta_id         INTEGER     NOT NULL REFERENCES ofertas(id) ON DELETE CASCADE,
    estado            VARCHAR(30) NOT NULL DEFAULT 'Enviada',
    nota_empresa      TEXT        DEFAULT '',
    fecha_postulacion TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (usuario_id, oferta_id)
);

-- 15. Pertenencia a comunidades (N:M)
CREATE TABLE usuario_comunidad (
    usuario_id   INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    comunidad_id INTEGER NOT NULL REFERENCES comunidades(id) ON DELETE CASCADE,
    PRIMARY KEY (usuario_id, comunidad_id)
);

-- 16. Tabla de auditoría de eventos (alimentada por triggers)
CREATE TABLE auditoria_eventos (
    id             SERIAL PRIMARY KEY,
    tabla_afectada VARCHAR(50) NOT NULL,
    accion         VARCHAR(20) NOT NULL,
    usuario_id     INTEGER,
    detalle        TEXT        NOT NULL,
    fecha_evento   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Relación cuenta de empresa -> empresa (se agrega al final porque empresas se crea después)
ALTER TABLE usuarios
    ADD CONSTRAINT fk_usuarios_empresa
    FOREIGN KEY (empresa_id) REFERENCES empresas(id) ON DELETE SET NULL;

-- Índices para optimizar consultas y JOINs frecuentes
CREATE INDEX idx_ofertas_empresa       ON ofertas(empresa_id);
CREATE INDEX idx_ofertas_activa        ON ofertas(activa);
CREATE INDEX idx_usuarios_empresa      ON usuarios(empresa_id);
CREATE INDEX idx_publicaciones_fecha   ON publicaciones(fecha DESC);
CREATE INDEX idx_publicaciones_usuario ON publicaciones(usuario_id);
CREATE INDEX idx_conexiones_b          ON conexiones(usuario_b_id);
CREATE INDEX idx_postulaciones_oferta  ON postulaciones(oferta_id);
CREATE INDEX idx_exp_empresa           ON experiencia_laboral(empresa_id);
CREATE INDEX idx_auditoria_fecha       ON auditoria_eventos(fecha_evento DESC);
