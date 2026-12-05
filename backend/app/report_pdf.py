import os
import re
from base64 import b64decode
from functools import lru_cache
from html import escape
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, Image, KeepTogether, Paragraph, SimpleDocTemplate

METHODS = {"synthseg": "SynthSeg", "bet": "FSL BET", "synthstrip": "SynthStrip", "fast": "FSL FAST",
           "freesurfer": "FreeSurfer", "neurofm": "NeuroFM-S", "visual": "MRI Visual Scores"}
METRICS = {"brain_age_years": "Расчётный возраст мозга, лет", "brain_volume_ml": "Объём мозга, мл",
           "ventricle_volume_ml": "Объём желудочков, мл", "registration_space": "Пространство регистрации",
           "gca": "GCA", "mta_left": "MTA слева", "mta_right": "MTA справа",
           "erica_left": "ERICA слева", "erica_right": "ERICA справа",
           "volumes_mm3": "Объёмы, мм³", "volumes_icv_percent": "Доля внутричерепного объёма, %",
           "total intracranial": "Внутричерепной объём", "gray": "Серое вещество", "white": "Белое вещество",
           "csf": "Ликвор", "shape": "Размеры тома", "voxel_mm": "Размер вокселя, мм",
           "resolutions_mm": "Разрешение, мм", "reused": "Подготовленный том использован повторно"}


