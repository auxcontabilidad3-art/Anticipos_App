"""
App de Gestión de Anticipos a Proveedores
==========================================
Replica el modelo de datos y la lógica del informe de Power BI "Informe anticipos".

Modelo de datos (extraído del .pbix):
    PROVEEDORES (NIT, NOMBRE)                  -> Dimensión
    AREAS (Código, Área, Gerencia)              -> Dimensión (centros de costo / gerencias)
    SALDO (NIT, CODIGO, FECHA, SALDO, PROVEEDOR)-> Saldos históricos de anticipos (semilla inicial)
    T_TI_BI_GL50000 (GL Dynamics GP)             -> Detalle contable fuente de las medidas DAX
    ANTICIPOS (medida)      -> SUMX(GL, DEBITAMT-CRDTAMNT) excluyendo transacciones del 31-dic
    SALDO ANTICIPO (medida) -> Saldo GL (>= fecha de corte) + SUM(SALDO[SALDO])

Relaciones (1 a N):
    SALDO.NIT            -> PROVEEDORES.NIT
    SALDO.CODIGO          -> AREAS.Código
    T_TI_BI_GL50000.ORMSTRID -> PROVEEDORES.NIT
    T_TI_BI_GL50000.DSCRIPTN -> AREAS.Código

Esta app agrega una tabla operativa persistente "anticipos" (equivalente a "Expedientes")
donde el usuario registra/gestiona anticipos nuevos, con autocompletado (merge/vlookup)
contra PROVEEDORES y AREAS, badges de estado, soporte PDF y acciones de archivado.
"""

import os
import sqlite3
from datetime import datetime, date

import pandas as pd
import streamlit as st

# --------------------------------------------------------------------------------------
# Configuración general
# --------------------------------------------------------------------------------------
APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(APP_DIR, "data")
DB_PATH = os.path.join(APP_DIR, "anticipos.db")
SOPORTES_DIR = os.path.join(APP_DIR, "soportes")
os.makedirs(SOPORTES_DIR, exist_ok=True)

MESES_ES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio",
            "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]

ESTADOS = ["Pendiente", "Aprobado", "Legalizado", "Archivado"]

ESTADO_STYLE = {
    "Pendiente":  {"bg": "#FFF4DE", "fg": "#B7791F", "dot": "#F5A623"},
    "Aprobado":   {"bg": "#E3ECFB", "fg": "#1F4E9C", "dot": "#2E5AAC"},
    "Legalizado": {"bg": "#E3F7EC", "fg": "#1E8A54", "dot": "#1DB954"},
    "Archivado":  {"bg": "#ECEEF1", "fg": "#5B6472", "dot": "#8A94A6"},
}

st.set_page_config(
    page_title="Anticipos a Proveedores",
    page_icon="💼",
    layout="wide",
    initial_sidebar_state="expanded",
)

