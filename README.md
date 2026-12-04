
# Sistema Predictivo de Riesgo Crediticio — Panadería Los Linos

Sistema web de evaluación predictiva del riesgo crediticio para la Panadería **Los Linos**, ubicada en el Callao, Perú. Integra aprendizaje automático mediante un modelo Ensemble Stacking e inteligencia artificial explicable (XAI) mediante SHAP, con el propósito de apoyar la toma de decisiones sobre el otorgamiento de crédito comercial.

## 1. Descripción del proyecto

El proyecto consiste en diseñar y construir un sistema predictivo que permita estimar el riesgo de morosidad de los clientes comerciales de la Panadería Los Linos.

La solución integra:

- Gestión de clientes y operaciones comerciales.
- Registro y seguimiento de pedidos y pagos.
- Evaluación predictiva del riesgo crediticio.
- Explicación de las predicciones mediante SHAP.
- Registro de decisiones y trazabilidad de auditoría.
- Procesamiento y sincronización de información comercial hacia estructuras analíticas.

## 2. Objetivos

### Objetivo general

Diseñar y construir un sistema predictivo con Ensemble Stacking e inteligencia artificial explicable para el riesgo crediticio en la Panadería Los Linos del Callao.

### Objetivos específicos

- Preparar y transformar los datos históricos para el entrenamiento de modelos predictivos.
- Construir un modelo Ensemble Stacking para la clasificación del riesgo de morosidad.
- Incorporar técnicas de inteligencia artificial explicable mediante SHAP.
- Desarrollar una aplicación web para gestionar y evaluar el riesgo crediticio.
- Integrar mecanismos de persistencia, auditoría y procesamiento analítico de información.

## 3. Funcionalidades principales

- Administración de clientes comerciales.
- Gestión de pedidos y operaciones de crédito.
- Registro de pagos y seguimiento de saldos.
- Evaluación del riesgo crediticio mediante el modelo predictivo.
- Visualización de explicaciones SHAP.
- Revisión y reevaluación de predicciones.
- Gestión de decisiones por parte del propietario.
- Consulta de versiones y registros de auditoría.
- Procesamiento ETL para información analítica.
- Control de acceso según el perfil del usuario.

## 4. Arquitectura del sistema

La solución utiliza una arquitectura de cuatro capas:

| Capa | Responsabilidad |
|---|---|
| Presentación | Interfaz web mediante HTML, CSS, JavaScript y plantillas Jinja2. |
| API y negocio | Servicios FastAPI, validaciones y reglas de negocio. |
| ML y explicabilidad | Preparación de características, Ensemble Stacking y SHAP. |
| Persistencia | Acceso a datos mediante SQLAlchemy y almacenamiento SQLite o PostgreSQL. |

La aplicación sigue un enfoque de monolito modular, con separación lógica de responsabilidades.

## 5. Tecnologías utilizadas

### Backend
- Python 3.13
- FastAPI
- Uvicorn
- Pydantic
- SQLAlchemy
- Jinja2

### Frontend
- HTML5
- CSS3
- JavaScript
- Tailwind CSS
- Chart.js

### Aprendizaje automático e inteligencia artificial explicable
- Scikit-learn
- CatBoost
- XGBoost
- LightGBM
- Imbalanced-learn
- SHAP
- NumPy
- Pandas
- Joblib

### Persistencia e infraestructura
- SQLite
- PostgreSQL
- Supabase
- Render
- Docker

## 6. Modelo predictivo y notebooks

El desarrollo del modelo se encuentra documentado mediante tres notebooks:

| Notebook | Propósito |
|---|---|
| `01_Preprocesamiento_y_SMOTE_HE2_COMPATIBLE_VALIDADO.ipynb` | Preparación de datos y tratamiento del desbalance de clases. |
| `02_Modelado_Ensemble_Stacking_HE2_CARGA_CORREGIDA.ipynb` | Entrenamiento y construcción del modelo Ensemble Stacking. |
| `03_Explicabilidad_XAI_SHAP_OE3_HE3_Los_Linos.ipynb` | Interpretación de predicciones mediante SHAP. |

Los notebooks se encuentran en el directorio `notebooks/`.

El proyecto contempla 15 variables predictoras de entrada y 23 columnas utilizadas en el procesamiento de explicabilidad SHAP.

Los artefactos del modelo se descargan desde almacenamiento privado y se verifican mediante hashes SHA-256. Los archivos `.joblib` no se publican directamente en el repositorio.

## 7. Estructura del repositorio

```text
los-linos-demo-despliegue/
│
├── app/
│   ├── main.py
│   ├── database.py
│   └── módulos de aplicación
│
├── artifacts/
│   ├── .gitkeep
│   └── model_sha256.json
│
├── notebooks/
│   ├── 01_Preprocesamiento_y_SMOTE_HE2_COMPATIBLE_VALIDADO.ipynb
│   ├── 02_Modelado_Ensemble_Stacking_HE2_CARGA_CORREGIDA.ipynb
│   └── 03_Explicabilidad_XAI_SHAP_OE3_HE3_Los_Linos.ipynb
│
├── scripts/
│   ├── setup.py
│   ├── download_private_models.py
│   └── scripts de validación y migración
│
├── static/
├── templates/
│   └── index.html
│
├── .dockerignore
├── .gitignore
├── Dockerfile
├── MANIFIESTO_8G.json
├── requirements.txt
└── requirements-ml.txt
```

