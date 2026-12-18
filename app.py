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
# IMPORTACIÓN DE SUBMÓDULOS LOCALES (CARPETA 'modules' EN RAÍZ)
# -----------------------------------------------------------------------------
from modules.modulo_agua import calcular_indice_langelier, calcular_sst
from modules.modulo_calidad import generar_grafico_shewhart
from modules.modulo_crudo import (
    calcular_api_corregido,
    calcular_bsw,
    evaluar_conformidad_crudo,
)
from modules.modulo_emulsiones import (
    calcular_costo_tratamiento,
    calcular_eficiencia_deshidratacion,
)
from modules.modulo_evaluacion import generar_caso_examen
from modules.modulo_gas import calcular_propiedades_gas
from modules.modulo_pdf import generar_pdf_protocolo_analitico
from modules.modulo_salinidad import calcular_ptb_sales, evaluar_conforme_sales
from modules.modulo_sara import evaluar_estabilidad_asfaltenos
from modules.modulo_viscosidad import (
    calcular_viscosidad_temperatura,
    evaluar_clasificacion_viscosidad,
)
from modules.modulo_volatilidad import calcular_rvr_estimada, evaluar_flash_point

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


def _extraer_tupla_o_valor(res: Any, cantidad: int = 2, por_defecto: Any = None) -> tuple:
    if isinstance(res, (tuple, list)):
        salida = list(res[:cantidad])
        while len(salida) < cantidad:
            salida.append(por_defecto)
        return tuple(salida)
    if isinstance(res, dict):
        vals = list(res.values())
        salida = vals[:cantidad]
        while len(salida) < cantidad:
            salida.append(por_defecto)
        return tuple(salida)
    salida = [res] + [por_defecto] * (cantidad - 1)
    return tuple(salida)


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
        res = invocar_flexible(generar_pdf_protocolo_analitico, modulo_nombre, filas, ctx)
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
                width="stretch",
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
                width="stretch",
            )
        else:
            st.info("Exportación PDF pendiente de configurar en modulo_pdf.py.")


# -----------------------------------------------------------------------------
# BARRA LATERAL Y CONTEXTO OPERATIVO
# -----------------------------------------------------------------------------
logo_path = os.path.join(BASE_DIR, "logo_menfa.png")
if os.path.exists(logo_path):
    st.sidebar.image(logo_path, width="stretch")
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
        "1. Crudo: API Corregido, BSW y Conformidad",
        "2. Agua de Producción / Inyección: LSI y SST (SM 2540 D)",
        "3. Emulsiones: Eficiencia de Deshidratación y Costo",
        "4. Salinidad: PTB de Sales y Conformidad",
        "5. Viscosidad: Relación Temperatura y Clasificación",
        "6. Volatilidad: RVR Estimada y Flash Point",
        "7. Gas Natural: Propiedades Operativas",
        "8. Control de Calidad: Gráfico Shewhart",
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
# MÓDULO 1: CRUDO
# -----------------------------------------------------------------------------
if opcion_modulo == "1. Crudo: API Corregido, BSW y Conformidad":
    st.markdown(
        '<div class="main-header">🛢️ Módulo 1: Caracterización de Crudo (API, BSW y Conformidad)</div>',
        unsafe_allow_html=True,
    )
    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("⚙️ Parámetros de Ensayo")
        api_obs = st.number_input("API Observado (°API):", min_value=5.0, max_value=70.0, value=24.5, step=0.1, key="m1_api")
        temp_obs = st.number_input("Temperatura de Ensayo (°C):", min_value=-10.0, max_value=120.0, value=28.0, step=0.5, key="m1_temp")
        agua_libre_ml = st.number_input("Agua Libre / Sedimento Separado (mL):", min_value=0.0, max_value=100.0, value=1.2, step=0.1, key="m1_agua")
        muestra_total_ml = st.number_input("Volumen Total de Muestra (mL):", min_value=1.0, max_value=1000.0, value=100.0, step=1.0, key="m1_tot")
        limite_bsw = st.number_input("Límite Máximo BSW Operativo (%):", min_value=0.05, max_value=25.0, value=1.0, step=0.05, key="m1_lim")

    with col2:
        st.subheader("📊 Resultados y Conformidad")
        api_corr = float(_extraer_tupla_o_valor(invocar_flexible(calcular_api_corregido, api_obs, temp_obs), 1, api_obs)[0])
        bsw_pct = float(
            _extraer_tupla_o_valor(
                invocar_flexible(calcular_bsw, agua_libre_ml, muestra_total_ml),
                1,
                (agua_libre_ml / muestra_total_ml) * 100.0,
            )[0]
        )
        res_conf = invocar_flexible(evaluar_conformidad_crudo, api_corr, bsw_pct, limite_bsw)
        dictamen_crudo = str(
            _extraer_tupla_o_valor(
                res_conf, 1, "Conforme" if bsw_pct <= limite_bsw else "Fuera de Especificación"
            )[0]
        )

        m1, m2 = st.columns(2)
        m1.metric("API Corregido @ 60°F", f"{api_corr:.2f} °API")
        m2.metric("BSW Calculado", f"{bsw_pct:.2f} %")

        if "no" in dictamen_crudo.lower() or "fuera" in dictamen_crudo.lower() or bsw_pct > limite_bsw:
            st.error(f"🚨 {dictamen_crudo}")
        else:
            st.success(f"✅ {dictamen_crudo}")

    exportar_reportes(
        [
            ["API Corregido (°API)", f"{api_corr:.2f}", "Referencia 60°F", "Calculado"],
            ["BSW (% v/v)", f"{bsw_pct:.2f}", f"<= {limite_bsw:.2f} %", dictamen_crudo],
        ],
        "CRUDO",
    )

