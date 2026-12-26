import csv
import io
import re
from functools import lru_cache
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, HTTPException, Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from auth import current_user
from clash import detect, load
from database import get_db
from models import Timetable
from settings import WEEK, cfg_from_data, pretty

router = APIRouter(prefix="/api/history", dependencies=[Depends(current_user)])


def name_of(row):
    """The stored name of a version, for example 'Clash resolved timetable #3 (from #1) - Computer Science - Fall 2026'."""
    d = row.data
    parts = [f"{d.get('origin', 'Generated')} timetable #{row.id}" + (f" (from #{d['parent_id']})" if d.get("parent_id") else "")]
    parts += [", ".join(x["name"] for x in d.get("departments", []))]
    if (d.get("settings") or {}).get("term"):
        parts.append(d["settings"]["term"])
    return " - ".join(p for p in parts if p)


@router.get("")
def history(db: Session = Depends(get_db)):
    out = []
    for row in db.scalars(select(Timetable).order_by(Timetable.id.desc())):
        d = row.data
        out.append({"id": row.id, "name": name_of(row), "type": d.get("origin", "Generated"), "parent_id": d.get("parent_id"),
                    "departments": [x["name"] for x in d.get("departments", [])], "term": (d.get("settings") or {}).get("term", ""),
                    "created_at": row.created_at, "classes": sum(len(x["entries"]) for x in d.get("departments", [])),
                    "clashes": len(detect(load(db, [row.id])[0])[0])})
    return {"versions": out}


def sheet_title(text, used):
    title = re.sub(r"[\[\]\*\?/\\:]", "", text)[:28] or "Sheet"
    while title in used:
        title = title[:25] + f" {len(used)}"
    used.add(title)
    return title


@router.delete("/{timetable_id}")
def delete_one(timetable_id: int, db: Session = Depends(get_db)):
    row = db.get(Timetable, timetable_id)
    if not row:
        raise HTTPException(404, "Timetable not found.")
    db.delete(row)
    db.commit()
    return {"ok": True}


@router.delete("")
def delete_all(db: Session = Depends(get_db)):
    db.execute(delete(Timetable))
    db.commit()
    return {"ok": True}


def entry_text(e):
    """One class as written in a timetable cell."""
    return f"{e['semester']} - {e['subject']} - {e['teacher']}" + (f" - {e['room']}" if e["room"] else "") + f"\n{pretty(e['start'])} to {pretty(e['end'])}"


ALL_CLASSES = ["Department", "Day", "Start", "End", "Semester", "Subject", "Teacher", "Room"]


def all_classes(data):
    """Every class of the timetable as flat rows, the same for the Excel list, the CSV file and the PDF list."""
    return [[dep["name"], WEEK[e["day"]], pretty(e["start"]), pretty(e["end"]), e["semester"], e["subject"], e["teacher"], e["room"]]
            for dep in data["departments"] for e in sorted(dep["entries"], key=lambda x: (x["day"], x["start"]))]


