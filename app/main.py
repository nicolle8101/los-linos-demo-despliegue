"""API Los Linos fase 2: operaciones B2B y adaptador de inferencia real.

Predicción sólo con artefactos joblib compatibles y antecedentes trazables.
Los indicadores del historial son provisionales hasta su revisión con OE1.
"""
from __future__ import annotations
import os
import secrets
import logging
from threading import RLock
from types import SimpleNamespace
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, Depends, HTTPException, Request, Header, Query
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from .deployment_config import check_production

from .database import Base, create_db_engine, get_database_url, get_session_factory
from .models import (Usuario, Auditoria, ClienteComercial, VueltaReparto, PedidoCredito, PagoLiquidacion,
    EvaluacionCrediticia, VersionModelo, PrediccionStacking, ExplicacionShap)
from .schemas import LoginIn, ClienteIn, ClienteEstadoIn, PedidoIn, PedidoEditarIn, PedidoEstadoIn, PagoIn, PagoAnularIn, PagoRectificarIn, EvaluacionIn, ReevaluacionIn, DecisionPropietarioIn, AcuerdoCobroIn
from .security import verify_password, hash_password
from .user_accounts import (UserCreate, UserUpdate, OwnPasswordChange, OwnLoginChange,
    public_user, username_available, require_owner_remains, new_temporary_password,
    cookie_signature)
from .ml_service import RealMLService, ModelUnavailable, MODEL_DB_VERSION
from .credit_features import build_features, diagnosticar_evaluacion, InsufficientHistory
from .credit_profile import credit_profile
from .due_date_audit import audit_client_due_dates
from .payment_agreements import register_agreement
from .credit_decisions import owner_review, decision_audit
from .commercial_exceptions import commercial_exceptions
from .services import now_lima, soles, balance, actual_state, serialize_client, serialize_order
from .historical_reference import HistoricalReference, HistoryUnavailable, HistoryRecordNotFound, REPLAY_NOTE
from .olap import plan_etl, rebuild_olap, dashboard_olap
from .audit_report import list_audit, audit_summary, export_rows, audit_csv, audit_json, ACTION_TYPES
from .evaluation_metrics import saved_latency
from .lifecycle_metrics import evaluation_cycle, list_cycles
from .evaluation_versions import (versions_by_order, latest_for_order, version_metadata, _order_id)
from .temporal_evidence import compare_context

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = Jinja2Templates(directory=str(ROOT / "templates"))


