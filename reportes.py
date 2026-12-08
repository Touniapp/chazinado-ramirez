"""Exportación local de planillas y cierres PDF en español."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
import csv
import unicodedata

from database import Database, parse_cents
from theme import BLUE, RED, format_currency, format_date


_CSV_EXPORT_TABLES = {
    "purchases", "sales", "expenses", "cash_movements",
    "payable_payments", "receivable_payments", "arca_invoices", "cash_closings",
}

_CSV_FIELD_LABELS = {
    "id": "ID",
    "day": "Fecha",
    "due_date": "Vencimiento",
    "supplier": "Proveedor",
    "category": "Categoría",
    "kilos_milli": "Kilos",
    "price_per_kg_cents": "Precio por kilo",
    "total_cents": "Total",
    "paid_cents": "Importe pagado",
    "person": "Persona / comercio",
    "concept": "Concepto",
    "shift": "Turno",
    "cash_cents": "Efectivo",
    "transfer_cents": "Transferencia / QR",
    "debit_cents": "Débito",
    "credit_cents": "Crédito",
    "fiado_cents": "Fiado",
    "customer": "Cliente",
    "amount_cents": "Importe",
    "method": "Medio de pago",
    "note": "Observación",
    "kind": "Movimiento",
    "opening_cents": "Efectivo inicial",
    "counted_cents": "Efectivo contado",
    "expected_cents": "Efectivo esperado",
    "difference_cents": "Diferencia",
    "invoice_type": "Tipo de comprobante",
    "point_of_sale": "Punto de venta",
    "number": "Número",
    "cuit": "CUIT",
    "business_name": "Razón social",
    "net_cents": "Neto",
    "vat_105_cents": "IVA 10,5%",
    "vat_21_cents": "IVA 21%",
    "exempt_cents": "Exento",
    "payable_id": "ID de deuda",
    "receivable_id": "ID de cuenta de cliente",
}


def exportar_registro_csv(db: Database, table: str, record_id: int,
                          destination_dir: str | Path | None = None) -> Path:
    """Export one saved local record as an Argentina-friendly CSV file."""
    if table not in _CSV_EXPORT_TABLES:
        raise ValueError("Este tipo de registro no se puede exportar individualmente.")
    rows = db.rows(f"SELECT * FROM {table} WHERE id=?", (record_id,))
    if not rows:
        raise ValueError("No se encontró el registro que se quiere exportar.")

    record = rows[0]
    directory = Path(destination_dir) if destination_dir else Path.home() / "Downloads"
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = directory / f"faustina_{table}_{record_id}_{stamp}.csv"

    def value_for(column: str, value):
        if value is None:
            return ""
        if column.endswith("_cents"):
            return format_currency(int(value))
        if column in {"day", "due_date"}:
            return format_date(value) if value else ""
        if column == "kilos_milli":
            return f"{Decimal(value) / Decimal(1000):.3f}".replace(".", ",")
        return value

    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow([_CSV_FIELD_LABELS.get(column, column) for column in record])
        writer.writerow([value_for(column, value) for column, value in record.items()])
    return path


def _period_label(start: str, end: str) -> str:
    if start == end:
        return format_date(start)
    return f"{format_date(start)} al {format_date(end)}"


def importar_comprobantes_csv(db: Database, source: str | Path) -> int:
    """Import Mis Comprobantes CSV with common Spanish column headings."""
    aliases = {
        "fecha": ("fecha", "fecha comprobante", "fecha de emision"),
        "tipo": ("tipo", "tipo comprobante", "tipo de comprobante", "tipo cbte"),
        "pv": ("pv", "punto de venta", "pto vta"),
        "numero": ("numero", "nro comprobante", "número", "nro desde"),
        "cuit": ("cuit", "nro doc emisor", "documento"),
        "razon": ("razon social", "denominacion emisor", "razón social"),
        "neto": ("neto", "imp neto gravado", "importe neto"),
        "iva105": ("iva 10,5", "iva 10.5", "iva 10,50"),
        "iva21": ("iva 21", "iva 21%"),
        "exento": ("exento", "imp op exentas", "importe exento"),
        "total": ("total", "imp total", "importe total"),
    }

    def normalized(value: str) -> str:
        text = unicodedata.normalize("NFKD", value.strip().lower())
        text = "".join(char for char in text if not unicodedata.combining(char))
        text = text.replace("_", " ").replace(".", "").replace("%", "")
        return " ".join(text.split())

    with open(source, "r", encoding="utf-8-sig", newline="") as stream:
        sample = stream.read(4096)
        stream.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
        except csv.Error:
            dialect = csv.excel
            dialect.delimiter = ";"
        reader = csv.DictReader(stream, dialect=dialect)
        headers = {normalized(key): key for key in (reader.fieldnames or [])}
        columns = {}
        for field, names in aliases.items():
            found = next((headers[name] for name in names if name in headers), None)
            if found:
                columns[field] = found
        required = {"fecha", "tipo", "pv", "numero", "cuit", "razon", "neto", "total"}
        missing = sorted(required - columns.keys())
        if missing:
            raise ValueError(f"El CSV no tiene las columnas necesarias: {', '.join(missing)}.")
        invoices = []
        for line, row in enumerate(reader, start=2):
            try:
                for field in ("tipo", "pv", "numero", "cuit", "razon", "neto", "total"):
                    if not (row.get(columns[field]) or "").strip():
                        raise ValueError(f"Falta completar {field}.")
                raw_day = (row[columns["fecha"]] or "").strip()
                if "/" in raw_day:
                    parts = raw_day.split("/")
                    day = date(int(parts[2]), int(parts[1]), int(parts[0])).isoformat()
                else:
                    day = date.fromisoformat(raw_day[:10]).isoformat()
                value = lambda field: parse_cents(row[columns[field]]) if field in columns and row[columns[field]].strip() else 0
                invoices.append({
                    "day": day,
                    "invoice_type": row[columns["tipo"]].strip(),
                    "point_of_sale": row[columns["pv"]].strip(),
                    "number": row[columns["numero"]].strip(),
                    "cuit": row[columns["cuit"]].strip(),
                    "business_name": row[columns["razon"]].strip(),
                    "net_cents": value("neto"),
                    "vat_105_cents": value("iva105"),
                    "vat_21_cents": value("iva21"),
                    "exempt_cents": value("exento"),
                    "total_cents": value("total"),
                })
            except (ValueError, KeyError) as exc:
                raise ValueError(f"Error en la fila {line}: {exc}") from exc
    try:
        return db.add_invoices(invoices)
    except (ValueError, KeyError) as exc:
        raise ValueError(f"No se pudo guardar la importación: {exc}") from exc


def exportar_xlsx(db: Database, destination: str | Path,
                  start: str | None = None, end: str | None = None) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    start = start or "0001-01-01"
    end = end or "9999-12-31"
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Resumen"
    summary.append(["Faustina Ramirez", "Período", _period_label(start, end)])
    totals = db.period_totals(start, end)
    summary_rows = [
        ("Ventas", totals["sales"]), ("Compras", totals["purchases"]),
        ("Compras de animales (kg)", totals["purchases_kilos"] / 1000),
        ("Gastos", totals["expenses"]),
        ("Ganancia operativa estimada", totals["sales"] - totals["purchases"] - totals["expenses"]),
        ("Ventas efectivo", totals["sales_cash"]), ("Transferencia / QR", totals["sales_transfer"]),
        ("Débito", totals["sales_debit"]), ("Crédito", totals["sales_credit"]),
        ("Fiado", totals["sales_fiado"]),
    ]
    summary.append(["Concepto", "Importe ARS"])
    for label, amount in summary_rows:
        summary.append([label, amount / 100 if label != "Compras de animales (kg)" else amount])
        summary.cell(summary.max_row, 2).number_format = (
            '#,##0.000 "kg"' if label == "Compras de animales (kg)" else '"$" #,##0.00'
        )

    tab_names = [
        "Compras_Animales", "Ventas", "Gastos",
        "Deudas_A_Pagar", "Clientes_Deudores", "Facturas_ARCA",
    ]
    data_sets = db.export_rows(as_of=end)
    for tab in tab_names:
        sheet = workbook.create_sheet(tab)
        rows = data_sets[tab]
        if not rows:
            sheet.append(["Sin registros"])
            continue
        columns = list(rows[0].keys())
        sheet.append(columns)
        for record in rows:
            if "day" in record and not start <= str(record["day"]) <= end:
                continue
            if tab == "Deudas_A_Pagar" and record["balance_cents"] <= 0:
                continue
            if tab == "Clientes_Deudores" and record["balance_cents"] <= 0:
                continue
            sheet.append([record[column] for column in columns])
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor=BLUE.lstrip("#"))
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                key = str(sheet.cell(1, cell.column).value).lower()
                if key.endswith("_cents"):
                    cell.value = (cell.value or 0) / 100
                    cell.number_format = '"$" #,##0.00'
        currency_columns = [
            index for index, name in enumerate(columns, start=1)
            if name.lower().endswith("_cents")
        ]
        if currency_columns and sheet.max_row > 1:
            total_row = sheet.max_row + 1
            sheet.cell(total_row, 1, "TOTAL")
            for index in currency_columns:
                letter = get_column_letter(index)
                sheet.cell(total_row, index, f"=SUM({letter}2:{letter}{total_row - 1})")
                sheet.cell(total_row, index).number_format = '"$" #,##0.00'
            for cell in sheet[total_row]:
                cell.font = Font(bold=True, color=BLUE.lstrip("#"))
        sheet.freeze_panes = "A2"

    for sheet in workbook.worksheets:
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor=BLUE.lstrip("#"))
            cell.alignment = Alignment(vertical="center")
        sheet.freeze_panes = "A2"
        for column in sheet.columns:
            width = min(max(max((len(str(cell.value or "")) for cell in column), default=10) + 2, 12), 36)
            sheet.column_dimensions[get_column_letter(column[0].column)].width = width
    workbook.save(path)
    return path


def _style_table(table, header_color: str = BLUE):
    from reportlab.lib import colors
    from reportlab.platypus import TableStyle

    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(header_color)),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("LEADING", (0, 0), (-1, -1), 11),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#E5DEC9")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FAF8F5")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return table


def _pdf_base(destination: str | Path, title: str, period: str, logo: str | Path | None):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer

    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(path), pagesize=A4, rightMargin=15*mm,
                            leftMargin=15*mm, topMargin=16*mm, bottomMargin=16*mm)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="BrandTitle", parent=styles["Title"],
                              textColor=colors.HexColor(BLUE), fontSize=20, leading=24,
                              alignment=0, spaceAfter=2))
    styles.add(ParagraphStyle(name="Small", parent=styles["Normal"], fontSize=7, leading=9))
    story = []
    if logo and Path(logo).is_file():
        image = Image(str(logo), width=23*mm, height=23*mm, kind="proportional")
        image.hAlign = "LEFT"
        story.extend([image, Spacer(1, 3*mm)])
    story.append(Paragraph(title, styles["BrandTitle"]))
    story.append(Paragraph(period, styles["Normal"]))
    story.append(Spacer(1, 5*mm))
    return path, doc, story, styles


def exportar_cierre_diario(db: Database, destination: str | Path, day: str,
                           opening_cents: int, counted_cents: int,
                           logo: str | Path | None = None, shift: str = "Día") -> Path:
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Table

    closing = db.close_cash(day=day, shift=shift, opening_cents=opening_cents,
                            counted_cents=counted_cents)
    path, doc, story, styles = _pdf_base(destination, "Faustina Ramirez · Cierre diario",
                                          f"{format_date(day)} · Turno {shift}", logo)
    totals = db.cash_summary(day)
    story.append(Paragraph("Resumen de caja", styles["Heading2"]))
    values = [
        ["Concepto", "Importe"],
        ["Efectivo inicial", format_currency(closing["opening_cents"])],
        ["Ventas en efectivo", format_currency(totals["sales_cash"])],
        ["Cobros de clientes en efectivo", format_currency(totals["collections_cash"])],
        ["Pagos, compras y gastos en efectivo", format_currency(-sum(
            row["amount_cents"] for row in db.day_movements(day) if row["amount_cents"] < 0 and row["kind"] != "retiro"))],
        ["Retiros", format_currency(totals["outflows"] - sum(
            -row["amount_cents"] for row in db.day_movements(day)
            if row["amount_cents"] < 0 and row["kind"] != "retiro"))],
        ["Efectivo esperado", format_currency(closing["expected_cents"])],
        ["Efectivo contado", format_currency(closing["counted_cents"])],
        ["Diferencia", format_currency(closing["difference_cents"])],
    ]
    table = Table(values, colWidths=[115*mm, 55*mm], repeatRows=1)
    _style_table(table)
    table.setStyle(__import__("reportlab.platypus", fromlist=["TableStyle"]).TableStyle([
        ("TEXTCOLOR", (0, -1), (-1, -1),
         colors.HexColor(RED if closing["difference_cents"] else BLUE)),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
    ]))
    story.extend([table, Paragraph("Medios de pago", styles["Heading2"])])
    methods = db.rows(
        """SELECT
          COALESCE(SUM(cash_cents),0) cash,
          COALESCE(SUM(transfer_cents),0) transfer,
          COALESCE(SUM(debit_cents),0) debit,
          COALESCE(SUM(credit_cents),0) credit,
          COALESCE(SUM(fiado_cents),0) fiado
          FROM sales WHERE day=?""", (day,)
    )[0]
    collection_methods = {
        row["method"]: row["total_cents"] for row in db.rows(
            """SELECT method,COALESCE(SUM(amount_cents),0) total_cents
               FROM receivable_payments WHERE day=? GROUP BY method""", (day,)
        )
    }
    method_table = Table([
        ["Medio", "Ventas", "Cobros de clientes"],
        ["Efectivo", format_currency(methods["cash"]),
         format_currency(collection_methods.get("efectivo", 0))],
        ["Transferencia / QR", format_currency(methods["transfer"]),
         format_currency(collection_methods.get("transferencia/QR", 0))],
        ["Débito", format_currency(methods["debit"]),
         format_currency(collection_methods.get("debito", 0))],
        ["Crédito", format_currency(methods["credit"]),
         format_currency(collection_methods.get("credito", 0))],
        ["Fiado", format_currency(methods["fiado"]), format_currency(0)],
    ], colWidths=[56*mm, 56*mm, 58*mm])
    _style_table(method_table)
    story.extend([method_table, Paragraph("Ventas por turno", styles["Heading2"])])
    shifts = db.rows(
        "SELECT shift,COALESCE(SUM(total_cents),0) total_cents FROM sales WHERE day=? GROUP BY shift ORDER BY shift",
        (day,),
    )
    shift_data = [["Turno", "Ventas"]]
    shift_data.extend([[row["shift"], format_currency(row["total_cents"])] for row in shifts])
    if len(shift_data) == 1:
        shift_data.append(["Sin ventas", "$ 0,00"])
    story.append(_style_table(Table(shift_data, colWidths=[90*mm, 80*mm], repeatRows=1)))
    story.append(Paragraph("Movimientos de caja", styles["Heading2"]))
    movements = [["Hora/ID", "Movimiento", "Persona", "Detalle", "Importe"]]
    for row in db.day_movements(day):
        movements.append([str(row["id"]), row["kind"], row["person"] or "—",
                          row["concept"] or "—", format_currency(row["amount_cents"])])
    if len(movements) == 1:
        movements.append(["—", "Sin movimientos", "—", "—", "$ 0,00"])
    movement_table = Table(movements, colWidths=[14*mm, 32*mm, 36*mm, 56*mm, 30*mm], repeatRows=1)
    _style_table(movement_table)
    story.extend([movement_table, Paragraph("Vencimientos cercanos", styles["Heading2"])])
    upcoming = [item for item in db.alerts(day) if item["kind"] == "A pagar"]
    due = [["Persona", "Vence", "Saldo", "Estado"]]
    for item in upcoming:
        due.append([item["person"], format_date(item["due_date"]),
                    format_currency(item["amount_cents"]),
                    "Vencida" if item["days"] < 0 else "Hoy" if item["days"] == 0 else f"En {item['days']} días"])
    if len(due) == 1:
        due.append(["Sin pagos próximos", "—", "$ 0,00", "—"])
    due_table = Table(due, colWidths=[65*mm, 35*mm, 40*mm, 40*mm], repeatRows=1)
    _style_table(due_table)
    story.append(due_table)
    doc.build(story)
    return path


def exportar_cierre_mensual(db: Database, destination: str | Path,
                            start: str, end: str, logo: str | Path | None = None) -> Path:
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Table

    path, doc, story, styles = _pdf_base(destination, "Faustina Ramirez · Cierre mensual",
                                          _period_label(start, end), logo)
    totals = db.period_totals(start, end)
    kilos = totals["purchases_kilos"]
    avg_price = int(totals["purchases"] / kilos * 1000) if kilos else 0
    net = totals["sales"] - totals["purchases"] - totals["expenses"]
    summary = [
        ["Indicador", "Resultado"],
        ["Ventas", format_currency(totals["sales"])],
        ["Compras de animales", format_currency(totals["purchases"])],
        ["Kilos comprados", f"{kilos / 1000:.3f} kg"],
        ["Precio promedio de compra", format_currency(avg_price) + " / kg"],
        ["Gastos", format_currency(totals["expenses"])],
        ["Ganancia neta estimada*", format_currency(net)],
    ]
    table = Table(summary, colWidths=[95*mm, 75*mm], repeatRows=1)
    _style_table(table)
    story.extend([Paragraph("Resumen", styles["Heading2"]), table,
                  Paragraph("*Estimación operativa: ventas menos compras y gastos registrados; no reemplaza liquidación impositiva ni contable.", styles["Small"]),
                  Paragraph("Gastos por rubro", styles["Heading2"])])
    expenses = db.rows(
        """SELECT category, SUM(total_cents) total FROM expenses
           WHERE day BETWEEN ? AND ? GROUP BY category ORDER BY total DESC""", (start, end)
    )
    expense_table = [["Rubro", "Importe"]]
    expense_table.extend([[item["category"], format_currency(item["total"])] for item in expenses])
    if len(expense_table) == 1:
        expense_table.append(["Sin gastos registrados", "$ 0,00"])
    story.append(_style_table(Table(expense_table, colWidths=[100*mm, 70*mm], repeatRows=1)))
    story.append(Paragraph("Medios de pago", styles["Heading2"]))
    methods = [["Medio", "Total"], ["Efectivo", format_currency(totals["sales_cash"])],
               ["Transferencia / QR", format_currency(totals["sales_transfer"])],
               ["Débito", format_currency(totals["sales_debit"])],
               ["Crédito", format_currency(totals["sales_credit"])],
               ["Fiado", format_currency(totals["sales_fiado"])]]
    story.append(_style_table(Table(methods, colWidths=[100*mm, 70*mm], repeatRows=1)))
    story.append(Paragraph("Saldos de deudas y clientes", styles["Heading2"]))
    payable = db.rows(
        """SELECT p.person,p.concept,p.due_date,
           p.total_cents-COALESCE(SUM(pp.amount_cents),0) balance_cents
           FROM payables p LEFT JOIN payable_payments pp
           ON pp.payable_id=p.id AND pp.day<=?
           WHERE p.day<=? GROUP BY p.id HAVING balance_cents>0 ORDER BY p.due_date,p.person""",
        (end, end),
    )
    receivable = db.rows(
        """SELECT r.customer,r.concept,r.due_date,
           r.total_cents-COALESCE(SUM(rp.amount_cents),0) balance_cents
           FROM receivables r LEFT JOIN receivable_payments rp
           ON rp.receivable_id=r.id AND rp.day<=?
           WHERE r.day<=? GROUP BY r.id HAVING balance_cents>0 ORDER BY r.due_date,r.customer""",
        (end, end),
    )
    balances = [["Cuenta", "Persona", "Vencimiento", "Saldo"]]
    balances.extend([["A pagar", row["person"], format_date(row["due_date"]) if row["due_date"] else "—",
                      format_currency(row["balance_cents"])] for row in payable])
    balances.extend([["A cobrar", row["customer"], format_date(row["due_date"]) if row["due_date"] else "—",
                      format_currency(row["balance_cents"])] for row in receivable])
    if len(balances) == 1:
        balances.append(["—", "Sin saldos pendientes", "—", "$ 0,00"])
    story.append(_style_table(Table(balances, colWidths=[30*mm, 55*mm, 40*mm, 45*mm], repeatRows=1)))
    story.append(Paragraph("Comprobantes registrados (ARCA)", styles["Heading2"]))
    invoices = db.rows(
        """SELECT COALESCE(SUM(net_cents),0) net,COALESCE(SUM(vat_105_cents),0) vat105,
           COALESCE(SUM(vat_21_cents),0) vat21,COALESCE(SUM(exempt_cents),0) exempt,
           COALESCE(SUM(total_cents),0) total FROM arca_invoices WHERE day BETWEEN ? AND ?""",
        (start, end)
    )[0]
    invoice_table = [["Neto", "IVA 10,5%", "IVA 21%", "Exento", "Total"],
                     [format_currency(invoices["net"]), format_currency(invoices["vat105"]),
                      format_currency(invoices["vat21"]), format_currency(invoices["exempt"]),
                      format_currency(invoices["total"])]]
    story.append(_style_table(Table(invoice_table, colWidths=[34*mm]*5)))
    doc.build(story)
    return path
