# -----------------------------------------------------------------------------
# MÓDULO 8: CALIDAD / SHEWHART (ISO 17025)
# -----------------------------------------------------------------------------
elif opcion_modulo == "8. Control de Calidad: Gráfico Shewhart":
    st.markdown(
        '<div class="main-header">📈 Módulo 8: Control Estadístico de Procesos — Carta Shewhart (ISO 17025)</div>',
        unsafe_allow_html=True,
    )
    col1, col2 = st.columns([1, 2])

    with col1:
        st.subheader("⚙️ Parámetros de Carta de Control")
        n_muestras_sh = st.number_input(
            "Cantidad de muestras (n):", min_value=3, max_value=100, value=15, step=1, key="m8_n"
        )
        media_ref_sh = st.number_input(
            "Media de referencia (μ):", value=28.5, step=0.1, format="%.2f", key="m8_media"
        )
        std_dev_sh = st.number_input(
            "Desvío estándar de referencia (σ):", min_value=0.001, max_value=100.0, value=0.3, step=0.05, format="%.3f", key="m8_std"
        )

    with col2:
        st.subheader("📊 Carta de Control Shewhart")
        res_sh = invocar_flexible(
            generar_grafico_shewhart, int(n_muestras_sh), float(media_ref_sh), float(std_dev_sh)
        )

        if isinstance(res_sh, (tuple, list)) and len(res_sh) >= 6:
            datos_sh, media_sh, ucl_sh, lcl_sh, uwl_sh, lwl_sh = res_sh[:6]
            datos_num = [float(x) for x in datos_sh]
            xs = list(range(1, len(datos_num) + 1))

            fuera_control = [
                (idx + 1, val)
                for idx, val in enumerate(datos_num)
                if val > float(ucl_sh) or val < float(lcl_sh)
            ]

            fig_sh = go.Figure()
            fig_sh.add_trace(
                go.Scatter(
                    x=xs,
                    y=datos_num,
                    mode="lines+markers",
                    name="Muestras",
                )
            )
            if fuera_control:
                fig_sh.add_trace(
                    go.Scatter(
                        x=[p[0] for p in fuera_control],
                        y=[p[1] for p in fuera_control],
                        mode="markers",
                        name="Fuera de Control (±3σ)",
                        marker=dict(size=11, symbol="circle-open", line=dict(width=2.5)),
                    )
                )

            fig_sh.add_hline(y=float(media_sh), line_dash="solid", annotation_text=f"Media ({media_sh:.2f})")
            fig_sh.add_hline(y=float(ucl_sh), line_dash="dash", annotation_text=f"UCL +3σ ({ucl_sh:.2f})")
            fig_sh.add_hline(y=float(lcl_sh), line_dash="dash", annotation_text=f"LCL -3σ ({lcl_sh:.2f})")
            fig_sh.add_hline(y=float(uwl_sh), line_dash="dot", annotation_text=f"UWL +2σ ({uwl_sh:.2f})")
            fig_sh.add_hline(y=float(lwl_sh), line_dash="dot", annotation_text=f"LWL -2σ ({lwl_sh:.2f})")

            fig_sh.update_layout(
                title="Carta de Control Shewhart — ISO 17025",
                xaxis_title="N° de Muestra",
                yaxis_title="Valor Medido",
            )
            st.plotly_chart(fig_sh, width="stretch")

            k1, k2, k3 = st.columns(3)
            k1.metric("Línea Central (μ)", f"{float(media_sh):.2f}")
            k2.metric("UCL / LCL (±3σ)", f"{float(ucl_sh):.2f} / {float(lcl_sh):.2f}")
            k3.metric("Puntos Fuera de Control", str(len(fuera_control)))

            if fuera_control:
                pts_txt = ", ".join(f"#{p[0]} ({p[1]:.2f})" for p in fuera_control)
                st.error(f"🚨 Desviación detectada fuera de límites ±3σ en muestra(s): {pts_txt}")
            else:
                st.success("✅ Todas las muestras dentro de los límites de control (±3σ).")

            exportar_reportes(
                [
                    ["Media de Referencia (μ)", f"{float(media_sh):.2f}", "Línea Central", "OK"],
                    ["Límite Superior de Control (UCL)", f"{float(ucl_sh):.2f}", "+3σ", "ISO 17025"],
                    ["Límite Inferior de Control (LCL)", f"{float(lcl_sh):.2f}", "-3σ", "ISO 17025"],
                    ["Límite Superior de Advertencia (UWL)", f"{float(uwl_sh):.2f}", "+2σ", "Advertencia"],
                    ["Límite Inferior de Advertencia (LWL)", f"{float(lwl_sh):.2f}", "-2σ", "Advertencia"],
                    [
                        "Puntos Fuera de Control",
                        str(len(fuera_control)),
                        "0 puntos",
                        "Alerta" if fuera_control else "Conforme",
                    ],
                ],
                "CALIDAD",
            )
        else:
            st.warning("No se pudieron obtener los parámetros de control de generar_grafico_shewhart.")
