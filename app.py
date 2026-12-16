import base64
import io
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# Inyección del directorio raíz al PATH
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

# Importación de submódulos locales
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

# Configuración de página
st.set_page_config(
    page_title="Simulador Interactivo de Laboratorio | IPCL MENFA",
    page_icon="🧪",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Estilos CSS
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

# Presets operativos para demostraciones rápidas ante operadoras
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


def obtener_contexto_actual() -> dict:
    ctx = st.session_state.contexto_op
    return {
        "fecha_hora": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "operadora": ctx["operadora"],
        "yacimiento": ctx["yacimiento"],
        "instalacion": ctx["instalacion"],
        "responsable": ctx["responsable"],
        "turno": ctx["turno"],
    }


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
nombre_estudiante = st.sidebar.text_input("Nombre y Apellido:", value="Estudiante MENFA")
legajo_estudiante = st.sidebar.text_input("DNI / Legajo:", value="ALUM-2026")

with st.sidebar.expander("🏭 Contexto Operativo (Operadora)", expanded=False):
    st.session_state.contexto_op["operadora"] = st.text_input(
        "Operadora / Cliente:", value=st.session_state.contexto_op["operadora"]
    )
    st.session_state.contexto_op["yacimiento"] = st.text_input(
        "Yacimiento / Área:", value=st.session_state.contexto_op["yacimiento"]
    )
    st.session_state.contexto_op["instalacion"] = st.text_input(
        "Batería / Planta / Ducto:", value=st.session_state.contexto_op["instalacion"]
    )
    st.session_state.contexto_op["responsable"] = st.text_input(
        "Supervisor / Legajo Operativo:", value=st.session_state.contexto_op["responsable"]
    )
    st.session_state.contexto_op["turno"] = st.selectbox(
        "Turno:",
        options=["Turno Día", "Turno Noche", "Guardia / Auditoría"],
        index=["Turno Día", "Turno Noche", "Guardia / Auditoría"].index(
            st.session_state.contexto_op["turno"]
        ),
    )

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
st.caption(
    f"🏭 **{ctx_actual['operadora']}** | Yacimiento: **{ctx_actual['yacimiento']}** | "
    f"Instalación: **{ctx_actual['instalacion']}** | Turno: **{ctx_actual['turno']}**"
)

# -----------------------------------------------------------------------------
# MÓDULO 8: VOLATILIDAD Y SEGURIDAD
# -----------------------------------------------------------------------------
if opcion_modulo == "8. Volatilidad: Flash Point y Presión de Vapor (RVR)":
    st.markdown(
        '<div class="main-header">🔥 Módulo 8: Volatilidad y Seguridad (ASTM D93 / D323)</div>',
        unsafe_allow_html=True,
    )

    preset_sel = st.selectbox("⚡ Escenario Operativo Preconfigurado:", list(PRESETS_MODULO_8.keys()))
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
        rvr_psi = calcular_rvr_estimada(api_val, temp_op_f)
        apto_flash, cat_flash = evaluar_flash_point(flash_c)

        m1, m2 = st.columns(2)
        m1.metric("Presión Vapor Reid (RVR)", f"{rvr_psi:.2f} psi")
        m2.metric("Flash Point", f"{flash_c:.1f} °C")

        if apto_flash and rvr_psi <= 12.0:
            st.success(f"✅ **CONDICIÓN APTA** — {cat_flash}")
        elif not apto_flash:
            st.error(f"🚨 **ALERTA DE INFLAMABILIDAD** — {cat_flash}")
        else:
            st.warning(f"⚠️ **PRESIÓN DE VAPOR ELEVADA (RVR > 12 psi)** — {cat_flash}")

        comparar_m8 = st.checkbox("🔁 Comparar contra Escenario Objetivo / Ajuste Operativo")
        if comparar_m8:
            st.markdown("**Escenario Objetivo / Ajuste**")
            c_a, c_b = st.columns(2)
            api_obj = c_a.slider("°API Objetivo:", 10.0, 50.0, api_val, 0.5, key="m8_api_obj")
            temp_obj = c_b.slider(
                "Temp. Operación Objetivo (°F):", 50.0, 130.0, temp_op_f, 1.0, key="m8_temp_obj"
            )
            rvr_obj = calcular_rvr_estimada(api_obj, temp_obj)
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
        "⚡ Escenario Operativo Preconfigurado:", list(PRESETS_MODULO_9.keys())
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
        cii, diag_sara = evaluar_estabilidad_asfaltenos(sat, aro, res, asf)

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
# MÓDULO 10: MODO EVALUACIÓN / EXAMEN PRÁCTICO (30 CASOS DINÁMICOS)
# -----------------------------------------------------------------------------
elif opcion_modulo == "10. Modo Evaluación / Examen Práctico":
    st.markdown(
        '<div class="main-header">📝 Módulo 10: Examen de Laboratorio / Caso Práctico</div>',
        unsafe_allow_html=True,
    )

    if "caso_actual" not in st.session_state or "modulo" not in st.session_state.caso_actual:
        st.session_state.caso_actual = generar_caso_examen()

    c_top1, c_top2 = st.columns([3, 1])
    with c_top1:
        st.subheader(f"📌 {st.session_state.caso_actual.get('titulo', 'Caso Práctico')}")
        st.caption(f"Módulo Evaluado: **{st.session_state.caso_actual.get('modulo', 'General')}**")
    with c_top2:
        if st.button("🎲 Siguiente Caso"):
            st.session_state.caso_actual = generar_caso_examen()
            st.rerun()

    caso = st.session_state.caso_actual

    st.info(f"**Enunciado:**\n\n{caso['enunciado']}")
    st.markdown("---")

    ans_user = st.number_input(
        f"👉 {caso['pregunta']} ({caso['unidad']}):",
        value=0.0,
        step=0.01,
        format="%.2f",
    )

    if st.button("📩 Enviar Respuesta para Calificación"):
        val_real = caso["respuesta_correcta"]
        tol = caso["tolerancia"]
        es_ok = abs(ans_user - val_real) <= tol

        st.session_state.historial_evaluacion.append(
            {
                "fecha": datetime.now().strftime("%H:%M:%S"),
                "caso": caso.get("titulo", "Caso"),
                "modulo": caso.get("modulo", "General"),
                "respuesta_ingresada": ans_user,
                "valor_esperado": val_real,
                "resultado": "CORRECTO" if es_ok else "INCORRECTO",
            }
        )

        if es_ok:
            st.success(f"🎉 **¡RESPUESTA CORRECTA!**\n\n{caso['explicacion']}")
        else:
            st.error(
                f"❌ **RESPUESTA INCORRECTA.**\n\n"
                f"Tu valor: **{ans_user} {caso['unidad']}** | "
                f"Valor esperado: **{val_real} {caso['unidad']}** (±{tol})\n\n"
                f"**Explicación técnica:** {caso['explicacion']}"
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