# --------------------------------------------------------------------------------------
# Estilos (sidebar azul, tarjetas KPI, badges, tabla)
# --------------------------------------------------------------------------------------
st.markdown("""
<style>
    #MainMenu, footer, header {visibility: hidden;}

    /* ---- Sidebar azul corporativo ---- */
    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0B2A5B 0%, #0F3A7A 100%);
    }
    section[data-testid="stSidebar"] * { color: #E7EEFC !important; }
    section[data-testid="stSidebar"] .stButton>button {
        background: rgba(255,255,255,0.08);
        border: 1px solid rgba(255,255,255,0.15);
        border-radius: 8px;
        width: 100%;
        text-align: left;
    }
    section[data-testid="stSidebar"] .stButton>button:hover {
        background: rgba(255,255,255,0.18);
        border-color: rgba(255,255,255,0.35);
    }
    section[data-testid="stSidebar"] hr { border-color: rgba(255,255,255,0.15); }

    /* ---- Tarjetas KPI ---- */
    .kpi-card {
        background: #FFFFFF;
        border: 1px solid #E7EAF0;
        border-radius: 14px;
        padding: 18px 20px;
        box-shadow: 0 2px 10px rgba(16,24,64,0.04);
    }
    .kpi-label {
        font-size: 12.5px;
        font-weight: 600;
        letter-spacing: .04em;
        text-transform: uppercase;
        color: #6B7280;
        margin-bottom: 6px;
    }
    .kpi-value {
        font-size: 26px;
        font-weight: 700;
        color: #0B2A5B;
    }
    .kpi-sub { font-size: 12px; color: #8A94A6; margin-top: 4px; }

    /* ---- Badges de estado ---- */
    .badge {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 3px 11px;
        border-radius: 999px;
        font-size: 12.5px;
        font-weight: 600;
        white-space: nowrap;
    }
    .badge .dot { width: 7px; height: 7px; border-radius: 50%; display:inline-block; }

    .table-header {
        font-size: 12px;
        font-weight: 700;
        color: #6B7280;
        text-transform: uppercase;
        letter-spacing: .03em;
        border-bottom: 2px solid #EDEFF3;
        padding-bottom: 6px;
    }
    .row-line { border-bottom: 1px solid #F0F1F4; padding: 8px 0; }
    .app-title { color:#0B2A5B; font-weight:800; }
</style>
""", unsafe_allow_html=True)


# --------------------------------------------------------------------------------------
# Base de datos: creación + carga de semillas (PROVEEDORES / AREAS / SALDO inicial)
# --------------------------------------------------------------------------------------
@st.cache_resource
def get_connection():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    return conn