# -----------------------------------------------------------------------------
# MÓDULO 2: AGUA
# -----------------------------------------------------------------------------
elif opcion_modulo == "2. Agua de Producción / Inyección: LSI y SST (SM 2540 D)":
    st.markdown(
        '<div class="main-header">💧 Módulo 2: Calidad de Agua — Índice de Langelier (LSI) y SST</div>',
        unsafe_allow_html=True,
    )
    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("⚙️ Parámetros Fisicoquímicos")
        ph_agua = st.number_input("pH Medido:", min_value=3.0, max_value=11.0, value=7.4, step=0.1, key="m2_ph")
        temp_agua = st.number_input("Temperatura del Agua (°C):", min_value=0.0, max_value=150.0, value=45.0, step=1.0, key="m2_temp")
        tds_mg_l = st.number_input("Sólidos Disueltos Totales - TDS (mg/L):", min_value=10.0, max_value=300000.0, value=12000.0, step=100.0, key="m2_tds")
        calcio_mg_l = st.number_input("Calcio como Ca²⁺ (mg/L):", min_value=0.0, max_value=50000.0, value=250.0, step=10.0, key="m2_ca")
        alc_mg_l = st.number_input("Alcalinidad Total como CaCO₃ (mg/L):", min_value=0.0, max_value=20000.0, value=180.0, step=5.0, key="m2_alc")

        st.markdown("---")
        st.subheader("🧪 Sólidos Suspendidos Totales (SM 2540 D)")
        peso_filtro_g = st.number_input("Peso Filtro + Residuo Seco (g):", min_value=0.0, max_value=50.0, value=1.2540, step=0.0005, format="%.4f", key="m2_pf")
        tara_filtro_g = st.number_input("Peso Filtro Seco Inicial / Tara (g):", min_value=0.0, max_value=50.0, value=1.2480, step=0.0005, format="%.4f", key="m2_tf")
        vol_muestra_ml = st.number_input("Volumen de Muestra Filtrada (mL):", min_value=1.0, max_value=10000.0, value=250.0, step=10.0, key="m2_vol")

    with col2:
        st.subheader("📊 Diagnóstico LSI y SST")
        lsi_val, diag_lsi = _extraer_tupla_o_valor(
            invocar_flexible(calcular_indice_langelier, ph_agua, temp_agua, tds_mg_l, calcio_mg_l, alc_mg_l),
            2,
            "",
        )
        lsi_num = float(lsi_val) if lsi_val is not None else 0.0
        diag_lsi_str = str(diag_lsi) if diag_lsi else (
            "Incrustante" if lsi_num > 0.3 else ("Corrosiva" if lsi_num < -0.3 else "Balanceada")
        )

        sst_mg_l = float(
            _extraer_tupla_o_valor(
                invocar_flexible(calcular_sst, peso_filtro_g, tara_filtro_g, vol_muestra_ml),
                1,
                max(0.0, ((peso_filtro_g - tara_filtro_g) * 1000.0) / (vol_muestra_ml / 1000.0)),
            )[0]
        )

        k1, k2 = st.columns(2)
        k1.metric("Índice de Langelier (LSI)", f"{lsi_num:+.2f}")
        k2.metric("SST (mg/L)", f"{sst_mg_l:.2f} mg/L")

        if abs(lsi_num) <= 0.3:
            st.success(f"✅ LSI: {diag_lsi_str}")
        elif lsi_num > 0.3:
            st.warning(f"⚠️ LSI: {diag_lsi_str} (Riesgo de incrustación CaCO₃)")
        else:
            st.error(f"🚨 LSI: {diag_lsi_str} (Riesgo de corrosión)")

        if sst_mg_l > 5.0:
            st.warning(f"⚠️ SST en {sst_mg_l:.2f} mg/L — Evaluar filtración / inyección en formación.")
        else:
            st.success(f"✅ SST en {sst_mg_l:.2f} mg/L dentro de rango operativo habitual.")

    exportar_reportes(
        [
            ["Índice de Langelier (LSI)", f"{lsi_num:+.2f}", "-0.30 a +0.30", diag_lsi_str],
            ["Sólidos Suspendidos Totales (mg/L)", f"{sst_mg_l:.2f}", "<= 5.00 mg/L (ref. inyección)", "Evaluado"],
        ],
        "AGUA",
    )

