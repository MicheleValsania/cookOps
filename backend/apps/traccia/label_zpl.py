"""
A recorded label print as ZPL II, the language of label printers (the Brother TD-2120N understands it in
ZPL emulation). The phone sends this text to the printer on the kitchen network (port 9100).

Same content as the web printout (frontend lib/labels.ts), always in French: labels are read in a French
kitchen and by French customers. Built from what was recorded (LabelPrintJob), so the printout matches the
register.

To check on the real printer (not verifiable without it): accents with ^CI28 (UTF-8) in Brother's ZPL
emulation, and the scalable font ^A0.
"""

from __future__ import annotations

from django.utils import timezone

from .kitchen_time import KITCHEN_TZ
from .models import LabelPrintJob, LabelPrinterSettings

DOTS_PER_MM = 8  # 203 dpi
MAX_PRINT_WIDTH_MM = 56  # TD-2120N: the head prints 56 mm, whatever the roll width
MARGIN = 2 * DOTS_PER_MM

MADE = {
    "FREEZE": "Congelé le {when}",
    "THAW": "Décongelé le {when}",
    "OPENING": "Ouvert le {when}",
    "VACUUM": "Conditionné le {when}",
}
MADE_DEFAULT = "Fabriqué le {when}"


def _field(value: str) -> str:
    """Field data with the ZPL control characters escaped (^FH: _ followed by two hex digits)."""
    text = " ".join(str(value or "").split())  # no line breaks inside a field
    return text.replace("_", "_5F").replace("^", "_5E").replace("~", "_7E")


def _day(value) -> str:
    return value.strftime("%d/%m/%Y") if value else ""


def _moment(value) -> str:
    return timezone.localtime(value, KITCHEN_TZ).strftime("%d/%m/%Y %H:%M") if value else ""


def label_lines(job: LabelPrintJob) -> list[tuple[str, int, int]]:
    """(text, font height in dots, max lines) of one label, top to bottom; empty lines are left out."""
    payload = job.payload or {}
    kind = job.template_type or "PREPARATION"
    takeaway = kind == "TAKEAWAY"
    lines: list[tuple[str, int, int]] = [(job.label_name or payload.get("label_name", ""), 30, 2)]
    if takeaway:
        allergens = str(payload.get("allergen_text") or "").strip()
        lines.append((f"Allergènes : {allergens.upper() if allergens else 'aucun déclaré'}", 22, 3))
    else:
        made = _moment(job.produced_at) if job.produced_at else _day(job.production_date)
        lines.append((MADE.get(kind, MADE_DEFAULT).format(when=made), 22, 1))
    use_by = _moment(job.dlc_at) if job.dlc_at else _day(job.dlc_date)
    lines.append(((f"À consommer avant {use_by}" if kind == "FREEZE" else f"DLC {use_by}"), 30, 1))
    storage = str(payload.get("storage_instructions") or "").strip()
    if storage:
        lines.append((storage, 20, 1))
    lot = job.lot_internal_code
    if lot and not takeaway:
        lines.append((f"Lot {lot}", 22, 1))
    origins = payload.get("origin_lot_codes") or []
    if origins and not takeaway:
        lines.append((f"Origine : {', '.join(origins)}", 18, 2))
    return [line for line in lines if line[0].strip()]


def label_zpl(job: LabelPrintJob, settings: LabelPrinterSettings | None = None, copies: int | None = None) -> str:
    """ZPL of ``copies`` identical labels (the recorded number by default), sized for the site's roll."""
    width_mm = settings.label_width_mm if settings else 60
    height_mm = settings.label_height_mm if settings else 40
    width = min(width_mm, MAX_PRINT_WIDTH_MM) * DOTS_PER_MM
    height = height_mm * DOTS_PER_MM
    block = width - 2 * MARGIN
    count = max(1, min(200, copies if copies is not None else job.copies))

    commands = ["^XA", "^CI28", f"^PW{width}", f"^LL{height}", "^LH0,0"]
    y = MARGIN
    for text, size, lines in _fit(label_lines(job), block, height - 2 * MARGIN):
        commands.append(f"^FO{MARGIN},{y}^A0N,{size},{size}^FB{block},{lines},4,L,0^FH^FD{_field(text)}^FS")
        y += (size + 4) * lines
    commands += [f"^PQ{count},0,1,Y", "^XZ"]
    return "\n".join(commands) + "\n"


# What a small roll keeps first: the name and the use-by date are never left out.
DROP_ORDER = ("Origine", "storage", "Lot", "made")


def _fit(lines: list[tuple[str, int, int]], block: int, room: int) -> list[tuple[str, int, int]]:
    """Lines with the number of text lines each takes; on a small roll the least useful lines go first."""
    fitted = [(text, size, _lines_needed(text, size, block, max_lines)) for text, size, max_lines in lines]

    def total(rows):
        return sum((size + 4) * count for _, size, count in rows)

    if total(fitted) > room and fitted[0][2] > 1:
        fitted[0] = (fitted[0][0], fitted[0][1], 1)  # the name on one line (cut by the printer)
    name, use_by = fitted[0], next(row for row in fitted if row[0].startswith(("DLC", "À consommer")))
    for kind in DROP_ORDER:
        if total(fitted) <= room:
            break
        for row in reversed(fitted):
            if row in (name, use_by):
                continue
            label = row[0]
            matches = (
                label.startswith(kind) if kind in ("Origine", "Lot")
                else not label.startswith(("Fabriqué", "Congelé", "Décongelé", "Ouvert", "Conditionné", "Allergènes", "Origine", "Lot"))
                if kind == "storage"
                else label.startswith(("Fabriqué", "Congelé", "Décongelé", "Ouvert", "Conditionné"))
            )
            if matches:
                fitted.remove(row)
                break
    return fitted


def _lines_needed(text: str, size: int, block: int, max_lines: int) -> int:
    """Rough number of lines a text takes in a block (the ^A0 font is about 0.55 x its height per letter)."""
    per_line = max(1, int(block / (size * 0.55)))
    return max(1, min(max_lines, -(-len(text) // per_line)))


def site_printer_settings(site) -> LabelPrinterSettings:
    settings, _ = LabelPrinterSettings.objects.get_or_create(site=site)
    return settings
