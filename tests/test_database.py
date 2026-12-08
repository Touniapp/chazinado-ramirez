import csv
from pathlib import Path
import tempfile
import unittest

from database import Database, calculate_weight_price, parse_cents, parse_date, parse_kilos_milli
from reportes import (
    exportar_cierre_diario, exportar_cierre_mensual, exportar_registro_csv,
    exportar_xlsx, importar_comprobantes_csv,
)
from ui.app import FaustinaApp


class DatabaseAccountingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = Database(self.root / "test.db")

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def test_exact_argentine_currency_and_weight_calculation(self):
        self.assertEqual(parse_cents("1.250,50"), 125050)
        self.assertEqual(parse_cents("1250.50"), 125050)
        self.assertEqual(parse_kilos_milli("12,375"), 12375)
        self.assertEqual(calculate_weight_price(12375, 120050), 1485619)
        with self.assertRaises(ValueError):
            parse_cents("-2,00")
        self.assertEqual(parse_date("08/12/2026"), "2026-12-08")
        with self.assertRaises(ValueError):
            parse_date("31/02/2026")

    def test_purchase_debt_and_partial_payment_are_not_double_counted(self):
        purchase_id = self.db.add_purchase(
            day="2026-12-01", supplier="Frigorífico Sur", category="Media res",
            kilos_milli=100000, price_per_kg_cents=50000,
            due_date="2026-12-10", paid_cents=1000000,
        )
        payable = next(row for row in self.db.balances_payable() if row["person"] == "Frigorífico Sur")
        self.assertEqual(payable["total_cents"], 5000000)
        self.assertEqual(payable["balance_cents"], 4000000)
        snapshot_before_payment = self.db.export_rows(as_of="2026-12-01")["Deudas_A_Pagar"][0]
        self.assertEqual(snapshot_before_payment["balance_cents"], 4000000)
        self.assertEqual(len(self.db.day_movements("2026-12-01")), 1)
        self.db.pay_payable(payable["id"], day="2026-12-02", amount_cents=500000)
        snapshot = self.db.export_rows(as_of="2026-12-01")["Deudas_A_Pagar"][0]
        self.assertEqual(snapshot["balance_cents"], 4000000)
        updated = self.db.balances_payable()[0]
        self.assertEqual(updated["balance_cents"], 3500000)
        purchase = self.db.rows("SELECT paid_cents FROM purchases WHERE id=?", (purchase_id,))[0]
        self.assertEqual(purchase["paid_cents"], 1500000)
        self.assertEqual(self.db.cash_summary("2026-12-02")["net_movements"], -500000)
        with self.assertRaisesRegex(ValueError, "supera"):
            self.db.pay_payable(payable["id"], day="2026-12-02", amount_cents=4000000)
        self.assertEqual(self.db.connection.execute(
            "SELECT COUNT(*) FROM payable_payments WHERE payable_id=?", (payable["id"],)
        ).fetchone()[0], 2)

    def test_fiado_and_partial_collection_only_add_cash_when_paid_in_cash(self):
        self.db.add_sale(day="2026-12-03", shift="Mañana", cash_cents=250000,
                         transfer_cents=100000, debit_cents=0, credit_cents=0,
                         fiado_cents=500000, customer="Ana Pérez")
        receivable = self.db.balances_receivable()[0]
        self.assertEqual(receivable["balance_cents"], 500000)
        self.assertEqual(self.db.cash_summary("2026-12-03")["net_movements"], 250000)
        self.db.collect_receivable(receivable["id"], day="2026-12-04",
                                   amount_cents=200000, method="transferencia/QR")
        self.assertEqual(self.db.cash_summary("2026-12-04")["net_movements"], 0)
        self.db.collect_receivable(receivable["id"], day="2026-12-05", amount_cents=100000)
        self.assertEqual(self.db.cash_summary("2026-12-05")["net_movements"], 100000)
        self.assertEqual(self.db.balances_receivable()[0]["balance_cents"], 200000)

    def test_expense_balances_keep_payment_history_and_month_totals(self):
        self.db.add_expense(day="2026-12-06", person="Cooperativa", category="Electricidad/Cámaras",
            concept="Luz", amount_cents=300000, due_date="2026-12-10", paid_cents=100000)
        debt = self.db.balances_payable()[0]
        self.db.pay_payable(debt["id"], day="2026-12-07", amount_cents=50000,
                            method="transferencia/QR", note="Pago parcial")
        totals = self.db.period_totals("2026-12-01", "2026-12-31")
        self.assertEqual(totals["expenses"], 300000)
        self.assertNotIn("butcher", totals)
        self.assertEqual(self.db.balances_payable()[0]["balance_cents"], 150000)
        self.assertEqual(self.db.rows("SELECT COUNT(*) count FROM payable_payments")[0]["count"], 2)

    def test_due_alerts_cover_overdue_today_and_three_and_seven_day_windows(self):
        for person, due_date in (
            ("Vencida", "2026-12-01"),
            ("Hoy", "2026-12-08"),
            ("Tres días", "2026-12-11"),
            ("Siete días", "2026-12-15"),
            ("Fuera de aviso", "2026-12-16"),
        ):
            self.db.add_expense(
                day="2026-12-01", person=person, category="Otros",
                concept="Cuenta", amount_cents=10000, due_date=due_date, paid_cents=0,
            )
        self.db.add_expense(
            day="2026-12-01", person="Ya pagada", category="Otros",
            concept="Cuenta", amount_cents=10000, due_date="2026-12-08", paid_cents=10000,
        )

        alerts = self.db.alerts("2026-12-08")
        payable_alerts = [row for row in alerts if row["kind"] == "A pagar"]
        self.assertEqual(
            [(row["person"], row["days"]) for row in payable_alerts],
            [("Vencida", -7), ("Hoy", 0), ("Tres días", 3), ("Siete días", 7)],
        )
        self.assertTrue(all(row["amount_cents"] == 10000 for row in payable_alerts))

    def test_alert_copy_and_field_guidance_are_plain_and_actionable(self):
        app = object.__new__(FaustinaApp)
        self.assertEqual(app._alert_status(-2), "Vencida hace 2 días")
        self.assertIn("próximos 3 días", app._alert_status(3))
        self.assertIn("próximos 7 días", app._alert_status(7))
        self.assertEqual(app._field_icon({"key": "due", "label": "Vence"}), "⏰")
        self.assertIn("00001-00000123", app._field_guidance({"key": "number", "label": "Número"}))

    def test_dashboard_cards_reflow_to_two_columns_at_narrow_width(self):
        class FakeCard:
            def __init__(self):
                self.position = None

            def grid_configure(self, **kwargs):
                self.position = (kwargs["row"], kwargs["column"])

        class FakeGrid:
            def __init__(self):
                self.weights = {}

            def grid_columnconfigure(self, column, weight):
                self.weights[column] = weight

        app = object.__new__(FaustinaApp)
        app.metric_cards = [FakeCard() for _ in range(4)]
        app.metric_area = FakeGrid()
        FaustinaApp._layout_dashboard_metrics(app, type("Event", (), {"width": 760})())
        self.assertEqual([card.position for card in app.metric_cards],
                         [(0, 0), (0, 1), (1, 0), (1, 1)])
        self.assertEqual(app.metric_area.weights, {0: 1, 1: 1, 2: 0, 3: 0})
        FaustinaApp._layout_dashboard_metrics(app, type("Event", (), {"width": 1000})())
        self.assertEqual([card.position for card in app.metric_cards],
                         [(0, 0), (0, 1), (1, 0), (1, 1)])
        self.assertEqual(app.metric_area.weights, {0: 1, 1: 1, 2: 0, 3: 0})
        FaustinaApp._layout_dashboard_metrics(app, type("Event", (), {"width": 1300})())
        self.assertEqual([card.position for card in app.metric_cards],
                         [(0, 0), (0, 1), (0, 2), (0, 3)])
        self.assertEqual(app.metric_area.weights, {0: 1, 1: 1, 2: 1, 3: 1})

    def test_footer_summarizes_local_database_backup_and_due_alerts(self):
        from datetime import date

        class FakeLabel:
            def __init__(self):
                self.options = {}

            def configure(self, **kwargs):
                self.options.update(kwargs)

        class FakeVariable:
            def set(self, value):
                self.value = value

        self.db.add_expense(
            day=date.today().isoformat(), person="Proveedor",
            category="Otros", concept="Cuenta", amount_cents=50000,
            due_date=date.today().isoformat(), paid_cents=0,
        )
        app = object.__new__(FaustinaApp)
        app.db = self.db
        app.last_backup = self.root / "respaldo.db"
        app.backup_text = FakeVariable()
        app.footer_info_labels = {
            key: FakeLabel() for key in ("database", "backup", "alerts")
        }

        FaustinaApp._update_footer(app)

        self.assertIn(str(self.db.path), app.footer_info_labels["database"].options["text"])
        self.assertEqual(app.footer_info_labels["backup"].options["text"], "Respaldo: respaldo.db")
        self.assertIn("1 hoy", app.footer_info_labels["alerts"].options["text"])
        self.assertEqual(app.footer_info_labels["alerts"].options["foreground"], "#C81E1E")
        self.assertEqual(app.backup_text.value, "Último respaldo: respaldo.db")

    def test_cash_closing_and_automatic_backup_restore(self):
        self.db.add_sale(day="2026-12-06", shift="Tarde", cash_cents=120000,
                         transfer_cents=0, debit_cents=0, credit_cents=0, fiado_cents=0)
        self.db.add_withdrawal(day="2026-12-06", person="Dueño", concept="Retiro", amount_cents=20000)
        closing = self.db.close_cash(day="2026-12-06", shift="Día",
                                     opening_cents=50000, counted_cents=150000)
        self.assertEqual(closing["expected_cents"], 150000)
        self.assertEqual(closing["difference_cents"], 0)
        backup = self.db.backup(self.root / "backups with spaces")
        self.assertTrue(backup.name.startswith("faustina_"))
        self.db.add_sale(day="2026-12-07", shift="Noche", cash_cents=30000,
                         transfer_cents=0, debit_cents=0, credit_cents=0, fiado_cents=0)
        self.db.restore(backup)
        self.assertEqual(self.db.connection.execute("SELECT COUNT(*) FROM sales").fetchone()[0], 1)

    def test_inline_arca_invoice_uses_template_defaults(self):
        class FieldValue:
            def __init__(self, value):
                self.value = value

            def get(self):
                return self.value

        app = object.__new__(FaustinaApp)
        app.db = self.db
        app.invoice_template_vars = {
            "business_name": FieldValue("Proveedor habitual"),
            "cuit": FieldValue("30123456789"),
            "point_of_sale": FieldValue("0003"),
            "invoice_type": FieldValue("A"),
            "vat_rate": FieldValue("10,5%"),
        }
        FaustinaApp._quick_save_invoice(app, {
            "day": "05/12/2026", "number": "42", "net": "1.000,00",
            "vat_amount": "105,00", "total": "1.105,00",
        }, {})
        invoice = self.db.rows("SELECT * FROM arca_invoices")[0]
        self.assertEqual(invoice["business_name"], "Proveedor habitual")
        self.assertEqual(invoice["vat_105_cents"], 10500)
        self.assertEqual(invoice["vat_21_cents"], 0)
        self.assertEqual(invoice["total_cents"], 110500)


    def test_report_exports_and_arca_csv_import(self):
        csv_path = self.root / "arca.csv"
        with csv_path.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.writer(stream, delimiter=";")
            writer.writerow(["Fecha", "Tipo", "Pto. Vta.", "Nro. Desde",
                             "Nro Doc. Emisor", "Denominación Emisor", "Imp. Neto Gravado",
                             "IVA 10,5%", "IVA 21%", "Imp. Op. Exentas", "Imp. Total"])
            writer.writerow(["05/12/2026", "Factura A", "0001", "00000042", "30123456789",
                             "Proveedor SA", "1.000,00", "105,00", "0,00", "0,00", "1.105,00"])
        self.assertEqual(importar_comprobantes_csv(self.db, csv_path), 1)
        self.db.add_sale(day="2026-12-05", shift="Mañana", cash_cents=500000,
                         transfer_cents=0, debit_cents=0, credit_cents=0, fiado_cents=0)
        self.db.connection.execute("DROP TABLE yield_records")
        self.db.connection.execute("DROP TABLE temperatures")
        self.db.connection.commit()
        self.assertNotIn("Rinde_Mermas", self.db.export_rows())
        self.assertNotIn("Pagos_Carneador", self.db.export_rows())
        xlsx = exportar_xlsx(self.db, self.root / "libro.xlsx", "2026-12-01", "2026-12-31")
        from openpyxl import load_workbook
        book = load_workbook(xlsx, read_only=True)
        self.assertEqual(book.sheetnames, [
            "Resumen", "Compras_Animales", "Ventas", "Gastos",
            "Deudas_A_Pagar", "Clientes_Deudores", "Facturas_ARCA",
        ])
        try:
            self.assertEqual(book["Resumen"]["A1"].value, "Faustina Ramirez")
            self.assertEqual(book["Facturas_ARCA"].max_row, 3)
            self.assertEqual(book["Facturas_ARCA"]["A3"].value, "TOTAL")
            self.assertEqual(book["Facturas_ARCA"]["K3"].value, "=SUM(K2:K2)")
        finally:
            book.close()
        logo = Path(__file__).resolve().parents[1] / "assets" / "logo.png"
        daily = exportar_cierre_diario(self.db, self.root / "daily.pdf", "2026-12-05", 0, 500000, logo)
        monthly = exportar_cierre_mensual(self.db, self.root / "monthly.pdf",
                                          "2026-12-01", "2026-12-31", logo)
        self.assertGreater(daily.stat().st_size, 500)
        self.assertGreater(monthly.stat().st_size, 500)

    def test_saved_records_can_be_exported_as_argentine_csv(self):
        sale_id = self.db.add_sale(
            day="2026-12-08", shift="Tarde", cash_cents=125050,
            transfer_cents=0, debit_cents=0, credit_cents=0, fiado_cents=0,
        )
        destination = self.root / "Descargas"
        class ExportToggle:
            def __init__(self, value):
                self.value = value

            def get(self):
                return self.value

        app = object.__new__(FaustinaApp)
        app.db = self.db
        app.csv_export_enabled = ExportToggle(False)
        app.csv_download_dir = destination
        self.assertEqual(
            FaustinaApp._csv_export_result(app, ("sales", sale_id), "Venta guardada."),
            ("Venta guardada.", False),
        )
        self.assertFalse(destination.exists())

        app.csv_export_enabled.value = True
        feedback, failed = FaustinaApp._csv_export_result(
            app, ("sales", sale_id), "Venta guardada."
        )
        self.assertFalse(failed)
        self.assertIn("CSV descargado", feedback)
        path = next(destination.glob("faustina_sales_*.csv"))
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream, delimiter=";"))
        self.assertEqual(rows[0][:4], ["ID", "Fecha", "Turno", "Total"])
        self.assertEqual(rows[1][1:4], ["08/12/2026", "Tarde", "$ 1.250,50"])

        with self.assertRaises(ValueError):
            exportar_registro_csv(
                self.db, "payables; DROP TABLE sales", sale_id, destination
            )

    def test_invalid_csv_does_not_partially_import_invoices(self):
        source = self.root / "bad.csv"
        with source.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.writer(stream, delimiter=";")
            writer.writerow(["Fecha", "Tipo", "Punto de venta", "Número", "CUIT",
                             "Razón social", "Neto", "Total"])
            writer.writerow(["05/12/2026", "A", "1", "1", "20123456789", "Uno", "100", "121"])
            writer.writerow(["fecha-mala", "A", "1", "2", "20123456789", "Dos", "100", "121"])
        with self.assertRaisesRegex(ValueError, "fila 3"):
            importar_comprobantes_csv(self.db, source)
        self.assertEqual(self.db.connection.execute(
            "SELECT COUNT(*) FROM arca_invoices"
        ).fetchone()[0], 0)

    def test_arca_invoice_template_persists_and_can_be_cleared(self):
        template = {
            "business_name": "Proveedor habitual",
            "cuit": "30123456789",
            "point_of_sale": "0003",
            "invoice_type": "A",
            "vat_rate": "10,5%",
        }
        self.db.save_arca_invoice_template(**template)
        self.db.close()
        self.db = Database(self.root / "test.db")
        self.assertEqual(self.db.get_arca_invoice_template(), template)
        with self.assertRaisesRegex(ValueError, "alícuota"):
            self.db.save_arca_invoice_template(**{**template, "vat_rate": "7%"})
        self.db.clear_arca_invoice_template()
        self.assertIsNone(self.db.get_arca_invoice_template())

    def test_restoring_older_backup_creates_new_local_tables(self):
        self.db.connection.execute("DROP TABLE arca_invoice_template")
        self.db.connection.execute("DROP TABLE categories")
        self.db.connection.commit()
        old_backup = self.db.backup(self.root / "old-backups")
        upgraded = Database(self.db.path)
        upgraded.add_category("purchase", "Cordero")
        upgraded.save_arca_invoice_template(
            business_name="Proveedor nuevo", cuit="30123456789",
            point_of_sale="0001", invoice_type="A", vat_rate="21%",
        )
        upgraded.close()
        self.db.restore(old_backup)
        self.assertIsNone(self.db.get_arca_invoice_template())
        self.assertIn("Condimentos", self.db.list_categories("expense"))

    def test_new_database_omits_butcher_module_but_restore_keeps_legacy_records(self):
        tables = {row[0] for row in self.db.connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        self.assertNotIn("butcher_work", tables)
        self.db.connection.execute(
            """CREATE TABLE butcher_work (
               id INTEGER PRIMARY KEY, day TEXT, butcher TEXT, concept TEXT,
               animals INTEGER, kilos_milli INTEGER, rate_cents INTEGER,
               total_cents INTEGER, due_date TEXT, paid_cents INTEGER)"""
        )
        self.db.connection.execute(
            """INSERT INTO butcher_work VALUES
               (1,'2026-12-01','Luis','Faena',1,10000,20000,20000,NULL,20000)"""
        )
        self.db.connection.commit()
        backup = self.db.backup(self.root / "legacy-backups")
        self.db.restore(backup)
        self.assertEqual(
            self.db.rows("SELECT butcher FROM butcher_work")[0]["butcher"], "Luis"
        )

    def test_custom_categories_are_local_and_scoped_by_module(self):
        self.assertIn("Capón", self.db.list_categories("purchase"))
        self.assertIn("Condimentos", self.db.list_categories("expense"))
        self.assertEqual(self.db.add_category("purchase", "Cordero"), "Cordero")
        self.assertEqual(self.db.add_category("purchase", "cordero"), "Cordero")
        self.assertNotIn("Cordero", self.db.list_categories("expense"))
        self.db.close()
        self.db = Database(self.root / "test.db")
        self.assertIn("Cordero", self.db.list_categories("purchase"))
        with self.assertRaisesRegex(ValueError, "nombre"):
            self.db.add_category("expense", " ")


if __name__ == "__main__":
    unittest.main()