# -----------------------------------------------------------------------------
# MÓDULO 3: EMULSIONES
# -----------------------------------------------------------------------------
elif opcion_modulo == "3. Emulsiones: Eficiencia de Deshidratación y Costo":
    st.markdown(
        '<div class="main-header">⚗️ Módulo 3: Tratamiento de Emulsiones (Deshidratación y Costo)</div>',
        unsafe_allow_html=True,
    )
    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("⚙️ Parámetros de Planta / Tratadora")
        bsw_entrada = st.number_input("BSW de Entrada (%):", min_value=0.0, max_value=95.0, value=18.0, step=0.5, key="m3_bsw_in")
        bsw_salida = st.number_input("BSW de Salida (%):", min_value=0.0, max_value=95.0, value=0.8, step=0.1, key="m3_bsw_out")
        caudal_bpd = st.number_input("Caudal de Líquido / Crudo (bbl/d):", min_value=1.0, max_value=500000.0, value=2500.0, step=50.0, key="m3_q")
        ppm_quimico = st.number_input("Dosificación Demulsificante (ppm):", min_value=0.0, max_value=1000.0, value=35.0, step=1.0, key="m3_ppm")
        precio_usd_l = st.number_input("Costo Químico (USD / L):", min_value=0.0, max_value=100.0, value=4.5, step=0.1, key="m3_cost")

    with col2:
        st.subheader("📊 Eficiencia y Costo Operativo")
        efic_pct = float(
            _extraer_tupla_o_valor(
                invocar_flexible(calcular_eficiencia_deshidratacion, bsw_entrada, bsw_salida), 1, 0.0
            )[0]
        )
        costo_usd_dia = float(
            _extraer_tupla_o_valor(
                invocar_flexible(calcular_costo_tratamiento, caudal_bpd, ppm_quimico, precio_usd_l), 1, 0.0
            )[0]
        )

        c_m1, c_m2 = st.columns(2)
        c_m1.metric("Eficiencia Deshidratación", f"{efic_pct:.2f} %")
        c_m2.metric("Costo Químico Diario", f"USD {costo_usd_dia:,.2f} / día")

    exportar_reportes(
        [
            ["Eficiencia de Deshidratación (%)", f"{efic_pct:.2f}", "> 90 % (ref.)", "Calculado"],
            ["Costo de Tratamiento (USD/día)", f"{costo_usd_dia:,.2f}", "Control Presupuestario", "Operativo"],
        ],
        "EMULSIONES",
    )

