import base64
import inspect
import io
import os
import sys
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# -----------------------------------------------------------------------------
# INYECCIÓN DEL DIRECTORIO RAÍZ AL PATH
# -----------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

# -----------------------------------------------------------------------------
# IMPORTACIÓN DE SUBMÓDULOS LOCALES
# -----------------------------------------------------------------------------
from modulos.modulo_agua import calcular_indice_langelier, calcular_sst
from modulos.modulo_calidad import generar_grafico_shewhart
from modulos.modulo_crudo import (
    calcular_api_corregido,
    calcular_bsw,
    evaluar_conformidad_crudo,
)
from modulos.modulo_emulsiones import (
    calcular_costo_tratamiento,
    calcular_eficiencia_deshidratacion,
)
from modulos.modulo_evaluacion import generar_caso_examen
from modulos.modulo_gas import calcular_propiedades_gas
from modulos.modulo_pdf import generar_pdf_protocolo_analitico
from modulos.modulo_salinidad import calcular_ptb_sales, evaluar_conforme_sales
from modulos.modulo_sara import evaluar_estabilidad_asfaltenos
from modulos.modulo_viscosidad import (
    calcular_viscosidad_temperatura,
    evaluar_clasificacion_viscosidad,
)
from modulos.modulo_volatilidad import calcular_rvr_estimada, evaluar_flash_point

