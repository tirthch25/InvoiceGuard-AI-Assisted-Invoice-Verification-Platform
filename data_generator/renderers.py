"""Multi-layout PDF invoice renderer (ReportLab) and scan image simulator (Pillow)."""

from __future__ import annotations

import io
import random
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas

from data_generator.catalog import BUYER_ADDRESS, BUYER_COMPANY

LAYOUTS: tuple[str, ...] = (
    "classic_grid",
    "modern_minimal",
    "compact_sidebar",
    "traditional_boxed",
)


@dataclass(frozen=True)
class RenderLine:
    item_code: str | None
    description: str
    quantity: Decimal
    unit_price: Decimal
    line_total: Decimal


@dataclass(frozen=True)
class RenderInvoice:
    vendor_name: str
    vendor_tax_id: str
    vendor_address: str
    vendor_email: str
    vendor_phone: str
    payment_terms: str
    invoice_number: str | None
    invoice_date: str | None
    due_date: str | None
    po_number: str | None
    currency: str
    subtotal: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    total_amount: Decimal | None
    lines: tuple[RenderLine, ...]
    layout: str
    omit_note: str | None = None


def _fmt_money(amount: Decimal | None, currency: str = "USD") -> str:
    if amount is None:
        return ""
    symbol = "$" if currency == "USD" else f"{currency} "
    return f"{symbol}{amount:,.2f}"


def _fmt_qty(qty: Decimal) -> str:
    if qty == qty.to_integral_value():
        return str(int(qty))
    return f"{qty:.2f}"


def _truncate(text: str, max_len: int = 44) -> str:
    return text if len(text) <= max_len else text[: max_len - 3] + "..."