def init_db():
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS proveedores (
            NIT TEXT PRIMARY KEY,
            NOMBRE TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS areas (
            CODIGO TEXT PRIMARY KEY,
            AREA TEXT,
            GERENCIA TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS anticipos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            NIT TEXT,
            NOMBRE_PROVEEDOR TEXT,
            CODIGO_AREA TEXT,
            AREA TEXT,
            GERENCIA TEXT,
            FECHA TEXT,
            MONTO REAL,
            REFERENCIA TEXT,
            COMITE TEXT,
            ESTADO TEXT,
            PDF_SOPORTE TEXT,
            OBSERVACIONES TEXT,
            FECHA_REGISTRO TEXT
        )
    """)
    conn.commit()

    # Semilla PROVEEDORES / AREAS (solo si las tablas están vacías)
    cur.execute("SELECT COUNT(*) FROM proveedores")
    if cur.fetchone()[0] == 0:
        prov_path = os.path.join(DATA_DIR, "proveedores.csv")
        if os.path.exists(prov_path):
            df = pd.read_csv(prov_path, dtype=str)
            df.to_sql("proveedores", conn, if_exists="append", index=False)

    cur.execute("SELECT COUNT(*) FROM areas")
    if cur.fetchone()[0] == 0:
        areas_path = os.path.join(DATA_DIR, "areas.csv")
        if os.path.exists(areas_path):
            df = pd.read_csv(areas_path, dtype=str)
            df = df.rename(columns={"CODIGO": "CODIGO", "AREA": "AREA", "GERENCIA": "GERENCIA"})
            df[["CODIGO", "AREA", "GERENCIA"]].to_sql("areas", conn, if_exists="append", index=False)

    # Semilla de anticipos históricos, a partir de la tabla SALDO real del pbix
    cur.execute("SELECT COUNT(*) FROM anticipos")
    if cur.fetchone()[0] == 0:
        saldo_path = os.path.join(DATA_DIR, "saldo_inicial.csv")
        if os.path.exists(saldo_path):
            saldo = pd.read_csv(saldo_path, dtype=str)
            saldo["MONTO"] = pd.to_numeric(saldo["SALDO"], errors="coerce").fillna(0)
            areas_df = pd.read_sql("SELECT * FROM areas", conn)
            saldo = saldo.merge(areas_df, left_on="CODIGO_AREA", right_on="CODIGO", how="left")
            registros = pd.DataFrame({
                "NIT": saldo["NIT"],
                "NOMBRE_PROVEEDOR": saldo["PROVEEDOR"],
                "CODIGO_AREA": saldo["CODIGO_AREA"],
                "AREA": saldo["AREA"],
                "GERENCIA": saldo["GERENCIA"],
                "FECHA": saldo["FECHA"],
                "MONTO": saldo["MONTO"],
                "REFERENCIA": "SALDO INICIAL GL",
                "COMITE": "",
                "ESTADO": "Aprobado",
                "PDF_SOPORTE": "",
                "OBSERVACIONES": "Cargado automáticamente desde el saldo histórico del modelo Power BI",
                "FECHA_REGISTRO": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            registros.to_sql("anticipos", conn, if_exists="append", index=False)

    conn.commit()


init_db()
conn = get_connection()


def load_df(query, params=None):
    return pd.read_sql(query, conn, params=params)


def run(query, params=None):
    cur = conn.cursor()
    cur.execute(query, params or [])
    conn.commit()


# --------------------------------------------------------------------------------------
# Sidebar
# --------------------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### 💼 Anticipos a Proveedores")
    st.caption("Modelo replicado desde Power BI · Dynamics GP")
    st.markdown("---")

    if "vista" not in st.session_state:
        st.session_state.vista = "Dashboard"

    if st.button("📊  Dashboard", use_container_width=True):
        st.session_state.vista = "Dashboard"
    if st.button("➕  Nuevo Anticipo", use_container_width=True):
        st.session_state.vista = "Nuevo"

    st.markdown("---")
    st.markdown("#### Filtros")

    df_all = load_df("SELECT * FROM anticipos")
    df_all["FECHA_DT"] = pd.to_datetime(df_all["FECHA"], errors="coerce")
    anios_disponibles = sorted([int(a) for a in df_all["FECHA_DT"].dt.year.dropna().unique()], reverse=True)

    f_anio = st.selectbox("Año", ["Todos"] + anios_disponibles)
    f_mes = st.selectbox("Mes", ["Todos"] + MESES_ES)

    gerencias_df = load_df("SELECT DISTINCT GERENCIA FROM areas WHERE GERENCIA IS NOT NULL ORDER BY GERENCIA")
    f_gerencia = st.selectbox("Gerencia / Centro de costo", ["Todas"] + gerencias_df["GERENCIA"].tolist())

    f_texto = st.text_input("Buscar por NIT o Cliente", placeholder="Ej: 900123456 o nombre...")

    f_estado = st.multiselect("Estado", ESTADOS, default=[])

    st.markdown("---")
    st.caption(f"Base local: `anticipos.db`  \nProveedores cargados: {load_df('SELECT COUNT(*) c FROM proveedores').c[0]:,}")


# --------------------------------------------------------------------------------------
# Utilidades de filtrado (aplica la lógica de relaciones sobre la fact table)
# --------------------------------------------------------------------------------------
def aplicar_filtros(df):
    out = df.copy()
    out["FECHA_DT"] = pd.to_datetime(out["FECHA"], errors="coerce")
    if f_anio != "Todos":
        out = out[out["FECHA_DT"].dt.year == f_anio]
    if f_mes != "Todos":
        out = out[out["FECHA_DT"].dt.month == (MESES_ES.index(f_mes) + 1)]
    if f_gerencia != "Todas":
        out = out[out["GERENCIA"] == f_gerencia]
    if f_texto:
        t = f_texto.strip().lower()
        out = out[
            out["NIT"].astype(str).str.lower().str.contains(t, na=False) |
            out["NOMBRE_PROVEEDOR"].astype(str).str.lower().str.contains(t, na=False)
        ]
    if f_estado:
        out = out[out["ESTADO"].isin(f_estado)]
    return out.sort_values("FECHA_DT", ascending=False)


# --------------------------------------------------------------------------------------
# Vista: Dashboard
# --------------------------------------------------------------------------------------
def badge_html(estado):
    s = ESTADO_STYLE.get(estado, ESTADO_STYLE["Pendiente"])
    return (f'<span class="badge" style="background:{s["bg"]};color:{s["fg"]};">'
            f'<span class="dot" style="background:{s["dot"]};"></span>{estado}</span>')


def money(v):
    try:
        return f"${v:,.0f}"
    except Exception:
        return "$0"


def vista_dashboard():
    st.markdown('<h2 class="app-title">Panel de Anticipos</h2>', unsafe_allow_html=True)
    st.caption("Réplica de las medidas **ANTICIPOS** y **SALDO ANTICIPO** del modelo Power BI, "
               "calculadas sobre los registros gestionados en esta aplicación.")

    df = aplicar_filtros(df_all)

    total_saldo = df.loc[df["ESTADO"] != "Archivado", "MONTO"].sum()
    total_registros = len(df)
    pendientes = df[df["ESTADO"] == "Pendiente"]
    archivados = df[df["ESTADO"] == "Archivado"]
    proveedores_unicos = df["NIT"].nunique()

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.markdown(f"""<div class="kpi-card"><div class="kpi-label">Saldo Anticipos</div>
        <div class="kpi-value">{money(total_saldo)}</div>
        <div class="kpi-sub">Equivale a la medida SALDO ANTICIPO</div></div>""", unsafe_allow_html=True)
    with c2:
        st.markdown(f"""<div class="kpi-card"><div class="kpi-label">Registros</div>
        <div class="kpi-value">{total_registros:,}</div>
        <div class="kpi-sub">{proveedores_unicos:,} proveedores distintos</div></div>""", unsafe_allow_html=True)
    with c3:
        st.markdown(f"""<div class="kpi-card"><div class="kpi-label">Pendientes de legalizar</div>
        <div class="kpi-value">{len(pendientes):,}</div>
        <div class="kpi-sub">{money(pendientes["MONTO"].sum())}</div></div>""", unsafe_allow_html=True)
    with c4:
        st.markdown(f"""<div class="kpi-card"><div class="kpi-label">Archivados</div>
        <div class="kpi-value">{len(archivados):,}</div>
        <div class="kpi-sub">{money(archivados["MONTO"].sum())}</div></div>""", unsafe_allow_html=True)

    st.write("")
    left, right = st.columns([2, 1])
    with left:
        if not df.empty:
            por_gerencia = df.groupby("GERENCIA", dropna=True)["MONTO"].sum().sort_values(ascending=False)
            st.markdown("##### Saldo por Gerencia")
            st.bar_chart(por_gerencia)
    with right:
        if not df.empty:
            por_estado = df["ESTADO"].value_counts()
            st.markdown("##### Registros por Estado")
            st.bar_chart(por_estado)

    st.write("")
    st.markdown("##### Registros de Anticipos")

    if df.empty:
        st.info("No hay registros que coincidan con los filtros seleccionados.")
        return

    hcols = st.columns([1.3, 2.4, 1.6, 1.2, 1.2, 1.3, 1.1, 1.6])
    headers = ["NIT", "Proveedor", "Gerencia / Área", "Fecha", "Monto", "Estado", "Soporte", "Acciones"]
    for c, h in zip(hcols, headers):
        c.markdown(f'<div class="table-header">{h}</div>', unsafe_allow_html=True)

    for _, row in df.head(200).iterrows():
        c1, c2, c3, c4, c5, c6, c7, c8 = st.columns([1.3, 2.4, 1.6, 1.2, 1.2, 1.3, 1.1, 1.6])
        c1.markdown(f'<div class="row-line">{row["NIT"]}</div>', unsafe_allow_html=True)
        c2.markdown(f'<div class="row-line">{row["NOMBRE_PROVEEDOR"] or "—"}</div>', unsafe_allow_html=True)
        c3.markdown(f'<div class="row-line">{row["GERENCIA"] or "—"}<br><span style="color:#9AA3B2;font-size:11.5px;">{row["AREA"] or ""}</span></div>', unsafe_allow_html=True)
        fecha_txt = row["FECHA_DT"].strftime("%d/%m/%Y") if pd.notna(row["FECHA_DT"]) else "—"
        c4.markdown(f'<div class="row-line">{fecha_txt}</div>', unsafe_allow_html=True)
        c5.markdown(f'<div class="row-line">{money(row["MONTO"])}</div>', unsafe_allow_html=True)
        c6.markdown(f'<div class="row-line">{badge_html(row["ESTADO"])}</div>', unsafe_allow_html=True)

        pdf_path = row["PDF_SOPORTE"]
        with c7:
            if pdf_path and os.path.exists(pdf_path):
                with open(pdf_path, "rb") as fh:
                    st.download_button("📄 Ver", fh.read(), file_name=os.path.basename(pdf_path),
                                        key=f"dl_{row['id']}", use_container_width=True)
            else:
                st.button("+ PDF", key=f"addpdf_{row['id']}", use_container_width=True,
                          on_click=lambda rid=row["id"]: st.session_state.update({"subir_pdf_id": rid}))

        with c8:
            b1, b2 = st.columns(2)
            if row["ESTADO"] != "Archivado":
                if b1.button("Archivar", key=f"arch_{row['id']}", use_container_width=True):
                    run("UPDATE anticipos SET ESTADO='Archivado' WHERE id=?", [row["id"]])
                    st.rerun()
            else:
                if b1.button("Reabrir", key=f"reab_{row['id']}", use_container_width=True):
                    run("UPDATE anticipos SET ESTADO='Aprobado' WHERE id=?", [row["id"]])
                    st.rerun()
            if b2.button("🗑️", key=f"del_{row['id']}", use_container_width=True):
                run("DELETE FROM anticipos WHERE id=?", [row["id"]])
                st.rerun()

    # Uploader contextual de soporte PDF para el registro seleccionado con "+ PDF"
    if st.session_state.get("subir_pdf_id"):
        rid = st.session_state["subir_pdf_id"]
        with st.expander(f"Subir soporte PDF · Registro #{rid}", expanded=True):
            up = st.file_uploader("Archivo PDF de soporte", type=["pdf"], key=f"uploader_{rid}")
            csave, ccancel = st.columns(2)
            if up is not None and csave.button("Guardar soporte", key=f"save_{rid}"):
                dest = os.path.join(SOPORTES_DIR, f"{rid}_{up.name}")
                with open(dest, "wb") as f:
                    f.write(up.getbuffer())
                run("UPDATE anticipos SET PDF_SOPORTE=? WHERE id=?", [dest, rid])
                st.session_state.pop("subir_pdf_id", None)
                st.success("Soporte guardado correctamente.")
                st.rerun()
            if ccancel.button("Cancelar", key=f"cancel_{rid}"):
                st.session_state.pop("subir_pdf_id", None)
                st.rerun()


# --------------------------------------------------------------------------------------
# Vista: Nuevo Anticipo (formulario con merge/vlookup automático)
# --------------------------------------------------------------------------------------
def vista_nuevo():
    st.markdown('<h2 class="app-title">+ Nuevo Anticipo</h2>', unsafe_allow_html=True)
    st.caption("Al seleccionar el NIT y el Centro de Costo, la app hace el cruce (merge) automático "
               "con las tablas PROVEEDORES y AREAS, igual que las relaciones del modelo de Power BI.")

    proveedores_df = load_df("SELECT NIT, NOMBRE FROM proveedores ORDER BY NOMBRE")
    areas_df = load_df("SELECT CODIGO, AREA, GERENCIA FROM areas ORDER BY GERENCIA, AREA")

    modo = st.radio("Proveedor", ["Seleccionar existente", "Registrar proveedor nuevo"], horizontal=True)

    if modo == "Seleccionar existente":
        opciones = (proveedores_df["NIT"] + " — " + proveedores_df["NOMBRE"].fillna("")).tolist()
        sel = st.selectbox("NIT / Proveedor", opciones, index=None,
                            placeholder="Escribe para buscar por NIT o nombre...")
        nit_sel, nombre_sel = "", ""
        if sel:
            nit_sel = sel.split(" — ")[0]
            match = proveedores_df.loc[proveedores_df["NIT"] == nit_sel, "NOMBRE"]
            nombre_sel = match.iloc[0] if not match.empty else ""
        st.text_input("Razón social (autocompletado)", value=nombre_sel, disabled=True)
    else:
        nit_sel = st.text_input("NIT del nuevo proveedor")
        nombre_sel = st.text_input("Razón social")

    area_opciones = (areas_df["CODIGO"] + " — " + areas_df["AREA"].fillna("") + " (" + areas_df["GERENCIA"].fillna("") + ")").tolist()
    area_sel_txt = st.selectbox("Centro de costo / Área", area_opciones, index=None,
                                 placeholder="Escribe para buscar por código, área o gerencia...")
    codigo_area, area_nombre, gerencia_nombre = "", "", ""
    if area_sel_txt:
        codigo_area = area_sel_txt.split(" — ")[0]
        row = areas_df.loc[areas_df["CODIGO"] == codigo_area].iloc[0]
        area_nombre, gerencia_nombre = row["AREA"], row["GERENCIA"]
        st.text_input("Gerencia (autocompletado)", value=gerencia_nombre, disabled=True)

    with st.form("form_nuevo_anticipo", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        fecha = c1.date_input("Fecha del anticipo", value=date.today())
        monto = c2.number_input("Monto ($)", min_value=0.0, step=100000.0, format="%.2f")
        estado = c3.selectbox("Estado inicial", ESTADOS, index=0)

        c4, c5 = st.columns(2)
        referencia = c4.text_input("Referencia / N° documento", placeholder="Ej: OC-2026-0456")
        comite = c5.text_input("Comité que aprueba", placeholder="Ej: Comité Financiero Agosto")

        observaciones = st.text_area("Observaciones", placeholder="Detalle adicional del anticipo...")
        pdf_file = st.file_uploader("Soporte PDF (opcional al crear)", type=["pdf"])

        enviado = st.form_submit_button("Guardar anticipo", use_container_width=True, type="primary")

        if enviado:
            if not nit_sel or not codigo_area:
                st.error("Debes indicar el NIT del proveedor y el centro de costo antes de guardar.")
            else:
                if modo != "Seleccionar existente":
                    cur = conn.cursor()
                    cur.execute("INSERT OR IGNORE INTO proveedores (NIT, NOMBRE) VALUES (?, ?)",
                                [nit_sel, nombre_sel])
                    conn.commit()

                pdf_path = ""
                if pdf_file is not None:
                    pdf_path = os.path.join(SOPORTES_DIR, f"{nit_sel}_{fecha}_{pdf_file.name}")
                    with open(pdf_path, "wb") as f:
                        f.write(pdf_file.getbuffer())

                run("""INSERT INTO anticipos
                    (NIT, NOMBRE_PROVEEDOR, CODIGO_AREA, AREA, GERENCIA, FECHA, MONTO,
                     REFERENCIA, COMITE, ESTADO, PDF_SOPORTE, OBSERVACIONES, FECHA_REGISTRO)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    [nit_sel, nombre_sel, codigo_area, area_nombre, gerencia_nombre,
                     fecha.isoformat(), monto, referencia, comite, estado, pdf_path,
                     observaciones, datetime.now().strftime("%Y-%m-%d %H:%M:%S")])

                st.success(f"Anticipo registrado para {nombre_sel} ({nit_sel}).")
                st.session_state.vista = "Dashboard"
                st.rerun()


# --------------------------------------------------------------------------------------
# Router
# --------------------------------------------------------------------------------------
if st.session_state.vista == "Dashboard":
    vista_dashboard()
else:
    vista_nuevo()
