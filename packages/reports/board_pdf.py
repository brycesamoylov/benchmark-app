"""Reusable vector grouped-bar PDF renderer for one-page school board reports."""

import base64
import binascii
import re
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from PIL import Image
from reportlab.lib.colors import HexColor  # type: ignore[import-untyped]
from reportlab.lib.styles import ParagraphStyle  # type: ignore[import-untyped]
from reportlab.lib.utils import ImageReader  # type: ignore[import-untyped]
from reportlab.pdfgen.canvas import Canvas  # type: ignore[import-untyped]
from reportlab.platypus import Paragraph  # type: ignore[import-untyped]


def _paragraph(
    canvas: Canvas,
    text: str,
    top: float,
    size: float = 9,
    center: bool = False,
    left: float = 42,
    width: float = 528,
) -> float:
    style = ParagraphStyle(
        "report",
        fontName="Helvetica",
        fontSize=size,
        leading=size * 1.3,
        alignment=1 if center else 0,
        textColor=HexColor("#303039"),
    )
    paragraph = Paragraph(escape(text), style)
    _, wrapped_height = paragraph.wrap(width, 100)
    height = float(wrapped_height)
    paragraph.drawOn(canvas, left, top - height)
    return top - height


def grouped_bar_chart(
    canvas: Canvas, chart: dict[str, Any], metrics: list[dict[str, str]], top: float
) -> None:
    """Draw a grouped comparison with fixed 0-100 scale and explicit null markers."""
    _paragraph(canvas, chart["title"], top, size=11, center=True)
    count = len(chart["series"])
    legend_start = 306 - count * 30
    for index, series in enumerate(chart["series"]):
        x = legend_start + index * 60
        canvas.setFillColor(HexColor(series["color"]))
        canvas.rect(x, top - 34, 10, 7, stroke=0, fill=1)
        canvas.setFillColor(HexColor("#303039"))
        canvas.setFont("Helvetica", 8)
        canvas.drawString(x + 14, top - 34, str(series["year"]))
    baseline, plot_height = top - 186, 136
    canvas.setFont("Helvetica", 8)
    for tick in (0, 25, 50, 75, 100):
        y = baseline + tick / 100 * plot_height
        canvas.setStrokeColor(HexColor("#DDDDE2"))
        canvas.setLineWidth(0.5)
        canvas.line(83, y, 567, y)
        canvas.setFillColor(HexColor("#60606B"))
        canvas.drawRightString(75, y - 3, str(tick))
    canvas.saveState()
    canvas.translate(53, baseline + 50)
    canvas.rotate(90)
    canvas.drawString(0, 0, "0–100 scale")
    canvas.restoreState()
    group_width = 484 / 3
    bar_width = min(30, 120 / max(count, 1) - 4)
    for metric_index, metric in enumerate(metrics):
        center = 83 + group_width * (metric_index + 0.5)
        total_width = count * (bar_width + 4) - 4
        for index, series in enumerate(chart["series"]):
            bar_x = center - total_width / 2 + index * (bar_width + 4)
            value = series["values"][metric["key"]]
            canvas.setFillColor(HexColor(series["color"]))
            if value is not None:
                height = value / 100 * plot_height
                canvas.rect(bar_x, baseline, bar_width, height, stroke=0, fill=1)
                label = f"{value:g}"
            else:
                height, label = 0, "N/A"
            canvas.setFillColor(HexColor("#303039"))
            canvas.setFont("Helvetica-Bold", 7 if count > 3 else 8)
            canvas.drawCentredString(bar_x + bar_width / 2, baseline + height + 4, label)
        canvas.setFont("Helvetica", 9)
        canvas.drawCentredString(center, baseline - 16, metric["label"])


def style_board_report(report: dict[str, Any], year_colors: dict[int, str]) -> dict[str, Any]:
    """Apply appearance only, preserving every imported metric."""
    styled = deepcopy(report)
    if len(year_colors) > 6 or any(
        not re.fullmatch(r"#[0-9a-fA-F]{6}", color) for color in year_colors.values()
    ):
        raise ValueError("Choose up to six valid hex colors")
    for chart in styled["charts"]:
        for series in chart["series"]:
            series["color"] = year_colors.get(series["year"], series["color"])
    return styled


def board_logo(data_url: str | None) -> ImageReader | None:
    """Accept bounded PNG/JPEG image bytes only; never fetch external images."""
    if not data_url:
        return None
    try:
        prefix, encoded = data_url.split(",", 1)
        if (
            prefix not in ("data:image/png;base64", "data:image/jpeg;base64")
            or len(encoded) > 2_800_000
        ):
            raise ValueError
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > 2_000_000:
            raise ValueError
        with Image.open(BytesIO(raw)) as image:
            if image.format not in ("PNG", "JPEG") or image.width * image.height > 16_000_000:
                raise ValueError
            image.load()
            # Normalize to a bounded raster, stripping metadata from the export.
            image.thumbnail((1200, 600))
            normalized = BytesIO()
            image.convert("RGBA").save(normalized, format="PNG")
        normalized.seek(0)
        return ImageReader(normalized)
    except (ValueError, OSError, binascii.Error, Image.DecompressionBombError) as error:
        raise ValueError("Use a valid PNG or JPEG logo under 2 MB and 16 million pixels") from error


def render_board_pdf(report: dict[str, Any], logo: ImageReader | None = None) -> bytes:
    """Render the same formatted data as the web preview; no metric computation occurs here."""
    output = BytesIO()
    canvas = Canvas(output, pagesize=(612, 792), pageCompression=1)
    canvas.setTitle(f"{report['school']['name']} NWEA Board Report")
    canvas.setAuthor("CS Partners / Benchmark")
    canvas.setFillColor(HexColor("#753448"))
    canvas.setFont("Helvetica-Bold", 10)
    logo = logo or ImageReader(str(Path(__file__).parent / "assets" / "cs-partners.png"))
    canvas.drawImage(
        logo, 42, 720, width=150, height=60, preserveAspectRatio=True, anchor="nw", mask="auto"
    )
    title_bottom = _paragraph(canvas, report["school"]["name"], 715, size=18, center=True)
    _paragraph(
        canvas,
        f"Grades {report['grades']}" if report["grades"] else "Grade range unavailable",
        title_bottom - 9,
        size=10,
        center=True,
    )
    for index, chart in enumerate(report["charts"]):
        grouped_bar_chart(canvas, chart, report["metrics"], 657 - index * 225)
    canvas.setFillColor(HexColor("#753448"))
    canvas.setFont("Helvetica-Bold", 10)
    canvas.drawString(42, 218, "KEY")
    top = 209.0
    for metric in reversed(report["metrics"]):
        top = _paragraph(canvas, f"{metric['name']} - {metric['definition']}", top, size=8.5) - 5
    _paragraph(canvas, report["scale_note"], top - 2, size=8)
    _paragraph(canvas, "N/A = unavailable; omitted bars are not zero.", 121, size=8)
    if report["incomplete_summary"]:
        _paragraph(canvas, "Incomplete data: " + report["incomplete_summary"], 106, size=8)
    canvas.setFont("Helvetica-Oblique", 9)
    canvas.drawCentredString(306, 66, report["testing_note"])
    _paragraph(canvas, report["source_note"], 54, size=7.5, center=True)
    canvas.showPage()
    canvas.save()
    return output.getvalue()
