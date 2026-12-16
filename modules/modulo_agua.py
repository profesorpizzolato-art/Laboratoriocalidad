import math


def calcular_sst(peso_filtro_seco_g, peso_filtro_final_g, volumen_muestra_ml):
    """
    Calcula Solidos Suspendidos Totales (SST) en mg/L segun Standard Methods 2540 D.

    Parametros:
        peso_filtro_seco_g (float): Masa inicial del filtro seco en gramos (g).
        peso_filtro_final_g (float): Masa final del filtro con residuo seco en gramos (g).
        volumen_muestra_ml (float): Volumen de muestra filtrada en mililitros (mL).

    Retorna:
        float: Concentracion de SST en mg/L redondeada a 2 decimales.
    """
    if volumen_muestra_ml is None or volumen_muestra_ml <= 0:
        return 0.0

    diferencia_masa_g = float(peso_filtro_final_g) - float(peso_filtro_seco_g)
    if diferencia_masa_g <= 0:
        return 0.0

    sst_mg_l = (diferencia_masa_g * 1_000_000.0) / float(volumen_muestra_ml)
    return round(sst_mg_l, 2)


def calcular_indice_langelier(ph, temp_c, tds_mg_l, ca_mg_l, alcalinidad_mg_l):
    """
    Estima el Indice de Saturacion de Langelier (LSI = pH - pHs) para evaluar
    tendencia incrustante o corrosiva en aguas de produccion, inyeccion o proceso.

    Parametros:
        ph (float): pH medido del agua.
        temp_c (float): Temperatura operativa en grados Celsius (°C).
        tds_mg_l (float): Solidos Disueltos Totales en mg/L (ppm).
        ca_mg_l (float): Concentracion de calcio (como CaCO3) en mg/L (ppm).
        alcalinidad_mg_l (float): Alcalinidad total (como CaCO3) en mg/L (ppm).

    Retorna:
        tuple[float, str]: (lsi_redondeado, tendencia)
    """
    tds = max(float(tds_mg_l), 1.0)
    ca = max(float(ca_mg_l), 1.0)
    alc = max(float(alcalinidad_mg_l), 1.0)
    kelvin = max(float(temp_c) + 273.15, 1.0)

    factor_a = (math.log10(tds) - 1.0) / 10.0
    factor_b = -13.12 * math.log10(kelvin) + 34.55
    factor_c = math.log10(ca) - 0.4
    factor_d = math.log10(alc)

    phs = (9.3 + factor_a + factor_b) - (factor_c + factor_d)
    lsi = float(ph) - phs

    if lsi > 0.2:
        tendencia = "Incrustante"
    elif lsi < -0.2:
        tendencia = "Corrosiva"
    else:
        tendencia = "Neutro / Equilibrado"

    return round(lsi, 2), tendencia