def create_app(database_url: str | None = None, *, session_secret: str | None = None,
               history_db_path: Path | None = None):
    url = database_url or get_database_url()
    production = os.getenv('APP_ENV','').lower() == 'production'
    secret = session_secret or os.getenv('SESSION_SECRET')
    hosts = check_production(url, secret, os.environ) if production else []
    if production:
        for model_name in ('preprocesador_OE1.joblib', 'modelo_stacking_shap_los_linos_v1.joblib'):
            if not (ROOT / 'artifacts' / model_name).is_file():
                raise RuntimeError('Faltan artefactos privados del modelo; no iniciar producción incompleta.')
    engine = create_db_engine(url)
    factory = get_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        Base.metadata.create_all(engine)
        yield
        engine.dispose()

    app = FastAPI(title="Los Linos — Sistema de Gestión de Crédito B2B", version="0.7R", lifespan=lifespan,
                  docs_url=None if production else '/docs',
                  redoc_url=None if production else '/redoc',
                  openapi_url=None if production else '/openapi.json')
    app.state.session_factory = factory
    # Mutex local de serialización; en producción con varios workers usar
    # coordinación a nivel PostgreSQL antes de activar modo automático.
    app.state.etl_lock = RLock()
    app.state.evaluation_lock = RLock()  # Una evaluación por vez en la demo local; PostgreSQL además bloquea el pedido.
    app.state.database_url = url
    # Un indicador explícito evita confundir el entorno Fase 6B con datos comerciales.
    app.state.synthetic_demo = (os.getenv("DEMO_SYNTHETIC", "0") == "1" or url.lower().endswith("los_linos_prueba_sintetica_fase6b.db"))
    app.state.ml_service = RealMLService(ROOT / "artifacts")
    app.state.historical_reference = HistoricalReference(history_db_path or ROOT / "los_linos_historial_referencia.db")
    app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")

    # Producción: el contrato ha validado secreto, TLS, base persistente y dominios.
    secret = secret or secrets.token_urlsafe(40)
    if len(secret) < 32:
        raise ValueError('SESSION_SECRET debe tener al menos 32 caracteres.')
    app.add_middleware(SessionMiddleware, secret_key=secret, same_site='lax',
        https_only=os.getenv('COOKIE_SECURE', '0') == '1')
    if production:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.middleware("http")
    async def browser_safety_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if production:
            response.headers['Strict-Transport-Security'] = 'max-age=31536000'
            # El cliente actual usa barras SHAP con style=, por eso se permite CSS inline,
            # pero no JavaScript inline ni recursos de dominios externos.
            response.headers['Content-Security-Policy'] = (
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; object-src 'none'; base-uri 'none'; "
                "frame-ancestors 'none'; form-action 'self'")
        if request.url.path == "/" or request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def db_session(request: Request):
        with request.app.state.session_factory() as session:
            yield session

    def csrf_token(request: Request):
        if "csrf" not in request.session:
            request.session["csrf"] = secrets.token_urlsafe(32)
        return request.session["csrf"]

    def check_csrf(request: Request, x_csrf_token: str | None = Header(default=None)):
        expected = request.session.get("csrf")
        if not expected or not x_csrf_token or not secrets.compare_digest(expected, x_csrf_token):
            raise HTTPException(403, "Token de seguridad ausente o incorrecto. Recargue la página.")

    def current_user(request: Request, db: Session = Depends(db_session)):
        uid = request.session.get("uid")
        if not uid:
            raise HTTPException(401, "Inicie sesión para continuar.")
        user = db.get(Usuario, uid)
        signature = request.session.get('auth_sig')
        if (user is None or not user.estado_activo or not signature or
                not secrets.compare_digest(signature, cookie_signature(secret, user))):
            request.session.clear()
            raise HTTPException(401, "Sesión caducada o credenciales modificadas. Inicia sesión nuevamente.")
        return user

    def owner(user: Usuario = Depends(current_user)):
        if user.rol_acceso != "PROPIETARIO":
            raise HTTPException(403, "Esta operación requiere el rol PROPIETARIO.")
        return user

    def log(db, user, action, entity):
        db.add(Auditoria(id_usuario=user.id_usuario, fecha_hora=now_lima(),
                         accion_ejecutada=action, entidad_afectada=entity))

    # CU-08 Fase 7G — ETL automático opt-in, sólo tras confirmar el commit OLTP.
    # Se usa otra sesión para que un fallo OLAP NO revierta el pago/decisión.
    # El modo local por defecto permanece desactivado para instalaciones previas.
    def auto_etl_enabled() -> bool:
        return os.getenv('AUTO_ETL_ENABLED', '0').strip() == '1'

    def auto_etl_after_commit(request: Request, actor_id: int, event: str) -> dict:
        if not auto_etl_enabled():
            return {'estado': 'DESACTIVADO', 'evento': event}
        if event not in {'PAGO_REGISTRADO', 'PAGO_ANULADO', 'PAGO_RECTIFICADO',
                         'EVALUACION_COMPLETADA', 'DECISION_AUTORIZAR', 'DECISION_RECHAZAR'}:
            raise ValueError('Evento de sincronización no reconocido')
        # ¡No reutilizar la sesión de la transacción OLTP ya confirmada!
        actor = SimpleNamespace(id_usuario=actor_id)
        with request.app.state.etl_lock:
            try:
                with request.app.state.session_factory() as sync_db:
                    result = rebuild_olap(sync_db, actor, trigger=event)
                    sync_db.commit()
                return {'estado': 'COMPLETADO', 'evento': event,
                        'hechos_cargados': result['hechos_cargados'],
                        'omitidas': len(result['omitidas'])}
            except Exception:
                logging.getLogger('los_linos.etl').exception(
                    'ETL automático falló tras confirmar operación OLTP; origen=%s', event)
                # Intento independiente de dejar trazabilidad; jamás ocultar el
                # éxito de un pago por un error secundario de registro del ETL.
                try:
                    with request.app.state.session_factory() as error_db:
                        error_db.add(Auditoria(id_usuario=actor_id, fecha_hora=now_lima(),
                            accion_ejecutada=f'ETL_OLAP_FALLIDO|modo=AUTO|origen={event}',
                            entidad_afectada='hechos_evaluacion_credito'))
                        error_db.commit()
                except Exception:
                    logging.getLogger('los_linos.etl').exception('No se pudo auditar el fallo ETL')
                return {'estado': 'FALLIDO', 'evento': event,
                        'advertencia': 'Operación comercial guardada; OLAP pendiente de sincronización manual.'}

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        return TEMPLATES.TemplateResponse(request, "index.html", {"csrf": csrf_token(request)})

    @app.get("/api/health")
    def health(request: Request):
        if production:
            return {"estado": "ok", "version": "0.7R"}  # No exponer internamente bases ni modelo.
        return {"estado": "ok", "database": "sqlite" if url.startswith("sqlite:") else "postgresql",
                "model_mode": app.state.ml_service.status()["model_mode"], "version": "0.7R", "fase": "7R",
                "entorno_sintetico": app.state.synthetic_demo}

    @app.post("/api/auth/login", dependencies=[Depends(check_csrf)])
    def login(payload: LoginIn, request: Request, db: Session = Depends(db_session)):
        user = db.scalar(select(Usuario).where(Usuario.nombre_completo == payload.nombre_completo))
        if not user or not user.estado_activo or not verify_password(payload.password, user.credencial_hash):
            raise HTTPException(401, "Credenciales incorrectas.")
        request.session.clear()   # Evita reutilizar identificadores de sesión previos.
        request.session["uid"] = user.id_usuario
        request.session['auth_sig'] = cookie_signature(secret, user)
        new_csrf = csrf_token(request)
        return {"id_usuario": user.id_usuario, "nombre_completo": user.nombre_completo,
                "rol_acceso": user.rol_acceso, "csrf_token": new_csrf}

    @app.get("/api/auth/me")
    def me(user: Usuario = Depends(current_user)):
        return {"id_usuario": user.id_usuario, "nombre_completo": user.nombre_completo,
                "rol_acceso": user.rol_acceso}

    @app.post("/api/auth/logout", dependencies=[Depends(check_csrf)])
    def logout(request: Request):
        request.session.clear()
        return {"mensaje": "Sesión cerrada."}

    # Fase 7A / CU-01: administración de cuentas y gestión personal.
    def new_self_session(request: Request, account: Usuario) -> str:
        request.session.clear()
        request.session['uid'] = account.id_usuario
        request.session['auth_sig'] = cookie_signature(secret, account)
        return csrf_token(request)

    @app.get('/api/usuarios')
    def list_accounts(db: Session = Depends(db_session), user: Usuario = Depends(owner)):
        return [public_user(u) for u in db.scalars(
            select(Usuario).order_by(Usuario.id_usuario)).all()]

    @app.post('/api/usuarios', status_code=201, dependencies=[Depends(check_csrf)])
    def create_account(payload: UserCreate, db: Session = Depends(db_session),
                       user: Usuario = Depends(owner)):
        username_available(db, payload.nombre_completo)
        temporary = new_temporary_password()
        target = Usuario(nombre_completo=payload.nombre_completo, rol_acceso=payload.rol_acceso,
                         credencial_hash=hash_password(temporary), estado_activo=True)
        db.add(target)
        try:
            db.flush()
            log(db, user, 'USUARIO_CREADO', f'usuario:{target.id_usuario}')
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(409, 'No se pudo crear: nombre de usuario duplicado.') from exc
        return {'usuario': public_user(target), 'contrasena_temporal': temporary,
                'aviso': 'Copia esta contraseña ahora. No volverá a mostrarse.'}

    @app.patch('/api/usuarios/{id_usuario}', dependencies=[Depends(check_csrf)])
    def update_account(id_usuario: int, payload: UserUpdate,
                       db: Session = Depends(db_session), user: Usuario = Depends(owner)):
        target = db.get(Usuario, id_usuario)
        if target is None:
            raise HTTPException(404, 'Usuario no encontrado.')
        if target.id_usuario == user.id_usuario:
            raise HTTPException(409, 'Para cambiar tu nombre usa Mi cuenta. No puedes modificar tu propio rol o estado.')
        new_name = target.nombre_completo if payload.nombre_completo is None else payload.nombre_completo
        new_role = target.rol_acceso if payload.rol_acceso is None else payload.rol_acceso
        new_active = target.estado_activo if payload.estado_activo is None else payload.estado_activo
        username_available(db, new_name, exclude_id=target.id_usuario)
        require_owner_remains(db, target, new_role=new_role, new_active=new_active)
        previous = (target.nombre_completo, target.rol_acceso, target.estado_activo)
        target.nombre_completo = new_name
        target.rol_acceso = new_role
        target.estado_activo = new_active
        if previous != (new_name, new_role, new_active):
            log(db, user, 'USUARIO_EDITADO', f'usuario:{target.id_usuario}')
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(409, 'No se pudo guardar: nombre de usuario duplicado.') from exc
        return {'usuario': public_user(target), 'sesiones_anteriores_invalidadas': previous != (new_name, new_role, new_active)}

    @app.post('/api/usuarios/{id_usuario}/restablecer-clave', dependencies=[Depends(check_csrf)])
    def reset_account_password(id_usuario: int, db: Session = Depends(db_session),
                               user: Usuario = Depends(owner)):
        target = db.get(Usuario, id_usuario)
        if target is None:
            raise HTTPException(404, 'Usuario no encontrado.')
        if target.id_usuario == user.id_usuario:
            raise HTTPException(409, 'Para cambiar tu contraseña usa Mi cuenta.')
        temporary = new_temporary_password()
        target.credencial_hash = hash_password(temporary)
        log(db, user, 'USUARIO_CLAVE_RESTABLECIDA', f'usuario:{target.id_usuario}')
        db.commit()
        return {'usuario': public_user(target), 'contrasena_temporal': temporary,
                'aviso': 'Muestra esta contraseña solo al titular. Las sesiones anteriores han caducado.'}

    @app.post('/api/auth/cambiar-clave', dependencies=[Depends(check_csrf)])
    def change_own_password(payload: OwnPasswordChange, request: Request,
                            db: Session = Depends(db_session), user: Usuario = Depends(current_user)):
        if not verify_password(payload.contrasena_actual, user.credencial_hash):
            raise HTTPException(403, 'La contraseña actual es incorrecta.')
        if verify_password(payload.contrasena_nueva, user.credencial_hash):
            raise HTTPException(409, 'La contraseña nueva debe ser distinta de la actual.')
        user.credencial_hash = hash_password(payload.contrasena_nueva)
        log(db, user, 'USUARIO_CLAVE_CAMBIADA', f'usuario:{user.id_usuario}')
        db.commit()
        csrf = new_self_session(request, user)
        return {'usuario': public_user(user), 'csrf_token': csrf,
                'mensaje': 'Contraseña actualizada. Las sesiones anteriores quedaron invalidadas.'}

    @app.post('/api/auth/cambiar-usuario', dependencies=[Depends(check_csrf)])
    def change_own_login(payload: OwnLoginChange, request: Request,
                         db: Session = Depends(db_session), user: Usuario = Depends(current_user)):
        if not verify_password(payload.contrasena_actual, user.credencial_hash):
            raise HTTPException(403, 'La contraseña actual es incorrecta.')
        username_available(db, payload.nombre_completo, exclude_id=user.id_usuario)
        old_name = user.nombre_completo
        user.nombre_completo = payload.nombre_completo
        if old_name != user.nombre_completo:
            log(db, user, 'USUARIO_NOMBRE_CAMBIADO', f'usuario:{user.id_usuario}')
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(409, 'No se pudo guardar: nombre de usuario duplicado.') from exc
        csrf = new_self_session(request, user)
        return {'usuario': public_user(user), 'csrf_token': csrf,
                'mensaje': 'Nombre de acceso actualizado. Las sesiones anteriores quedaron invalidadas.'}

    @app.get("/api/catalogos")
    def catalogs(db: Session = Depends(db_session), user: Usuario = Depends(current_user)):
        vueltas = db.scalars(select(VueltaReparto).order_by(VueltaReparto.id_vuelta)).all()
        return {"segmentos": ["Bodega", "Colegio", "Fabrica", "Jugueria"],
                "modalidades": ["Diario_10am_Efectivo", "Diario_Yape", "Mensual_Boleta", "Semanal_Sabado_Yape"],
                "vueltas": [{"id_vuelta": v.id_vuelta, "nombre_vuelta": v.nombre_vuelta,
                    "horario_salida": v.horario_salida.strftime("%H:%M")} for v in vueltas]}

    @app.get("/api/clientes")
    def clients(segmento: str | None = None, estado: Literal["todos", "activos", "inactivos"] = "todos",
                busqueda: str | None = Query(default=None, max_length=80),
                db: Session = Depends(db_session), user: Usuario = Depends(current_user)):
        stmt = select(ClienteComercial).order_by(ClienteComercial.id_cliente)
        if segmento:
            stmt = stmt.where(ClienteComercial.segmento_b2b == segmento)
        if estado != "todos":
            stmt = stmt.where(ClienteComercial.estado_activo.is_(estado == "activos"))
        if busqueda and busqueda.strip():
            # LIKE utiliza parametros, no concatenación SQL sin control.
            stmt = stmt.where(func.lower(ClienteComercial.nombre_comercial).contains(busqueda.strip().lower(), autoescape=True))
        return [serialize_client(c) for c in db.scalars(stmt).all()]

    @app.post("/api/clientes", status_code=201, dependencies=[Depends(check_csrf)])
    def create_client(payload: ClienteIn, db: Session = Depends(db_session), user: Usuario = Depends(current_user)):
        # Evita registrar repetidamente un mismo identificador comercial (p. ej. CLI-0023).
        nombre = payload.nombre_comercial.strip()
        duplicado = db.scalar(select(ClienteComercial.id_cliente).where(
            func.lower(ClienteComercial.nombre_comercial) == nombre.lower()))
        if duplicado is not None:
            raise HTTPException(409, f"Ya existe un cliente con ese nombre (ID {duplicado}). Revísalo antes de crear otro.")
        client = ClienteComercial(**{**payload.model_dump(), "nombre_comercial": nombre})
        db.add(client)
        db.flush()
        log(db, user, "CLIENTE_CREADO", f"cliente_comercial:{client.id_cliente}")
        db.commit()
        db.refresh(client)
        return serialize_client(client)

    @app.get("/api/clientes/{id_cliente}")
    def get_client(id_cliente: int, db: Session = Depends(db_session), user: Usuario = Depends(current_user)):
        obj = db.get(ClienteComercial, id_cliente)
        if not obj:
            raise HTTPException(404, "Cliente no encontrado.")
        return serialize_client(obj)

    @app.put("/api/clientes/{id_cliente}", dependencies=[Depends(check_csrf)])
    def update_client(id_cliente: int, payload: ClienteIn, db: Session = Depends(db_session), user: Usuario = Depends(owner)):
        obj = db.get(ClienteComercial, id_cliente)
        if not obj:
            raise HTTPException(404, "Cliente no encontrado.")
        nombre = payload.nombre_comercial
        duplicado = db.scalar(select(ClienteComercial.id_cliente).where(
            func.lower(ClienteComercial.nombre_comercial) == nombre.lower(),
            ClienteComercial.id_cliente != id_cliente))
        if duplicado is not None:
            raise HTTPException(409, f"Otro cliente ya utiliza ese nombre (ID {duplicado}).")
        cambios = [key for key,value in payload.model_dump().items() if getattr(obj,key) != value]
        if cambios:
            for key, value in payload.model_dump().items():
                setattr(obj, key, value)
            log(db, user, "CLIENTE_EDITADO", f"cliente_comercial:{id_cliente}")
            db.commit()
        return serialize_client(obj)

    @app.patch("/api/clientes/{id_cliente}/estado", dependencies=[Depends(check_csrf)])
    def change_client_status(id_cliente: int, payload: ClienteEstadoIn,
                             db: Session = Depends(db_session), user: Usuario = Depends(owner)):
        client = db.get(ClienteComercial, id_cliente)
        if client is None:
            raise HTTPException(404, "Cliente no encontrado.")
        if client.estado_activo == payload.estado_activo:
            raise HTTPException(409, "El cliente ya se encuentra en ese estado.")
        # Prohibida la eliminación física: pedidos, pagos, decisiones y SHAP
        # mantienen sus referencias. Cobrar pedidos anteriores sigue permitido.
        client.estado_activo = payload.estado_activo
        action = "CLIENTE_REACTIVADO" if payload.estado_activo else "CLIENTE_DESACTIVADO"
        log(db, user, action, f"cliente_comercial:{id_cliente} | {payload.motivo}")
        db.commit()
        return {"cliente": serialize_client(client), "mensaje":
                "Reactivado; admite nuevos pedidos." if client.estado_activo else
                "Desactivado; no admite pedidos ni evaluaciones nuevas. Conserva saldos y pagos anteriores."}

    @app.get("/api/clientes/{id_cliente}/historial-crediticio")
    def history(id_cliente: int, db: Session = Depends(db_session), user: Usuario = Depends(current_user)):
        c = db.get(ClienteComercial, id_cliente)
        if not c:
            raise HTTPException(404, "Cliente no encontrado.")
        return credit_profile(db, c)

    # Fase 7J: hipótesis de vencimiento y conciliación, estrictamente lectura.
    @app.get("/api/clientes/{id_cliente}/revision-vencimientos")
    def review_client_due_dates(id_cliente: int, limite: int = Query(default=100, ge=1, le=200),
                                db: Session = Depends(db_session),
                                user: Usuario = Depends(current_user)):
        client = db.get(ClienteComercial, id_cliente)
        if client is None:
            raise HTTPException(404, "Cliente no encontrado.")
        return audit_client_due_dates(db, client, limit=limite)

    # Historial de REFERENCIA: base externa en modo lectura. No altera las 17 tablas OLTP/OLAP.
    @app.get("/api/historial-referencia/estado")
    def reference_status(request: Request, user: Usuario = Depends(current_user)):
        return request.app.state.historical_reference.status()

    @app.get("/api/historial-referencia/clientes/{id_cliente}")
    def reference_client(id_cliente: int, request: Request, limite: int = 20, desplazamiento: int = 0,
                         db: Session = Depends(db_session), user: Usuario = Depends(current_user)):
        client = db.get(ClienteComercial, id_cliente)
        if client is None:
            raise HTTPException(404, "Cliente no encontrado en la base operativa.")
        if not (1 <= limite <= 50 and 0 <= desplazamiento <= 100000):
            raise HTTPException(422, "Rango de paginación inválido.")
        try:
            # Mantener vínculo histórico aunque cambie el nombre visible del cliente.
            codigo = client.codigo_referencia or client.nombre_comercial
            return request.app.state.historical_reference.client_history(
                codigo, limit=limite, offset=desplazamiento)
        except HistoryUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except HistoryRecordNotFound:
            # Cliente nuevo que no pertenece al catálogo histórico: simplemente no hay referencia.
            return {"cliente":client.nombre_comercial, "total":0, "operaciones":[],
                    "fecha_inicio":None, "fecha_fin":None, "faltantes":{},
                    "limite":limite, "desplazamiento":desplazamiento,
                    "advertencia":"No existe un historial 2024–2025 para este cliente; no se supondrán antecedentes."}

    @app.get("/api/historial-referencia/operaciones/{codigo}/preparar")
    def reference_prepare(codigo: str, request: Request, user: Usuario = Depends(current_user)):
        try:
            return request.app.state.historical_reference.prepare(codigo)
        except HistoryUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except HistoryRecordNotFound as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.post("/api/historial-referencia/operaciones/{codigo}/explicar",
              dependencies=[Depends(check_csrf)])
    def reference_replay(codigo: str, request: Request, user: Usuario = Depends(owner)):
        """Reproducción retrospectiva: NO es evaluación prospectiva y NO se persiste."""
        try:
            preview=request.app.state.historical_reference.prepare(codigo)
        except HistoryUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except HistoryRecordNotFound as exc:
            raise HTTPException(404, str(exc)) from exc
        if not preview["preparado"]:
            raise HTTPException(409, {"mensaje":"No se puede explicar un registro incompleto.",
                                       "campos_con_problemas":preview["campos_con_problemas"]})
        try:
            result=request.app.state.ml_service.predict(preview["variables_crudas"])
        except ModelUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        # Sin crear EvaluacionCrediticia, PrediccionStacking ni ExplicacionShap.
        return {"codigo_registro":codigo, "cliente":preview["cliente"],
                "fecha_operacion_historica":preview["fecha_operacion_historica"],
                "tipo_resultado":"reproduccion_tecnica_retrospectiva",
                "no_persistido":True, "advertencia":REPLAY_NOTE,
                "resultado_modelo":result, "trazabilidad":preview["fuentes"]}

    @app.get("/api/pedidos")
    def orders(db: Session = Depends(db_session), user: Usuario = Depends(current_user)):
        objects = db.scalars(select(PedidoCredito).order_by(PedidoCredito.id_pedido.desc()).limit(200)).all()
        return [serialize_order(db, p) for p in objects]

    @app.post("/api/pedidos", status_code=201, dependencies=[Depends(check_csrf)])
    def create_order(payload: PedidoIn, db: Session = Depends(db_session), user: Usuario = Depends(current_user)):
        if payload.fecha_vencimiento < payload.fecha_despacho:
            raise HTTPException(422, "El vencimiento no puede ser anterior al despacho.")
        c = db.get(ClienteComercial, payload.id_cliente)
        if not c:
            raise HTTPException(404, "Cliente no encontrado.")
        if not c.estado_activo:
            raise HTTPException(409, "Cliente inactivo: reactívalo antes de crear pedidos nuevos.")
        if not db.get(VueltaReparto, payload.id_vuelta):
            raise HTTPException(404, "Vuelta no encontrada. Configure las vueltas primero.")
        # Los clientes registrados antes de esta corrección pueden tener campos intercambiados.
        if Decimal(c.tarifa_unitaria) > Decimal(c.linea_credito_max):
            raise HTTPException(409, f"El cliente ID {c.id_cliente} tiene una tarifa de S/ "
                f"{c.tarifa_unitaria} mayor que su línea de crédito S/ {c.linea_credito_max}. "
                "Revisa sus datos antes de registrar pedidos.")
        amount = soles(Decimal(payload.cantidad_panes) * c.tarifa_unitaria)
        agreement_fields = ('modalidad_acordada', 'fuente_acuerdo', 'referencia_acuerdo')
        if payload.modalidad_acordada is not None and user.rol_acceso != 'PROPIETARIO':
            raise HTTPException(403, 'Solo el propietario puede declarar acuerdos de cobro.')
        pedido = PedidoCredito(**payload.model_dump(exclude=set(agreement_fields)),
            monto_total_soles=amount, estado_pago="PENDIENTE", estado_operativo="REGISTRADO")
        db.add(pedido)
        db.flush()
        if payload.modalidad_acordada is not None:
            register_agreement(pedido, user, modalidad=payload.modalidad_acordada,
                fuente=payload.fuente_acuerdo, referencia=payload.referencia_acuerdo,
                momento='AL_REGISTRAR')
            log(db, user, 'ACUERDO_COBRO_DECLARADO', f'pedido_credito:{pedido.id_pedido}')
        log(db, user, "PEDIDO_CREADO", f"pedido_credito:{pedido.id_pedido}")
        db.commit()
        return serialize_order(db, pedido)

    @app.get("/api/pedidos/{id_pedido}")
    def get_order(id_pedido: int, db: Session = Depends(db_session), user: Usuario = Depends(current_user)):
        p = db.get(PedidoCredito, id_pedido)
        if not p:
            raise HTTPException(404, "Pedido no encontrado.")
        return serialize_order(db, p)

    # Fase 7K: declaración POSTERIOR, nunca retrodatada ni prueba de pago/contrato.
    @app.post('/api/pedidos/{id_pedido}/acuerdo-cobro', dependencies=[Depends(check_csrf)])
    def document_payment_agreement(id_pedido: int, payload: AcuerdoCobroIn, request: Request,
                db: Session = Depends(db_session), user: Usuario = Depends(owner)):
        with request.app.state.evaluation_lock:
            p = db.scalar(select(PedidoCredito).where(
                PedidoCredito.id_pedido == id_pedido).with_for_update())
            if p is None:
                raise HTTPException(404, 'Pedido no encontrado.')
            if p.estado_operativo == 'CANCELADO':
                raise HTTPException(409, 'No se documentan nuevos acuerdos para pedidos cancelados.')
            try:
                snapshot = register_agreement(p, user, modalidad=payload.modalidad_acordada,
                    fuente=payload.fuente_acuerdo, referencia=payload.referencia_acuerdo,
                    momento='DOCUMENTADO_POSTERIORMENTE')
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
            log(db, user, 'ACUERDO_COBRO_DOCUMENTADO', f'pedido_credito:{id_pedido}')
            db.commit()
            return {'id_pedido': id_pedido, 'acuerdo_cobro': snapshot,
                    'advertencia': 'Registro posterior; no certifica un contrato ni un pago histórico.'}

    # Fase 7C — gestión de PEDIDOS, no confundir con estado_pago (cobranzas).
    def order_evaluations(db: Session, pedido: PedidoCredito) -> list[EvaluacionCrediticia]:
        return [row['evaluacion'] for row in versions_by_order(db, pedido.id_cliente, pedido.id_pedido)]

    def order_links(db: Session, pedido: PedidoCredito) -> tuple[int, int]:
        pays = db.scalar(select(func.count()).select_from(PagoLiquidacion).where(
            PagoLiquidacion.id_pedido == pedido.id_pedido)) or 0
        return int(pays), len(order_evaluations(db,pedido))

    def append_order_change(p: PedidoCredito, user: Usuario, action: str, reason: str, before: dict, after: dict):
        old = list(p.historial_cambios or [])
        old.append({
            'accion': action, 'fecha_hora': now_lima().isoformat(timespec='seconds'),
            'id_usuario': user.id_usuario, 'motivo': reason, 'antes': before, 'despues': after
        })
        p.historial_cambios = old

    @app.get('/api/pedidos/{id_pedido}/detalle')
    def order_detail(id_pedido: int, db: Session = Depends(db_session),
                     user: Usuario = Depends(current_user)):
        p = db.get(PedidoCredito, id_pedido)
        if not p:
            raise HTTPException(404, 'Pedido no encontrado.')
        pagos, evals = order_links(db, p)
        output = serialize_order(db, p)
        output.update({'pagos_registrados': pagos, 'evaluaciones_vinculadas': evals,
            'historial_cambios': p.historial_cambios or [],
            'mensaje': 'Los pedidos anteriores a 7C no se consideran despachados por defecto.'})
        return output

    @app.put('/api/pedidos/{id_pedido}', dependencies=[Depends(check_csrf)])
    def edit_order(id_pedido: int, payload: PedidoEditarIn,
                   db: Session = Depends(db_session), user: Usuario = Depends(owner)):
        p = db.scalar(select(PedidoCredito).where(
            PedidoCredito.id_pedido == id_pedido).with_for_update())
        if p is None:
            raise HTTPException(404, 'Pedido no encontrado.')
        if p.estado_operativo != 'REGISTRADO':
            raise HTTPException(409, 'Solo se editan pedidos REGISTRADOS, nunca despachados, cancelados o anteriores sin verificar.')
        pays, evals = order_links(db, p)
        if pays or evals:
            raise HTTPException(409, 'Pedido con pagos o evaluaciones: no puede cambiarse su importe, fecha ni ruta.')
        if payload.fecha_vencimiento < payload.fecha_despacho:
            raise HTTPException(422, 'El vencimiento no puede ser anterior al despacho programado.')
        c = db.get(ClienteComercial, p.id_cliente)
        if c is None or not c.estado_activo:
            raise HTTPException(409, 'Cliente inexistente o inactivo; no se permite editar.')
        if db.get(VueltaReparto, payload.id_vuelta) is None:
            raise HTTPException(404, 'Vuelta de reparto no encontrada.')
        if Decimal(c.tarifa_unitaria) > Decimal(c.linea_credito_max):
            raise HTTPException(409, 'Tarifa y línea de crédito incoherentes; revisa el cliente.')
        new_amount = soles(Decimal(payload.cantidad_panes) * Decimal(c.tarifa_unitaria))
        before = {k: (v.isoformat() if isinstance(v, date) else float(v) if isinstance(v, Decimal) else v)
                  for k,v in {'id_vuelta':p.id_vuelta, 'fecha_despacho':p.fecha_despacho,
                              'fecha_vencimiento':p.fecha_vencimiento,'cantidad_panes':p.cantidad_panes,
                              'monto_total_soles':p.monto_total_soles}.items()}
        after = {'id_vuelta':payload.id_vuelta, 'fecha_despacho':payload.fecha_despacho.isoformat(),
                 'fecha_vencimiento':payload.fecha_vencimiento.isoformat(),
                 'cantidad_panes':payload.cantidad_panes, 'monto_total_soles':float(new_amount)}
        if before == after:
            raise HTTPException(409, 'No hay cambios para guardar.')
        for key in ('id_vuelta','fecha_despacho','fecha_vencimiento','cantidad_panes'):
            setattr(p,key,getattr(payload,key))
        p.monto_total_soles = new_amount
        append_order_change(p,user,'PEDIDO_EDITADO',payload.motivo,before,after)
        log(db,user, f'PEDIDO_EDITADO|{payload.motivo[:100]}', f'pedido_credito:{id_pedido}')
        db.commit()
        return serialize_order(db,p)

    @app.post('/api/pedidos/{id_pedido}/estado', dependencies=[Depends(check_csrf)])
    def order_status(id_pedido: int, payload: PedidoEstadoIn, request: Request,
                     db: Session = Depends(db_session),user: Usuario = Depends(owner)):
        with request.app.state.evaluation_lock:
            p = db.scalar(select(PedidoCredito).where(
                PedidoCredito.id_pedido == id_pedido).with_for_update())
            if p is None:
                raise HTTPException(404, 'Pedido no encontrado.')
            if p.estado_operativo != 'REGISTRADO':
                raise HTTPException(409, 'Solo se puede resolver un pedido REGISTRADO sin despacho confirmado.')
            pays, evals = order_links(db, p)
            if payload.accion == 'CANCELAR':
                if pays or evals:
                    raise HTTPException(409, 'No se cancela un pedido con pagos o evaluaciones: requiere conciliación específica.')
                p.estado_operativo='CANCELADO'
                p.fecha_hora_cancelacion=now_lima()
                p.motivo_cancelacion=payload.motivo
                append_order_change(p,user,'PEDIDO_CANCELADO',payload.motivo,
                    {'estado_operativo':'REGISTRADO'}, {'estado_operativo':'CANCELADO'})
                log(db,user, f'PEDIDO_CANCELADO|{payload.motivo[:100]}', f'pedido_credito:{id_pedido}')
            else:
                if p.fecha_despacho > now_lima().date():
                    raise HTTPException(409, 'No se puede confirmar hoy un despacho programado para una fecha futura.')
                destinatario = db.get(ClienteComercial, p.id_cliente)
                if destinatario is None or not destinatario.estado_activo:
                    raise HTTPException(409, 'Cliente inactivo o inexistente: no se confirma un nuevo despacho; los cobros anteriores se conservan.')
                # No confiar en evaluaciones de otros pedidos del mismo cliente.
                current_version = latest_for_order(db, p.id_cliente, p.id_pedido)
                if current_version:
                    # Fase 7M: las versiones anteriores NUNCA autorizan un despacho.
                    ev = current_version['evaluacion']
                    if ev.estado_evaluacion not in ('APROBADA','CONDICIONADA','AUTORIZADA_PROPIETARIO'):
                        raise HTTPException(409, 'La evaluación VIGENTE no autoriza el despacho; las versiones anteriores son históricas.')
                    # Fase 4C: jamás ejecutar despacho con decisión crediticia obsoleta.
                    # La instantánea de la inferencia debe coincidir con el perfil vigente.
                    pred = db.scalar(select(PrediccionStacking).where(
                        PrediccionStacking.id_evaluacion == ev.id_evaluacion))
                    exp = db.scalar(select(ExplicacionShap).where(
                        ExplicacionShap.id_prediccion == pred.id_prediccion)) if pred else None
                    snapshot = exp.aporte_variables.get('variables_crudas') if exp and isinstance(exp.aporte_variables, dict) else None
                    report = diagnosticar_evaluacion(db, p)
                    if not isinstance(snapshot,dict) or not report['evaluable'] or snapshot != report['variables_crudas']:
                        raise HTTPException(409, 'El perfil crediticio cambió desde la predicción o ya no es evaluable. Revisar antes del despacho.')
                    coherence = compare_context(exp.aporte_variables, report.get('contexto_modalidad_cobro'))
                    if coherence['requiere_reevaluacion']:
                        raise HTTPException(409, 'La procedencia del acuerdo cambió desde la evaluación: se requiere una nueva versión antes del despacho.')
                elif not payload.sin_evaluacion_confirmada:
                    raise HTTPException(409, 'Sin evaluación: el propietario debe confirmar expresamente el despacho manual y justificarlo.')
                p.estado_operativo='DESPACHADO'
                p.fecha_hora_confirmacion=now_lima()  # Hora de CONFIRMACIÓN en el sistema, no hora física.
                p.motivo_confirmacion=payload.motivo
                append_order_change(p,user,'PEDIDO_DESPACHO_CONFIRMADO',payload.motivo,
                    {'estado_operativo':'REGISTRADO'}, {'estado_operativo':'DESPACHADO',
                    'sin_evaluacion':not bool(current_version)})
                log(db,user, ('PEDIDO_DESPACHO_MANUAL' if not current_version else 'PEDIDO_DESPACHO_CONFIRMADO') +
                    '|' + payload.motivo[:90], f'pedido_credito:{id_pedido}')
            db.commit()
            return serialize_order(db,p)

    def serialize_payment(p: PagoLiquidacion, *, is_owner: bool = False) -> dict:
        # Los pagos originales NO se eliminan. La interfaz distingue registro vigente/anulado.
        return {"id_pago": p.id_pago, "id_pedido": p.id_pedido,
            "monto_pagado_soles": float(p.monto_pagado_soles), "medio_pago": p.medio_pago,
            "fecha_hora_pago": p.fecha_hora_pago.isoformat(),
            "dias_mora_calculados": p.dias_mora_calculados,
            "estado_registro": p.estado_registro,
            "id_pago_origen": p.id_pago_origen,
            "fecha_hora_anulacion": p.fecha_hora_anulacion.isoformat() if p.fecha_hora_anulacion else None,
            "motivo_anulacion": p.motivo_anulacion if is_owner else None,
            "id_usuario_anulacion": p.id_usuario_anulacion if is_owner else None}

    @app.get("/api/pagos")
    def payments(db: Session = Depends(db_session), user: Usuario = Depends(current_user)):
        rows = db.scalars(select(PagoLiquidacion).order_by(PagoLiquidacion.id_pago.desc()).limit(200)).all()
        return [serialize_payment(p, is_owner=user.rol_acceso == 'PROPIETARIO') for p in rows]

    def adjust_payment(id_pago: int, db: Session, user: Usuario, reason: str,
                       replacement: PagoRectificarIn | None = None, *, request: Request):
        # Bloquear primero el pedido para serializar con altas de nuevas cobranzas.
        original = db.get(PagoLiquidacion, id_pago)
        if original is None:
            raise HTTPException(404, 'Pago no encontrado.')
        pedido = db.scalar(select(PedidoCredito).where(
            PedidoCredito.id_pedido == original.id_pedido).with_for_update())
        if pedido is None:
            raise HTTPException(409, 'El pago ya no tiene un pedido asociado.')
        original = db.scalar(select(PagoLiquidacion).where(
            PagoLiquidacion.id_pago == id_pago).with_for_update())
        if original.estado_registro != 'VIGENTE':
            raise HTTPException(409, 'El pago ya fue anulado; no admite una segunda corrección.')
        if pedido.estado_operativo == 'CANCELADO':
            raise HTTPException(409, 'Pedido cancelado: requiere conciliación externa antes de ajustar cobros.')
        old_amount = soles(original.monto_pagado_soles)
        if replacement is not None:
            # La rectificación es atómica: original ANULADO + nuevo registro VIGENTE.
            # Comparar contra el saldo que quedaría al retirar el pago original.
            available = balance(db, pedido) + old_amount
            if soles(replacement.monto_pagado_soles) > available:
                raise HTTPException(409, f'El pago corregido supera el saldo disponible S/ {available:.2f}.')
            if (soles(replacement.monto_pagado_soles) == old_amount and
                    replacement.medio_pago == original.medio_pago):
                raise HTTPException(409, 'El importe y medio no cambian; no existe una rectificación.')
        now = now_lima()
        original.estado_registro = 'ANULADO'
        original.fecha_hora_anulacion = now
        original.motivo_anulacion = reason
        original.id_usuario_anulacion = user.id_usuario
        db.flush()
        new_payment = None
        if replacement is not None:
            new_payment = PagoLiquidacion(
                id_pedido=pedido.id_pedido, fecha_hora_pago=now,
                monto_pagado_soles=soles(replacement.monto_pagado_soles),
                medio_pago=replacement.medio_pago,
                dias_mora_calculados=max((now.date() - pedido.fecha_vencimiento).days, 0),
                estado_registro='VIGENTE', id_pago_origen=original.id_pago)
            db.add(new_payment)
            db.flush()
        pedido.estado_pago = actual_state(db, pedido, now.date())
        if new_payment is None:
            log(db, user, 'PAGO_ANULADO', f'pago_liquidacion:{id_pago}:pedido:{pedido.id_pedido}')
        else:
            log(db, user, 'PAGO_RECTIFICADO',
                f'pago_liquidacion:{id_pago}->pago_liquidacion:{new_payment.id_pago}')
        actor_id = user.id_usuario
        db.commit()
        etl_info = auto_etl_after_commit(request, actor_id,
            'PAGO_RECTIFICADO' if new_payment is not None else 'PAGO_ANULADO')
        return {"auto_etl": etl_info, "id_pago_original": id_pago,
            "id_pago_reemplazo": new_payment.id_pago if new_payment else None,
            "id_pedido": pedido.id_pedido,
            "estado_registro_original": original.estado_registro,
            "saldo_pendiente_soles": float(balance(db, pedido)),
            "estado_pago": actual_state(db, pedido),
            "advertencia": 'Anular un registro NO demuestra devolución de dinero. '
                'Evaluaciones anteriores permanecen como evidencia histórica y deben revisarse; '
                'no son una nueva autorización de despacho.'}

    @app.post('/api/pagos/{id_pago}/anular', dependencies=[Depends(check_csrf)])
    def void_payment(id_pago: int, payload: PagoAnularIn, request: Request,
                     db: Session = Depends(db_session), user: Usuario = Depends(owner)):
        with request.app.state.evaluation_lock:
            return adjust_payment(id_pago, db, user, payload.motivo, request=request)

    @app.post('/api/pagos/{id_pago}/rectificar', dependencies=[Depends(check_csrf)])
    def rectify_payment(id_pago: int, payload: PagoRectificarIn, request: Request,
                        db: Session = Depends(db_session), user: Usuario = Depends(owner)):
        with request.app.state.evaluation_lock:
            return adjust_payment(id_pago, db, user, payload.motivo, replacement=payload, request=request)

    @app.post("/api/pagos", status_code=201, dependencies=[Depends(check_csrf)])
    def create_payment(payload: PagoIn, request: Request,
                       db: Session = Depends(db_session), user: Usuario = Depends(current_user)):
        with request.app.state.evaluation_lock:
            p = db.scalar(select(PedidoCredito).where(PedidoCredito.id_pedido == payload.id_pedido).with_for_update())
            if not p:
                raise HTTPException(404, "Pedido no encontrado.")
            if p.estado_operativo == "CANCELADO":
                raise HTTPException(409, "Pedido cancelado: no se aceptan nuevas cobranzas.")
            remaining = balance(db, p)
            if payload.monto_pagado_soles > remaining:
                raise HTTPException(409, f"El pago supera el saldo pendiente S/ {remaining:.2f}.")
            now = now_lima()
            item = PagoLiquidacion(id_pedido=p.id_pedido, fecha_hora_pago=now,
                monto_pagado_soles=soles(payload.monto_pagado_soles), medio_pago=payload.medio_pago,
                dias_mora_calculados=max((now.date() - p.fecha_vencimiento).days, 0))
            db.add(item)
            db.flush()
            p.estado_pago = actual_state(db, p, now.date())
            log(db, user, "PAGO_REGISTRADO", f"pago_liquidacion:{item.id_pago}")
            actor_id = user.id_usuario
            db.commit()
            etl_info = auto_etl_after_commit(request, actor_id, 'PAGO_REGISTRADO')
            return {"auto_etl": etl_info, "id_pago": item.id_pago, "id_pedido": item.id_pedido,
                    "saldo_pendiente_soles": float(balance(db, p)), "estado_pago": p.estado_pago}

    @app.get("/api/dashboard/resumen")
    def dashboard(db: Session = Depends(db_session), user: Usuario = Depends(current_user)):
        # Dashboard operacional fase 1. NO es el Datamart OLAP solicitado para la entrega final.
        orders = db.scalars(select(PedidoCredito)).all()
        total_pending = sum((balance(db, p) for p in orders), Decimal("0.00"))
        return {"clientes": db.scalar(select(func.count()).select_from(ClienteComercial)),
            "pedidos": len(orders), "pedidos_vencidos": sum(1 for p in orders if actual_state(db, p) == "MOROSO"),
            "saldo_pendiente_soles": float(total_pending), "fuente": "OLTP (provisional; OLAP pendiente)"}

    @app.get("/api/olap/estado")
    def olap_status(db: Session = Depends(db_session), user: Usuario = Depends(current_user)):
        result = dashboard_olap(db)
        result['auto_etl_habilitado'] = auto_etl_enabled()
        result['politica_etl'] = ('AUTOMATICO_DESPUES_DE_COMMIT' if auto_etl_enabled()
                                 else 'SOLO_MANUAL')
        return result

    @app.get("/api/olap/etl/diagnostico")
    def olap_etl_preview(db: Session = Depends(db_session), user: Usuario = Depends(owner)):
        plan = plan_etl(db)
        return {"evaluaciones_oltp": plan["total_evaluaciones"],
                "aptas_para_etl": len(plan["aptas"]), "omitidas": plan["omitidas"],
                "modo": "PREVISUALIZACION_SIN_ESCRITURAS",
                "advertencia": "No se extraen pagos ni predicciones del historial Excel."}

    @app.post("/api/olap/etl/sincronizar", dependencies=[Depends(check_csrf)])
    def olap_etl_sync(db: Session = Depends(db_session), user: Usuario = Depends(owner)):
        with app.state.etl_lock:
            try:
                output = rebuild_olap(db, user)
                db.commit()  # Reconstrucción OLAP y auditoría en una transacción.
                return output
            except Exception:
                db.rollback()
                raise

    # Fase 6A / CU-09: consulta y exportación READ-ONLY de eventos OLTP.
    # La auditoría contiene justificaciones humanas: únicamente propietario.
    @app.get("/api/auditoria/acciones")
    def audit_actions(user: Usuario = Depends(owner)):
        return {"tipos_accion": list(ACTION_TYPES)}

    @app.get("/api/auditoria/registros")
    def audit_entries(limite: int = 30, desplazamiento: int = 0,
                      desde: date | None = None, hasta: date | None = None,
                      accion: str | None = None, id_usuario: int | None = None,
                      db: Session = Depends(db_session), user: Usuario = Depends(owner)):
        try:
            return list_audit(db, limite=limite, desplazamiento=desplazamiento,
                desde=desde, hasta=hasta, accion=accion, id_usuario=id_usuario)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/auditoria/resumen")
    def audit_metrics(desde: date | None = None, hasta: date | None = None,
                      accion: str | None = None, id_usuario: int | None = None,
                      db: Session = Depends(db_session), user: Usuario = Depends(owner)):
        try:
            return audit_summary(db, desde=desde, hasta=hasta,
                accion=accion, id_usuario=id_usuario)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    # Fase 7O: revisión operacional de excepciones, sin escrituras ni cambios automáticos.
    @app.get('/api/auditoria/excepciones-comerciales')
    def operation_exceptions(limite: int = Query(default=20, ge=1, le=100),
                             desplazamiento: int = Query(default=0, ge=0, le=10000),
                             prioridad: Literal['TODAS', 'ALTA', 'REVISION', 'INFORMATIVA'] = 'TODAS',
                             db: Session = Depends(db_session), user: Usuario = Depends(owner)):
        return commercial_exceptions(db, limite=limite, desplazamiento=desplazamiento,
                                     prioridad=prioridad)

    # CU-09 Fase 7H: ciclo registrado -> evaluación -> decisión; sólo lectura.
    # Nunca equiparar fecha de pedido programada con inicio de solicitud.
    @app.get("/api/auditoria/ciclos")
    def audit_cycles(limite: int = 20, desplazamiento: int = 0,
                     db: Session = Depends(db_session), user: Usuario = Depends(owner)):
        try:
            return list_cycles(db, limite=limite, desplazamiento=desplazamiento)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/auditoria/ciclos/{id_evaluacion}")
    def audit_cycle_detail(id_evaluacion: int, db: Session = Depends(db_session),
                           user: Usuario = Depends(owner)):
        item = db.get(EvaluacionCrediticia, id_evaluacion)
        if item is None:
            raise HTTPException(404, "Evaluación no encontrada.")
        return evaluation_cycle(db, item)

    @app.get("/api/auditoria/exportar")
    def audit_export(formato: str = 'csv', desde: date | None = None,
                     hasta: date | None = None, accion: str | None = None,
                     id_usuario: int | None = None,
                     db: Session = Depends(db_session), user: Usuario = Depends(owner)):
        if formato not in ('csv', 'json'):
            raise HTTPException(422, 'Seleccione CSV o JSON.')
        try:
            rows = export_rows(db, desde=desde, hasta=hasta,
                accion=accion, id_usuario=id_usuario)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except OverflowError as exc:
            raise HTTPException(409, str(exc)) from exc
        content = audit_csv(rows) if formato == 'csv' else audit_json(rows)
        filename = f'los_linos_auditoria.{formato}'
        media = 'text/csv; charset=utf-8' if formato == 'csv' else 'application/json; charset=utf-8'
        return Response(content=content, media_type=media,
                        headers={'Content-Disposition': f'attachment; filename="{filename}"',
                                 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})

    @app.get("/api/modelo/estado")
    def model_status(request: Request, user: Usuario = Depends(current_user)):
        return request.app.state.ml_service.status()

    @app.get("/api/evaluaciones/diagnostico/{id_pedido}")
    def diagnostic_evaluation(id_pedido: int, db: Session = Depends(db_session),
                              user: Usuario = Depends(current_user)):
        """Diagnóstico legible, sin ML ni escrituras; jamás autoriza el despacho."""
        order = db.get(PedidoCredito, id_pedido)
        if order is None:
            raise HTTPException(404, "Pedido no encontrado.")
        return diagnosticar_evaluacion(db, order)

    @app.get("/api/evaluaciones/preparar/{id_pedido}")
    def prepare_evaluation(id_pedido: int, db: Session = Depends(db_session),
                           user: Usuario = Depends(current_user)):
        order = db.get(PedidoCredito, id_pedido)
        if order is None:
            raise HTTPException(404, "Pedido no encontrado.")
        try:
            raw, provenance = build_features(db, order)
        except InsufficientHistory as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"id_pedido": id_pedido, "variables_crudas": raw, "trazabilidad": provenance}

    def existing_evaluation_for_order(db: Session, id_cliente: int, id_pedido: int):
        item = latest_for_order(db, id_cliente, id_pedido)
        return item['id_evaluacion'] if item else None

    @app.get('/api/evaluaciones/pedido/{id_pedido}/versiones')
    def evaluation_versions(id_pedido: int, db: Session = Depends(db_session),
                            user: Usuario = Depends(current_user)):
        order = db.get(PedidoCredito, id_pedido)
        if not order:
            raise HTTPException(404, 'Pedido no encontrado.')
        versions = versions_by_order(db, order.id_cliente, id_pedido)
        return {'id_pedido': id_pedido, 'total_versiones': len(versions),
                'versiones': [{
                    'id_evaluacion': row['id_evaluacion'], 'version_pedido': i+1,
                    'vigente': i==len(versions)-1,
                    'estado_evaluacion': row['evaluacion'].estado_evaluacion,
                    'fecha_evaluacion': row['evaluacion'].fecha_evaluacion.isoformat(),
                    'categoria_riesgo': row['prediccion'].categoria_riesgo,
                    'id_evaluacion_anterior': versions[i-1]['id_evaluacion'] if i else None,
                } for i,row in enumerate(versions)],
                'advertencia': 'Versiones históricas inmutables; solo la última puede fundamentar una decisión nueva.'}

    @app.get("/api/evaluaciones")
    def list_evaluations(limite: int = 80, db: Session = Depends(db_session),
                         user: Usuario = Depends(current_user)):
        if not 1 <= limite <= 200:
            raise HTTPException(422, "El límite debe estar entre 1 y 200.")
        rows = db.execute(select(EvaluacionCrediticia, PrediccionStacking, ExplicacionShap)
            .join(PrediccionStacking, PrediccionStacking.id_evaluacion == EvaluacionCrediticia.id_evaluacion)
            .outerjoin(ExplicacionShap, ExplicacionShap.id_prediccion == PrediccionStacking.id_prediccion)
            .order_by(EvaluacionCrediticia.id_evaluacion.desc()).limit(limite)).all()
        return [{
            "id_evaluacion": ev.id_evaluacion,
            "id_cliente": ev.id_cliente,
            "id_pedido": (exp.aporte_variables or {}).get("id_pedido") if exp and isinstance(exp.aporte_variables,dict) else None,
            "fecha_evaluacion": ev.fecha_evaluacion.isoformat(),
            "estado_evaluacion": ev.estado_evaluacion,
            "risk_probability": float(pred.probabilidad_riesgo),
            "risk_category": pred.categoria_riesgo,
            **(version_metadata(db, ev.id_cliente, exp.aporte_variables['id_pedido'], ev.id_evaluacion)
               if exp and isinstance(exp.aporte_variables, dict) and
               _order_id(exp.aporte_variables) else {}),
        } for ev, pred, exp in rows]

    def save_evaluation(db: Session, request: Request, user: Usuario, order: PedidoCredito,
                        raw: dict, provenance: dict, *, prior: dict | None = None,
                        reason: str | None = None, version_number: int = 1):
        train_date = os.environ.get("MODEL_TRAIN_DATE", "")
        try:
            recorded_train_date = date.fromisoformat(train_date)
        except ValueError:
            raise HTTPException(503, "Configure MODEL_TRAIN_DATE=AAAA-MM-DD con la fecha real de entrenamiento antes de registrar evaluaciones.")
        if recorded_train_date > now_lima().date():
            raise HTTPException(422, "La fecha de entrenamiento no puede ser futura.")
        try:
            result = request.app.state.ml_service.predict(raw)
        except ModelUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        # Las métricas son las GUARDADAS en Cuaderno 2 (test independiente), no
        # son estimaciones nuevas de esta aplicación ni resultados reproducidos aquí.
        model_version = db.scalar(select(VersionModelo).where(
            VersionModelo.codigo_version == MODEL_DB_VERSION))
        if model_version is None:
            model_version = VersionModelo(codigo_version=MODEL_DB_VERSION,
                fecha_entrenamiento=recorded_train_date,
                metrica_roc_auc=Decimal("0.9957"), metrica_recall=Decimal("0.9494"))
            db.add(model_version)
            db.flush()
        state = {"Bajo": "APROBADA", "Medio": "CONDICIONADA",
                 "Alto": "BLOQUEADA_PROPIETARIO"}[result["risk_category"]]
        evaluation = EvaluacionCrediticia(id_cliente=order.id_cliente,
            id_usuario=user.id_usuario, fecha_evaluacion=now_lima(),
            dias_atraso_previos=raw["dias_atraso_previos"],
            ratio_linea_usada=Decimal(str(round(raw["ratio_linea_utilizada"],3))),
            pagos_incompletos_3m=raw["pagos_incompletos_ult3m"],
            estado_evaluacion=state)
        db.add(evaluation)
        db.flush()
        pred = PrediccionStacking(id_evaluacion=evaluation.id_evaluacion,
            id_version_modelo=model_version.id_version_modelo,
            probabilidad_riesgo=Decimal(str(round(result["risk_probability"],4))),
            categoria_riesgo=result["risk_category"],
            umbral_aplicado=Decimal(str(round(result["applied_threshold"],4))))
        db.add(pred)
        db.flush()
        first = result["top_contributing_factors"][0]
        json_data = {"contribuciones": result["todos_aportes"],
            "factores_principales": result["top_contributing_factors"],
            "trazabilidad": provenance, "variables_crudas": raw,
            "auditoria_shap": result["auditoria_shap"],
            # Persiste la medición de inferencia + SHAP junto a la predicción.
            # No incluye la carga de .joblib, el tráfico HTTP ni el commit SQL.
            "latencia_ms": result["latencia_ms"],
            "latencia_alcance": "preprocesamiento_inferencia_SHAP",
            "id_pedido": order.id_pedido,
            "version_pedido": version_number,
            "reevaluacion_de": prior['id_evaluacion'] if prior else None,
            "motivo_reevaluacion": reason if prior else None,
            "tipo_reevaluacion": ("CAMBIO_VARIABLES" if prior and
                raw != prior['datos'].get('variables_crudas') else
                "CAMBIO_EVIDENCIA" if prior else None),
            "modelo_real": True, "advertencia": "Prototipo académico; las decisiones requieren supervisión humana."}
        explanation = ExplicacionShap(id_prediccion=pred.id_prediccion,
            valor_base_shap=Decimal(str(round(result["auditoria_shap"]["valor_esperado"],6))),
            factor_principal=first["feature"], aporte_variables=json_data)
        db.add(explanation)
        log(db, user, f"EVALUACION_COMPLETADA|seg={result['latencia_ms']/1000:.2f}",
            f"evaluacion_crediticia:{evaluation.id_evaluacion}")
        if prior:
            # Motivo de la nueva versión también queda en el JSON SHAP; no
            # reescribir la evaluación ni el dictamen anterior.
            log(db, user, f"REEVALUACION_COMPLETADA|de={prior['id_evaluacion']}|motivo={reason[:75]}",
                f"evaluacion_crediticia:{evaluation.id_evaluacion}")
        actor_id = user.id_usuario
        db.commit()
        etl_info = auto_etl_after_commit(request, actor_id, 'EVALUACION_COMPLETADA')
        return {"auto_etl": etl_info, **{k:v for k,v in result.items() if k!="todos_aportes"},
            "id_evaluacion": evaluation.id_evaluacion, "id_pedido": order.id_pedido,
            "id_cliente": order.id_cliente, "estado_evaluacion": state,
            "version_pedido": version_number, "reevaluacion_de": prior['id_evaluacion'] if prior else None,
            "trazabilidad": provenance,
            "contribuciones": result["todos_aportes"]}


    @app.post('/api/evaluaciones/predecir', dependencies=[Depends(check_csrf)])
    def predict(payload: EvaluacionIn, request: Request,
                db: Session = Depends(db_session), user: Usuario = Depends(current_user)):
        # Modo local: serializar creación para evitar dos primeras evaluaciones.
        with request.app.state.evaluation_lock:
            order = db.get(PedidoCredito, payload.id_pedido, with_for_update=True)
            if order is None:
                raise HTTPException(404, 'Pedido no encontrado.')
            already = latest_for_order(db, order.id_cliente, order.id_pedido)
            if already:
                raise HTTPException(409, f"Ya existe la evaluación #{already['id_evaluacion']}; usa Reevaluar con justificación si cambiaron las condiciones.")
            try:
                raw, provenance = build_features(db, order)
            except InsufficientHistory as exc:
                raise HTTPException(409, str(exc)) from exc
            return save_evaluation(db, request, user, order, raw, provenance)

    @app.post('/api/evaluaciones/{id_evaluacion}/reevaluar', dependencies=[Depends(check_csrf)])
    def reevaluate(id_evaluacion: int, payload: ReevaluacionIn, request: Request,
                   db: Session = Depends(db_session), user: Usuario = Depends(owner)):
        with request.app.state.evaluation_lock:
            previous = db.get(EvaluacionCrediticia, id_evaluacion)
            if not previous:
                raise HTTPException(404, 'Evaluación anterior no encontrada.')
            pred = db.scalar(select(PrediccionStacking).where(
                PrediccionStacking.id_evaluacion == id_evaluacion))
            exp = db.scalar(select(ExplicacionShap).where(
                ExplicacionShap.id_prediccion == pred.id_prediccion)) if pred else None
            saved = exp.aporte_variables if exp and isinstance(exp.aporte_variables, dict) else {}
            order_id = _order_id(saved)
            order = (db.get(PedidoCredito, order_id, with_for_update=True) if order_id else None)
            if not order or order.id_cliente != previous.id_cliente:
                raise HTTPException(409, 'La evaluación anterior no tiene un pedido verificable.')
            versions = versions_by_order(db, order.id_cliente, order.id_pedido)
            if not versions or versions[-1]['id_evaluacion'] != id_evaluacion:
                raise HTTPException(409, 'La evaluación seleccionada ya no es la última versión.')
            if order.estado_operativo != 'REGISTRADO':
                raise HTTPException(409, 'Solo se reevalúan pedidos REGISTRADOS, no despachados, cancelados ni antiguos sin verificar.')
            if db.scalar(select(func.count()).select_from(PagoLiquidacion).where(
                    PagoLiquidacion.id_pedido == order.id_pedido)):
                raise HTTPException(409, 'Este pedido tiene cobros registrados; no se permite reevaluar sin conciliación específica.')
            if not isinstance(saved.get('variables_crudas'), dict) or len(saved['variables_crudas']) != 15:
                raise HTTPException(409, 'La versión anterior no conserva las 15 variables comparables.')
            try:
                raw, provenance = build_features(db, order)
            except InsufficientHistory as exc:
                raise HTTPException(409, str(exc)) from exc
            coherence = compare_context(saved, provenance.get('contexto_modalidad_cobro'))
            if raw == saved['variables_crudas'] and not coherence['requiere_reevaluacion']:
                raise HTTPException(409, 'Las 15 variables y su contexto siguen iguales: no se creará una predicción duplicada.')
            return save_evaluation(db, request, user, order, raw, provenance,
                                   prior=versions[-1], reason=payload.motivo,
                                   version_number=len(versions)+1)

    @app.get("/api/evaluaciones/{id_evaluacion}")
    def evaluation_details(id_evaluacion: int, db: Session = Depends(db_session),
                           user: Usuario = Depends(current_user)):
        obj = db.get(EvaluacionCrediticia, id_evaluacion)
        if obj is None:
            raise HTTPException(404, "Evaluación no encontrada.")
        pred = db.scalar(select(PrediccionStacking).where(PrediccionStacking.id_evaluacion == id_evaluacion))
        shap_row = db.scalar(select(ExplicacionShap).where(ExplicacionShap.id_prediccion == pred.id_prediccion))
        explanation_data = shap_row.aporte_variables if shap_row and isinstance(shap_row.aporte_variables, dict) else {}
        latency = saved_latency(db, id_evaluacion, explanation_data)
        return {"id_evaluacion": id_evaluacion, "id_cliente": obj.id_cliente,
            "id_pedido": (shap_row.aporte_variables or {}).get("id_pedido") if shap_row else None,
            "fecha_evaluacion": obj.fecha_evaluacion.isoformat(),
            "estado_evaluacion": obj.estado_evaluacion,
            "risk_probability": float(pred.probabilidad_riesgo),
            "risk_category": pred.categoria_riesgo,
            **(version_metadata(db, obj.id_cliente, explanation_data['id_pedido'], id_evaluacion)
               if _order_id(explanation_data) else {}),
            "datos_explicacion": explanation_data if shap_row else None,
            **latency,
            "revision_humana": bool(pred and pred.categoria_riesgo == "Alto"),
            "advertencia": "Prototipo: el estado no constituye prueba de despacho físico."}

    @app.get('/api/evaluaciones/{id_evaluacion}/integridad-contexto')
    def context_integrity(id_evaluacion: int, db: Session = Depends(db_session),
                          user: Usuario = Depends(owner)):
        """Solo lectura; compara la última versión con el contexto OLTP actual."""
        ev = db.get(EvaluacionCrediticia, id_evaluacion)
        if not ev:
            raise HTTPException(404, 'Evaluación no encontrada.')
        pred = db.scalar(select(PrediccionStacking).where(
            PrediccionStacking.id_evaluacion == id_evaluacion))
        exp = db.scalar(select(ExplicacionShap).where(
            ExplicacionShap.id_prediccion == pred.id_prediccion)) if pred else None
        saved = exp.aporte_variables if exp and isinstance(exp.aporte_variables, dict) else {}
        order_id = _order_id(saved)
        order = db.get(PedidoCredito, order_id) if order_id else None
        if not order or order.id_cliente != ev.id_cliente:
            return {'id_evaluacion': id_evaluacion, 'estado': 'SIN_PEDIDO_VERIFICABLE',
                    'requiere_reevaluacion': True, 'es_vigente': False,
                    'campos_modificados': [], 'variables_modificadas': [],
                    'advertencia': 'No existe un pedido vinculado verificable.'}
        latest = latest_for_order(db, order.id_cliente, order.id_pedido)
        report = diagnosticar_evaluacion(db, order)
        coherence = compare_context(saved, report.get('contexto_modalidad_cobro'))
        before = saved.get('variables_crudas')
        actual = report.get('variables_crudas')
        variable_changes = (sorted(k for k in set(before) | set(actual)
                         if before.get(k) != actual.get(k))
                         if isinstance(before, dict) and isinstance(actual, dict) else [])
        is_latest = latest is not None and latest['id_evaluacion'] == id_evaluacion
        return {'id_evaluacion': id_evaluacion, 'id_pedido': order.id_pedido,
                'es_vigente': is_latest, 'evaluable': bool(report['evaluable']),
                'bloqueos_diagnostico': report['bloqueos'],
                'variables_modificadas': variable_changes,
                **coherence,
                'requiere_reevaluacion': (coherence['requiere_reevaluacion'] or
                    bool(variable_changes) or not report['evaluable']),
                'advertencia': (coherence['advertencia'] +
                    ' Es una revisión de trazabilidad, no una validación científica del modelo.'),
        }

    @app.get("/api/evaluaciones/{id_evaluacion}/revision")
    def check_owner_review(id_evaluacion: int, db: Session = Depends(db_session),
                           user: Usuario = Depends(owner)):
        ev = db.get(EvaluacionCrediticia, id_evaluacion)
        if ev is None:
            raise HTTPException(404, "Evaluación no encontrada.")
        return owner_review(db, ev)

    @app.get("/api/evaluaciones/{id_evaluacion}/auditoria")
    def audit_owner_decisions(id_evaluacion: int, db: Session = Depends(db_session),
                              user: Usuario = Depends(owner)):
        if db.get(EvaluacionCrediticia, id_evaluacion) is None:
            raise HTTPException(404, "Evaluación no encontrada.")
        return {"id_evaluacion": id_evaluacion,
                "decisiones": decision_audit(db, id_evaluacion)}

    @app.post("/api/evaluaciones/{id_evaluacion}/autorizar", dependencies=[Depends(check_csrf)])
    def owner_decision(id_evaluacion: int, payload: DecisionPropietarioIn, request: Request,
                       db: Session = Depends(db_session), user: Usuario = Depends(owner)):
        with request.app.state.evaluation_lock:
            ev = db.get(EvaluacionCrediticia, id_evaluacion)
            if ev is None:
                raise HTTPException(404, "Evaluación no encontrada.")
            if ev.estado_evaluacion != "BLOQUEADA_PROPIETARIO":
                raise HTTPException(409, "Solo puede decidir sobre evaluaciones bloqueadas pendientes.")
            # AUTORIZAR requiere volver a comparar los datos actuales con los de la predicción.
            # RECHAZAR sigue permitido si el contexto cambió; nunca reabre el crédito.
            review = owner_review(db, ev)
            if payload.decision == "AUTORIZAR" and not review["puede_autorizar"]:
                raise HTTPException(409, {"mensaje": "No se permite autorizar esta evaluación.",
                                          "bloqueos": review["bloqueos"]})
            if payload.decision == "RECHAZAR" and not review["puede_rechazar"]:
                raise HTTPException(409, "La evaluación ya fue resuelta.")
            reason = payload.justificacion.strip()
            if len(reason) < 10:
                raise HTTPException(422, "La justificación debe tener al menos 10 caracteres útiles.")
            # Escritura atómica condicional: dos peticiones concurrentes no deciden dos veces.
            state = "AUTORIZADA_PROPIETARIO" if payload.decision == "AUTORIZAR" else "RECHAZADA"
            changed = db.execute(update(EvaluacionCrediticia)
                .where(EvaluacionCrediticia.id_evaluacion == id_evaluacion,
                       EvaluacionCrediticia.estado_evaluacion == "BLOQUEADA_PROPIETARIO")
                .values(estado_evaluacion=state))
            if changed.rowcount != 1:
                db.rollback()
                raise HTTPException(409, "La evaluación ya fue resuelta por otra solicitud.")
            log(db, user, f"DECISION_{payload.decision}|{reason}",
                f"evaluacion_crediticia:{id_evaluacion}")
            actor_id = user.id_usuario
            db.commit()
            etl_info = auto_etl_after_commit(request, actor_id, 'DECISION_' + payload.decision)
            return {"auto_etl": etl_info, "id_evaluacion": id_evaluacion, "estado_evaluacion": state,
                    "decision": payload.decision, "mensaje":
                    "Decisión excepcional registrada y auditada; no acredita un despacho físico."}

    return app


app = create_app()