def render_pdf(invoice: RenderInvoice, output_path: Path) -> None:
    """Render an invoice to a vector text PDF using one of 4 distinct layouts."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(output_path), pagesize=LETTER)
    width, height = LETTER

    if invoice.layout == "classic_grid":
        _draw_classic_grid(c, invoice, width, height)
    elif invoice.layout == "modern_minimal":
        _draw_modern_minimal(c, invoice, width, height)
    elif invoice.layout == "compact_sidebar":
        _draw_compact_sidebar(c, invoice, width, height)
    elif invoice.layout == "traditional_boxed":
        _draw_traditional_boxed(c, invoice, width, height)
    else:
        raise ValueError(f"Unknown layout: {invoice.layout}")

    c.showPage()
    c.save()


def _draw_classic_grid(c: canvas.Canvas, inv: RenderInvoice, w: float, h: float) -> None:
    navy = colors.HexColor("#1B365D")
    light = colors.HexColor("#F0F4F8")
    border = colors.HexColor("#CBD5E1")

    c.setFillColor(navy)
    c.rect(0, h - 92, w, 92, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 19)
    c.drawString(42, h - 46, inv.vendor_name)
    c.setFont("Helvetica", 9)
    c.drawString(42, h - 62, f"{inv.vendor_address} | Tax ID: {inv.vendor_tax_id}")
    c.drawString(42, h - 76, f"{inv.vendor_email} | {inv.vendor_phone}")
    c.setFont("Helvetica-Bold", 24)
    c.drawRightString(w - 42, h - 54, "INVOICE")

    # Metadata box
    y = h - 118
    c.setFillColor(light)
    c.setStrokeColor(border)
    c.rect(42, y - 66, 250, 66, fill=1, stroke=1)
    c.rect(310, y - 66, w - 352, 66, fill=1, stroke=1)

    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 9)
    c.drawString(52, y - 18, "BILL TO")
    c.setFont("Helvetica", 9)
    c.drawString(52, y - 33, BUYER_COMPANY)
    c.drawString(52, y - 47, BUYER_ADDRESS[:40])
    c.drawString(52, y - 59, BUYER_ADDRESS[40:].strip(" ,"))

    meta = [
        ("Invoice #:", inv.invoice_number or ""),
        ("Invoice Date:", inv.invoice_date or ""),
        ("Due Date:", inv.due_date or ""),
        ("PO Number:", inv.po_number or "N/A"),
    ]
    my = y - 18
    for label, val in meta:
        c.setFont("Helvetica-Bold", 9)
        c.drawString(322, my, label)
        c.setFont("Helvetica", 9)
        c.drawRightString(w - 52, my, val)
        my -= 14

    # Table
    ty = y - 102
    cols = [42, 112, 336, 396, 480, w - 42]
    c.setFillColor(navy)
    c.rect(42, ty - 22, w - 84, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 9)
    c.drawString(cols[0] + 6, ty - 15, "Item Code")
    c.drawString(cols[1] + 6, ty - 15, "Description")
    c.drawRightString(cols[3] - 6, ty - 15, "Qty")
    c.drawRightString(cols[4] - 6, ty - 15, "Unit Price")
    c.drawRightString(cols[5] - 6, ty - 15, "Line Total")

    ry = ty - 22
    c.setFont("Helvetica", 9)
    for idx, line in enumerate(inv.lines):
        row_h = 24
        ry -= row_h
        if idx % 2 == 1:
            c.setFillColor(light)
            c.rect(42, ry, w - 84, row_h, fill=1, stroke=0)
        c.setStrokeColor(border)
        c.rect(42, ry, w - 84, row_h, fill=0, stroke=1)
        c.setFillColor(colors.black)
        c.drawString(cols[0] + 6, ry + 8, line.item_code or "-")
        c.drawString(cols[1] + 6, ry + 8, _truncate(line.description, 42))
        c.drawRightString(cols[3] - 6, ry + 8, _fmt_qty(line.quantity))
        c.drawRightString(cols[4] - 6, ry + 8, _fmt_money(line.unit_price, inv.currency))
        c.drawRightString(cols[5] - 6, ry + 8, _fmt_money(line.line_total, inv.currency))

    # Totals
    sy = ry - 26
    c.setFont("Helvetica", 10)
    c.drawRightString(475, sy, "Subtotal:")
    c.drawRightString(w - 48, sy, _fmt_money(inv.subtotal, inv.currency))
    sy -= 18
    c.drawRightString(475, sy, f"Tax ({(inv.tax_rate * 100):.1f}%):")
    c.drawRightString(w - 48, sy, _fmt_money(inv.tax_amount, inv.currency))
    sy -= 24
    c.setFillColor(navy)
    c.rect(365, sy - 6, w - 407, 24, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(376, sy + 2, "TOTAL DUE")
    c.drawRightString(w - 48, sy + 2, _fmt_money(inv.total_amount, inv.currency))

    c.setFillColor(colors.HexColor("#475569"))
    c.setFont("Helvetica", 8)
    c.drawString(42, 54, f"Payment Terms: {inv.payment_terms}. Please reference invoice number on remittance.")
    if inv.omit_note:
        c.drawString(42, 42, inv.omit_note)


def _draw_modern_minimal(c: canvas.Canvas, inv: RenderInvoice, w: float, h: float) -> None:
    accent = colors.HexColor("#0F766E")
    muted = colors.HexColor("#64748B")
    rule = colors.HexColor("#E2E8F0")

    c.setFillColor(accent)
    c.rect(42, h - 42, 36, 6, fill=1, stroke=0)
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(42, h - 68, inv.vendor_name)
    c.setFillColor(muted)
    c.setFont("Helvetica", 8.5)
    c.drawString(42, h - 83, f"{inv.vendor_address}")
    c.drawString(42, h - 95, f"Tax ID {inv.vendor_tax_id}  ·  {inv.vendor_email}")

    c.setFillColor(accent)
    c.setFont("Helvetica-Bold", 26)
    c.drawRightString(w - 42, h - 70, "Invoice")
    c.setFillColor(colors.black)
    c.setFont("Helvetica", 9.5)
    c.drawRightString(w - 42, h - 88, f"No. {inv.invoice_number or ''}")
    c.drawRightString(w - 42, h - 102, f"Issued: {inv.invoice_date or ''}")

    c.setStrokeColor(rule)
    c.line(42, h - 122, w - 42, h - 122)

    y = h - 146
    c.setFillColor(muted)
    c.setFont("Helvetica-Bold", 8)
    c.drawString(42, y, "BILLED TO")
    c.drawString(320, y, "ORDER REFERENCE")
    c.setFillColor(colors.black)
    c.setFont("Helvetica", 9.5)
    c.drawString(42, y - 16, BUYER_COMPANY)
    c.drawString(42, y - 30, BUYER_ADDRESS[:44])
    c.drawString(320, y - 16, f"PO: {inv.po_number or ''}")
    c.drawString(320, y - 30, f"Terms: {inv.payment_terms}  |  Due: {inv.due_date or ''}")

    ty = y - 68
    c.setFillColor(accent)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(42, ty, "SKU")
    c.drawString(114, ty, "ITEM DESCRIPTION")
    c.drawRightString(395, ty, "QTY")
    c.drawRightString(475, ty, "RATE")
    c.drawRightString(w - 42, ty, "AMOUNT")
    c.setStrokeColor(accent)
    c.setLineWidth(1.2)
    c.line(42, ty - 7, w - 42, ty - 7)
    c.setLineWidth(0.6)

    ry = ty - 26
    c.setFont("Helvetica", 9.5)
    for line in inv.lines:
        c.setFillColor(colors.black)
        c.drawString(42, ry, line.item_code or "—")
        c.drawString(114, ry, _truncate(line.description, 44))
        c.drawRightString(395, ry, _fmt_qty(line.quantity))
        c.drawRightString(475, ry, _fmt_money(line.unit_price, inv.currency))
        c.drawRightString(w - 42, ry, _fmt_money(line.line_total, inv.currency))
        c.setStrokeColor(rule)
        c.line(42, ry - 9, w - 42, ry - 9)
        ry -= 26

    # Totals summary
    sy = ry - 18
    c.setFillColor(muted)
    c.setFont("Helvetica", 9.5)
    c.drawRightString(475, sy, "Subtotal")
    c.setFillColor(colors.black)
    c.drawRightString(w - 42, sy, _fmt_money(inv.subtotal, inv.currency))
    sy -= 18
    c.setFillColor(muted)
    c.drawRightString(475, sy, f"Sales Tax ({(inv.tax_rate * 100):.1f}%)")
    c.setFillColor(colors.black)
    c.drawRightString(w - 42, sy, _fmt_money(inv.tax_amount, inv.currency))
    sy -= 24
    c.setStrokeColor(accent)
    c.setLineWidth(1.2)
    c.line(350, sy + 14, w - 42, sy + 14)
    c.setFillColor(accent)
    c.setFont("Helvetica-Bold", 12)
    c.drawString(350, sy - 2, "Amount Due")
    c.drawRightString(w - 42, sy - 2, _fmt_money(inv.total_amount, inv.currency))

    c.setFillColor(muted)
    c.setFont("Helvetica", 8)
    c.drawString(42, 48, f"Thank you for your business — {inv.vendor_name} ({inv.vendor_phone})")


def _draw_compact_sidebar(c: canvas.Canvas, inv: RenderInvoice, w: float, h: float) -> None:
    sidebar_w = 172
    slate = colors.HexColor("#1E293B")
    amber = colors.HexColor("#D97706")
    tint = colors.HexColor("#F8FAFC")

    c.setFillColor(slate)
    c.rect(0, 0, sidebar_w, h, fill=1, stroke=0)
    c.setFillColor(amber)
    c.rect(sidebar_w, 0, 4, h, fill=1, stroke=0)

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 13)
    words = inv.vendor_name.split()
    c.drawString(18, h - 50, " ".join(words[:2]))
    if len(words) > 2:
        c.drawString(18, h - 66, " ".join(words[2:]))
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.setFont("Helvetica", 8)
    c.drawString(18, h - 92, f"Tax ID: {inv.vendor_tax_id}")
    c.drawString(18, h - 106, inv.vendor_address[:28])
    c.drawString(18, h - 118, inv.vendor_address[28:].strip(" ,"))
    c.drawString(18, h - 134, inv.vendor_email[:30])
    c.drawString(18, h - 146, inv.vendor_phone)

    sy = h - 205
    sidebar_meta = [
        ("INVOICE NO.", inv.invoice_number or ""),
        ("INVOICE DATE", inv.invoice_date or ""),
        ("DUE DATE", inv.due_date or ""),
        ("PURCHASE ORDER", inv.po_number or ""),
        ("TERMS", inv.payment_terms),
    ]
    for label, val in sidebar_meta:
        c.setFillColor(amber)
        c.setFont("Helvetica-Bold", 7.5)
        c.drawString(18, sy, label)
        c.setFillColor(colors.white)
        c.setFont("Helvetica", 9.5)
        c.drawString(18, sy - 13, val)
        sy -= 42

    c.setFillColor(amber)
    c.setFont("Helvetica-Bold", 7.5)
    c.drawString(18, sy - 8, "BILL TO")
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.setFont("Helvetica", 8)
    c.drawString(18, sy - 22, BUYER_COMPANY[:28])
    c.drawString(18, sy - 34, BUYER_COMPANY[28:].strip())
    c.drawString(18, sy - 46, BUYER_ADDRESS[:28])

    # Main content area
    x0 = sidebar_w + 26
    x1 = w - 32
    c.setFillColor(slate)
    c.setFont("Helvetica-Bold", 22)
    c.drawString(x0, h - 58, "TAX INVOICE")
    c.setFillColor(tint)
    c.rect(x0, h - 108, x1 - x0, 34, fill=1, stroke=0)
    c.setFillColor(slate)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(x0 + 10, h - 94, "Total Amount Due:")
    c.setFont("Helvetica-Bold", 14)
    c.drawRightString(x1 - 10, h - 95, _fmt_money(inv.total_amount, inv.currency))

    ty = h - 140
    c.setFillColor(colors.HexColor("#334155"))
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(x0, ty, "CODE")
    c.drawString(x0 + 58, ty, "DESCRIPTION")
    c.drawRightString(x1 - 122, ty, "QTY")
    c.drawRightString(x1 - 62, ty, "PRICE")
    c.drawRightString(x1, ty, "TOTAL")
    c.setStrokeColor(slate)
    c.line(x0, ty - 6, x1, ty - 6)

    ry = ty - 26
    c.setFont("Helvetica", 8.5)
    for line in inv.lines:
        c.setFillColor(colors.black)
        c.drawString(x0, ry, line.item_code or "-")
        c.drawString(x0 + 58, ry, _truncate(line.description, 32))
        c.drawRightString(x1 - 122, ry, _fmt_qty(line.quantity))
        c.drawRightString(x1 - 62, ry, _fmt_money(line.unit_price, inv.currency))
        c.drawRightString(x1, ry, _fmt_money(line.line_total, inv.currency))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.line(x0, ry - 9, x1, ry - 9)
        ry -= 26

    # Totals
    ty2 = ry - 20
    c.setFont("Helvetica", 9.5)
    c.drawRightString(x1 - 80, ty2, "Subtotal:")
    c.drawRightString(x1, ty2, _fmt_money(inv.subtotal, inv.currency))
    ty2 -= 18
    c.drawRightString(x1 - 80, ty2, f"Tax ({(inv.tax_rate * 100):.1f}%):")
    c.drawRightString(x1, ty2, _fmt_money(inv.tax_amount, inv.currency))
    ty2 -= 22
    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(x1 - 80, ty2, "Grand Total:")
    c.drawRightString(x1, ty2, _fmt_money(inv.total_amount, inv.currency))


def _draw_traditional_boxed(c: canvas.Canvas, inv: RenderInvoice, w: float, h: float) -> None:
    ink = colors.HexColor("#111827")
    c.setStrokeColor(ink)
    c.setLineWidth(1.5)
    c.rect(34, 34, w - 68, h - 68, fill=0, stroke=1)
    c.setLineWidth(0.6)

    c.setFont("Times-Bold", 17)
    c.drawCentredString(w / 2, h - 64, inv.vendor_name.upper())
    c.setFont("Times-Roman", 9)
    c.drawCentredString(w / 2, h - 79, f"{inv.vendor_address}  |  Tel: {inv.vendor_phone}")
    c.drawCentredString(w / 2, h - 92, f"Email: {inv.vendor_email}  |  Federal Tax ID: {inv.vendor_tax_id}")

    c.line(48, h - 104, w - 48, h - 104)
    c.line(48, h - 107, w - 48, h - 107)

    c.setFont("Times-Bold", 13)
    c.drawCentredString(w / 2, h - 128, "COMMERCIAL INVOICE")

    # Boxed header info
    y = h - 144
    c.rect(48, y - 62, 260, 62, fill=0, stroke=1)
    c.rect(308, y - 62, w - 356, 62, fill=0, stroke=1)
    c.setFont("Times-Bold", 9)
    c.drawString(56, y - 16, "SOLD TO:")
    c.setFont("Times-Roman", 9)
    c.drawString(56, y - 30, BUYER_COMPANY)
    c.drawString(56, y - 43, BUYER_ADDRESS[:44])
    c.drawString(56, y - 55, BUYER_ADDRESS[44:].strip(" ,"))

    c.setFont("Times-Bold", 9)
    c.drawString(318, y - 16, f"Invoice Number:  {inv.invoice_number or ''}")
    c.drawString(318, y - 30, f"Invoice Date:       {inv.invoice_date or ''}")
    c.drawString(318, y - 44, f"P.O. Reference:    {inv.po_number or ''}")
    c.drawString(318, y - 57, f"Payment Terms:    {inv.payment_terms}")

    ty = y - 84
    col_x = [48, 114, 344, 404, 482, w - 48]
    c.setFillColor(colors.HexColor("#E5E7EB"))
    c.rect(48, ty - 20, w - 96, 20, fill=1, stroke=1)
    c.setFillColor(ink)
    c.setFont("Times-Bold", 9)
    c.drawString(col_x[0] + 5, ty - 14, "PART NO.")
    c.drawString(col_x[1] + 5, ty - 14, "DESCRIPTION OF GOODS")
    c.drawRightString(col_x[3] - 5, ty - 14, "QTY")
    c.drawRightString(col_x[4] - 5, ty - 14, "UNIT PRICE")
    c.drawRightString(col_x[5] - 5, ty - 14, "EXTENDED")

    ry = ty - 20
    c.setFont("Times-Roman", 9)
    for line in inv.lines:
        row_h = 24
        ry -= row_h
        c.rect(48, ry, w - 96, row_h, fill=0, stroke=1)
        for cx in col_x[1:-1]:
            c.line(cx, ry, cx, ry + row_h)
        c.drawString(col_x[0] + 5, ry + 8, line.item_code or "-")
        c.drawString(col_x[1] + 5, ry + 8, _truncate(line.description, 42))
        c.drawRightString(col_x[3] - 5, ry + 8, _fmt_qty(line.quantity))
        c.drawRightString(col_x[4] - 5, ry + 8, _fmt_money(line.unit_price, inv.currency))
        c.drawRightString(col_x[5] - 5, ry + 8, _fmt_money(line.line_total, inv.currency))

    # Totals box
    box_y = ry - 70
    c.rect(368, box_y, w - 416, 62, fill=0, stroke=1)
    c.setFont("Times-Roman", 9.5)
    c.drawString(378, box_y + 44, "Subtotal:")
    c.drawRightString(w - 56, box_y + 44, _fmt_money(inv.subtotal, inv.currency))
    c.drawString(378, box_y + 26, f"Tax ({(inv.tax_rate * 100):.1f}%):")
    c.drawRightString(w - 56, box_y + 26, _fmt_money(inv.tax_amount, inv.currency))
    c.line(368, box_y + 19, w - 48, box_y + 19)
    c.setFont("Times-Bold", 10.5)
    c.drawString(378, box_y + 5, "TOTAL:")
    c.drawRightString(w - 56, box_y + 5, _fmt_money(inv.total_amount, inv.currency))

    c.setFont("Times-Italic", 8.5)
    c.drawString(50, 52, f"Make checks payable to {inv.vendor_name}. Due Date: {inv.due_date or ''}.")


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        ["arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"]
        if bold
        else ["arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"]
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def render_scan_png(
    invoice: RenderInvoice,
    output_path: Path,
    rng: random.Random,
    poor_scan: bool = False,
) -> None:
    """Render an invoice as a realistic scanned PNG image (with optional heavy degradation)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    w, h = 1240, 1754
    bg_shade = rng.randint(244, 252) if not poor_scan else rng.randint(226, 240)
    img = Image.new("RGB", (w, h), (bg_shade, bg_shade - rng.randint(0, 4), bg_shade - rng.randint(2, 6)))
    draw = ImageDraw.Draw(img)

    f_title = _load_font(38, bold=True)
    f_head = _load_font(26, bold=True)
    f_body = _load_font(21, bold=False)
    f_bold = _load_font(21, bold=True)
    f_small = _load_font(18, bold=False)

    accent = {
        "classic_grid": (27, 54, 93),
        "modern_minimal": (15, 118, 110),
        "compact_sidebar": (30, 41, 59),
        "traditional_boxed": (20, 20, 20),
    }.get(invoice.layout, (27, 54, 93))

    ink = (25, 25, 28) if not poor_scan else (65, 65, 70)

    draw.rectangle([(0, 0), (w, 165)], fill=accent)
    draw.text((64, 42), invoice.vendor_name, fill=(255, 255, 255), font=f_title)
    draw.text((64, 96), f"{invoice.vendor_address} | Tax ID: {invoice.vendor_tax_id}", fill=(225, 232, 240), font=f_small)
    draw.text((w - 280, 56), "INVOICE", fill=(255, 255, 255), font=f_title)

    y = 215
    draw.text((64, y), "BILL TO:", fill=ink, font=f_bold)
    draw.text((64, y + 32), BUYER_COMPANY, fill=ink, font=f_body)
    draw.text((64, y + 62), BUYER_ADDRESS, fill=ink, font=f_small)

    draw.text((730, y), f"Invoice #: {invoice.invoice_number or ''}", fill=ink, font=f_bold)
    draw.text((730, y + 34), f"Invoice Date: {invoice.invoice_date or ''}", fill=ink, font=f_body)
    draw.text((730, y + 66), f"Due Date: {invoice.due_date or ''}", fill=ink, font=f_body)
    draw.text((730, y + 98), f"PO Number: {invoice.po_number or ''}", fill=ink, font=f_bold)

    ty = 390
    draw.rectangle([(64, ty), (w - 64, ty + 48)], fill=accent)
    draw.text((80, ty + 12), "Code", fill=(255, 255, 255), font=f_bold)
    draw.text((220, ty + 12), "Description", fill=(255, 255, 255), font=f_bold)
    draw.text((760, ty + 12), "Qty", fill=(255, 255, 255), font=f_bold)
    draw.text((880, ty + 12), "Unit Price", fill=(255, 255, 255), font=f_bold)
    draw.text((1040, ty + 12), "Total", fill=(255, 255, 255), font=f_bold)

    ry = ty + 64
    for line in invoice.lines:
        draw.text((80, ry), line.item_code or "-", fill=ink, font=f_body)
        draw.text((220, ry), _truncate(line.description, 40), fill=ink, font=f_body)
        draw.text((760, ry), _fmt_qty(line.quantity), fill=ink, font=f_body)
        draw.text((880, ry), _fmt_money(line.unit_price, invoice.currency), fill=ink, font=f_body)
        draw.text((1040, ry), _fmt_money(line.line_total, invoice.currency), fill=ink, font=f_body)
        draw.line([(64, ry + 36), (w - 64, ry + 36)], fill=(195, 200, 208), width=1)
        ry += 52

    sy = ry + 40
    draw.text((820, sy), "Subtotal:", fill=ink, font=f_body)
    draw.text((1020, sy), _fmt_money(invoice.subtotal, invoice.currency), fill=ink, font=f_body)
    draw.text((820, sy + 38), f"Tax ({(invoice.tax_rate * 100):.1f}%):", fill=ink, font=f_body)
    draw.text((1020, sy + 38), _fmt_money(invoice.tax_amount, invoice.currency), fill=ink, font=f_body)
    draw.line([(810, sy + 78), (w - 64, sy + 78)], fill=accent, width=3)
    draw.text((820, sy + 92), "TOTAL:", fill=ink, font=f_head)
    draw.text((1000, sy + 92), _fmt_money(invoice.total_amount, invoice.currency), fill=ink, font=f_head)

    draw.text((64, h - 120), f"Terms: {invoice.payment_terms}  |  {invoice.vendor_email}", fill=ink, font=f_small)

    # Simulate scanner artifacts
    if poor_scan:
        # Subtle shadow band
        band_y = rng.randint(150, h - 300)
        draw.rectangle([(0, band_y), (w, band_y + rng.randint(18, 42))], fill=(210, 208, 204))
        # Speck noise
        pixels = img.load()
        for _ in range(14000):
            px = rng.randint(0, w - 1)
            py = rng.randint(0, h - 1)
            shade = rng.randint(90, 210)
            pixels[px, py] = (shade, shade, shade)
        img = img.filter(ImageFilter.GaussianBlur(radius=rng.uniform(1.1, 1.7)))
        img = ImageEnhance.Contrast(img).enhance(rng.uniform(0.62, 0.78))
        angle = rng.choice([-1, 1]) * rng.uniform(1.8, 3.4)
        img = img.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=(232, 230, 226))
        jpeg_quality = rng.randint(28, 42)
    else:
        angle = rng.choice([-1, 1]) * rng.uniform(0.2, 0.8)
        img = img.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=(248, 248, 246))
        jpeg_quality = rng.randint(78, 88)

    buf = io.BytesIO()
    img.convert("L" if poor_scan else "RGB").save(buf, format="JPEG", quality=jpeg_quality)
    buf.seek(0)
    final_img = Image.open(buf).convert("RGB")
    final_img.save(output_path, format="PNG")
