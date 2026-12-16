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
# IMPORTACIÓN DE SUBMÓDULOS LOCALES (CARPETA 'modules' EN RAÍZ)
# Si algún archivo interno dentro de 'modules/' tiene tilde (ej. módulo_agua.py),
# ajustá el nombre de ese archivo en la línea correspondiente.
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
# BARRA LATERAL Y CONTEXTO OPERATIVO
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
# MÓDULO 9: CARACTERIZACIÓN SARA E ÍNDICE CII
# -----------------------------------------------------------------------------
if opcion_modulo == "9. Caracterización SARA y Estabilidad de Asfaltenos":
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
