-- NexoPro · Proyecto Final Bases de Datos (PostgreSQL)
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
