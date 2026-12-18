import os
from datetime import datetime
from typing import Any, Dict, List, Optional

from fpdf import FPDF


def _sanear_texto(texto: Any) -> str:
    """Convierte a texto compatible con fuentes estándar Latin-1 de FPDF sin romper caracteres comunes."""
    if texto is None:
        return ""
    s = str(texto)
    reemplazos = {
        "—": "-",
        "–": "-",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "•": "*",
        "…": "...",
        "≥": ">=",
        "≤": "<=",
        "±": "+/-",
        "°": " deg ",
        "μ": "u",
        "σ": "s",
        "²": "2",
        "³": "3",
        "₁": "1",
        "₂": "2",
    }
    for orig, dest in reemplazos.items():
        s = s.replace(orig, dest)
    return s.encode("latin-1", errors="replace").decode("latin-1")


class _ProtocoloPDF(FPDF):
    def __init__(self, titulo_modulo: str, ctx: Dict[str, str], logo_path: Optional[str] = None):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.titulo_modulo = _sanear_texto(titulo_modulo)
        self.ctx = {k: _sanear_texto(v) for k, v in (ctx or {}).items()}
        self.logo_path = logo_path
        self.set_auto_page_break(auto=True, margin=16)

    def header(self) -> None:
        if self.logo_path and os.path.exists(self.logo_path):
            try:
                self.image(self.logo_path, x=12, y=10, w=18)
            except Exception:
                pass

        self.set_xy(34 if (self.logo_path and os.path.exists(self.logo_path)) else 12, 10)
        self.set_font("Helvetica", "B", 13)
        self.set_text_color(30, 58, 138)
        self.cell(0, 6, "IPCL MENFA - LABORATORIO PETROLERO", ln=True)

        self.set_x(34 if (self.logo_path and os.path.exists(self.logo_path)) else 12)
        self.set_font("Helvetica", "", 10)
        self.set_text_color(51, 65, 85)
        self.cell(0, 5, f"Protocolo Analitico | Modulo: {self.titulo_modulo}", ln=True)

        self.ln(4)
        self.set_draw_color(59, 130, 246)
        self.set_line_width(0.6)
        self.line(12, self.get_y(), 198, self.get_y())
        self.ln(5)

    def footer(self) -> None:
        self.set_y(-13)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 116, 139)
        fecha_str = self.ctx.get("fecha_hora") or datetime.now().strftime("%Y-%m-%d %H:%M")
        self.cell(
            0,
            8,
            _sanear_texto(f"Generado: {fecha_str}   |   Pagina {self.page_no()}/{{nb}}"),
            align="C",
        )


