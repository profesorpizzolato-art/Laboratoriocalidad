# --- MÓDULO 5: VISCOSIDAD ---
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