# -----------------------------------------------------------------------------
# MÓDULO 4: SALINIDAD
# -----------------------------------------------------------------------------
elif opcion_modulo == "4. Salinidad: PTB de Sales y Conformidad":
    st.markdown(
        '<div class="main-header">🧂 Módulo 4: Salinidad del Crudo (PTB de Sales y Conformidad)</div>',
        unsafe_allow_html=True,
    )
    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("⚙️ Datos de Ensayo de Cloruros / Sales")
        cloruros_mg_l = st.number_input("Concentración de Cloruros (mg/L Cl⁻):", min_value=0.0, max_value=250000.0, value=45.0, step=1.0, key="m4_cl")
        corte_agua_pct = st.number_input("Corte de Agua / BSW (%):", min_value=0.0, max_value=100.0, value=0.5, step=0.1, key="m4_cw")
        limite_ptb = st.number_input("Límite Máximo de Sales (PTB - lb/1000 bbl):", min_value=1.0, max_value=500.0, value=10.0, step=1.0, key="m4_lim")

    with col2:
        st.subheader("📊 Resultado PTB y Dictamen")
        ptb_val = float(
            _extraer_tupla_o_valor(
                invocar_flexible(calcular_ptb_sales, cloruros_mg_l, corte_agua_pct), 1, 0.0
            )[0]
        )
        res_sal = invocar_flexible(evaluar_conforme_sales, ptb_val, limite_ptb)
        dictamen_sal = str(
            _extraer_tupla_o_valor(
                res_sal, 1, "Conforme" if ptb_val <= limite_ptb else "Fuera de Especificación"
            )[0]
        )

        st.metric("Contenido de Sales (PTB)", f"{ptb_val:.2f} lb/1000 bbl")
        if ptb_val <= limite_ptb and "no" not in dictamen_sal.lower() and "fuera" not in dictamen_sal.lower():
            st.success(f"✅ {dictamen_sal}")
        else:
            st.error(f"🚨 {dictamen_sal}")

    exportar_reportes(
        [["Sales Equivalentes (PTB)", f"{ptb_val:.2f}", f"<= {limite_ptb:.2f} PTB", dictamen_sal]],
        "SALINIDAD",
    )

# -----------------------------------------------------------------------------
# MÓDULO 5: VISCOSIDAD
# -----------------------------------------------------------------------------
elif opcion_modulo == "5. Viscosidad: Relación Temperatura y Clasificación":
    st.markdown(
        '<div class="main-header">🍯 Módulo 5: Viscosidad Cinemática y Clasificación (ASTM D341 / Walther)</div>',
        unsafe_allow_html=True,
    )
    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("⚙️ Condiciones de Ensayo (Dos Puntos)")
        v1_ref = st.number_input("Viscosidad 1 - v₁ (cP / cSt):", min_value=0.1, max_value=100000.0, value=120.0, step=1.0, key="m5_v1")
        t1_ref = st.number_input("Temperatura 1 - T₁ (°C):", min_value=-20.0, max_value=250.0, value=40.0, step=1.0, key="m5_t1")
        v2_ref = st.number_input("Viscosidad 2 - v₂ (cP / cSt):", min_value=0.1, max_value=100000.0, value=45.0, step=1.0, key="m5_v2")
        t2_ref = st.number_input("Temperatura 2 - T₂ (°C):", min_value=-20.0, max_value=250.0, value=60.0, step=1.0, key="m5_t2")
        t_obj_c = st.number_input("Temperatura Objetivo - T_obj (°C):", min_value=-20.0, max_value=250.0, value=25.0, step=1.0, key="m5_tobj")

    with col2:
        st.subheader("📊 Viscosidad a Temperatura Objetivo")
        visc_obj = float(
            _extraer_tupla_o_valor(
                invocar_flexible(calcular_viscosidad_temperatura, v1_ref, t1_ref, v2_ref, t2_ref, t_obj_c),
                1,
                v1_ref,
            )[0]
        )
        clasif_visc, rec_visc = _extraer_tupla_o_valor(
            invocar_flexible(evaluar_clasificacion_viscosidad, visc_obj),
            2,
            "",
        )
        clasif_str = str(clasif_visc or "Evaluada")
        rec_str = str(rec_visc or "")

        st.metric(f"Viscosidad Estimada @ {t_obj_c:.1f} °C", f"{visc_obj:.2f} cP / cSt")

        if visc_obj > 500:
            st.error(f"🚨 **{clasif_str}** — {rec_str}")
        elif visc_obj > 150:
            st.warning(f"⚠️ **{clasif_str}** — {rec_str}")
        else:
            st.success(f"✅ **{clasif_str}** — {rec_str}")

    exportar_reportes(
        [
            [
                f"Viscosidad @ {t_obj_c:.1f} °C",
                f"{visc_obj:.2f}",
                f"Ref: {v1_ref:.1f}@{t1_ref:.0f}°C / {v2_ref:.1f}@{t2_ref:.0f}°C",
                clasif_str,
            ],
            [
                "Recomendación Operativa",
                rec_str or "Sin observación",
                "Transporte / Bombeo",
                clasif_str,
            ],
        ],
        "VISCOSIDAD",
    )

