"""SQLite persistence and accounting operations for the local application."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
import shutil
import sqlite3
from typing import Any


PAYMENT_METHODS = ("efectivo", "transferencia/QR", "debito", "credito")
ARCA_INVOICE_TYPES = ("A", "B", "C", "NC", "Remito")
ARCA_VAT_RATES = ("10,5%", "21%", "Exento")
DEFAULT_CATEGORIES = {
    "purchase": ("Capón", "Chancha", "Novillo", "Vaca", "Pollo", "Hamburguesa", "Chorizo", "Otros"),
    "expense": (
        "Condimentos", "Electricidad/Cámaras", "Insumos", "Limpieza", "Alquiler",
        "Impuestos/Contador", "Mantenimiento", "Otros",
    ),
}

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS purchases (
    id INTEGER PRIMARY KEY, day TEXT NOT NULL, supplier TEXT NOT NULL,
    category TEXT NOT NULL, kilos_milli INTEGER NOT NULL CHECK(kilos_milli > 0),
    price_per_kg_cents INTEGER NOT NULL CHECK(price_per_kg_cents >= 0),
    total_cents INTEGER NOT NULL CHECK(total_cents >= 0),
    due_date TEXT, paid_cents INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY, day TEXT NOT NULL, person TEXT NOT NULL,
    category TEXT NOT NULL, concept TEXT NOT NULL, total_cents INTEGER NOT NULL,
    due_date TEXT, paid_cents INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sales (
    id INTEGER PRIMARY KEY, day TEXT NOT NULL, shift TEXT NOT NULL,
    total_cents INTEGER NOT NULL CHECK(total_cents >= 0),
    cash_cents INTEGER NOT NULL DEFAULT 0, transfer_cents INTEGER NOT NULL DEFAULT 0,
    debit_cents INTEGER NOT NULL DEFAULT 0, credit_cents INTEGER NOT NULL DEFAULT 0,
    fiado_cents INTEGER NOT NULL DEFAULT 0, customer TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS payables (
    id INTEGER PRIMARY KEY, day TEXT NOT NULL, person TEXT NOT NULL,
    concept TEXT NOT NULL, source_type TEXT NOT NULL, source_id INTEGER NOT NULL,
    total_cents INTEGER NOT NULL, due_date TEXT,
    UNIQUE(source_type, source_id)
);
CREATE TABLE IF NOT EXISTS payable_payments (
    id INTEGER PRIMARY KEY, payable_id INTEGER NOT NULL REFERENCES payables(id),
    day TEXT NOT NULL, amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
    method TEXT NOT NULL, note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS receivables (
    id INTEGER PRIMARY KEY, day TEXT NOT NULL, customer TEXT NOT NULL,
    concept TEXT NOT NULL, total_cents INTEGER NOT NULL,
    due_date TEXT, source_sale_id INTEGER REFERENCES sales(id)
);
CREATE TABLE IF NOT EXISTS receivable_payments (
    id INTEGER PRIMARY KEY, receivable_id INTEGER NOT NULL REFERENCES receivables(id),
    day TEXT NOT NULL, amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
    method TEXT NOT NULL, note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS cash_movements (
    id INTEGER PRIMARY KEY, day TEXT NOT NULL, kind TEXT NOT NULL,
    person TEXT NOT NULL DEFAULT '', concept TEXT NOT NULL DEFAULT '',
    amount_cents INTEGER NOT NULL, method TEXT NOT NULL DEFAULT 'efectivo',
    ref_type TEXT NOT NULL DEFAULT '', ref_id INTEGER
);
CREATE TABLE IF NOT EXISTS cash_closings (
    id INTEGER PRIMARY KEY, day TEXT NOT NULL, shift TEXT NOT NULL,
    opening_cents INTEGER NOT NULL, counted_cents INTEGER NOT NULL,
    expected_cents INTEGER NOT NULL, difference_cents INTEGER NOT NULL,
    UNIQUE(day, shift)
);
CREATE TABLE IF NOT EXISTS yield_records (
    id INTEGER PRIMARY KEY, day TEXT NOT NULL, incoming_kilos_milli INTEGER NOT NULL,
    sold_kilos_milli INTEGER NOT NULL, waste_kilos_milli INTEGER NOT NULL,
    note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS temperatures (
    id INTEGER PRIMARY KEY, day TEXT NOT NULL, chamber_c REAL, display_c REAL,
    note TEXT NOT NULL DEFAULT '', UNIQUE(day)
);
CREATE TABLE IF NOT EXISTS arca_invoices (
    id INTEGER PRIMARY KEY, day TEXT NOT NULL, invoice_type TEXT NOT NULL,
    point_of_sale TEXT NOT NULL, number TEXT NOT NULL, cuit TEXT NOT NULL,
    business_name TEXT NOT NULL, net_cents INTEGER NOT NULL,
    vat_105_cents INTEGER NOT NULL DEFAULT 0, vat_21_cents INTEGER NOT NULL DEFAULT 0,
    exempt_cents INTEGER NOT NULL DEFAULT 0, total_cents INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS arca_invoice_template (
    id INTEGER PRIMARY KEY CHECK(id=1), business_name TEXT NOT NULL,
    cuit TEXT NOT NULL, point_of_sale TEXT NOT NULL, invoice_type TEXT NOT NULL,
    vat_rate TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY,
    category_type TEXT NOT NULL CHECK(category_type IN ('purchase','expense')),
    name TEXT NOT NULL COLLATE NOCASE,
    UNIQUE(category_type,name)
);
CREATE INDEX IF NOT EXISTS idx_payables_due ON payables(due_date);
CREATE INDEX IF NOT EXISTS idx_receivables_due ON receivables(due_date);
CREATE INDEX IF NOT EXISTS idx_cash_day ON cash_movements(day);
CREATE INDEX IF NOT EXISTS idx_sales_day ON sales(day);
"""