## 8. Instalación y ejecución local

### Requisitos

- Python 3.13.
- Git.
- Acceso autorizado al almacenamiento privado de los modelos.

### 8.1. Clonar el repositorio

```bash
git clone https://github.com/nicolle8101/los-linos-demo-despliegue.git
cd los-linos-demo-despliegue
```

### 8.2. Crear un entorno virtual

En Windows PowerShell:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 8.3. Instalar dependencias

```powershell
python -m pip install --upgrade pip
pip install -r requirements-ml.txt
```

### 8.4. Configurar el acceso a los modelos privados

La aplicación necesita los artefactos predictivos para realizar evaluaciones.

Configura la variable de entorno `SUPABASE_SECRET_KEY` mediante un mecanismo seguro y ejecuta:

```powershell
python scripts/download_private_models.py
```

No publiques esta clave ni la incorpores al código fuente.

### 8.5. Inicializar la base de datos

Para una instalación nueva:

```powershell
python scripts/setup.py
```

El asistente solicita los datos necesarios para configurar el usuario propietario y las vueltas de reparto.

Este paso está destinado a una base de datos nueva. No debe utilizarse para reemplazar una base de datos existente con información que se desee conservar.

### 8.6. Iniciar la aplicación

```powershell
uvicorn app.main:app --reload
```

La aplicación estará disponible en:

- Aplicación web: http://127.0.0.1:8000
- Estado del servicio: http://127.0.0.1:8000/api/health
- Documentación API local: http://127.0.0.1:8000/docs

## 9. Configuración del entorno de producción

La configuración de producción requiere variables de entorno:

| Variable | Descripción |
|---|---|
| `APP_ENV` | Entorno de ejecución. Debe ser `production`. |
| `DATABASE_URL` | Conexión PostgreSQL mediante Psycopg 3 y TLS. |
| `SESSION_SECRET` | Clave segura para las sesiones, de al menos 32 caracteres. |
| `COOKIE_SECURE` | Debe estar habilitada en producción. |
| `ALLOWED_HOSTS` | Dominios autorizados para acceder a la aplicación. |
| `MODEL_TRAIN_DATE` | Fecha de entrenamiento del modelo en formato `YYYY-MM-DD`. |
| `SUPABASE_SECRET_KEY` | Credencial privada para descargar los artefactos del modelo. |

Las credenciales deben configurarse en el gestor de variables de entorno de la infraestructura correspondiente. Nunca deben publicarse en GitHub.

## 10. Datos y seguridad

El repositorio contiene el código fuente y los notebooks del proyecto, pero no debe incluir:

- Bases de datos comerciales.
- Archivos históricos originales.
- Credenciales y archivos `.env`.
- Artefactos privados `.joblib`.
- Copias de seguridad.
- Archivos con información confidencial.

Para demostraciones se contempla el uso de una base de datos sintética independiente de los datos comerciales originales.

La base de referencia histórica se utiliza para consulta y no debe confundirse con la base de datos operativa.

## 11. Validación y pruebas

El proyecto cuenta con scripts de validación asociados a las fases de desarrollo, entre ellos:

- `aceptacion_fase7p.py`
- `verificar_fase7r.py`
- `verificar_fase8c1.py`
- `validar_artefactos.py`

Estos scripts permiten verificar distintos aspectos de la aplicación, sus componentes y los artefactos del modelo.

Deben ejecutarse según sus requisitos y configuración correspondientes; no todos se ejecutan automáticamente al iniciar el servicio.

## 12. Despliegue de demostración

La aplicación cuenta con un entorno de demostración desplegado en Render:

https://los-linos-demo-despliegue.onrender.com

La disponibilidad del servicio depende del estado de la infraestructura y de la configuración de sus servicios asociados.

## 13. Metodología

El desarrollo integra CRISP-DM con Ingeniería de Software por Capas como metodología marco.

Esta combinación permite organizar el trabajo de preparación de datos, modelado predictivo, evaluación, explicabilidad e implementación del sistema.

## 14. Alcance académico

Este sistema forma parte del proyecto académico:

**“Diseñar y construir un sistema predictivo con Ensemble Stacking e inteligencia artificial explicable para el riesgo crediticio en la Panadería Los Linos del Callao”.**

Su finalidad es proporcionar una herramienta de apoyo para la evaluación del riesgo crediticio y la interpretación de las predicciones, manteniendo la decisión comercial bajo responsabilidad del propietario.

---

**Panadería Los Linos — Sistema Predictivo de Riesgo Crediticio**  
Proyecto académico de Ingeniería de Sistemas.