# -----------------------------------------------------------------------------
# MÓDULO 6: VOLATILIDAD
# -----------------------------------------------------------------------------
elif opcion_modulo == "6. Volatilidad: RVR Estimada y Flash Point":
    st.markdown(
        '<div class="main-header">🔥 Módulo 6: Volatilidad — RVR Estimada y Punto de Inflamación</div>',
        unsafe_allow_html=True,
    )
    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("⚙️ Parámetros de Volatilidad")
        api_vol = st.number_input("Gravedad API (°API):", min_value=5.0, max_value=90.0, value=38.0, step=0.5, key="m6_api")
        temp_dest = st.number_input("Temperatura de Ensayo / Destilación (°C):", min_value=-20.0, max_value=300.0, value=37.8, step=0.5, key="m6_td")
        fp_medido = st.number_input("Flash Point Medido (°C):", min_value=-50.0, max_value=350.0, value=28.0, step=0.5, key="m6_fp")

    with col2:
        st.subheader("📊 RVR y Seguridad por Flash Point")
        rvr_psi = float(
            _extraer_tupla_o_valor(
                invocar_flexible(calcular_rvr_estimada, api_vol, temp_dest), 1, 0.0
            )[0]
        )
        res_fp = invocar_flexible(evaluar_flash_point, fp_medido)
        diag_fp = str(_extraer_tupla_o_valor(res_fp, 1, "Evaluado")[0])

        k1, k2 = st.columns(2)
        k1.metric("RVR Estimada", f"{rvr_psi:.2f} psi")
        k2.metric("Flash Point", f"{fp_medido:.1f} °C")

        if fp_medido < 37.8:
            st.error(f"🚨 {diag_fp} (Riesgo inflamable / líquido Clase I)")
        else:
            st.warning(f"⚠️ {diag_fp}")

    exportar_reportes(
        [
            ["RVR Estimada (psi)", f"{rvr_psi:.2f}", "Control de Transporte / Almacenaje", "Estimado"],
            ["Flash Point (°C)", f"{fp_medido:.1f}", "Referencia NFPA / Norma", diag_fp],
        ],
        "VOLATILIDAD",
    )