# -----------------------------------------------------------------------------
# CONFIGURACIÓN DE PÁGINA Y ESTILOS
# -----------------------------------------------------------------------------
st.set_page_config(
    page_title="Simulador Interactivo de Laboratorio | IPCL MENFA",
    page_icon="🧪",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .main-header {
        font-size: 26px;
        font-weight: bold;
        color: #1E3A8A;
        border-bottom: 3px solid #3B82F6;
        padding-bottom: 8px;
        margin-bottom: 20px;
    }
    .ctx-banner {
        background-color: #F1F5F9;
        border-left: 4px solid #1E3A8A;
        padding: 8px 12px;
        border-radius: 4px;
        margin-bottom: 14px;
        font-size: 0.92rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# -----------------------------------------------------------------------------
# ESTADO INICIAL: CONTEXTO OPERATIVO Y EVALUACIÓN
# -----------------------------------------------------------------------------
if "contexto_op" not in st.session_state:
    st.session_state.contexto_op = {
        "operadora": "Operadora Demo S.A.",
        "yacimiento": "Área Norte",
        "instalacion": "Batería Central N° 1",
        "responsable": "SUP-2026",
        "turno": "Turno Día",
    }

if "historial_evaluacion" not in st.session_state:
    st.session_state.historial_evaluacion = []

PRESETS_MODULO_5 = {
    "Personalizado": None,
    "Batería Estándar (1200 m³/d | 45 ppm)": {
        "bsw_in": 25.0,
        "bsw_out": 0.40,
        "caudal": 1200.0,
        "dosis": 45.0,
        "costo": 3.50,
    },
    "Alta Emulsión / Crudo Pesado (1800 m³/d | 65 ppm)": {
        "bsw_in": 40.0,
        "bsw_out": 0.60,
        "caudal": 1800.0,
        "dosis": 65.0,
        "costo": 3.50,
    },
    "Optimización Química Post-Ajuste (1200 m³/d | 32 ppm)": {
        "bsw_in": 25.0,
        "bsw_out": 0.35,
        "caudal": 1200.0,
        "dosis": 32.0,
        "costo": 3.50,
    },
}

PRESETS_MODULO_8 = {
    "Personalizado": None,
    "Caso Base: Crudo Intermedio (30 °API / 80 °F)": {
        "api": 30.0,
        "temp_f": 80.0,
        "flash_c": 45.0,
    },
    "Alerta: Alta Volatilidad / Liviano (42 °API / 105 °F)": {
        "api": 42.0,
        "temp_f": 105.0,
        "flash_c": 22.0,
    },
    "Despacho Seguro / Crudo Pesado (18 °API / 65 °F)": {
        "api": 18.0,
        "temp_f": 65.0,
        "flash_c": 72.0,
    },
}

PRESETS_MODULO_9 = {
    "Personalizado": None,
    "Caso Base: Riesgo Alto de Asfaltenos (CII ~1.22)": {
        "sat": 45.0,
        "aro": 30.0,
        "res": 15.0,
        "asf": 10.0,
    },
    "Crudo Estable / Mayor Peptización": {
        "sat": 35.0,
        "aro": 35.0,
        "res": 24.0,
        "asf": 6.0,
    },
    "Riesgo Crítico de Precipitación": {
        "sat": 55.0,
        "aro": 22.0,
        "res": 10.0,
        "asf": 13.0,
    },
}


def obtener_contexto_actual() -> Dict[str, str]:
    ctx = st.session_state.contexto_op
    return {
        "fecha_hora": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "operadora": (ctx.get("operadora") or "No especificada").strip(),
        "yacimiento": (ctx.get("yacimiento") or "No especificado").strip(),
        "instalacion": (ctx.get("instalacion") or "No especificada").strip(),
        "responsable": (ctx.get("responsable") or "No especificado").strip(),
        "turno": ctx.get("turno") or "Turno Día",
    }


def invocar_flexible(func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    try:
        sig = inspect.signature(func)
        params = [
            p
            for p in sig.parameters.values()
            if p.kind
            in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        has_varargs = any(
            p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values()
        )
        if has_varargs or len(params) >= len(args):
            return func(*args, **kwargs)
        return func(*args[: len(params)])
    except Exception:
        return func(*args)


def construir_excel_bytes(
    filas: List[List[Any]], modulo_nombre: str, ctx: Dict[str, str]
) -> bytes:
    output = io.BytesIO()
    df_res = pd.DataFrame(
        filas, columns=["Parámetro / Indicador", "Valor", "Referencia / Límite", "Dictamen / Estado"]
    )
    df_ctx = pd.DataFrame(
        [
            {"Campo": "Fecha y Hora", "Valor": ctx["fecha_hora"]},
            {"Campo": "Módulo", "Valor": modulo_nombre},
            {"Campo": "Operadora / Cliente", "Valor": ctx["operadora"]},
            {"Campo": "Yacimiento / Área", "Valor": ctx["yacimiento"]},
            {"Campo": "Instalación", "Valor": ctx["instalacion"]},
            {"Campo": "Responsable / Legajo", "Valor": ctx["responsable"]},
            {"Campo": "Turno", "Valor": ctx["turno"]},
        ]
    )
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df_res.to_excel(writer, sheet_name="Resultados", index=False)
        df_ctx.to_excel(writer, sheet_name="Contexto_Operativo", index=False)
    output.seek(0)
    return output.getvalue()


def construir_pdf_bytes(
    filas: List[List[Any]], modulo_nombre: str, ctx: Dict[str, str]
) -> Optional[bytes]:
    try:
        res = invocar_flexible(
            generar_pdf_protocolo_analitico,
            modulo_nombre,
            filas,
            ctx,
        )
        if isinstance(res, (bytes, bytearray)) and len(res) > 0:
            return bytes(res)
        if isinstance(res, io.BytesIO):
            return res.getvalue()
    except Exception:
        pass

    try:
        from fpdf import FPDF

        pdf = FPDF()
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 14)
        pdf.cell(0, 10, f"Protocolo Analitico - {modulo_nombre}", ln=True)
        pdf.set_font("Helvetica", "", 10)
        for k, v in ctx.items():
            pdf.cell(0, 6, f"{k}: {v}", ln=True)
        pdf.ln(4)
        for fila in filas:
            linea = " | ".join(str(x) for x in fila)
            pdf.cell(0, 6, linea[:110], ln=True)
        out = pdf.output(dest="S")
        if isinstance(out, (bytes, bytearray)):
            return bytes(out)
        if isinstance(out, str):
            return out.encode("latin-1", errors="replace")
    except Exception:
        return None
    return None


def exportar_reportes(filas: List[List[Any]], modulo_clave: str) -> None:
    ctx = obtener_contexto_actual()
    st.markdown("---")
    st.subheader("📤 Exportar Protocolo Analítico y Datos")
    st.caption(
        "Incluye metadatos de contexto operativo. Validar con procedimientos normados "
        "y condiciones reales de planta/contrato antes de decisiones definitivas."
    )
    c1, c2 = st.columns(2)
    sello = datetime.now().strftime("%Y%m%d_%H%M")
    nombre_base = f"protocolo_{modulo_clave.lower()}_{sello}"

    with c1:
        try:
            xlsx_bytes = construir_excel_bytes(filas, modulo_clave, ctx)
            st.download_button(
                label="📊 Descargar Datos (Excel)",
                data=xlsx_bytes,
                file_name=f"{nombre_base}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key=f"dl_xlsx_{modulo_clave}",
                use_container_width=True,
            )
        except Exception as exc:
            st.info(f"Exportación Excel no disponible ({exc}).")

    with c2:
        pdf_bytes = construir_pdf_bytes(filas, modulo_clave, ctx)
        if pdf_bytes:
            st.download_button(
                label="📄 Descargar Protocolo (PDF)",
                data=pdf_bytes,
                file_name=f"{nombre_base}.pdf",
                mime="application/pdf",
                key=f"dl_pdf_{modulo_clave}",
                use_container_width=True,
            )
        else:
            st.info("Exportación PDF pendiente de configurar en modulo_pdf.py.")


# -----------------------------------------------------------------------------
# LOGOTIPO OFICIAL MENFA Y BARRA LATERAL
# -----------------------------------------------------------------------------
logo_path = os.path.join(BASE_DIR, "logo_menfa.png")

if os.path.exists(logo_path):
    st.sidebar.image(logo_path, use_container_width=True)
else:
    st.sidebar.warning("⚠️ Recordá guardar 'logo_menfa.png' en la carpeta raíz del proyecto.")

st.sidebar.title("LABORATORIO-PETROLERO")

st.sidebar.subheader("👤 Datos del Alumno / Responsable")
nombre_estudiante = st.sidebar.text_input("Nombre y Apellido:", value="Estudiante MENFA", key="sb_nombre")
legajo_estudiante = st.sidebar.text_input("DNI / Legajo:", value="ALUM-2026", key="sb_legajo")

with st.sidebar.expander("🏭 Contexto Operativo (Operadora)", expanded=False):
    st.session_state.contexto_op["operadora"] = st.text_input(
        "Operadora / Cliente:", value=st.session_state.contexto_op["operadora"], key="sb_op"
    )
    st.session_state.contexto_op["yacimiento"] = st.text_input(
        "Yacimiento / Área:", value=st.session_state.contexto_op["yacimiento"], key="sb_yac"
    )
    st.session_state.contexto_op["instalacion"] = st.text_input(
        "Batería / Planta / Ducto:", value=st.session_state.contexto_op["instalacion"], key="sb_inst"
    )
    st.session_state.contexto_op["responsable"] = st.text_input(
        "Supervisor / Legajo Operativo:", value=st.session_state.contexto_op["responsable"], key="sb_resp"
    )
    turnos = ["Turno Día", "Turno Noche", "Guardia / Auditoría"]
    turno_actual = st.session_state.contexto_op.get("turno", "Turno Día")
    idx_turno = turnos.index(turno_actual) if turno_actual in turnos else 0
    st.session_state.contexto_op["turno"] = st.selectbox("Turno:", turnos, index=idx_turno, key="sb_turno")

st.sidebar.markdown("---")
opcion_modulo = st.sidebar.radio(
    "Seleccione Módulo de Trabajo:",
    [
        "1. Crudo: Deshidratación y Centrifugado",
        "2. Agua: Tratamiento e Incrustación",
        "3. Gas Natural: Cromatografía y Mezcla",
        "4. Control de Calidad Dinámico (ISO 17025)",
        "5. Emulsiones y Química Deshidratante",
        "6. Rheología y Viscosimetría de Crudos",
        "7. Determinación de Sales en Crudo (PTB)",
        "8. Volatilidad: Flash Point y Presión de Vapor (RVR)",
        "9. Caracterización SARA y Estabilidad de Asfaltenos",
        "10. Modo Evaluación / Examen Práctico",
    ],
)

ctx_actual = obtener_contexto_actual()
st.markdown(
    f'<div class="ctx-banner">🏭 <b>{ctx_actual["operadora"]}</b> | '
    f'Yacimiento: <b>{ctx_actual["yacimiento"]}</b> | '
    f'Instalación: <b>{ctx_actual["instalacion"]}</b> | '
    f'Turno: <b>{ctx_actual["turno"]}</b> | '
    f'Responsable: <b>{ctx_actual["responsable"]}</b> ({legajo_estudiante})</div>',
    unsafe_allow_html=True,
)

# -----------------------------------------------------------------------------
# MÓDULO 1: CRUDO — DESHIDRATACIÓN Y CENTRIFUGADO
# -----------------------------------------------------------------------------
if opcion_modulo == "1. Crudo: Deshidratación y Centrifugado":
    st.markdown(
        '<div class="main-header">🛢️ Módulo 1: Calidad de Crudo y Deshidratación (ASTM D1298 / D4007)</div>',
        unsafe_allow_html=True,
    )
    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("⚙️ Parámetros de Campo y Centrífuga")
        api_obs = st.number_input("°API Observado:", 5.0, 60.0, 28.5, 0.1, key="m1_api")
        temp_f = st.number_input("Temperatura de Lectura (°F):", 32.0, 212.0, 85.0, 1.0, key="m1_temp")
        tubo1 = st.number_input("Agua + Sed. Tubo 1 (mL):", 0.0, 50.0, 0.30, 0.05, key="m1_t1")
        tubo2 = st.number_input("Agua + Sed. Tubo 2 (mL):", 0.0, 50.0, 0.30, 0.05, key="m1_t2")
        limite_bsw = st.number_input("Límite Máximo BS&W (%):", 0.05, 10.0, 0.50, 0.05, key="m1_lim")

    with col2:
        st.subheader("📊 Resultados y Dictamen")
        res_api = invocar_flexible(calcular_api_corregido, api_obs, temp_f)
        if isinstance(res_api, (tuple, list)):
            api_60 = float(res_api[0])
            sg_60 = float(res_api[1]) if len(res_api) > 1 else 141.5 / (api_60 + 131.5)
        else:
            api_60 = float(res_api)
            sg_60 = 141.5 / (api_60 + 131.5)

        bsw_pct = float(invocar_flexible(calcular_bsw, tubo1, tubo2))
        res_conf = invocar_flexible(evaluar_conformidad_crudo, bsw_pct, limite_bsw)
        if isinstance(res_conf, (tuple, list)):
            conforme = bool(res_conf[0])
            dictamen = str(res_conf[1]) if len(res_conf) > 1 else ("CONFORME" if conforme else "RECHAZADO")
        else:
            conforme = bool(res_conf)
            dictamen = "CONFORME" if conforme else "RECHAZADO"

        m1, m2, m3 = st.columns(3)
        m1.metric("°API (60 °F)", f"{api_60:.2f}", delta=f"{api_60 - api_obs:+.2f}")
        m2.metric("Gravedad Esp.", f"{sg_60:.4f}")
        m3.metric("BS&W (%)", f"{bsw_pct:.2f} %", delta=f"{bsw_pct - limite_bsw:+.2f}% vs límite", delta_color="inverse")

        if conforme:
            st.success(f"✅ **{dictamen}** — BS&W dentro del límite ({limite_bsw:.2f}%).")
        else:
            st.error(f"🚨 **{dictamen}** — Excede el límite ({limite_bsw:.2f}%) en {bsw_pct - limite_bsw:.2f}%.")

        fig_donut = px.pie(
            names=["Crudo Neto (%)", "BS&W (%)"],
            values=[max(0.0, 100.0 - bsw_pct), bsw_pct],
            hole=0.55,
            title="Composición Volumétrica Estimada",
        )
        st.plotly_chart(fig_donut, use_container_width=True)

    exportar_reportes(
        [
            ["°API Corregido (60 °F)", f"{api_60:.2f} °API", f"Obs {api_obs:.2f} @ {temp_f:.1f} °F", "OK"],
            ["Gravedad Específica", f"{sg_60:.4f}", "60/60 °F", "OK"],
            ["BS&W", f"{bsw_pct:.2f} %", f"Máx {limite_bsw:.2f} %", dictamen],
        ],
        "Crudo_BSW",
    )

# -----------------------------------------------------------------------------
# MÓDULO 2: AGUA — TRATAMIENTO E INCRUSTACIÓN
# -----------------------------------------------------------------------------
elif opcion_modulo == "2. Agua: Tratamiento e Incrustación":
    st.markdown(
        '<div class="main-header">💧 Módulo 2: Fisicoquímica de Agua e Índice de Langelier (LSI)</div>',
        unsafe_allow_html=True,
    )
    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("⚙️ Gravimetría (SST) y Parámetros del Agua")
        vol_ml = st.number_input("Volumen Filtrado (mL):", 10.0, 5000.0, 500.0, 50.0, key="m2_vol")
        peso_seco = st.number_input("Peso Filtro Seco (mg):", 0.0, 5000.0, 120.0, 1.0, key="m2_seco")
        peso_res = st.number_input("Peso Filtro + Residuo (mg):", 0.0, 5000.0, 145.0, 1.0, key="m2_res")
        ph_val = st.slider("pH del Agua:", 4.0, 11.0, 7.80, 0.05, key="m2_ph")
        temp_c = st.slider("Temperatura Operativa (°C):", 5.0, 120.0, 45.0, 1.0, key="m2_temp")
        tds_val = st.number_input("TDS (ppm):", 100.0, 250000.0, 15000.0, 500.0, key="m2_tds")
        ca_val = st.number_input("Calcio Ca²⁺ (ppm):", 1.0, 10000.0, 400.0, 10.0, key="m2_ca")
        alc_val = st.number_input("Alcalinidad Total (ppm):", 1.0, 10000.0, 600.0, 10.0, key="m2_alc")

    with col2:
        st.subheader("📊 Diagnóstico de Sólidos y Escala")
        sst_val = float(invocar_flexible(calcular_sst, vol_ml, peso_seco, peso_res))
        res_lsi = invocar_flexible(calcular_indice_langelier, ph_val, temp_c, tds_val, ca_val, alc_val)
        if isinstance(res_lsi, (tuple, list)):
            lsi_val = float(res_lsi[0])
            diag_lsi = str(res_lsi[1]) if len(res_lsi) > 1 else ""
        else:
            lsi_val = float(res_lsi)
            diag_lsi = ""

        if not diag_lsi:
            diag_lsi = (
                "Cerca del Equilibrio"
                if abs(lsi_val) <= 0.3
                else ("Tendencia Incrustante" if lsi_val > 0.3 else "Tendencia Corrosiva")
            )

        m1, m2 = st.columns(2)
        m1.metric("SST", f"{sst_val:.2f} mg/L")
        m2.metric("Índice LSI", f"{lsi_val:+.2f}")

        if abs(lsi_val) <= 0.3:
            st.success(f"✅ **{diag_lsi}** (LSI {lsi_val:+.2f})")
        elif lsi_val > 0.3:
            st.warning(f"⚠️ **{diag_lsi}** (LSI {lsi_val:+.2f})")
        else:
            st.error(f"🚨 **{diag_lsi}** (LSI {lsi_val:+.2f})")

        fig_lsi = go.Figure(
            go.Bar(
                x=["pH Actual", "LSI"],
                y=[ph_val, lsi_val],
                text=[f"{ph_val:.2f}", f"{lsi_val:+.2f}"],
                textposition="auto",
            )
        )
        fig_lsi.update_layout(title="pH vs. Índice de Langelier (LSI)", height=320)
        st.plotly_chart(fig_lsi, use_container_width=True)

    exportar_reportes(
        [
            ["SST", f"{sst_val:.2f} mg/L", "Gravimetría", "OK"],
            ["Índice LSI", f"{lsi_val:+.2f}", "-0.3 a +0.3", diag_lsi],
        ],
        "Agua_LSI",
    )

# -----------------------------------------------------------------------------
# MÓDULO 3: GAS NATURAL — CROMATOGRAFÍA Y MEZCLA
# -----------------------------------------------------------------------------
elif opcion_modulo == "3. Gas Natural: Cromatografía y Mezcla":
    st.markdown(
        '<div class="main-header">🔥 Módulo 3: Gas Natural — Cromatografía y Mezcla</div>',
        unsafe_allow_html=True,
    )
    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("⚙️ Composición Molar (% mol)")
        c1 = st.slider("Metano (C1) %:", 0.0, 100.0, 85.0, 0.5, key="m3_c1")
        c2 = st.slider("Etano (C2) %:", 0.0, 50.0, 7.0, 0.5, key="m3_c2")
        c3 = st.slider("Propano (C3) %:", 0.0, 30.0, 3.0, 0.5, key="m3_c3")
        co2 = st.slider("CO₂ %:", 0.0, 50.0, 3.0, 0.5, key="m3_co2")
        n2 = st.slider("N₂ %:", 0.0, 50.0, 2.0, 0.5, key="m3_n2")
        suma_gas = c1 + c2 + c3 + co2 + n2
        st.caption(f"Suma molar actual: **{suma_gas:.1f}%**")

    with col2:
        st.subheader("📊 Propiedades Calculadas")
        comp_dict = {"C1": c1, "C2": c2, "C3": c3, "CO2": co2, "N2": n2}
        res_gas = invocar_flexible(calcular_propiedades_gas, comp_dict)
        if isinstance(res_gas, dict):
            pm_gas = float(res_gas.get("pm", 0.0))
            sg_gas = float(res_gas.get("sg", 0.0))
            pcs_gas = float(res_gas.get("pcs", 0.0))
        elif isinstance(res_gas, (tuple, list)):
            pm_gas = float(res_gas[0]) if len(res_gas) > 0 else 0.0
            sg_gas = float(res_gas[1]) if len(res_gas) > 1 else 0.0
            pcs_gas = float(res_gas[2]) if len(res_gas) > 2 else 0.0
        else:
            pm_gas, sg_gas, pcs_gas = 0.0, 0.0, 0.0

        m1, m2, m3 = st.columns(3)
        m1.metric("PM Mezcla", f"{pm_gas:.2f}")
        m2.metric("Grav. Específica", f"{sg_gas:.3f}")
        m3.metric("PCS Estimado", f"{pcs_gas:.1f}")

        df_gas = pd.DataFrame(
            {"Componente": list(comp_dict.keys()), "% Molar": list(comp_dict.values())}
        )
        fig_gas = px.bar(df_gas, x="Componente", y="% Molar", title="Composición Cromatográfica (% mol)")
        st.plotly_chart(fig_gas, use_container_width=True)

    exportar_reportes(
        [
            ["Suma Molar", f"{suma_gas:.1f} %", "100.0 %", "OK" if abs(suma_gas - 100.0) <= 0.5 else "REVISAR"],
            ["PM Mezcla", f"{pm_gas:.2f}", "Referencia", "OK"],
            ["Gravedad Específica", f"{sg_gas:.3f}", "Aire = 1.000", "OK"],
            ["PCS", f"{pcs_gas:.1f}", "Poder Calorífico", "OK"],
        ],
        "Gas_Natural",
    )

# -----------------------------------------------------------------------------
# MÓDULO 4: CONTROL DE CALIDAD DINÁMICO (ISO 17025)
# -----------------------------------------------------------------------------
elif opcion_modulo == "4. Control de Calidad Dinámico (ISO 17025)":
    st.markdown(
        '<div class="main-header">📈 Módulo 4: Control de Calidad Dinámico (ISO/IEC 17025)</div>',
        unsafe_allow_html=True,
    )
    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("⚙️ Parámetros de Carta de Control")
        n_muestras = st.slider("Cantidad de Muestras a Evaluar:", 5, 50, 15, 1, key="m4_n")
        valor_ref = st.number_input("Valor de Referencia (Patrón):", value=28.50, step=0.10, format="%.2f", key="m4_ref")
        desv_std = st.number_input("Desviación Estándar (s):", 0.01, 10.0, 0.30, 0.05, format="%.2f", key="m4_s")

    with col2:
        st.subheader("📊 Carta de Control Analítica")
        ucl = valor_ref + 3 * desv_std
        lcl = valor_ref - 3 * desv_std
        m1, m2, m3 = st.columns(3)
        m1.metric("Media (Patrón)", f"{valor_ref:.2f}")
        m2.metric("UCL (+3s)", f"{ucl:.2f}")
        m3.metric("LCL (-3s)", f"{lcl:.2f}")

        fig_qc = invocar_flexible(generar_grafico_shewhart, n_muestras, valor_ref, desv_std)
        if fig_qc is not None:
            st.plotly_chart(fig_qc, use_container_width=True)

    exportar_reportes(
        [
            ["Muestras Evaluadas", str(n_muestras), "ISO 17025", "OK"],
            ["Valor de Referencia", f"{valor_ref:.2f}", f"LCL {lcl:.2f} / UCL {ucl:.2f}", "OK"],
            ["Desviación Estándar (s)", f"{desv_std:.2f}", "±3s", "OK"],
        ],
        "Calidad_ISO17025",
    )

# -----------------------------------------------------------------------------
# MÓDULO 5: EMULSIONES Y QUÍMICA DESHIDRATANTE
# -----------------------------------------------------------------------------
elif opcion_modulo == "5. Emulsiones y Química Deshidratante":
    st.markdown(
        '<div class="main-header">🧪 Módulo 5: Emulsiones y Química Deshidratante</div>',
        unsafe_allow_html=True,
    )

    preset_m5_sel = st.selectbox("⚡ Escenario Operativo Preconfigurado:", list(PRESETS_MODULO_5.keys()), key="m5_preset")
    p5 = PRESETS_MODULO_5[preset_m5_sel]

    col1, col2 = st.columns([1, 1])
    with col1:
        st.subheader("⚙️ Condición Actual en Campo")
        bsw_in = st.number_input("BS&W Entrada (%):", 0.0, 99.0, p5["bsw_in"] if p5 else 25.0, 0.5, key="m5_bin")
        bsw_out = st.number_input("BS&W Salida (%):", 0.0, 50.0, p5["bsw_out"] if p5 else 0.40, 0.05, key="m5_bout")
        caudal = st.number_input("Caudal de Planta (m³/día):", 10.0, 100000.0, p5["caudal"] if p5 else 1200.0, 50.0, key="m5_q")
        dosis_ppm = st.number_input("Dosis Desemulsionante (ppm):", 0.0, 2000.0, p5["dosis"] if p5 else 45.0, 1.0, key="m5_dosis")
        costo_litro = st.number_input("Costo Aditivo (USD/Litro):", 0.0, 100.0, p5["costo"] if p5 else 3.50, 0.10, key="m5_costo")

    with col2:
        st.subheader("📊 Consumo y Costo Operativo")
        efi = float(invocar_flexible(calcular_eficiencia_deshidratacion, bsw_in, bsw_out))
        res_costo = invocar_flexible(calcular_costo_tratamiento, caudal, dosis_ppm, costo_litro)
        if isinstance(res_costo, (tuple, list)):
            consumo_ldia = float(res_costo[0])
            costo_dia = float(res_costo[1]) if len(res_costo) > 1 else consumo_ldia * costo_litro
        else:
            consumo_ldia = caudal * dosis_ppm * 1e-3
            costo_dia = float(res_costo)

        m1, m2, m3 = st.columns(3)
        m1.metric("Eficiencia", f"{efi:.1f} %")
        m2.metric("Consumo Química", f"{consumo_ldia:.1f} L/día")
        m3.metric("Costo Diario", f"${costo_dia:,.2f} USD/día")
        st.caption(f"Proyección estimada: **${costo_dia * 30:,.0f} USD/mes** | **${costo_dia * 365:,.0f} USD/año**")

        if st.checkbox("🔁 Comparar contra Escenario Propuesto / Optimización", key="m5_comp"):
            dosis_prop = st.number_input("Dosis Propuesta (ppm):", 0.0, 2000.0, max(0.0, dosis_ppm - 10.0), 1.0, key="m5_dosis_p")
            costo_prop_res = invocar_flexible(calcular_costo_tratamiento, caudal, dosis_prop, costo_litro)
            if isinstance(costo_prop_res, (tuple, list)):
                consumo_prop = float(costo_prop_res[0])
                costo_prop_dia = float(costo_prop_res[1]) if len(costo_prop_res) > 1 else consumo_prop * costo_litro
            else:
                consumo_prop = caudal * dosis_prop * 1e-3
                costo_prop_dia = float(costo_prop_res)

            diff_dia = costo_prop_dia - costo_dia
            st.metric(
                "Costo Diario Propuesto",
                f"${costo_prop_dia:,.2f} USD/día",
                delta=f"{diff_dia:+,.2f} USD/día ({diff_dia * 365:+,.0f} USD/año)",
                delta_color="inverse",
            )

    exportar_reportes(
        [
            ["Eficiencia Deshidratación", f"{efi:.1f} %", f"BS&W {bsw_in:.1f}% -> {bsw_out:.2f}%", "OK"],
            ["Consumo Química", f"{consumo_ldia:.1f} L/día", f"{dosis_ppm:.0f} ppm @ {caudal:.0f} m³/d", "OK"],
            ["Costo Operativo Diario", f"${costo_dia:,.2f} USD/día", f"${costo_dia * 365:,.0f} USD/año", "OK"],
        ],
        "Emulsiones",
    )

# -----------------------------------------------------------------------------
# MÓDULO 6: REOLOGÍA Y VISCOSIMETRÍA DE CRUDOS (ASTM D341)
# -----------------------------------------------------------------------------
elif opcion_modulo == "6. Rheología y Viscosimetría de Crudos":
    st.markdown(
        '<div class="main-header">🌊 Módulo 6: Reología y Viscosimetría de Crudos (ASTM D341)</div>',
        unsafe_allow_html=True,
    )
    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("⚙️ Pares Medidos y Temperatura Objetivo")
        visc1 = st.number_input("Viscosidad Medida 1 (cP):", 0.1, 500000.0, 450.0, 10.0, key="m6_v1")
        temp1 = st.number_input("Temperatura Medición 1 (°C):", -20.0, 250.0, 20.0, 1.0, key="m6_t1")
        visc2 = st.number_input("Viscosidad Medida 2 (cP):", 0.1, 500000.0, 85.0, 5.0, key="m6_v2")
        temp2 = st.number_input("Temperatura Medición 2 (°C):", -20.0, 250.0, 50.0, 1.0, key="m6_t2")
        temp_obj = st.slider("Temperatura Operativa Objetivo (°C):", -10.0, 150.0, 35.0, 1.0, key="m6_tobj")

    with col2:
        st.subheader("📊 Estimación Walther y Clasificación")
        visc_est = float(invocar_flexible(calcular_viscosidad_temperatura, visc1, temp1, visc2, temp2, temp_obj))
        res_clas = invocar_flexible(evaluar_clasificacion_viscosidad, visc_est)
        if isinstance(res_clas, (tuple, list)):
            cat_visc = str(res_clas[0])
            rec_visc = str(res_clas[1]) if len(res_clas) > 1 else ""
        else:
            cat_visc = str(res_clas)
            rec_visc = ""

        st.metric(f"Viscosidad Estimada @ {temp_obj:.1f} °C", f"{visc_est:,.2f} cP")
        st.info(f"**Categoría:** {cat_visc}" + (f"\n\n**Recomendación:** {rec_visc}" if rec_visc else ""))

    exportar_reportes(
        [
            [
                f"Viscosidad Estimada ({temp_obj:.1f} °C)",
                f"{visc_est:,.2f} cP",
                f"Med1 {visc1}@{temp1}°C / Med2 {visc2}@{temp2}°C",
                cat_visc,
            ]
        ],
        "Reologia_Viscosidad",
    )

# -----------------------------------------------------------------------------
# MÓDULO 7: DETERMINACIÓN DE SALES EN CRUDO (PTB)
# -----------------------------------------------------------------------------
elif opcion_modulo == "7. Determinación de Sales en Crudo (PTB)":
    st.markdown(
        '<div class="main-header">🧂 Módulo 7: Contenido de Sales Electrométrico (ASTM D3230)</div>',
        unsafe_allow_html=True,
    )
    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("⚙️ Parámetros Electrométricos")
        cond_val = st.number_input("Conductividad Medida (μS/cm):", 0.0, 10000.0, 48.0, 1.0, key="m7_cond")
        temp_celda = st.number_input("Temperatura de Celda (°C):", 0.0, 100.0, 25.0, 0.5, key="m7_temp")
        lim_ptb = st.number_input("Límite de Entrega (PTB):", 0.1, 200.0, 10.0, 0.5, key="m7_lim")

    with col2:
        st.subheader("📊 Resultado y Conformidad")
        ptb = float(invocar_flexible(calcular_ptb_sales, cond_val, temp_celda))
        res_ptb = invocar_flexible(evaluar_conforme_sales, ptb, lim_ptb)
        if isinstance(res_ptb, (tuple, list)):
            es_conforme = bool(res_ptb[0])
            msg_ptb = str(res_ptb[1]) if len(res_ptb) > 1 else ("CONFORME" if es_conforme else "NO CONFORME")
        else:
            es_conforme = bool(res_ptb)
            msg_ptb = "CONFORME" if es_conforme else "NO CONFORME"

        st.metric(
            "Sales Totales (PTB)",
            f"{ptb:.2f} PTB",
            delta=f"{ptb - lim_ptb:+.2f} PTB vs límite",
            delta_color="inverse",
        )
        if es_conforme:
            st.success(f"✅ **{msg_ptb}** — Dentro del límite de {lim_ptb:.2f} PTB.")
        else:
            st.error(f"🚨 **{msg_ptb}** — Supera el límite de {lim_ptb:.2f} PTB.")

    exportar_reportes(
        [["Totales de Ventas (PTB)", f"{ptb:.2f} PTB", f"Máx {lim_ptb:.2f} PTB", msg_ptb]],
        "Salinidad_PTB",
    )

# -----------------------------------------------------------------------------
# MÓDULO 8: VOLATILIDAD Y SEGURIDAD
# -----------------------------------------------------------------------------
elif opcion_modulo == "8. Volatilidad: Flash Point y Presión de Vapor (RVR)":
    st.markdown(
        '<div class="main-header">🔥 Módulo 8: Volatilidad y Seguridad (ASTM D93 / D323)</div>',
        unsafe_allow_html=True,
    )

    preset_sel = st.selectbox("⚡ Escenario Operativo Preconfigurado:", list(PRESETS_MODULO_8.keys()), key="m8_preset")
    preset_vals = PRESETS_MODULO_8[preset_sel]

    def_api = preset_vals["api"] if preset_vals else 30.0
    def_temp_f = preset_vals["temp_f"] if preset_vals else 80.0
    def_flash_c = preset_vals["flash_c"] if preset_vals else 45.0

    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("⚙️ Parámetros de Seguridad y Transf. Crudo")
        api_val = st.slider("°API del Crudo:", 10.0, 50.0, def_api, 0.5, key="m8_api")
        temp_op_f = st.slider(
            "Temperatura de Operación (°F):", 50.0, 130.0, def_temp_f, 1.0, key="m8_temp_f"
        )
        flash_c = st.number_input(
            "Punto de Inflamación Medido (°C):", -10.0, 100.0, def_flash_c, 1.0, key="m8_flash_c"
        )

    with col2:
        st.subheader("📊 Diagnóstico de Seguridad")
        rvr_psi = float(invocar_flexible(calcular_rvr_estimada, api_val, temp_op_f))
        res_flash = invocar_flexible(evaluar_flash_point, flash_c)
        if isinstance(res_flash, (tuple, list)):
            apto_flash = bool(res_flash[0])
            cat_flash = str(res_flash[1]) if len(res_flash) > 1 else ("APTO" if apto_flash else "RIESGO")
        else:
            apto_flash = bool(res_flash)
            cat_flash = "APTO" if apto_flash else "RIESGO"

        m1, m2 = st.columns(2)
        m1.metric("Presión Vapor Reid (RVR)", f"{rvr_psi:.2f} psi")
        m2.metric("Flash Point", f"{flash_c:.1f} °C")

        if apto_flash and rvr_psi <= 12.0:
            st.success(f"✅ **CONDICIÓN APTA** — {cat_flash}")
        elif not apto_flash:
            st.error(f"🚨 **ALERTA DE INFLAMABILIDAD** — {cat_flash}")
        else:
            st.warning(f"⚠️ **PRESIÓN DE VAPOR ELEVADA (RVR > 12 psi)** — {cat_flash}")

        comparar_m8 = st.checkbox("🔁 Comparar contra Escenario Objetivo / Ajuste Operativo", key="m8_comp")
        if comparar_m8:
            st.markdown("**Escenario Objetivo / Ajuste**")
            c_a, c_b = st.columns(2)
            api_obj = c_a.slider("°API Objetivo:", 10.0, 50.0, api_val, 0.5, key="m8_api_obj")
            temp_obj = c_b.slider(
                "Temp. Operación Objetivo (°F):", 50.0, 130.0, temp_op_f, 1.0, key="m8_temp_obj"
            )
            rvr_obj = float(invocar_flexible(calcular_rvr_estimada, api_obj, temp_obj))
            st.metric(
                "RVR Escenario Objetivo",
                f"{rvr_obj:.2f} psi",
                delta=f"{rvr_obj - rvr_psi:+.2f} psi vs. actual",
                delta_color="inverse",
            )

    exportar_reportes(
        [
            [
                "Presión Vapor Reid (RVR)",
                f"{rvr_psi:.2f} psi",
                "Máx 12.0 psi",
                "OK" if rvr_psi <= 12.0 else "EXCEDIDO",
            ],
            [
                "Flash Point",
                f"{flash_c:.1f} °C",
                "Referencia ASTM D93",
                cat_flash,
            ],
        ],
        "Volatilidad",
    )

# -----------------------------------------------------------------------------
# MÓDULO 9: CARACTERIZACIÓN SARA
# -----------------------------------------------------------------------------
elif opcion_modulo == "9. Caracterización SARA y Estabilidad de Asfaltenos":
    st.markdown(
        '<div class="main-header">🧬 Módulo 9: Caracterización SARA e Índice CII</div>',
        unsafe_allow_html=True,
    )

    preset_sara_sel = st.selectbox(
        "⚡ Escenario Operativo Preconfigurado:", list(PRESETS_MODULO_9.keys()), key="m9_preset"
    )
    preset_sara = PRESETS_MODULO_9[preset_sara_sel]

    def_sat = preset_sara["sat"] if preset_sara else 45.0
    def_aro = preset_sara["aro"] if preset_sara else 30.0
    def_res = preset_sara["res"] if preset_sara else 15.0
    def_asf = preset_sara["asf"] if preset_sara else 10.0

    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("⚙️ Composición SARA (% peso)")
        sat = st.slider("Saturados (%):", 10.0, 80.0, def_sat, 1.0, key="m9_sat")
        aro = st.slider("Aromáticos (%):", 10.0, 60.0, def_aro, 1.0, key="m9_aro")
        res = st.slider("Resinas (%):", 1.0, 30.0, def_res, 0.5, key="m9_res")
        asf = st.slider("Asfaltenos (%):", 0.1, 20.0, def_asf, 0.5, key="m9_asf")

        suma_sara = sat + aro + res + asf
        if abs(suma_sara - 100.0) > 0.5:
            st.info(
                f"ℹ️ Suma actual de fracciones: **{suma_sara:.1f}%** "
                "(en ensayos reales SARA las fracciones suelen normalizarse al 100%)."
            )

    with col2:
        st.subheader("📊 Estabilidad Coloidal")
        res_sara = invocar_flexible(evaluar_estabilidad_asfaltenos, sat, aro, res, asf)
        if isinstance(res_sara, (tuple, list)):
            cii = float(res_sara[0])
            diag_sara = str(res_sara[1]) if len(res_sara) > 1 else ""
        else:
            cii = float(res_sara)
            diag_sara = ""

        if not diag_sara:
            diag_sara = "Estable" if cii < 0.7 else ("Precaución" if cii <= 0.9 else "Inestable / Riesgo Asfaltenos")

        st.metric("Índice Inestabilidad Coloidal (CII)", f"{cii:.2f}")
        if cii < 0.7:
            st.success(f"✅ {diag_sara}")
        elif cii <= 0.9:
            st.warning(f"⚠️ {diag_sara}")
        else:
            st.error(f"🚨 {diag_sara}")

        df_sara = pd.DataFrame(
            {
                "Fracción": ["Saturados", "Aromáticos", "Resinas", "Asfaltenos"],
                "Porcentaje": [sat, aro, res, asf],
            }
        )
        fig_sara = px.pie(df_sara, names="Fracción", values="Porcentaje", title="Distribución SARA")
        st.plotly_chart(fig_sara, use_container_width=True)

    exportar_reportes(
        [["Índice CII", f"{cii:.2f}", "< 0.70 (Estable)", diag_sara]],
        "SARA",
    )

# -----------------------------------------------------------------------------
# MÓDULO 10: MODO EVALUACIÓN / EXAMEN PRÁCTICO
# -----------------------------------------------------------------------------
elif opcion_modulo == "10. Modo Evaluación / Examen Práctico":
    st.markdown(
        '<div class="main-header">📝 Módulo 10: Examen de Laboratorio / Caso Práctico</div>',
        unsafe_allow_html=True,
    )

    if "caso_actual" not in st.session_state or not isinstance(st.session_state.caso_actual, dict):
        st.session_state.caso_actual = invocar_flexible(generar_caso_examen)

    c_top1, c_top2 = st.columns([3, 1])
    with c_top1:
        st.subheader(f"📌 {st.session_state.caso_actual.get('titulo', 'Caso Práctico')}")
        st.caption(f"Módulo Evaluado: **{st.session_state.caso_actual.get('modulo', 'General')}**")
    with c_top2:
        if st.button("🎲 Siguiente Caso", use_container_width=True, key="m10_next"):
            st.session_state.caso_actual = invocar_flexible(generar_caso_examen)
            st.rerun()

    caso = st.session_state.caso_actual

    st.info(f"**Enunciado:**\n\n{caso.get('enunciado', '')}")
    st.markdown("---")

    pregunta_txt = caso.get("pregunta", "Ingrese el valor calculado")
    unidad_txt = caso.get("unidad", "")
    ans_user = st.number_input(
        f"👉 {pregunta_txt} ({unidad_txt}):" if unidad_txt else f"👉 {pregunta_txt}:",
        value=0.0,
        step=0.01,
        format="%.2f",
        key="m10_ans",
    )

    if st.button("📩 Enviar Respuesta para Calificación", key="m10_submit"):
        val_real = float(caso.get("respuesta_correcta", 0.0))
        tol = float(caso.get("tolerancia", 0.05))
        explicacion = caso.get("explicacion", "")
        es_ok = abs(ans_user - val_real) <= tol

        st.session_state.historial_evaluacion.append(
            {
                "fecha": datetime.now().strftime("%H:%M:%S"),
                "instalacion": ctx_actual["instalacion"],
                "caso": caso.get("titulo", "Caso"),
                "modulo": caso.get("modulo", "General"),
                "respuesta_ingresada": ans_user,
                "valor_esperado": val_real,
                "resultado": "CORRECTO" if es_ok else "INCORRECTO",
            }
        )

        if es_ok:
            st.success(f"🎉 **¡RESPUESTA CORRECTA!**\n\n{explicacion}")
        else:
            st.error(
                f"❌ **RESPUESTA INCORRECTA.**\n\n"
                f"Tu valor: **{ans_user:.2f} {unidad_txt}** | "
                f"Valor esperado: **{val_real:.2f} {unidad_txt}** (±{tol})\n\n"
                f"**Explicación técnica:** {explicacion}"
            )

    if st.session_state.historial_evaluacion:
        st.markdown("---")
        st.subheader("📈 Resumen de Desempeño en la Sesión")
        df_hist = pd.DataFrame(st.session_state.historial_evaluacion)
        total_intentos = len(df_hist)
        aciertos = int((df_hist["resultado"] == "CORRECTO").sum())
        efectividad = (aciertos / total_intentos) * 100

        k1, k2, k3 = st.columns(3)
        k1.metric("Casos Resueltos", total_intentos)
        k2.metric("Aciertos", aciertos)
        k3.metric("Efectividad", f"{efectividad:.1f}%")

        st.dataframe(df_hist, use_container_width=True, hide_index=True)
