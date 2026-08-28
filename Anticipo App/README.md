# App de Gestión de Anticipos a Proveedores

Réplica funcional en Streamlit del modelo de datos real extraído de tu archivo
`Modelo_Anticipos.pbix` (informe **"Informe anticipos"**, tablas `PROVEEDORES`,
`AREAS`, `SALDO`, `Calendario` y `T_TI_BI_GL50000`, con las medidas DAX
`ANTICIPOS` y `SALDO ANTICIPO`).

## 1. Qué incluye la carpeta

```
anticipos_app/
├── app.py                  # Aplicación Streamlit completa
├── requirements.txt        # Dependencias
├── data/
│   ├── proveedores.csv     # Dimensión PROVEEDORES real (14.760 registros)
│   ├── areas.csv           # Dimensión AREAS / Gerencias real (107 registros)
│   └── saldo_inicial.csv   # Semilla histórica real de la tabla SALDO
└── soportes/                # Aquí se guardan los PDF que subas desde la app
```

Al primer arranque, la app crea `anticipos.db` (SQLite) y carga automáticamente
`proveedores.csv`, `areas.csv` y `saldo_inicial.csv` como datos base. A partir
de ahí, todo lo que registres queda persistido en esa base local: no se pierde
nada al refrescar la página.

## 2. Cómo replica el modelo de Power BI

| Power BI | En la app |
|---|---|
| Tabla `PROVEEDORES` (NIT, NOMBRE) | Tabla `proveedores` en SQLite |
| Tabla `AREAS` (Código, Área, Gerencia) | Tabla `areas` en SQLite |
| Tabla `SALDO` (saldo histórico por NIT/Área) | Semilla inicial de la tabla `anticipos` |
| Relación `SALDO.NIT → PROVEEDORES.NIT` | `merge` automático NIT → Proveedor en el formulario |
| Relación `SALDO.CODIGO → AREAS.Código` | `merge` automático Código → Área/Gerencia en el formulario |
| Medida `SALDO ANTICIPO` | Tarjeta KPI "Saldo Anticipos" (suma de montos activos) |
| Medida `ANTICIPOS` | Base del cálculo de saldos por registro |

La tabla operativa `anticipos` es el equivalente al concepto de "Expedientes"
que describiste: cada fila es un anticipo con NIT, proveedor, gerencia/área,
fecha, monto, estado (badge de color), soporte PDF y botones de acción.

> Nota: la tabla `T_TI_BI_GL50000` del `.pbix` tiene **1.235.312 filas** de
> detalle contable (Dynamics GP), por lo que no se embebe completa en la app
> para mantenerla liviana. Si quieres alimentar el histórico contable
> completo, exporta esa tabla desde Power BI (o directamente desde GP) a CSV
> y puedo darte el código para cargarla a una tabla adicional en SQLite.

## 3. Ejecutar localmente

Requisitos: Python 3.10+

```bash
# 1. Crear entorno virtual (opcional pero recomendado)
python -m venv venv
source venv/bin/activate        # En Windows: venv\Scripts\activate

# 2. Instalar dependencias
pip install -r requirements.txt

# 3. Ejecutar
streamlit run app.py
```

Se abrirá automáticamente en `http://localhost:8501`.

## 4. Publicar la app (Streamlit Community Cloud — gratis)

1. Sube esta carpeta completa a un repositorio de **GitHub** (incluye la
   carpeta `data/`; **no subas** `anticipos.db` ni la carpeta `soportes/` con
   archivos reales — agrégalas a un `.gitignore`).
2. Entra a [share.streamlit.io](https://share.streamlit.io) e inicia sesión
   con tu cuenta de GitHub.
3. Clic en **"New app"** → selecciona el repositorio, la rama y el archivo
   `app.py`.
4. Clic en **"Deploy"**. En 1-2 minutos tendrás una URL pública.

`.gitignore` sugerido:
```
anticipos.db
soportes/*
!soportes/.gitkeep
__pycache__/
venv/
```

### Alternativas de publicación
- **Streamlit Community Cloud**: gratis, la más simple para este caso.
- **Servidor propio / Docker**: usa `streamlit run app.py --server.port 8501
  --server.address 0.0.0.0` detrás de un proxy (Nginx) con HTTPS.
- **Render / Railway / Azure App Service**: cualquiera que soporte apps
  Python con un `Procfile` tipo `web: streamlit run app.py --server.port
  $PORT --server.address 0.0.0.0`.

> Importante sobre persistencia en la nube: en Streamlit Community Cloud el
> sistema de archivos se reinicia cuando la app "duerme" por inactividad. Para
> un uso productivo real (multiusuario, datos que no se deben perder), migra
> `anticipos.db` a una base de datos gestionada (Postgres/MySQL) usando
> `sqlalchemy` en vez de `sqlite3` — la lógica de la app cambia mínimamente.

## 5. Próximos pasos sugeridos

- Autenticación de usuarios (`streamlit-authenticator`) si varias personas
  van a registrar anticipos.
- Exportar la tabla filtrada a Excel/PDF con un botón (`pandas` +
  `xlsxwriter` o `fpdf2`).
- Cargar el histórico completo de `T_TI_BI_GL50000` para replicar al 100% las
  medidas `ANTICIPOS` y `SALDO ANTICIPO` con fecha de corte dinámica.