# -----------------------------------------------------------------------------
# MÓDULO 7: GAS
# -----------------------------------------------------------------------------
elif opcion_modulo == "7. Gas Natural: Propiedades Operativas":
    st.markdown(
        '<div class="main-header">⛽ Módulo 7: Propiedades de Gas Natural</div>',
        unsafe_allow_html=True,
    )
    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("⚙️ Condiciones y Composición")
        sg_gas = st.number_input("Gravedad Específica del Gas (SG, aire=1):", min_value=0.50, max_value=2.50, value=0.65, step=0.01, key="m7_sg")
        pres_psia = st.number_input("Presión Operativa (psia):", min_value=14.7, max_value=10000.0, value=1200.0, step=10.0, key="m7_p")
        temp_r = st.number_input("Temperatura (°F):", min_value=-40.0, max_value=400.0, value=110.0, step=1.0, key="m7_t")

    with col2:
        st.subheader("📊 Resultados Calculados")
        res_gas = invocar_flexible(calcular_propiedades_gas, sg_gas, pres_psia, temp_r)
        if isinstance(res_gas, dict):
            st.json(res_gas)
            filas_gas = [[str(k), str(v), "Condición Operativa", "OK"] for k, v in res_gas.items()]
        elif isinstance(res_gas, (tuple, list)):
            for idx, val in enumerate(res_gas, start=1):
                st.metric(f"Parámetro {idx}", f"{val:.4f}" if isinstance(val, (int, float)) else str(val))
            filas_gas = [
                [f"Parámetro {idx}", str(val), "Condición Operativa", "OK"]
                for idx, val in enumerate(res_gas, start=1)
            ]
        else:
            st.metric(
                "Resultado Principal",
                f"{res_gas:.4f}" if isinstance(res_gas, (int, float)) else str(res_gas),
            )
            filas_gas = [["Propiedad Gas", str(res_gas), "Condición Operativa", "OK"]]

    exportar_reportes(filas_gas, "GAS")

# -----------------------------------------------------------------------------
# MÓDULO 8: CALIDAD / SHEWHART
# -----------------------------------------------------------------------------
elif opcion_modulo == "8. Control de Calidad: Gráfico Shewhart":
    st.markdown(
        '<div class="main-header">📈 Módulo 8: Control Estadístico de Procesos (Gráfico Shewhart)</div>',
        unsafe_allow_html=True,
    )
    col1, col2 = st.columns([1, 2])

    with col1:
        st.subheader("⚙️ Serie de Datos de Laboratorio")
        serie_txt = st.text_area(
            "Ingrese valores separados por coma o salto de línea:",
            value="10.1, 9.9, 10.2, 10.0, 9.8, 10.3, 10.1, 9.9, 10.0, 10.2",
            height=130,
            key="m8_vals",
        )
        try:
            valores = [
                float(x.strip().replace(",", "."))
                for x in serie_txt.replace("\n", ",").split(",")
                if x.strip()
            ]
        except ValueError:
            valores = []
            st.error("Revise el formato numérico de los datos ingresados.")

    with col2:
        st.subheader("📊 Carta de Control Shewhart")
        if len(valores) >= 2:
            res_sh = invocar_flexible(generar_grafico_shewhart, valores)
            fig_sh = res_sh[0] if isinstance(res_sh, (tuple, list)) and len(res_sh) > 0 else res_sh

            if isinstance(fig_sh, (go.Figure, dict)):
                st.plotly_chart(fig_sh, width="stretch")
            elif hasattr(fig_sh, "savefig"):
                st.pyplot(fig_sh, width="stretch")
            elif fig_sh is not None:
                st.write(fig_sh)
            else:
                st.info("La función generar_grafico_shewhart no devolvió una figura.")

            media_v = float(np.mean(valores))
            std_v = float(np.std(valores, ddof=1))
            st.caption(f"n = {len(valores)} | Media = {media_v:.3f} | Desvío estándar (s) = {std_v:.3f}")
        else:
            st.warning("Ingrese al menos 2 valores numéricos para generar el gráfico.")

    exportar_reportes(
        [
            ["Cantidad de muestras (n)", str(len(valores)), ">= 2", "OK" if len(valores) >= 2 else "Insuficiente"],
            ["Media muestral", f"{np.mean(valores):.3f}" if valores else "N/A", "Línea Central", "Calculado"],
        ],
        "CALIDAD",
    )

# -----------------------------------------------------------------------------
# MÓDULO 9: CARACTERIZACIÓN SARA E ÍNDICE CII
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
            diag_sara = (
                "Estable"
                if cii < 0.7
                else ("Precaución" if cii <= 0.9 else "Inestable / Riesgo Asfaltenos")
            )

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
        st.plotly_chart(fig_sara, width="stretch")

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
        if st.button("🎲 Siguiente Caso", width="stretch", key="m10_next"):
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

        st.dataframe(df_hist, width="stretch", hide_index=True)