def parse_cents(value: Any) -> int:
    """Parse Argentine decimal money into integer centavos without float math."""
    text = str(value).strip().replace("$", "").replace(" ", "")
    if not text:
        raise ValueError("Ingresá un importe.")
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        amount = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("El importe no es válido.") from exc
    if not amount.is_finite() or amount < 0:
        raise ValueError("El importe debe ser un número positivo.")
    return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def parse_kilos_milli(value: Any) -> int:
    text = str(value).strip().replace(",", ".")
    try:
        amount = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("Los kilos no son válidos.") from exc
    if not amount.is_finite() or amount <= 0:
        raise ValueError("Los kilos deben ser mayores que cero.")
    return int((amount * 1000).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def parse_nonnegative_kilos_milli(value: Any) -> int:
    text = str(value).strip().replace(",", ".")
    try:
        amount = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("Los kilos no son válidos.") from exc
    if not amount.is_finite() or amount < 0:
        raise ValueError("Los kilos no pueden ser negativos.")
    return int((amount * 1000).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def parse_date(value: Any) -> str:
    """Accept Argentine DD/MM/YYYY or ISO input and store a normalized ISO date."""
    text = str(value).strip()
    try:
        if "/" in text:
            return date.fromisoformat(
                datetime.strptime(text, "%d/%m/%Y").date().isoformat()
            ).isoformat()
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise ValueError("La fecha debe tener el formato DD/MM/AAAA.") from exc


def calculate_weight_price(kilos_milli: int, price_per_kg_cents: int) -> int:
    return int(
        (Decimal(kilos_milli) * Decimal(price_per_kg_cents) / Decimal(1000))
        .quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.executescript(SCHEMA)
        self.connection.commit()
        self._seed_categories()

    def close(self) -> None:
        self.connection.close()

    def rows(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        return [dict(row) for row in self.connection.execute(sql, params).fetchall()]

    def _seed_categories(self) -> None:
        with self.connection:
            self.connection.executemany(
                "INSERT OR IGNORE INTO categories(category_type,name) VALUES (?,?)",
                [(kind, name) for kind, names in DEFAULT_CATEGORIES.items() for name in names],
            )

    def list_categories(self, category_type: str) -> list[str]:
        if category_type not in DEFAULT_CATEGORIES:
            raise ValueError("El tipo de categoría no es válido.")
        return [
            row["name"] for row in self.rows(
                "SELECT name FROM categories WHERE category_type=? ORDER BY id",
                (category_type,),
            )
        ]

    def add_category(self, category_type: str, name: str) -> str:
        if category_type not in DEFAULT_CATEGORIES:
            raise ValueError("El tipo de categoría no es válido.")
        name = name.strip()
        if not name:
            raise ValueError("Ingresá el nombre de la categoría.")
        if len(name) > 60:
            raise ValueError("La categoría no puede superar los 60 caracteres.")
        with self.connection:
            self.connection.execute(
                "INSERT OR IGNORE INTO categories(category_type,name) VALUES (?,?)",
                (category_type, name),
            )
            row = self.connection.execute(
                "SELECT name FROM categories WHERE category_type=? AND name=?",
                (category_type, name),
            ).fetchone()
        return str(row["name"])

    def _movement(self, day: str, kind: str, amount_cents: int, person: str = "",
                  concept: str = "", method: str = "efectivo",
                  ref_type: str = "", ref_id: int | None = None) -> None:
        self.connection.execute(
            """INSERT INTO cash_movements
               (day,kind,person,concept,amount_cents,method,ref_type,ref_id)
               VALUES (?,?,?,?,?,?,?,?)""",
            (day, kind, person, concept, amount_cents, method, ref_type, ref_id),
        )

    @staticmethod
    def _check_day(day: str, optional: bool = False) -> None:
        if optional and not day:
            return
        try:
            date.fromisoformat(day)
        except (TypeError, ValueError) as exc:
            raise ValueError("La fecha debe tener el formato DD/MM/AAAA.") from exc

    def _create_payable(self, day: str, person: str, concept: str, source_type: str,
                        source_id: int, total_cents: int, due_date: str | None,
                        paid_cents: int = 0, method: str = "efectivo") -> int:
        cursor = self.connection.execute(
            """INSERT INTO payables(day,person,concept,source_type,source_id,total_cents,due_date)
               VALUES (?,?,?,?,?,?,?)""",
            (day, person, concept, source_type, source_id, total_cents, due_date),
        )
        payable_id = int(cursor.lastrowid)
        if paid_cents:
            self.connection.execute(
                "INSERT INTO payable_payments(payable_id,day,amount_cents,method) VALUES (?,?,?,?)",
                (payable_id, day, paid_cents, method),
            )
            if method == "efectivo":
                self._movement(day, "pago", -paid_cents, person, concept, method,
                               "payable", payable_id)
        return payable_id

    def add_purchase(self, *, day: str, supplier: str, category: str, kilos_milli: int,
                     price_per_kg_cents: int, due_date: str | None,
                     paid_cents: int, method: str = "efectivo") -> int:
        total = calculate_weight_price(kilos_milli, price_per_kg_cents)
        self._check_day(day)
        self._check_day(due_date, optional=True)
        if kilos_milli <= 0 or price_per_kg_cents < 0 or paid_cents < 0 or paid_cents > total:
            raise ValueError("El pago no puede superar el total de la compra.")
        if method not in PAYMENT_METHODS:
            raise ValueError("Elegí un medio de pago válido.")
        with self.connection:
            cursor = self.connection.execute(
                """INSERT INTO purchases(day,supplier,category,kilos_milli,price_per_kg_cents,
                   total_cents,due_date,paid_cents) VALUES (?,?,?,?,?,?,?,?)""",
                (day, supplier, category, kilos_milli, price_per_kg_cents, total, due_date, paid_cents),
            )
            row_id = int(cursor.lastrowid)
            self._create_payable(day, supplier, f"Compra de {category}", "purchase",
                                 row_id, total, due_date, paid_cents, method)
        return row_id

    def add_expense(self, *, day: str, person: str, category: str, concept: str,
                    amount_cents: int, due_date: str | None, paid_cents: int,
                    method: str = "efectivo") -> int:
        if amount_cents < 0 or paid_cents > amount_cents:
            raise ValueError("Revisá el importe y el pago.")
        self._check_day(day)
        self._check_day(due_date, optional=True)
        if paid_cents < 0:
            raise ValueError("El pago no puede ser negativo.")
        if method not in PAYMENT_METHODS:
            raise ValueError("Elegí un medio de pago válido.")
        with self.connection:
            cursor = self.connection.execute(
                """INSERT INTO expenses(day,person,category,concept,total_cents,due_date,paid_cents)
                   VALUES (?,?,?,?,?,?,?)""",
                (day, person, category, concept, amount_cents, due_date, paid_cents),
            )
            row_id = int(cursor.lastrowid)
            self._create_payable(day, person, concept or category, "expense",
                                 row_id, amount_cents, due_date, paid_cents, method)
        return row_id

    def add_sale(self, *, day: str, shift: str, cash_cents: int, transfer_cents: int,
                 debit_cents: int, credit_cents: int, fiado_cents: int,
                 customer: str = "", due_date: str | None = None) -> int:
        amounts = (cash_cents, transfer_cents, debit_cents, credit_cents, fiado_cents)
        if any(amount < 0 for amount in amounts):
            raise ValueError("Los importes no pueden ser negativos.")
        self._check_day(day)
        self._check_day(due_date, optional=True)
        if fiado_cents and not customer.strip():
            raise ValueError("Indicá el cliente para registrar una venta fiada.")
        total = sum(amounts)
        if total == 0:
            raise ValueError("Ingresá al menos un importe para la venta.")
        with self.connection:
            cursor = self.connection.execute(
                """INSERT INTO sales(day,shift,total_cents,cash_cents,transfer_cents,debit_cents,
                   credit_cents,fiado_cents,customer) VALUES (?,?,?,?,?,?,?,?,?)""",
                (day, shift, total, *amounts, customer.strip()),
            )
            sale_id = int(cursor.lastrowid)
            if cash_cents:
                self._movement(day, "venta", cash_cents, customer, f"Venta turno {shift}",
                               "efectivo", "sale", sale_id)
            if fiado_cents:
                self.connection.execute(
                    """INSERT INTO receivables(day,customer,concept,total_cents,due_date,source_sale_id)
                       VALUES (?,?,?,?,?,?)""",
                    (day, customer.strip(), f"Venta fiada #{sale_id}", fiado_cents, due_date, sale_id),
                )
        return sale_id

    def add_withdrawal(self, *, day: str, person: str, concept: str, amount_cents: int) -> int:
        self._check_day(day)
        if amount_cents <= 0:
            raise ValueError("El retiro debe ser mayor que cero.")
        with self.connection:
            cursor = self.connection.execute(
                """INSERT INTO cash_movements(day,kind,person,concept,amount_cents,method)
                   VALUES (?,?,?,?,?,'efectivo')""",
                (day, "retiro", person, concept, -amount_cents),
            )
        return int(cursor.lastrowid)

    def pay_payable(self, payable_id: int, *, day: str, amount_cents: int,
                    method: str = "efectivo", note: str = "") -> int:
        if amount_cents <= 0:
            raise ValueError("El pago debe ser mayor que cero.")
        self._check_day(day)
        if method not in PAYMENT_METHODS:
            raise ValueError("Elegí un medio de pago válido.")
        with self.connection:
            payable = self.connection.execute(
                """SELECT p.*, p.total_cents - COALESCE(SUM(pp.amount_cents),0) AS balance
                   FROM payables p LEFT JOIN payable_payments pp ON pp.payable_id=p.id
                   WHERE p.id=? GROUP BY p.id""", (payable_id,)
            ).fetchone()
            if not payable:
                raise ValueError("No se encontró la deuda seleccionada.")
            if amount_cents > payable["balance"]:
                raise ValueError("El pago supera el saldo pendiente.")
            cursor = self.connection.execute(
                "INSERT INTO payable_payments(payable_id,day,amount_cents,method,note) VALUES (?,?,?,?,?)",
                (payable_id, day, amount_cents, method, note),
            )
            source_table = {
                "purchase": "purchases",
                "butcher": "butcher_work",
                "expense": "expenses",
            }.get(payable["source_type"])
            if source_table:
                self.connection.execute(
                    f"UPDATE {source_table} SET paid_cents=paid_cents+? WHERE id=?",
                    (amount_cents, payable["source_id"]),
                )
            if method == "efectivo":
                self._movement(day, "pago", -amount_cents, payable["person"],
                               payable["concept"], method, "payable", payable_id)
        return int(cursor.lastrowid)

    def collect_receivable(self, receivable_id: int, *, day: str, amount_cents: int,
                           method: str = "efectivo", note: str = "") -> int:
        if amount_cents <= 0:
            raise ValueError("El cobro debe ser mayor que cero.")
        self._check_day(day)
        if method not in PAYMENT_METHODS:
            raise ValueError("Elegí un medio de cobro válido.")
        with self.connection:
            receivable = self.connection.execute(
                """SELECT r.*, r.total_cents - COALESCE(SUM(rp.amount_cents),0) AS balance
                   FROM receivables r LEFT JOIN receivable_payments rp ON rp.receivable_id=r.id
                   WHERE r.id=? GROUP BY r.id""", (receivable_id,)
            ).fetchone()
            if not receivable:
                raise ValueError("No se encontró la cuenta del cliente.")
            if amount_cents > receivable["balance"]:
                raise ValueError("El cobro supera el saldo pendiente.")
            cursor = self.connection.execute(
                """INSERT INTO receivable_payments(receivable_id,day,amount_cents,method,note)
                   VALUES (?,?,?,?,?)""",
                (receivable_id, day, amount_cents, method, note),
            )
            if method == "efectivo":
                self._movement(day, "cobro", amount_cents, receivable["customer"],
                               receivable["concept"], method, "receivable", receivable_id)
        return int(cursor.lastrowid)

    def add_yield(self, *, day: str, incoming_kilos_milli: int,
                  sold_kilos_milli: int, waste_kilos_milli: int, note: str = "") -> int:
        if min(incoming_kilos_milli, sold_kilos_milli, waste_kilos_milli) < 0:
            raise ValueError("Los kilos no pueden ser negativos.")
        self._check_day(day)
        with self.connection:
            cursor = self.connection.execute(
                """INSERT INTO yield_records(day,incoming_kilos_milli,sold_kilos_milli,
                   waste_kilos_milli,note) VALUES (?,?,?,?,?)""",
                (day, incoming_kilos_milli, sold_kilos_milli, waste_kilos_milli, note),
            )
        return int(cursor.lastrowid)

    def add_temperature(self, *, day: str, chamber_c: float | None,
                        display_c: float | None, note: str = "") -> int:
        self._check_day(day)
        with self.connection:
            self.connection.execute(
                """INSERT INTO temperatures(day,chamber_c,display_c,note) VALUES (?,?,?,?)
                   ON CONFLICT(day) DO UPDATE SET chamber_c=excluded.chamber_c,
                   display_c=excluded.display_c,note=excluded.note""",
                (day, chamber_c, display_c, note),
            )
        row = self.connection.execute("SELECT id FROM temperatures WHERE day=?", (day,)).fetchone()
        return int(row["id"])

    def add_invoice(self, *, day: str, invoice_type: str, point_of_sale: str,
                    number: str, cuit: str, business_name: str, net_cents: int,
                    vat_105_cents: int, vat_21_cents: int, exempt_cents: int,
                    total_cents: int) -> int:
        self._check_day(day)
        if min(net_cents, vat_105_cents, vat_21_cents, exempt_cents, total_cents) < 0:
            raise ValueError("Los importes del comprobante no pueden ser negativos.")
        with self.connection:
            cursor = self.connection.execute(
                """INSERT INTO arca_invoices(day,invoice_type,point_of_sale,number,cuit,
                   business_name,net_cents,vat_105_cents,vat_21_cents,exempt_cents,total_cents)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (day, invoice_type, point_of_sale, number, cuit, business_name,
                 net_cents, vat_105_cents, vat_21_cents, exempt_cents, total_cents),
            )
        return int(cursor.lastrowid)

    def add_invoices(self, invoices: list[dict[str, Any]]) -> int:
        for invoice in invoices:
            self._check_day(invoice["day"])
            values = (
                invoice["net_cents"], invoice["vat_105_cents"], invoice["vat_21_cents"],
                invoice["exempt_cents"], invoice["total_cents"],
            )
            if min(values) < 0:
                raise ValueError("Los importes del comprobante no pueden ser negativos.")
        with self.connection:
            self.connection.executemany(
                """INSERT INTO arca_invoices(day,invoice_type,point_of_sale,number,cuit,
                   business_name,net_cents,vat_105_cents,vat_21_cents,exempt_cents,total_cents)
                   VALUES (:day,:invoice_type,:point_of_sale,:number,:cuit,:business_name,
                   :net_cents,:vat_105_cents,:vat_21_cents,:exempt_cents,:total_cents)""",
                invoices,
            )
        return len(invoices)

    def get_arca_invoice_template(self) -> dict[str, str] | None:
        rows = self.rows(
            """SELECT business_name,cuit,point_of_sale,invoice_type,vat_rate
               FROM arca_invoice_template WHERE id=1"""
        )
        return rows[0] if rows else None

    def save_arca_invoice_template(self, *, business_name: str, cuit: str,
                                   point_of_sale: str, invoice_type: str,
                                   vat_rate: str) -> None:
        values = {
            "business_name": business_name.strip(),
            "cuit": cuit.strip(),
            "point_of_sale": point_of_sale.strip(),
            "invoice_type": invoice_type.strip(),
            "vat_rate": vat_rate.strip(),
        }
        if not all(values[key] for key in ("business_name", "cuit", "point_of_sale")):
            raise ValueError("Completá proveedor, CUIT y punto de venta para guardar la plantilla.")
        if values["invoice_type"] not in ARCA_INVOICE_TYPES:
            raise ValueError("Elegí un tipo de comprobante válido.")
        if values["vat_rate"] not in ARCA_VAT_RATES:
            raise ValueError("Elegí una alícuota de IVA válida.")
        with self.connection:
            self.connection.execute(
                """INSERT INTO arca_invoice_template
                   (id,business_name,cuit,point_of_sale,invoice_type,vat_rate)
                   VALUES (1,:business_name,:cuit,:point_of_sale,:invoice_type,:vat_rate)
                   ON CONFLICT(id) DO UPDATE SET business_name=excluded.business_name,
                   cuit=excluded.cuit,point_of_sale=excluded.point_of_sale,
                   invoice_type=excluded.invoice_type,vat_rate=excluded.vat_rate""",
                values,
            )

    def clear_arca_invoice_template(self) -> None:
        with self.connection:
            self.connection.execute("DELETE FROM arca_invoice_template WHERE id=1")

    def balances_payable(self) -> list[dict[str, Any]]:
        return self.rows(
            """SELECT p.id,p.day,p.person,p.concept,p.due_date,p.total_cents,
               COALESCE(SUM(pp.amount_cents),0) AS paid_cents,
               p.total_cents-COALESCE(SUM(pp.amount_cents),0) AS balance_cents
               FROM payables p LEFT JOIN payable_payments pp ON pp.payable_id=p.id
               GROUP BY p.id HAVING balance_cents>0 ORDER BY p.due_date,p.person"""
        )

    def balances_receivable(self) -> list[dict[str, Any]]:
        return self.rows(
            """SELECT r.id,r.day,r.customer,r.concept,r.due_date,r.total_cents,
               COALESCE(SUM(rp.amount_cents),0) AS paid_cents,
               r.total_cents-COALESCE(SUM(rp.amount_cents),0) AS balance_cents
               FROM receivables r LEFT JOIN receivable_payments rp ON rp.receivable_id=r.id
               GROUP BY r.id HAVING balance_cents>0 ORDER BY r.due_date,r.customer"""
        )

    def alerts(self, today: str | None = None) -> list[dict[str, Any]]:
        today = today or date.today().isoformat()
        result = []
        for kind, records, name_key in (
            ("A pagar", self.balances_payable(), "person"),
            ("A cobrar", self.balances_receivable(), "customer"),
        ):
            for record in records:
                due = record["due_date"]
                if due is None:
                    continue
                days = (date.fromisoformat(due) - date.fromisoformat(today)).days
                if days <= 7:
                    result.append({
                        "kind": kind, "person": record[name_key],
                        "amount_cents": record["balance_cents"], "due_date": due,
                        "days": days,
                    })
        return sorted(result, key=lambda item: (item["days"], item["due_date"]))

    def cash_summary(self, day: str) -> dict[str, int]:
        sums = self.connection.execute(
            """SELECT COALESCE(SUM(amount_cents),0) FROM cash_movements
               WHERE day=? AND method='efectivo'""", (day,)
        ).fetchone()[0]
        sales = self.connection.execute(
            "SELECT COALESCE(SUM(cash_cents),0) FROM sales WHERE day=?", (day,)
        ).fetchone()[0]
        collections = self.connection.execute(
            """SELECT COALESCE(SUM(rp.amount_cents),0) FROM receivable_payments rp
               WHERE rp.day=? AND rp.method='efectivo'""", (day,)
        ).fetchone()[0]
        outflows = self.connection.execute(
            """SELECT COALESCE(SUM(-amount_cents),0) FROM cash_movements
               WHERE day=? AND amount_cents<0""", (day,)
        ).fetchone()[0]
        return {"sales_cash": sales, "collections_cash": collections,
                "net_movements": sums, "outflows": outflows}

    def day_movements(self, day: str) -> list[dict[str, Any]]:
        return self.rows("SELECT * FROM cash_movements WHERE day=? ORDER BY id", (day,))

    def close_cash(self, *, day: str, shift: str, opening_cents: int,
                   counted_cents: int) -> dict[str, int]:
        self._check_day(day)
        if min(opening_cents, counted_cents) < 0:
            raise ValueError("La apertura y el efectivo contado no pueden ser negativos.")
        movement_total = self.connection.execute(
            """SELECT COALESCE(SUM(amount_cents),0) FROM cash_movements
               WHERE day=? AND method='efectivo'""", (day,)
        ).fetchone()[0]
        expected = opening_cents + movement_total
        difference = counted_cents - expected
        with self.connection:
            self.connection.execute(
                """INSERT INTO cash_closings(day,shift,opening_cents,counted_cents,
                   expected_cents,difference_cents) VALUES (?,?,?,?,?,?)
                   ON CONFLICT(day,shift) DO UPDATE SET opening_cents=excluded.opening_cents,
                   counted_cents=excluded.counted_cents,expected_cents=excluded.expected_cents,
                   difference_cents=excluded.difference_cents""",
                (day, shift, opening_cents, counted_cents, expected, difference),
            )
        return {"opening_cents": opening_cents, "expected_cents": expected,
                "counted_cents": counted_cents, "difference_cents": difference}

    def period_totals(self, start: str, end: str) -> dict[str, Any]:
        def scalar(sql: str, args: tuple) -> int:
            return int(self.connection.execute(sql, args).fetchone()[0] or 0)
        return {
            "sales": scalar("SELECT COALESCE(SUM(total_cents),0) FROM sales WHERE day BETWEEN ? AND ?", (start, end)),
            "sales_cash": scalar("SELECT COALESCE(SUM(cash_cents),0) FROM sales WHERE day BETWEEN ? AND ?", (start, end)),
            "sales_transfer": scalar("SELECT COALESCE(SUM(transfer_cents),0) FROM sales WHERE day BETWEEN ? AND ?", (start, end)),
            "sales_debit": scalar("SELECT COALESCE(SUM(debit_cents),0) FROM sales WHERE day BETWEEN ? AND ?", (start, end)),
            "sales_credit": scalar("SELECT COALESCE(SUM(credit_cents),0) FROM sales WHERE day BETWEEN ? AND ?", (start, end)),
            "sales_fiado": scalar("SELECT COALESCE(SUM(fiado_cents),0) FROM sales WHERE day BETWEEN ? AND ?", (start, end)),
            "purchases": scalar("SELECT COALESCE(SUM(total_cents),0) FROM purchases WHERE day BETWEEN ? AND ?", (start, end)),
            "purchases_kilos": scalar("SELECT COALESCE(SUM(kilos_milli),0) FROM purchases WHERE day BETWEEN ? AND ?", (start, end)),
            "expenses": scalar("SELECT COALESCE(SUM(total_cents),0) FROM expenses WHERE day BETWEEN ? AND ?", (start, end)),
            "withdrawals": -scalar("SELECT COALESCE(SUM(amount_cents),0) FROM cash_movements WHERE day BETWEEN ? AND ? AND kind='retiro'", (start, end)),
            "receipts": scalar("SELECT COALESCE(SUM(amount_cents),0) FROM receivable_payments WHERE day BETWEEN ? AND ?", (start, end)),
        }

    def backup(self, backup_dir: str | Path, keep: int = 30) -> Path:
        destination_dir = Path(backup_dir)
        destination_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        destination = destination_dir / f"faustina_{stamp}.db"
        target = sqlite3.connect(destination)
        try:
            self.connection.backup(target)
        finally:
            target.close()
        backups = list(destination_dir.glob("faustina_*.db"))
        backups.extend(destination_dir.glob("chazinado_*.db"))
        backups.sort(key=lambda item: item.stat().st_mtime, reverse=True)
        for old in backups[keep:]:
            old.unlink()
        return destination

    def restore(self, source: str | Path) -> None:
        source_path = Path(source)
        if not source_path.is_file():
            raise ValueError("No se encontró el archivo de respaldo.")
        if source_path.resolve() == self.path.resolve():
            raise ValueError("Elegí un archivo de respaldo distinto de la base que está abierta.")
        check = sqlite3.connect(f"{source_path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            valid = check.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            tables = {row[0] for row in check.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )}
            foreign_key_errors = check.execute("PRAGMA foreign_key_check").fetchall()
            required_tables = {
                "purchases", "expenses", "sales", "payables",
                "payable_payments", "receivables", "receivable_payments",
                "cash_movements", "cash_closings", "yield_records", "temperatures",
                "arca_invoices",
            }
            if not valid or foreign_key_errors or not required_tables.issubset(tables):
                raise ValueError("El archivo no parece ser un respaldo válido de Faustina Ramirez.")
        finally:
            check.close()
        staging = self.path.with_suffix(".restore.tmp")
        shutil.copy2(source_path, staging)
        self.connection.close()
        try:
            staging.replace(self.path)
        except OSError:
            self.connection = sqlite3.connect(self.path)
            self.connection.row_factory = sqlite3.Row
            self.connection.execute("PRAGMA foreign_keys = ON")
            raise
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.executescript(SCHEMA)
        self.connection.commit()
        self._seed_categories()

    def export_rows(self, as_of: str | None = None) -> dict[str, list[dict[str, Any]]]:
        if as_of is not None:
            self._check_day(as_of)
        queries = {
            "Compras_Animales": "SELECT * FROM purchases ORDER BY day,id",
            "Ventas": "SELECT * FROM sales ORDER BY day,id",
            "Gastos": "SELECT * FROM expenses ORDER BY day,id",
            "Deudas_A_Pagar": """SELECT p.*,COALESCE(SUM(pp.amount_cents),0) paid_cents,
                p.total_cents-COALESCE(SUM(pp.amount_cents),0) balance_cents FROM payables p
                LEFT JOIN payable_payments pp ON pp.payable_id=p.id
                AND (? IS NULL OR pp.day<=?)
                WHERE (? IS NULL OR p.day<=?) GROUP BY p.id ORDER BY p.due_date""",
            "Clientes_Deudores": """SELECT r.*,COALESCE(SUM(rp.amount_cents),0) paid_cents,
                r.total_cents-COALESCE(SUM(rp.amount_cents),0) balance_cents FROM receivables r
                LEFT JOIN receivable_payments rp ON rp.receivable_id=r.id
                AND (? IS NULL OR rp.day<=?)
                WHERE (? IS NULL OR r.day<=?) GROUP BY r.id ORDER BY r.due_date""",
            "Facturas_ARCA": "SELECT * FROM arca_invoices ORDER BY day,id",
        }
        result = {}
        for name, sql in queries.items():
            params = (as_of, as_of, as_of, as_of) if name in {
                "Deudas_A_Pagar", "Clientes_Deudores"
            } else ()
            result[name] = self.rows(sql, params)
        return result
