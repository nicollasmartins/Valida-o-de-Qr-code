"""Sobrepõe nome e data no PDF de participação fornecido pelo organizador.

O arquivo original é aberto como `PdfReader`; um overlay do ReportLab apaga as
linhas variáveis com retângulos brancos e desenha os valores da sessão. O
conteúdo é devolvido em memória para anexo de e-mail — nunca é gravado no git.
"""

import unicodedata
from datetime import date
from io import BytesIO
from pathlib import Path

from django.conf import settings
from pypdf import PdfReader, PdfWriter
from reportlab.lib.colors import white
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

# Medidas do template A4 paisagem (841.92 x 594.96 pt) lidas do PDF original.
_TEMPLATE_WIDTH = 841.92
_TEMPLATE_HEIGHT = 594.96
_NAME_BASELINE = 292.7
_NAME_FONT_SIZE = 28.0
_DATE_BASELINE = 204.2
_DATE_FONT_SIZE = 13.0
_DATE_CENTER_X = 440.0
_CITY_BASELINE = 138.2
_CITY_FONT_SIZE = 12.0

_MONTHS = (
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
)


def format_event_date(value: date) -> str:
    """Formata a data no padrão impresso no certificate ('5 de dezembro de 2026')."""
    return f"{value.day} de {_MONTHS[value.month - 1]} de {value.year}"


def _normalize_name(name: str) -> str:
    return " ".join(unicodedata.normalize("NFC", name).strip().split())


def _fit_font_size(name: str, font_size: float, max_width: float) -> float:
    while font_size > 16 and stringWidth(name, "Helvetica-Bold", font_size) > max_width:
        font_size -= 0.5
    return font_size


def render_certificate(
    name: str, event_date: date, template_path: str | Path | None = None
) -> bytes:
    """Gera o PDF personalizado e devolve os bytes para anexo de e-mail."""
    template = Path(template_path or settings.CERTIFICATE_TEMPLATE_PATH)
    reader = PdfReader(str(template))
    page = reader.pages[0]

    width = float(page.mediabox.width)
    height = float(page.mediabox.height)
    if abs(width - _TEMPLATE_WIDTH) > 1 or abs(height - _TEMPLATE_HEIGHT) > 1:
        raise ValueError(
            f"Template de certificado inesperado: {width:.0f}x{height:.0f} pt; "
            f"esperado {_TEMPLATE_WIDTH:.0f}x{_TEMPLATE_HEIGHT:.0f} pt."
        )

    person = _normalize_name(name)
    if not person:
        raise ValueError("Nome do participante está vazio.")

    formatted_date = format_event_date(event_date)
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(width, height))

    # Apaga somente as linhas variáveis; o restante do layout permanece intacto.
    pdf.setFillColor(white)
    pdf.rect(180, _NAME_BASELINE - 11, width - 360, 40, fill=1, stroke=0)
    pdf.rect(350, _DATE_BASELINE - 5, 185, 19, fill=1, stroke=0)
    pdf.rect(295, _CITY_BASELINE - 5, 255, 19, fill=1, stroke=0)

    font_size = _fit_font_size(person, _NAME_FONT_SIZE, width - 120)
    pdf.setFillColorRGB(0, 0, 0)
    pdf.setFont("Helvetica-Bold", font_size)
    pdf.drawCentredString(width / 2, _NAME_BASELINE, person)

    pdf.setFont("Helvetica", _DATE_FONT_SIZE)
    pdf.drawCentredString(_DATE_CENTER_X, _DATE_BASELINE, formatted_date)

    pdf.setFont("Helvetica", _CITY_FONT_SIZE)
    pdf.drawCentredString(width / 2, _CITY_BASELINE, f"Porto Alegre, {formatted_date}.")

    pdf.showPage()
    pdf.save()

    buffer.seek(0)
    overlay = PdfReader(buffer).pages[0]
    writer = PdfWriter()
    writer.append_pages_from_reader(reader)
    writer.pages[0].merge_page(overlay)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()