def generar_pdf_protocolo_analitico(
    modulo_nombre: str,
    filas: List[List[Any]],
    ctx: Optional[Dict[str, str]] = None,
    alumno: Optional[Dict[str, str]] = None,
) -> bytes:
    """
    Genera un protocolo analítico en formato PDF y lo retorna como bytes.
    Compatible con la llamada invocar_flexible(generar_pdf_protocolo_analitico, modulo_nombre, filas, ctx).
    """
    contexto = dict(ctx) if isinstance(ctx, dict) else {}
    if not contexto.get("fecha_hora"):
        contexto["fecha_hora"] = datetime.now().strftime("%Y-%m-%d %H:%M")

    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    logo_candidate = os.path.join(base_dir, "logo_menfa.png")

    pdf = _ProtocoloPDF(
        titulo_modulo=modulo_nombre,
        ctx=contexto,
        logo_path=logo_candidate if os.path.exists(logo_candidate) else None,
    )
    pdf.alias_nb_pages()
    pdf.add_page()

    # --- BLOQUE 1: CONTEXTO OPERATIVO ---
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_fill_color(241, 245, 249)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 7, "1. CONTEXTO OPERATIVO Y TRAZABILIDAD", ln=True, fill=True)
    pdf.ln(2)

    campos_ctx = [
        ("Fecha y Hora", contexto.get("fecha_hora", "")),
        ("Operadora / Cliente", contexto.get("operadora", "")),
        ("Yacimiento / Area", contexto.get("yacimiento", "")),
        ("Instalacion", contexto.get("instalacion", "")),
        ("Responsable / Legajo", contexto.get("responsable", "")),
        ("Turno", contexto.get("turno", "")),
    ]
    if isinstance(alumno, dict):
        if alumno.get("nombre"):
            campos_ctx.append(("Participante / Alumno", alumno["nombre"]))
        if alumno.get("legajo"):
            campos_ctx.append(("DNI / Legajo Alumno", alumno["legajo"]))

    pdf.set_font("Helvetica", "", 9.5)
    for etiqueta, valor in campos_ctx:
        if str(valor).strip():
            pdf.set_font("Helvetica", "B", 9.5)
            pdf.cell(48, 5.5, _sanear_texto(f"{etiqueta}:"), border=0)
            pdf.set_font("Helvetica", "", 9.5)
            pdf.multi_cell(0, 5.5, _sanear_texto(valor))

    pdf.ln(4)

    # --- BLOQUE 2: RESULTADOS ANALÍTICOS ---
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_fill_color(241, 245, 249)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 7, "2. RESULTADOS Y DICTAMEN TECNICO", ln=True, fill=True)
    pdf.ln(2)

    headers = ["Parametro / Indicador", "Valor", "Referencia / Limite", "Dictamen / Estado"]
    col_widths = [58, 34, 48, 46]  # Suma: 186 mm (margen izq 12 + der 12 = 210 mm)

    pdf.set_font("Helvetica", "B", 9)
    pdf.set_fill_color(30, 58, 138)
    pdf.set_text_color(255, 255, 255)
    for h, w in zip(headers, col_widths):
        pdf.cell(w, 7, _sanear_texto(h), border=1, align="C", fill=True)
    pdf.ln()

    pdf.set_font("Helvetica", "", 8.8)
    pdf.set_text_color(15, 23, 42)

    if not filas:
        pdf.cell(sum(col_widths), 7, "Sin registros analiticos cargados.", border=1, align="C")
        pdf.ln()
    else:
        for idx, fila in enumerate(filas):
            celdas = [
                _sanear_texto(fila[0] if len(fila) > 0 else ""),
                _sanear_texto(fila[1] if len(fila) > 1 else ""),
                _sanear_texto(fila[2] if len(fila) > 2 else ""),
                _sanear_texto(fila[3] if len(fila) > 3 else ""),
            ]
            # Altura estimada según longitud del texto más largo
            lineas_max = max(
                1,
                max(
                    (len(celdas[i]) // max(1, int(col_widths[i] / 2.1))) + 1
                    for i in range(4)
                ),
            )
            alto_fila = max(6.5, lineas_max * 4.8)

            # Salto de página preventivo si no entra la fila completa
            if pdf.get_y() + alto_fila > pdf.page_break_trigger:
                pdf.add_page()
                pdf.set_font("Helvetica", "B", 9)
                pdf.set_fill_color(30, 58, 138)
                pdf.set_text_color(255, 255, 255)
                for h, w in zip(headers, col_widths):
                    pdf.cell(w, 7, _sanear_texto(h), border=1, align="C", fill=True)
                pdf.ln()
                pdf.set_font("Helvetica", "", 8.8)
                pdf.set_text_color(15, 23, 42)

            if idx % 2 == 1:
                pdf.set_fill_color(248, 250, 252)
                fill_row = True
            else:
                fill_row = False

            x_inicio = pdf.get_x()
            y_inicio = pdf.get_y()

            for i, (texto_celda, ancho) in enumerate(zip(celdas, col_widths)):
                pdf.set_xy(x_inicio + sum(col_widths[:i]), y_inicio)
                pdf.rect(x_inicio + sum(col_widths[:i]), y_inicio, ancho, alto_fila, style="F" if fill_row else "")
                pdf.multi_cell(ancho, 4.8, texto_celda, border=1, align="L" if i != 1 else "C")

            pdf.set_xy(x_inicio, y_inicio + alto_fila)

    pdf.ln(6)
    pdf.set_font("Helvetica", "I", 8.5)
    pdf.set_text_color(71, 85, 105)
    pdf.multi_cell(
        0,
        5,
        _sanear_texto(
            "Nota: Documento generado por el Simulador Interactivo de Laboratorio Petrolero (IPCL MENFA) "
            "con fines de capacitacion tecnica, analisis operativo y simulacion de protocolos."
        ),
    )

    salida = pdf.output(dest="S")
    if isinstance(salida, (bytes, bytearray)):
        return bytes(salida)
    if isinstance(salida, str):
        return salida.encode("latin-1", errors="replace")
    return b""