def build_xlsx(data, cfg, name):
    edge, head = Side(style="thin", color="B7C7CF"), PatternFill("solid", fgColor="14495A")
    wb, used = Workbook(), set()
    wb.remove(wb.active)
    for dep in data["departments"]:
        ws = wb.create_sheet(sheet_title(dep["name"], used))
        ws["A1"] = f"{name}"
        ws["A1"].font = Font(name="Arial", bold=True, size=13, color="14495A")
        ws.append([])
        ws.append(["Time"] + [WEEK[d] for d in cfg.days])
        for c in ws[3]:
            c.font, c.fill, c.alignment = Font(name="Arial", bold=True, color="FFFFFF"), head, Alignment(horizontal="center", vertical="center")
        for start in sorted({e["start"] for e in dep["entries"]}):
            cells, lines = [], 1
            for day in cfg.days:
                blocks = [entry_text(e) for e in dep["entries"] if e["day"] == day and e["start"] == start]
                cells.append("\n\n".join(blocks))
                lines = max(lines, sum(b.count("\n") + 1 for b in blocks) + max(len(blocks) - 1, 0))
            ws.append([pretty(start)] + cells)
            ws.row_dimensions[ws.max_row].height = min(400, 15 * lines + 8)
        for r in ws.iter_rows(min_row=3):
            for c in r:
                c.border = Border(left=edge, right=edge, top=edge, bottom=edge)
                if c.row > 3:
                    c.font, c.alignment = Font(name="Arial"), Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions["A"].width = 10
        for i in range(len(cfg.days)):
            ws.column_dimensions[chr(66 + i)].width = 36
        ws.freeze_panes = "B4"
    flat = wb.create_sheet(sheet_title("All classes", used))
    flat.append(ALL_CLASSES)
    for c in flat[1]:
        c.font, c.fill = Font(name="Arial", bold=True, color="FFFFFF"), head
    for line in all_classes(data):
        flat.append(line)
    for col, w in zip("ABCDEFGH", (24, 12, 10, 10, 22, 40, 26, 14)):
        flat.column_dimensions[col].width = w
    flat.freeze_panes = "A2"
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def build_csv(data):
    """A CSV file holds one table, so it is the list of all classes (every department). UTF-8 with a byte-order mark so Excel reads it right."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(ALL_CLASSES)
    # a value that starts with = + - @ would run as a formula when the file is opened in Excel
    writer.writerows([("'" + v if v[:1] in ("=", "+", "-", "@") else v) for v in line] for line in all_classes(data))
    return b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8")


@lru_cache(maxsize=1)
def pdf_fonts():
    """A font with more than Western letters when the computer has one (Arial, DejaVu, Liberation); the built-in Helvetica otherwise."""
    for regular, bold in (("arial.ttf", "arialbd.ttf"), ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"), ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf")):
        try:
            pdfmetrics.registerFont(TTFont("Timetable", regular))
            pdfmetrics.registerFont(TTFont("Timetable-Bold", bold))
            return "Timetable", "Timetable-Bold"
        except Exception:
            continue
    return "Helvetica", "Helvetica-Bold"


def build_pdf(data, cfg, name):
    font, bold = pdf_fonts()
    small = ParagraphStyle("small", fontName=font, fontSize=7.5, leading=9.5)
    head = ParagraphStyle("head", parent=small, fontName=bold, textColor=colors.white)
    title = ParagraphStyle("title", fontName=bold, fontSize=13, leading=16, textColor=colors.HexColor("#14495A"), spaceAfter=6)
    para = lambda text, style=small: Paragraph(escape(str(text)).replace("\n", "<br/>"), style)
    look = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#14495A")), ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B7C7CF")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
    width = landscape(A4)[0] - 60
    story = []
    for dep in data["departments"]:
        story.append(para(f"{name}", title))
        story.append(para(f"Department: {dep['name']}"))
        story.append(Spacer(1, 6))
        day_width = (width - 55) / max(len(cfg.days), 1)
        rows = [[para("Time", head)] + [para(WEEK[d], head) for d in cfg.days]]
        for start in sorted({e["start"] for e in dep["entries"]}):
            cells = []
            for day in cfg.days:
                cells.append(para("\n\n".join(entry_text(e) for e in dep["entries"] if e["day"] == day and e["start"] == start)))
            rows.append([para(pretty(start))] + cells)
        story += [Table(rows, colWidths=[55] + [day_width] * len(cfg.days), repeatRows=1, style=look), PageBreak()]
    story.append(para(f"{name}: all classes", title))
    widths = [90, 50, 48, 48, 90, 190, 130, 60]
    scale = width / sum(widths)
    rows = [[para(h, head) for h in ALL_CLASSES]] + [[para(v) for v in line] for line in all_classes(data)]
    story.append(Table(rows, colWidths=[w * scale for w in widths], repeatRows=1, style=look))
    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=landscape(A4), leftMargin=30, rightMargin=30, topMargin=30, bottomMargin=30, title=name).build(story)
    return buffer.getvalue()


FORMATS = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
    "pdf": "application/pdf",
}


@router.get("/{timetable_id}/download")
def download(timetable_id: int, format: str = "xlsx", db: Session = Depends(get_db)):
    """Downloads one saved timetable as Excel (.xlsx), CSV (.csv) or PDF (.pdf)."""
    kind = format.lower().strip(".")
    if kind not in FORMATS:
        raise HTTPException(400, "Choose Excel (xlsx), CSV (csv) or PDF (pdf).")
    row = db.get(Timetable, timetable_id)
    if not row:
        raise HTTPException(404, "Timetable not found.")
    cfg, name = cfg_from_data(row.data), name_of(row)
    content = {"xlsx": lambda: build_xlsx(row.data, cfg, name), "csv": lambda: build_csv(row.data), "pdf": lambda: build_pdf(row.data, cfg, name)}[kind]()
    filename = re.sub(r"_+", "_", re.sub(r"[^A-Za-z0-9\-\(\)#]+", "_", name)).strip("_") or f"timetable_{timetable_id}"
    return Response(content, media_type=FORMATS[kind], headers={"Content-Disposition": f'attachment; filename="{filename}.{kind}"'})
