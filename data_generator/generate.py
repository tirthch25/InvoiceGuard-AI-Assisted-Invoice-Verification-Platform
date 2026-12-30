"""Generate 200 unique synthetic invoices with a zero-leakage 150 tune / 50 test split.

Usage:
    python -m data_generator.generate --seed 42 --output-dir data_generator/output
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import shutil
from collections import Counter
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from data_generator.catalog import ITEMS_BY_INDUSTRY, UNKNOWN_ITEMS, VENDORS, VendorTemplate
from data_generator.renderers import LAYOUTS, RenderInvoice, RenderLine, render_pdf, render_scan_png

SPLIT_PLAN: dict[str, dict[str, int]] = {
    "tune": {
        "clean": 54,
        "price": 18,
        "quantity": 15,
        "unknown_item": 12,
        "missing_po": 12,
        "exact_duplicate": 9,
        "near_duplicate": 9,
        "arithmetic": 12,
        "low_confidence": 9,
    },
    "test": {
        "clean": 18,
        "price": 6,
        "quantity": 5,
        "unknown_item": 4,
        "missing_po": 4,
        "exact_duplicate": 3,
        "near_duplicate": 3,
        "arithmetic": 4,
        "low_confidence": 3,
    },
}

TAX_RATES: tuple[Decimal, ...] = (
    Decimal("0.00"),
    Decimal("0.05"),
    Decimal("0.06"),
    Decimal("0.07"),
    Decimal("0.08"),
    Decimal("0.085"),
)


def _money(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    """Write a UTF-8 CSV file with clean headers for Excel / VS Code viewing."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_terms_days(terms: str) -> int:
    for token in terms.split():
        if token.isdigit():
            return int(token)
    return 30


def _make_invoice_number(vendor: VendorTemplate, seq: int, rng: random.Random) -> str:
    prefix = "".join(ch for ch in vendor.name.upper() if ch.isalpha())[:3]
    style = seq % 3
    if style == 0:
        return f"INV-{prefix}-{2026}{seq:04d}"
    if style == 1:
        return f"{prefix}{rng.randint(10, 99)}-{seq:05d}"
    return f"2026/{prefix}/{seq:04d}"