@lru_cache(maxsize=1)
def fonts():
    system = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    choices = [(system / "arial.ttf", system / "arialbd.ttf"),
               tuple(Path("/usr/share/fonts/truetype/dejavu") / name for name in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf")),
               (Path("/System/Library/Fonts/Supplemental/Arial.ttf"), Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"))]
    for regular, bold in choices:
        if regular.is_file() and bold.is_file():
            pdfmetrics.registerFont(TTFont("ReportBody", str(regular)))
            pdfmetrics.registerFont(TTFont("ReportHead", str(bold)))
            return
    raise RuntimeError("A Cyrillic TrueType font is required to export reports")


def metric_value(value):
    if isinstance(value, bool):
        return "Да" if value else "Нет"
    if isinstance(value, float):
        return f"{value:.2f}"
    if isinstance(value, list):
        return " × ".join(map(metric_value, value))
    return "—" if value is None else str(value)


def generate_pdf(report):
    fonts()
    styles = {
        "title": ParagraphStyle("Report title", fontName="ReportHead", fontSize=20, leading=25, spaceAfter=12),
        "heading": ParagraphStyle("Report heading", fontName="ReportHead", fontSize=12, leading=16, spaceBefore=12,
                                  spaceAfter=5, keepWithNext=True, textColor=colors.HexColor("#155e72")),
        "tool": ParagraphStyle("Tool heading", fontName="ReportHead", fontSize=11, leading=16,
                               spaceAfter=5, keepWithNext=True, textColor=colors.HexColor("#20243a")),
        "method": ParagraphStyle("MRI method", fontName="ReportHead", fontSize=10.5, leading=15,
                                 spaceBefore=7, spaceAfter=4, keepWithNext=True),
        "text": ParagraphStyle("Report body", fontName="ReportBody", fontSize=10.5, leading=15, spaceAfter=6),
        "muted": ParagraphStyle("Report meta", fontName="ReportBody", fontSize=9, leading=13, spaceAfter=6,
                                textColor=colors.HexColor("#536277")),
    }

    def paragraph(value, style="text"):
        safe = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value))
        return Paragraph(escape(safe).replace("\n", "<br/>"), styles[style])

    def date(value):
        return value[:10] + " " + value[11:16] + " UTC"

    def separated_heading(value, style):
        major = style == "heading"
        line = HRFlowable(width="100%", thickness=0.8 if major else 0.5,
                          color=colors.HexColor("#abb6c8" if major else "#cdd6e2"),
                          spaceBefore=13 if major else 10, spaceAfter=6)
        line.keepWithNext = True
        return line, paragraph(value, style)

    def figure(image):
        graphic = Image(BytesIO(b64decode(image["data"].split(",", 1)[1])))
        scale = min((pdf.width - 12) / graphic.imageWidth, 330 / graphic.imageHeight, 1)
        graphic.drawWidth = graphic.imageWidth * scale
        graphic.drawHeight = graphic.imageHeight * scale
        return KeepTogether([graphic, paragraph(image["caption"], "muted")])

    canvas = BytesIO()
    pdf = SimpleDocTemplate(canvas, pagesize=A4, rightMargin=46, leftMargin=46, topMargin=46, bottomMargin=46,
                            title=report["title"])
    story = [paragraph(report["title"], "title"),
             paragraph(("Опубликовано " if report["published_at"] else "Черновик от ")
                       + date(report["published_at"] or report["created_at"]), "muted")]
    if report["demo"]:
        story.append(paragraph("Демонстрационный отчёт", "muted"))
    if document := report.get("document"):
        if document["introduction"]:
            story.extend((paragraph("Введение", "heading"), paragraph(document["introduction"])))
        for section in document["sections"]:
            story.extend(separated_heading(section["title"], "heading"))
            story.append(paragraph(date(section["created_at"]), "muted"))
            if section["kind"] == "mri":
                interpretations = section.get("result_interpretations") or {}
                story.extend(figure(image) for image in section["images"] if not image.get("result_id"))
                for result in section["mri_results"]:
                    story.extend(separated_heading(METHODS.get(result["method"], result["method"]), "tool"))
                    story.append(paragraph(date(result["created_at"]), "muted"))
                    for key, value in result["metrics"].items():
                        if key in {"demo", "demo_source"}:
                            continue
                        label = METRICS.get(key, key)
                        if isinstance(value, dict):
                            story.append(paragraph(label, "method"))
                            story.extend(paragraph(f"{METRICS.get(name, name)} — {metric_value(amount)}")
                                         for name, amount in value.items())
                        else:
                            story.append(paragraph(f"{label} — {metric_value(value)}"))
                    if result["files"]:
                        story.append(paragraph("Файлы обработки · " + ", ".join(result["files"]), "muted"))
                    story.extend(figure(image) for image in section["images"] if image.get("result_id") == result["id"])
                    if interpretation := interpretations.get(result["id"]):
                        story.extend((paragraph("Интерпретация результата", "method"), paragraph(interpretation)))
            else:
                metrics = section["test_result"]["metrics"]
                story.append(paragraph(f"Точность — {metrics['accuracy']:.2%}. Верно — {metrics['correct']} из {metrics['trials']}. "
                                       f"Ошибки — {metrics['errors']}. Пропуски — {metrics['omissions']}."))
                for key, label in (("mean_reaction_ms", "Среднее время реакции"), ("median_reaction_ms", "Медианное время реакции")):
                    if (reaction := metrics.get(key)) is not None:
                        story.append(paragraph(f"{label} — {reaction:.2f} мс."))
                if memory := metrics.get("memory"):
                    story.append(paragraph(f"Распознано совпадений — {memory['hits']} из {memory['targets']}. "
                                           f"Ложные совпадения — {memory['false_alarms']} из {memory['foils']}. "
                                           f"Верно распознано различий — {memory['correct_rejections']} из {memory['foils']}."))
                if switching := metrics.get("switching"):
                    for key, label in (("repeat", "Повтор правила"), ("switch", "Смена правила")):
                        group = switching[key]
                        timing = "" if group["median_ms"] is None else f" Медиана — {group['median_ms']:.2f} мс."
                        story.append(paragraph(f"{label}: верно {group['correct']} из {group['total']}.{timing}"))
                    if switching["cost_ms"] is not None:
                        story.append(paragraph(f"Разница медиан (смена − повтор) — {switching['cost_ms']:.2f} мс."))
            if interpretation := section.get("interpretation"):
                label = ("Общая интерпретация исследования" if section["kind"] == "mri" and section["mri_results"]
                         else "Интерпретация результатов")
                story.extend((paragraph(label, "heading"), paragraph(interpretation)))
        if document["conclusion"]:
            story.extend(separated_heading("Заключение", "heading"))
            story.append(paragraph(document["conclusion"]))
    else:
        story.append(paragraph(report["content"]))
    if author := report.get("author"):
        story.extend(separated_heading("Психолог", "heading"))
        story.append(paragraph(author["full_name"]))
        if author["specialization"]:
            story.append(paragraph("Специализация — " + author["specialization"]))
        if author["organizations"]:
            story.append(paragraph("Организации — " + ", ".join(author["organizations"])))
    pdf.build(story)
    return canvas.getvalue()