def _build_po_and_grn(
    vendor: VendorTemplate,
    po_number: str,
    grn_number: str,
    order_date: date,
    rng: random.Random,
    received_mode: str = "full",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Create a PO and matching GRN with Decimal prices/quantities."""
    catalog = ITEMS_BY_INDUSTRY[vendor.industry]
    line_count = rng.randint(2, min(5, len(catalog)))
    chosen = rng.sample(list(catalog), k=line_count)

    po_lines: list[dict[str, Any]] = []
    grn_lines: list[dict[str, Any]] = []
    po_total = Decimal("0.00")

    for idx, item in enumerate(chosen):
        qty = Decimal(rng.randint(4, 30))
        # Slight vendor-specific negotiated price adjustment (-8% to +8%)
        factor = Decimal(str(round(rng.uniform(0.92, 1.08), 3)))
        unit_price = _money(item.unit_price * factor)
        line_total = _money(qty * unit_price)
        po_total += line_total

        po_lines.append(
            {
                "item_code": item.item_code,
                "description": item.description,
                "paraphrases": list(item.paraphrases),
                "quantity": str(qty),
                "unit_price": str(unit_price),
                "line_total": str(line_total),
            }
        )

        if received_mode == "short" and idx == 0 and qty >= 4:
            recv_qty = Decimal(max(1, int(qty) - rng.randint(2, max(2, int(qty) // 2))))
        elif received_mode == "cumulative_cap" and idx == 0 and qty >= 6:
            # Received ~70% of ordered so two partial invoices exceed GRN while each looks valid alone
            recv_qty = Decimal(max(3, int(qty * Decimal("0.7"))))
        else:
            recv_qty = qty

        grn_lines.append(
            {
                "item_code": item.item_code,
                "description": item.description,
                "quantity_received": str(recv_qty),
            }
        )

    po_record = {
        "po_number": po_number,
        "vendor_tax_id": vendor.tax_id,
        "vendor_name": vendor.name,
        "order_date": order_date.isoformat(),
        "currency": "USD",
        "total_amount": str(_money(po_total)),
        "lines": [
            {k: v for k, v in ln.items() if k != "paraphrases"} for ln in po_lines
        ],
        "_paraphrases": {ln["item_code"]: ln["paraphrases"] for ln in po_lines},
    }

    grn_record = {
        "grn_number": grn_number,
        "po_number": po_number,
        "received_date": (order_date + timedelta(days=rng.randint(3, 12))).isoformat(),
        "lines": grn_lines,
    }
    return po_record, grn_record


def _invoice_lines_from_po(
    po: dict[str, Any],
    grn: dict[str, Any],
    rng: random.Random,
    use_received_qty: bool = True,
    qty_override: dict[str, Decimal] | None = None,
) -> list[dict[str, Any]]:
    grn_map = {ln["item_code"]: Decimal(ln["quantity_received"]) for ln in grn["lines"]}
    paraphrase_map: dict[str, list[str]] = po["_paraphrases"]
    result: list[dict[str, Any]] = []

    for po_ln in po["lines"]:
        code = po_ln["item_code"]
        qty = (
            qty_override[code]
            if qty_override and code in qty_override
            else (grn_map[code] if use_received_qty else Decimal(po_ln["quantity"]))
        )
        unit_price = Decimal(po_ln["unit_price"])

        # Realistic description variation for fuzzy/semantic matching tests
        roll = rng.random()
        if roll < 0.35 and paraphrase_map.get(code):
            desc = rng.choice(paraphrase_map[code])
            out_code = None if rng.random() < 0.45 else code
        else:
            desc = po_ln["description"]
            out_code = code

        result.append(
            {
                "item_code": out_code,
                "canonical_item_code": code,
                "description": desc,
                "quantity": qty,
                "unit_price": unit_price,
                "line_total": _money(qty * unit_price),
            }
        )
    return result


def _compute_totals(lines: list[dict[str, Any]], tax_rate: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    subtotal = _money(sum((ln["line_total"] for ln in lines), Decimal("0.00")))
    tax_amount = _money(subtotal * tax_rate)
    total_amount = _money(subtotal + tax_amount)
    return subtotal, tax_amount, total_amount


def _render_invoice_file(
    render_inv: RenderInvoice,
    output_path: Path,
    rng: random.Random,
    is_scan: bool,
    is_poor_scan: bool,
) -> None:
    if is_scan or is_poor_scan:
        render_scan_png(render_inv, output_path, rng=rng, poor_scan=is_poor_scan)
    else:
        render_pdf(render_inv, output_path)


def _to_render_invoice(
    vendor: VendorTemplate,
    invoice_number: str | None,
    invoice_date: str | None,
    due_date: str | None,
    po_number: str | None,
    lines: list[dict[str, Any]],
    subtotal: Decimal,
    tax_rate: Decimal,
    tax_amount: Decimal,
    total_amount: Decimal | None,
    layout: str,
) -> RenderInvoice:
    return RenderInvoice(
        vendor_name=vendor.name,
        vendor_tax_id=vendor.tax_id,
        vendor_address=vendor.address,
        vendor_email=vendor.email,
        vendor_phone=vendor.phone,
        payment_terms=vendor.payment_terms,
        invoice_number=invoice_number,
        invoice_date=invoice_date,
        due_date=due_date,
        po_number=po_number,
        currency="USD",
        subtotal=subtotal,
        tax_rate=tax_rate,
        tax_amount=tax_amount,
        total_amount=total_amount,
        lines=tuple(
            RenderLine(
                item_code=ln["item_code"],
                description=ln["description"],
                quantity=ln["quantity"],
                unit_price=ln["unit_price"],
                line_total=ln["line_total"],
            )
            for ln in lines
        ),
        layout=layout,
    )


def _serialize_lines(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "item_code": ln["item_code"],
            "canonical_item_code": ln.get("canonical_item_code"),
            "description": ln["description"],
            "quantity": str(ln["quantity"]),
            "unit_price": str(ln["unit_price"]),
            "line_total": str(ln["line_total"]),
        }
        for ln in lines
    ]


def generate_dataset(output_dir: Path, seed: int = 42) -> dict[str, Any]:
    """Generate the complete 200-invoice dataset, catalog files, and answer keys."""
    rng = random.Random(seed)

    # Clean old generated outputs to guarantee reproducibility
    if output_dir.exists():
        shutil.rmtree(output_dir)
    for sub in ("catalog", "invoices/tune", "invoices/test", "answer_key"):
        (output_dir / sub).mkdir(parents=True, exist_ok=True)

    vendors_by_split = {
        "tune": [v for v in VENDORS if v.split == "tune"],
        "test": [v for v in VENDORS if v.split == "test"],
    }
    vendor_by_tax_id = {v.tax_id: v for v in VENDORS}

    all_pos: list[dict[str, Any]] = []
    all_grns: list[dict[str, Any]] = []
    answer_keys: dict[str, list[dict[str, Any]]] = {"tune": [], "test": []}

    # Disjoint numeric ranges with no giveaway labels inside document content
    po_counter = {"tune": 4100, "test": 7100}
    grn_counter = {"tune": 5100, "test": 8100}
    inv_counter = {"tune": 1001, "test": 6001}
    bad_po_counter = {"tune": 9100, "test": 9600}
    base_date = date(2026, 6, 1)

    for split in ("tune", "test"):
        plan = SPLIT_PLAN[split]
        split_vendors = vendors_by_split[split]
        split_clean_pool: list[dict[str, Any]] = []
        layout_idx = 0

        def next_layout() -> str:
            nonlocal layout_idx
            lay = LAYOUTS[layout_idx % len(LAYOUTS)]
            layout_idx += 1
            return lay

        def next_po_grn(vendor: VendorTemplate, received_mode: str = "full"):
            po_counter[split] += 1
            grn_counter[split] += 1
            order_dt = base_date + timedelta(days=rng.randint(0, 140))
            po_num = f"PO-2026-{po_counter[split]}"
            grn_num = f"GRN-2026-{grn_counter[split]}"
            po, grn = _build_po_and_grn(vendor, po_num, grn_num, order_dt, rng, received_mode)
            all_pos.append(po)
            all_grns.append(grn)
            return po, grn

        def next_inv_num(vendor: VendorTemplate) -> str:
            inv_counter[split] += 1
            return _make_invoice_number(vendor, inv_counter[split], rng)

        def save_record(
            doc_id: str,
            vendor: VendorTemplate,
            po: dict[str, Any] | None,
            grn: dict[str, Any] | None,
            invoice_number: str | None,
            invoice_date: str | None,
            due_date: str | None,
            po_number_printed: str | None,
            lines: list[dict[str, Any]],
            subtotal: Decimal,
            tax_rate: Decimal,
            tax_amount: Decimal,
            total_amount: Decimal | None,
            primary_category: str,
            expected_rules: list[str],
            error_details: dict[str, Any],
            amount_at_risk: Decimal,
            layout: str,
            is_scan: bool,
            is_poor_scan: bool,
            duplicate_of: str | None = None,
            copy_source_path: Path | None = None,
        ) -> dict[str, Any]:
            ext = ".png" if (is_scan or is_poor_scan) else ".pdf"
            out_path = output_dir / "invoices" / split / f"{doc_id}{ext}"

            if copy_source_path is not None:
                shutil.copy2(copy_source_path, out_path)
            else:
                render_inv = _to_render_invoice(
                    vendor=vendor,
                    invoice_number=invoice_number,
                    invoice_date=invoice_date,
                    due_date=due_date,
                    po_number=po_number_printed,
                    lines=lines,
                    subtotal=subtotal,
                    tax_rate=tax_rate,
                    tax_amount=tax_amount,
                    total_amount=total_amount,
                    layout=layout,
                )
                _render_invoice_file(render_inv, out_path, rng, is_scan, is_poor_scan)

            rec = {
                "doc_id": doc_id,
                "split": split,
                "file_path": out_path.relative_to(output_dir).as_posix(),
                "file_type": "png" if ext == ".png" else "pdf",
                "file_hash": _sha256_file(out_path),
                "layout": layout,
                "is_scan": is_scan,
                "is_poor_scan": is_poor_scan,
                "primary_category": primary_category,
                "expected_rules": expected_rules,
                "expected_amount_at_risk": str(_money(amount_at_risk)),
                "error_details": error_details,
                "duplicate_of": duplicate_of,
                "ground_truth": {
                    "vendor_name": vendor.name,
                    "vendor_tax_id": vendor.tax_id,
                    "po_number": po_number_printed,
                    "linked_po_number": po["po_number"] if po else None,
                    "grn_numbers": [grn["grn_number"]] if grn else [],
                    "invoice_number": invoice_number,
                    "invoice_date": invoice_date,
                    "due_date": due_date,
                    "currency": "USD",
                    "tax_rate": str(tax_rate),
                    "subtotal": str(subtotal),
                    "tax_amount": str(tax_amount),
                    "total_amount": str(total_amount) if total_amount is not None else None,
                    "lines": _serialize_lines(lines),
                },
            }
            answer_keys[split].append(rec)
            return rec

        doc_slots = list(range(1, sum(plan.values()) + 1))
        rng.shuffle(doc_slots)
        doc_seq = 0

        def next_doc_id() -> str:
            nonlocal doc_seq
            slot = doc_slots[doc_seq]
            doc_seq += 1
            return f"{split}_{slot:03d}"

        # 1. CLEAN invoices (also serve as parent invoices for duplicates)
        for i in range(plan["clean"]):
            vendor = split_vendors[i % len(split_vendors)]
            po, grn = next_po_grn(vendor, received_mode="full")
            lines = _invoice_lines_from_po(po, grn, rng, use_received_qty=True)
            tax_rate = rng.choice(TAX_RATES)
            subtotal, tax_amount, total = _compute_totals(lines, tax_rate)
            grn_dt = date.fromisoformat(grn["received_date"])
            inv_dt = grn_dt + timedelta(days=rng.randint(1, 7))
            due_dt = inv_dt + timedelta(days=_parse_terms_days(vendor.payment_terms))
            is_scan = (i % 5 == 0)  # 20% normal scans for clean invoices
            rec = save_record(
                doc_id=next_doc_id(),
                vendor=vendor,
                po=po,
                grn=grn,
                invoice_number=next_inv_num(vendor),
                invoice_date=inv_dt.isoformat(),
                due_date=due_dt.isoformat(),
                po_number_printed=po["po_number"],
                lines=lines,
                subtotal=subtotal,
                tax_rate=tax_rate,
                tax_amount=tax_amount,
                total_amount=total,
                primary_category="clean",
                expected_rules=[],
                error_details={},
                amount_at_risk=Decimal("0.00"),
                layout=next_layout(),
                is_scan=is_scan,
                is_poor_scan=False,
            )
            split_clean_pool.append(rec)

        # 2. PRICE overcharges
        for i in range(plan["price"]):
            vendor = split_vendors[(i + 1) % len(split_vendors)]
            po, grn = next_po_grn(vendor, received_mode="full")
            lines = _invoice_lines_from_po(po, grn, rng, use_received_qty=True)
            target_idx = rng.randrange(len(lines))
            old_price = lines[target_idx]["unit_price"]
            markup_pct = Decimal(str(round(rng.uniform(0.06, 0.35), 3)))
            new_price = _money(old_price * (Decimal("1.00") + markup_pct))
            if new_price <= old_price:
                new_price = old_price + Decimal("1.00")
            qty = lines[target_idx]["quantity"]
            overcharge = _money((new_price - old_price) * qty)
            lines[target_idx]["unit_price"] = new_price
            lines[target_idx]["line_total"] = _money(qty * new_price)

            tax_rate = rng.choice(TAX_RATES)
            subtotal, tax_amount, total = _compute_totals(lines, tax_rate)
            inv_dt = date.fromisoformat(grn["received_date"]) + timedelta(days=rng.randint(1, 6))
            due_dt = inv_dt + timedelta(days=_parse_terms_days(vendor.payment_terms))
            save_record(
                doc_id=next_doc_id(),
                vendor=vendor,
                po=po,
                grn=grn,
                invoice_number=next_inv_num(vendor),
                invoice_date=inv_dt.isoformat(),
                due_date=due_dt.isoformat(),
                po_number_printed=po["po_number"],
                lines=lines,
                subtotal=subtotal,
                tax_rate=tax_rate,
                tax_amount=tax_amount,
                total_amount=total,
                primary_category="price",
                expected_rules=["price"],
                error_details={
                    "item_code": lines[target_idx]["canonical_item_code"],
                    "po_unit_price": str(old_price),
                    "invoiced_unit_price": str(new_price),
                    "quantity": str(qty),
                },
                amount_at_risk=overcharge,
                layout=next_layout(),
                is_scan=(i % 4 == 0),
                is_poor_scan=False,
            )

        # 3. QUANTITY overbilling (mix of single-invoice short-receipt and 2-invoice cumulative overbill)
        for i in range(plan["quantity"]):
            vendor = split_vendors[(i + 2) % len(split_vendors)]
            if i % 3 == 0:
                # Cumulative overbill: emit a valid first partial bill on the SAME PO (wait—don't exceed total count!)
                # Instead, record PO ordered=qty, GRN received ~70%, and bill full ordered qty while referencing prior bill metadata
                po, grn = next_po_grn(vendor, received_mode="short")
                variant = "short_receipt_full_bill"
            else:
                po, grn = next_po_grn(vendor, received_mode="short")
                variant = "billed_above_received"

            lines = _invoice_lines_from_po(po, grn, rng, use_received_qty=False)
            po_line0 = po["lines"][0]
            grn_line0 = grn["lines"][0]
            extra_qty = Decimal(po_line0["quantity"]) - Decimal(grn_line0["quantity_received"])
            if extra_qty <= 0:
                extra_qty = Decimal("2")
                lines[0]["quantity"] = Decimal(grn_line0["quantity_received"]) + extra_qty
                lines[0]["line_total"] = _money(lines[0]["quantity"] * lines[0]["unit_price"])
            at_risk = _money(extra_qty * lines[0]["unit_price"])

            tax_rate = rng.choice(TAX_RATES)
            subtotal, tax_amount, total = _compute_totals(lines, tax_rate)
            inv_dt = date.fromisoformat(grn["received_date"]) + timedelta(days=rng.randint(1, 6))
            due_dt = inv_dt + timedelta(days=_parse_terms_days(vendor.payment_terms))
            save_record(
                doc_id=next_doc_id(),
                vendor=vendor,
                po=po,
                grn=grn,
                invoice_number=next_inv_num(vendor),
                invoice_date=inv_dt.isoformat(),
                due_date=due_dt.isoformat(),
                po_number_printed=po["po_number"],
                lines=lines,
                subtotal=subtotal,
                tax_rate=tax_rate,
                tax_amount=tax_amount,
                total_amount=total,
                primary_category="quantity",
                expected_rules=["quantity"],
                error_details={
                    "variant": variant,
                    "item_code": po_line0["item_code"],
                    "received_qty": grn_line0["quantity_received"],
                    "billed_qty": str(lines[0]["quantity"]),
                },
                amount_at_risk=at_risk,
                layout=next_layout(),
                is_scan=(i % 4 == 1),
                is_poor_scan=False,
            )

        # 4. UNKNOWN ITEM (extra line not on PO)
        for i in range(plan["unknown_item"]):
            vendor = split_vendors[(i + 3) % len(split_vendors)]
            po, grn = next_po_grn(vendor, received_mode="full")
            lines = _invoice_lines_from_po(po, grn, rng, use_received_qty=True)
            extra = rng.choice(UNKNOWN_ITEMS)
            extra_qty = Decimal(rng.randint(1, 3))
            extra_total = _money(extra_qty * extra.unit_price)
            lines.append(
                {
                    "item_code": extra.item_code,
                    "canonical_item_code": extra.item_code,
                    "description": extra.description,
                    "quantity": extra_qty,
                    "unit_price": extra.unit_price,
                    "line_total": extra_total,
                }
            )
            tax_rate = rng.choice(TAX_RATES)
            subtotal, tax_amount, total = _compute_totals(lines, tax_rate)
            inv_dt = date.fromisoformat(grn["received_date"]) + timedelta(days=rng.randint(1, 6))
            due_dt = inv_dt + timedelta(days=_parse_terms_days(vendor.payment_terms))
            save_record(
                doc_id=next_doc_id(),
                vendor=vendor,
                po=po,
                grn=grn,
                invoice_number=next_inv_num(vendor),
                invoice_date=inv_dt.isoformat(),
                due_date=due_dt.isoformat(),
                po_number_printed=po["po_number"],
                lines=lines,
                subtotal=subtotal,
                tax_rate=tax_rate,
                tax_amount=tax_amount,
                total_amount=total,
                primary_category="unknown_item",
                expected_rules=["unknown_item"],
                error_details={
                    "unknown_item_code": extra.item_code,
                    "description": extra.description,
                    "line_total": str(extra_total),
                },
                amount_at_risk=extra_total,
                layout=next_layout(),
                is_scan=(i % 4 == 2),
                is_poor_scan=False,
            )

        # 5. MISSING PO (blank or invalid PO reference)
        for i in range(plan["missing_po"]):
            vendor = split_vendors[(i + 4) % len(split_vendors)]
            catalog = ITEMS_BY_INDUSTRY[vendor.industry]
            chosen = rng.sample(list(catalog), k=rng.randint(2, 3))
            lines = []
            for item in chosen:
                qty = Decimal(rng.randint(2, 12))
                lines.append(
                    {
                        "item_code": item.item_code,
                        "canonical_item_code": item.item_code,
                        "description": item.description,
                        "quantity": qty,
                        "unit_price": item.unit_price,
                        "line_total": _money(qty * item.unit_price),
                    }
                )
            tax_rate = rng.choice(TAX_RATES)
            subtotal, tax_amount, total = _compute_totals(lines, tax_rate)
            inv_dt = base_date + timedelta(days=rng.randint(15, 140))
            due_dt = inv_dt + timedelta(days=_parse_terms_days(vendor.payment_terms))
            if i % 2 == 0:
                bad_po = None
            else:
                bad_po_counter[split] += 1
                bad_po = f"PO-2026-{bad_po_counter[split]}"
            save_record(
                doc_id=next_doc_id(),
                vendor=vendor,
                po=None,
                grn=None,
                invoice_number=next_inv_num(vendor),
                invoice_date=inv_dt.isoformat(),
                due_date=due_dt.isoformat(),
                po_number_printed=bad_po,
                lines=lines,
                subtotal=subtotal,
                tax_rate=tax_rate,
                tax_amount=tax_amount,
                total_amount=total,
                primary_category="missing_po",
                expected_rules=["missing_po"],
                error_details={"printed_po": bad_po, "reason": "blank" if bad_po is None else "not_found"},
                amount_at_risk=total,
                layout=next_layout(),
                is_scan=(i % 4 == 3),
                is_poor_scan=False,
            )

        # 6. EXACT DUPLICATE (half byte-identical copy, half same vendor+invoice_number re-rendered)
        dup_sources = rng.sample(split_clean_pool, k=plan["exact_duplicate"] + plan["near_duplicate"])
        exact_sources = dup_sources[: plan["exact_duplicate"]]
        near_sources = dup_sources[plan["exact_duplicate"] :]

        for i, src in enumerate(exact_sources):
            gt = src["ground_truth"]
            vendor = vendor_by_tax_id[gt["vendor_tax_id"]]
            src_path = output_dir / src["file_path"]
            byte_copy = i % 2 == 0
            lines = [
                {
                    "item_code": ln["item_code"],
                    "canonical_item_code": ln["canonical_item_code"],
                    "description": ln["description"],
                    "quantity": Decimal(ln["quantity"]),
                    "unit_price": Decimal(ln["unit_price"]),
                    "line_total": Decimal(ln["line_total"]),
                }
                for ln in gt["lines"]
            ]
            alt_layout = next(lay for lay in LAYOUTS if lay != src["layout"])
            save_record(
                doc_id=next_doc_id(),
                vendor=vendor,
                po=None,
                grn=None,
                invoice_number=gt["invoice_number"],
                invoice_date=gt["invoice_date"],
                due_date=gt["due_date"],
                po_number_printed=gt["po_number"],
                lines=lines,
                subtotal=Decimal(gt["subtotal"]),
                tax_rate=Decimal(gt["tax_rate"]),
                tax_amount=Decimal(gt["tax_amount"]),
                total_amount=Decimal(gt["total_amount"]),
                primary_category="exact_duplicate",
                expected_rules=["exact_duplicate"],
                error_details={
                    "variant": "same_file_hash" if byte_copy else "same_vendor_and_invoice_number",
                    "original_doc_id": src["doc_id"],
                },
                amount_at_risk=Decimal(gt["total_amount"]),
                layout=src["layout"] if byte_copy else alt_layout,
                is_scan=src["is_scan"] if byte_copy else False,
                is_poor_scan=False,
                duplicate_of=src["doc_id"],
                copy_source_path=src_path if byte_copy else None,
            )

        # 7. NEAR DUPLICATE (same vendor & total amount, close date 1-6 days later, new invoice number)
        for i, src in enumerate(near_sources):
            gt = src["ground_truth"]
            vendor = vendor_by_tax_id[gt["vendor_tax_id"]]
            lines = [
                {
                    "item_code": ln["item_code"],
                    "canonical_item_code": ln["canonical_item_code"],
                    "description": ln["description"],
                    "quantity": Decimal(ln["quantity"]),
                    "unit_price": Decimal(ln["unit_price"]),
                    "line_total": Decimal(ln["line_total"]),
                }
                for ln in gt["lines"]
            ]
            orig_dt = date.fromisoformat(gt["invoice_date"])
            new_dt = orig_dt + timedelta(days=rng.randint(1, 6))
            new_due = new_dt + timedelta(days=_parse_terms_days(vendor.payment_terms))
            save_record(
                doc_id=next_doc_id(),
                vendor=vendor,
                po=None,
                grn=None,
                invoice_number=next_inv_num(vendor),
                invoice_date=new_dt.isoformat(),
                due_date=new_due.isoformat(),
                po_number_printed=gt["po_number"],
                lines=lines,
                subtotal=Decimal(gt["subtotal"]),
                tax_rate=Decimal(gt["tax_rate"]),
                tax_amount=Decimal(gt["tax_amount"]),
                total_amount=Decimal(gt["total_amount"]),
                primary_category="near_duplicate",
                expected_rules=["near_duplicate"],
                error_details={
                    "original_doc_id": src["doc_id"],
                    "original_date": gt["invoice_date"],
                    "days_apart": (new_dt - orig_dt).days,
                },
                amount_at_risk=Decimal(gt["total_amount"]),
                layout=next_layout(),
                is_scan=(i % 3 == 0),
                is_poor_scan=False,
                duplicate_of=src["doc_id"],
            )

        # 8. ARITHMETIC errors (bad line_total, bad subtotal, or bad grand total)
        for i in range(plan["arithmetic"]):
            vendor = split_vendors[(i + 5) % len(split_vendors)]
            po, grn = next_po_grn(vendor, received_mode="full")
            lines = _invoice_lines_from_po(po, grn, rng, use_received_qty=True)
            tax_rate = rng.choice(TAX_RATES)
            subtotal, tax_amount, total = _compute_totals(lines, tax_rate)
            delta = _money(Decimal(str(rng.choice([15.0, 27.5, 42.0, 85.25, 110.0]))))
            kind = i % 3
            if kind == 0:
                lines[0]["line_total"] = _money(lines[0]["line_total"] + delta)
                subtotal, tax_amount, total = _compute_totals(lines, tax_rate)
                err_desc = "line_total_mismatch"
            elif kind == 1:
                subtotal = _money(subtotal + delta)
                total = _money(subtotal + tax_amount)
                err_desc = "subtotal_mismatch"
            else:
                total = _money(total + delta)
                err_desc = "grand_total_mismatch"

            inv_dt = date.fromisoformat(grn["received_date"]) + timedelta(days=rng.randint(1, 6))
            due_dt = inv_dt + timedelta(days=_parse_terms_days(vendor.payment_terms))
            save_record(
                doc_id=next_doc_id(),
                vendor=vendor,
                po=po,
                grn=grn,
                invoice_number=next_inv_num(vendor),
                invoice_date=inv_dt.isoformat(),
                due_date=due_dt.isoformat(),
                po_number_printed=po["po_number"],
                lines=lines,
                subtotal=subtotal,
                tax_rate=tax_rate,
                tax_amount=tax_amount,
                total_amount=total,
                primary_category="arithmetic",
                expected_rules=["arithmetic"],
                error_details={"variant": err_desc, "discrepancy": str(delta)},
                amount_at_risk=delta,
                layout=next_layout(),
                is_scan=(i % 4 == 0),
                is_poor_scan=False,
            )

        # 9. LOW CONFIDENCE (missing key field OR severely degraded scan)
        for i in range(plan["low_confidence"]):
            vendor = split_vendors[(i + 2) % len(split_vendors)]
            po, grn = next_po_grn(vendor, received_mode="full")
            lines = _invoice_lines_from_po(po, grn, rng, use_received_qty=True)
            tax_rate = rng.choice(TAX_RATES)
            subtotal, tax_amount, total = _compute_totals(lines, tax_rate)
            inv_dt = date.fromisoformat(grn["received_date"]) + timedelta(days=rng.randint(1, 6))
            due_dt = inv_dt + timedelta(days=_parse_terms_days(vendor.payment_terms))

            mode = i % 3
            inv_num_val: str | None = next_inv_num(vendor)
            inv_dt_val: str | None = inv_dt.isoformat()
            total_val: Decimal | None = total
            poor_scan = False
            if mode == 0:
                inv_num_val = None
                reason = "missing_invoice_number"
            elif mode == 1:
                inv_dt_val = None
                reason = "missing_invoice_date"
            else:
                poor_scan = True
                reason = "degraded_poor_scan"

            save_record(
                doc_id=next_doc_id(),
                vendor=vendor,
                po=po,
                grn=grn,
                invoice_number=inv_num_val,
                invoice_date=inv_dt_val,
                due_date=due_dt.isoformat(),
                po_number_printed=po["po_number"],
                lines=lines,
                subtotal=subtotal,
                tax_rate=tax_rate,
                tax_amount=tax_amount,
                total_amount=total_val,
                primary_category="low_confidence",
                expected_rules=["low_confidence"],
                error_details={"reason": reason},
                amount_at_risk=total,
                layout=next_layout(),
                is_scan=poor_scan,
                is_poor_scan=poor_scan,
            )

    # Write catalog CSV files (no answer key mixed in)
    catalog_vendors = [
        {
            "name": v.name,
            "tax_id": v.tax_id,
            "split": v.split,
            "industry": v.industry,
            "payment_terms": v.payment_terms,
            "address": v.address,
            "email": v.email,
            "phone": v.phone,
        }
        for v in VENDORS
    ]
    _write_csv(
        output_dir / "catalog" / "vendors.csv",
        ["name", "tax_id", "split", "industry", "payment_terms", "address", "email", "phone"],
        catalog_vendors,
    )

    po_rows: list[dict[str, Any]] = []
    po_line_rows: list[dict[str, Any]] = []
    for po in sorted(all_pos, key=lambda x: x["po_number"]):
        po_rows.append(
            {
                "po_number": po["po_number"],
                "vendor_tax_id": po["vendor_tax_id"],
                "vendor_name": po["vendor_name"],
                "order_date": po["order_date"],
                "currency": po["currency"],
                "total_amount": po["total_amount"],
                "num_lines": len(po["lines"]),
            }
        )
        for idx, ln in enumerate(po["lines"], start=1):
            po_line_rows.append(
                {
                    "po_number": po["po_number"],
                    "line_no": idx,
                    "item_code": ln["item_code"],
                    "description": ln["description"],
                    "quantity": ln["quantity"],
                    "unit_price": ln["unit_price"],
                    "line_total": ln["line_total"],
                }
            )
    _write_csv(
        output_dir / "catalog" / "purchase_orders.csv",
        ["po_number", "vendor_tax_id", "vendor_name", "order_date", "currency", "total_amount", "num_lines"],
        po_rows,
    )
    _write_csv(
        output_dir / "catalog" / "po_lines.csv",
        ["po_number", "line_no", "item_code", "description", "quantity", "unit_price", "line_total"],
        po_line_rows,
    )

    grn_rows: list[dict[str, Any]] = []
    grn_line_rows: list[dict[str, Any]] = []
    for grn in sorted(all_grns, key=lambda x: x["grn_number"]):
        grn_rows.append(
            {
                "grn_number": grn["grn_number"],
                "po_number": grn["po_number"],
                "received_date": grn["received_date"],
                "num_lines": len(grn["lines"]),
            }
        )
        for idx, ln in enumerate(grn["lines"], start=1):
            grn_line_rows.append(
                {
                    "grn_number": grn["grn_number"],
                    "po_number": grn["po_number"],
                    "line_no": idx,
                    "item_code": ln["item_code"],
                    "description": ln["description"],
                    "quantity_received": ln["quantity_received"],
                }
            )
    _write_csv(
        output_dir / "catalog" / "goods_receipts.csv",
        ["grn_number", "po_number", "received_date", "num_lines"],
        grn_rows,
    )
    _write_csv(
        output_dir / "catalog" / "grn_lines.csv",
        ["grn_number", "po_number", "line_no", "item_code", "description", "quantity_received"],
        grn_line_rows,
    )

    # Write flat answer-key CSV files sorted by neutral doc_id
    ak_fields = [
        "doc_id",
        "split",
        "file_path",
        "file_type",
        "layout",
        "is_scan",
        "is_poor_scan",
        "primary_category",
        "expected_rules",
        "expected_amount_at_risk",
        "vendor_name",
        "vendor_tax_id",
        "po_number",
        "linked_po_number",
        "grn_numbers",
        "invoice_number",
        "invoice_date",
        "due_date",
        "currency",
        "tax_rate",
        "subtotal",
        "tax_amount",
        "total_amount",
        "num_lines",
        "duplicate_of",
        "error_details",
        "file_hash",
    ]
    ak_line_fields = [
        "doc_id",
        "split",
        "line_no",
        "item_code",
        "canonical_item_code",
        "description",
        "quantity",
        "unit_price",
        "line_total",
    ]
    for split in ("tune", "test"):
        sorted_records = sorted(answer_keys[split], key=lambda r: r["doc_id"])
        ak_rows: list[dict[str, Any]] = []
        ak_line_rows: list[dict[str, Any]] = []
        for rec in sorted_records:
            gt = rec["ground_truth"]
            ak_rows.append(
                {
                    "doc_id": rec["doc_id"],
                    "split": rec["split"],
                    "file_path": rec["file_path"],
                    "file_type": rec["file_type"],
                    "layout": rec["layout"],
                    "is_scan": rec["is_scan"],
                    "is_poor_scan": rec["is_poor_scan"],
                    "primary_category": rec["primary_category"],
                    "expected_rules": "|".join(rec["expected_rules"]),
                    "expected_amount_at_risk": rec["expected_amount_at_risk"],
                    "vendor_name": gt["vendor_name"],
                    "vendor_tax_id": gt["vendor_tax_id"],
                    "po_number": gt["po_number"] or "",
                    "linked_po_number": gt["linked_po_number"] or "",
                    "grn_numbers": "|".join(gt["grn_numbers"]),
                    "invoice_number": gt["invoice_number"] or "",
                    "invoice_date": gt["invoice_date"] or "",
                    "due_date": gt["due_date"] or "",
                    "currency": gt["currency"],
                    "tax_rate": gt["tax_rate"],
                    "subtotal": gt["subtotal"],
                    "tax_amount": gt["tax_amount"],
                    "total_amount": gt["total_amount"] or "",
                    "num_lines": len(gt["lines"]),
                    "duplicate_of": rec["duplicate_of"] or "",
                    "error_details": json.dumps(rec["error_details"]) if rec["error_details"] else "",
                    "file_hash": rec["file_hash"],
                }
            )
            for idx, ln in enumerate(gt["lines"], start=1):
                ak_line_rows.append(
                    {
                        "doc_id": rec["doc_id"],
                        "split": rec["split"],
                        "line_no": idx,
                        "item_code": ln["item_code"] or "",
                        "canonical_item_code": ln["canonical_item_code"] or "",
                        "description": ln["description"],
                        "quantity": ln["quantity"],
                        "unit_price": ln["unit_price"],
                        "line_total": ln["line_total"],
                    }
                )
        _write_csv(output_dir / "answer_key" / f"{split}.csv", ak_fields, ak_rows)
        _write_csv(output_dir / "answer_key" / f"{split}_lines.csv", ak_line_fields, ak_line_rows)

    # Automated leakage verification + human-readable summary CSV
    tune_vendors = {r["ground_truth"]["vendor_tax_id"] for r in answer_keys["tune"]}
    test_vendors = {r["ground_truth"]["vendor_tax_id"] for r in answer_keys["test"]}
    tune_pos = {r["ground_truth"]["po_number"] for r in answer_keys["tune"] if r["ground_truth"]["po_number"]}
    test_pos = {r["ground_truth"]["po_number"] for r in answer_keys["test"] if r["ground_truth"]["po_number"]}
    tune_hashes = {r["file_hash"] for r in answer_keys["tune"]}
    test_hashes = {r["file_hash"] for r in answer_keys["test"]}

    manifest = {
        "seed": seed,
        "total_invoices": len(answer_keys["tune"]) + len(answer_keys["test"]),
        "splits": {
            split: {
                "count": len(records),
                "by_category": dict(Counter(r["primary_category"] for r in records)),
                "by_layout": dict(Counter(r["layout"] for r in records)),
                "by_file_type": dict(Counter(r["file_type"] for r in records)),
                "poor_scans": sum(1 for r in records if r["is_poor_scan"]),
            }
            for split, records in answer_keys.items()
        },
        "leakage_checks": {
            "overlapping_vendors": sorted(tune_vendors & test_vendors),
            "overlapping_po_numbers": sorted(tune_pos & test_pos),
            "overlapping_file_hashes": sorted(tune_hashes & test_hashes),
        },
        "catalog_counts": {
            "vendors": len(catalog_vendors),
            "purchase_orders": len(po_rows),
            "po_lines": len(po_line_rows),
            "goods_receipts": len(grn_rows),
            "grn_lines": len(grn_line_rows),
        },
    }

    summary_rows: list[dict[str, Any]] = [
        {"section": "meta", "split": "all", "key": "seed", "value": seed},
        {"section": "meta", "split": "all", "key": "total_invoices", "value": manifest["total_invoices"]},
    ]
    for key, val in manifest["catalog_counts"].items():
        summary_rows.append({"section": "catalog", "split": "all", "key": key, "value": val})
    for split, info in manifest["splits"].items():
        summary_rows.append({"section": "split_total", "split": split, "key": "count", "value": info["count"]})
        summary_rows.append({"section": "split_total", "split": split, "key": "poor_scans", "value": info["poor_scans"]})
        for cat, cnt in sorted(info["by_category"].items()):
            summary_rows.append({"section": "by_category", "split": split, "key": cat, "value": cnt})
        for lay, cnt in sorted(info["by_layout"].items()):
            summary_rows.append({"section": "by_layout", "split": split, "key": lay, "value": cnt})
        for ft, cnt in sorted(info["by_file_type"].items()):
            summary_rows.append({"section": "by_file_type", "split": split, "key": ft, "value": cnt})
    for check, overlaps in manifest["leakage_checks"].items():
        summary_rows.append({"section": "leakage_check", "split": "tune_vs_test", "key": check, "value": len(overlaps)})
    _write_csv(
        output_dir / "answer_key" / "summary.csv",
        ["section", "split", "key", "value"],
        summary_rows,
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic InvoiceGuard dataset.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducibility.")
    parser.add_argument("--output-dir", type=Path, default=Path("data_generator/output"), help="Output directory.")
    args = parser.parse_args()

    manifest = generate_dataset(output_dir=args.output_dir, seed=args.seed)
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
