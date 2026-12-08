"""Ventana principal de escritorio, orientada a tareas diarias de caja."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from app_paths import data_directory, fallback_logo, resource_path
from database import (
    ARCA_INVOICE_TYPES, ARCA_VAT_RATES, Database, PAYMENT_METHODS,
    DEFAULT_CATEGORIES, calculate_weight_price, parse_cents, parse_date, parse_kilos_milli,
)
from reportes import (
    exportar_cierre_diario, exportar_cierre_mensual, exportar_xlsx,
    exportar_registro_csv, importar_comprobantes_csv,
)
from theme import (
    BG, BLUE, FONT, FONT_SMALL, FONT_TITLE, GOLD, GREEN, MUTED, RED,
    SURFACE, TEXT, format_currency, format_date,
)


PURCHASE_CATEGORIES = list(DEFAULT_CATEGORIES["purchase"])
EXPENSE_CATEGORIES = list(DEFAULT_CATEGORIES["expense"])
PAGE_LABELS = {
    "Deudas a pagar": "A quién le debo",
    "Clientes deudores": "Quién me debe",
}
FIELD_ICONS = {
    "day": "📅",
    "due": "⏰",
    "person": "👤",
    "supplier": "👤",
    "customer": "👤",
    "butcher": "👤",
    "selected": "👤",
    "category": "🏷️",
    "amount": "💵",
    "price": "🧮",
    "paid": "💵",
    "opening": "💵",
    "counted": "💵",
    "net": "💵",
    "vat_amount": "💵",
    "total": "💵",
    "rate": "💵",
    "number": "🧾",
    "method": "💳",
    "kilos": "⚖️",
    "animals": "⚖️",
    "shift": "🕒",
    "concept": "📝",
    "note": "📝",
    "state": "🔖",
    "business_name": "👤",
    "cuit": "🪪",
    "point_of_sale": "🏪",
    "invoice_type": "🧾",
    "vat_rate": "％",
}


class FaustinaApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Faustina Ramirez · Caja y administración")
        screen_width = max(800, root.winfo_screenwidth() - 32)
        screen_height = max(560, root.winfo_screenheight() - 80)
        width = min(1320, screen_width)
        height = min(850, screen_height)
        root.geometry(f"{width}x{height}")
        root.minsize(min(1060, width), min(700, height))
        self.root.configure(bg=BG)
        self.data_dir = data_directory()
        self.backup_dir = self.data_dir / "backups"
        self.pdf_dir = self.data_dir / "reportes_pdf"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db = Database(self.data_dir / "chazinado_ramirez.db")
        self.last_backup = self.db.backup(self.backup_dir)
        self.logo_path = resource_path("assets/logo.png")
        if not self.logo_path.is_file():
            self.logo_path = fallback_logo(self.data_dir / "logo_respaldo.png")
        self.selected_page = "Inicio"
        self.period_kind = tk.StringVar(value="Día")
        self.period_date = tk.StringVar(value=date.today().strftime("%d/%m/%Y"))
        self.status_text = tk.StringVar(value="Listo para cargar.")
        self.backup_text = tk.StringVar(value=f"Último respaldo: {self.last_backup.name}")
        self.csv_export_enabled = tk.BooleanVar(value=True)
        self.csv_download_dir = Path.home() / "Downloads"
        self.frames: dict[str, ttk.Frame] = {}
        self.page_contents: dict[str, ttk.Frame] = {}
        self.page_scroll_canvases: dict[str, tk.Canvas] = {}
        self.quick_forms: dict[str, dict] = {}
        self._configure_style()
        self._build_shell()
        self.show_page("Inicio")
        self.refresh_all()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after_idle(self._notify_urgent_payables)

    def _configure_style(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", font=FONT, background=BG, foreground=TEXT)
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=SURFACE, relief="solid", borderwidth=1)
        style.configure("TLabel", background=BG, foreground=TEXT, font=FONT)
        style.configure("Muted.TLabel", foreground=MUTED, font=FONT_SMALL)
        style.configure("Title.TLabel", font=FONT_TITLE, foreground=BLUE)
        style.configure("CardValue.TLabel", font=("Segoe UI", 22, "bold"), foreground=BLUE, background=SURFACE)
        style.configure("CardTitle.TLabel", font=FONT_SMALL, foreground=MUTED, background=SURFACE)
        style.configure("Footer.TFrame", background="#F0EDE7")
        style.configure("FooterStatus.TLabel", background="#F0EDE7", foreground=GREEN,
                        font=("Segoe UI", 13, "bold"))
        style.configure("FooterInfo.TLabel", background="#F0EDE7", foreground=TEXT,
                        font=("Segoe UI", 12))
        style.configure("Template.TLabelframe", background="#FFFDF8", bordercolor=GOLD,
                        relief="solid", borderwidth=2, padding=10)
        style.configure("Template.TLabelframe.Label", background=BG, foreground=BLUE,
                        font=("Segoe UI", 13, "bold"))
        style.configure("Template.TFrame", background="#FFFDF8")
        style.configure("Template.TLabel", background="#FFFDF8", foreground=TEXT,
                        font=("Segoe UI", 13, "bold"))
        style.configure("TemplateMuted.TLabel", background="#FFFDF8", foreground=MUTED,
                        font=FONT_SMALL)
        style.configure("Alert.TLabelframe", background="#FFF5E7", bordercolor=GOLD,
                        relief="solid", borderwidth=1, padding=8)
        style.configure("Alert.TLabelframe.Label", background=BG, foreground=RED,
                        font=("Segoe UI", 13, "bold"))
        style.configure("Alert.TLabel", background="#FFF5E7", foreground=TEXT,
                        font=("Segoe UI", 13))
        style.configure("TButton", font=("Segoe UI", 14, "bold"), padding=(15, 11))
        style.configure("Small.TButton", font=("Segoe UI", 12, "bold"), padding=(9, 6))
        style.configure("Period.TButton", font=("Segoe UI", 12, "bold"), padding=(10, 7))
        style.configure("Primary.TButton", background=BLUE, foreground="white")
        style.map("Primary.TButton", background=[("active", "#183B91")])
        style.configure("Danger.TButton", background=RED, foreground="white")
        style.map("Danger.TButton", background=[("active", "#A91515")])
        style.configure("Nav.TButton", anchor="w", padding=(15, 10), font=("Segoe UI", 14))
        style.map("Nav.TButton", background=[("active", "#EAE6DE")])
        style.configure("Treeview", font=("Segoe UI", 13), rowheight=46, padding=(7, 6),
                        background=SURFACE, fieldbackground=SURFACE, foreground=TEXT)
        style.configure("Treeview.Heading", font=("Segoe UI", 13, "bold"),
                        background="#F0EDE7", foreground=BLUE, padding=(10, 13))
        style.configure("TEntry", padding=(10, 10), fieldbackground=SURFACE, foreground=TEXT)
        style.configure("TCombobox", padding=(10, 10), fieldbackground=SURFACE,
                        foreground=TEXT, background=SURFACE, arrowcolor=BLUE)
        style.map("TCombobox",
                  foreground=[("readonly", TEXT), ("!disabled", TEXT)],
                  fieldbackground=[("readonly", SURFACE), ("!disabled", SURFACE)],
                  selectforeground=[("readonly", TEXT)],
                  selectbackground=[("readonly", SURFACE)])

    def _build_shell(self):
        self.root.grid_columnconfigure(1, weight=1)
        self.root.grid_rowconfigure(0, weight=1)
        self.main_area = ttk.Frame(self.root, padding=(22, 16, 22, 10))
        self.main_area.grid(row=0, column=1, sticky="nsew")
        self.main_area.grid_rowconfigure(1, weight=1)
        self.main_area.grid_columnconfigure(0, weight=1)

        self.sidebar = tk.Frame(self.root, bg=BLUE, width=288)
        self.sidebar.grid(row=0, column=0, sticky="ns")
        self.sidebar.grid_propagate(False)

        logo_holder = tk.Frame(self.sidebar, bg=BLUE, height=110)
        logo_holder.pack(fill="x", pady=(10, 2))
        logo_holder.pack_propagate(False)
        try:
            image = tk.PhotoImage(file=str(self.logo_path))
            scale = max(1, image.width() // 90, image.height() // 90)
            image = image.subsample(scale, scale)
            self.logo_image = image
            tk.Label(logo_holder, image=image, bg=BLUE).pack(pady=5)
        except tk.TclError:
            mark = tk.Canvas(logo_holder, width=76, height=76, bg=BLUE, highlightthickness=0)
            mark.create_oval(5, 5, 71, 71, fill=GOLD, outline="#F4D38D", width=3)
            mark.create_text(38, 38, text="FR", fill=BLUE, font=("Segoe UI", 18, "bold"))
            mark.pack(pady=8)
        tk.Label(self.sidebar, text="FAUSTINA\nRAMIREZ", bg=BLUE, fg="white",
                 font=("Segoe UI", 15, "bold"), justify="center").pack(pady=(0, 10))
        self.nav_buttons = {}
        for label in [
            "Inicio", "Compras", "Ventas y caja", "Gastos",
            "Deudas a pagar", "Clientes deudores", "Facturas ARCA", "Reportes y copias",
        ]:
            button = tk.Button(
                self.sidebar, text=PAGE_LABELS.get(label, label), anchor="w", padx=18, pady=7,
                relief="flat", borderwidth=0, bg=BLUE, fg="#FFFFFF",
                activebackground="#26478D", activeforeground="white",
                font=("Segoe UI", 14), command=lambda name=label: self.show_page(name),
            )
            button.pack(fill="x", padx=8, pady=1)
            self.nav_buttons[label] = button

        header = ttk.Frame(self.main_area)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        header.grid_columnconfigure(0, weight=1)
        self.page_title = ttk.Label(header, text="Inicio", style="Title.TLabel")
        self.page_title.grid(row=0, column=0, sticky="w")
        self.status_label = ttk.Label(header, textvariable=self.backup_text, style="Muted.TLabel")
        self.status_label.grid(row=0, column=1, sticky="e")
        self.period_bar = self._period_controls(header)
        def reflow_header(event):
            narrow = event.width < 720
            self.page_title.grid(
                row=0, column=0, columnspan=2 if narrow else 1, sticky="w"
            )
            self.status_label.grid(
                row=1 if narrow else 0,
                column=0 if narrow else 1,
                columnspan=2 if narrow else 1,
                sticky="w" if narrow else "e",
                pady=(3, 0) if narrow else 0,
            )
            self.period_bar.grid(
                row=2 if narrow else 1, column=0, columnspan=2, sticky="ew",
                pady=(8, 0),
            )

        header.bind("<Configure>", reflow_header, add="+")
        self.content = ttk.Frame(self.main_area)
        self.content.grid(row=1, column=0, sticky="nsew")
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)
        footer = ttk.Frame(self.main_area, style="Footer.TFrame", padding=(10, 7))
        footer.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        footer.grid_columnconfigure(0, weight=1)
        self.footer_status_label = ttk.Label(
            footer, textvariable=self.status_text, style="FooterStatus.TLabel",
            wraplength=900,
        )
        self.footer_status_label.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 4))
        details = ttk.Frame(footer, style="Footer.TFrame")
        details.grid(row=1, column=0, sticky="ew")
        self.footer_info_labels = {}
        for column, key in enumerate(("database", "backup", "alerts")):
            cell = ttk.Frame(details, style="Footer.TFrame")
            cell.grid(row=0, column=column, sticky="ew", padx=(0, 12))
            details.grid_columnconfigure(column, weight=(2, 1, 1)[column])
            label = ttk.Label(
                cell, style="FooterInfo.TLabel", wraplength=220, justify="left"
            )
            label.pack(fill="x", anchor="w")
            self.footer_info_labels[key] = label
            self._bind_responsive_wrap(label, cell, min_width=120)
        self._update_footer()
        self._build_pages()

    def _build_pages(self):
        for name in [
            "Inicio", "Compras", "Ventas y caja", "Gastos",
            "Deudas a pagar", "Clientes deudores", "Facturas ARCA", "Reportes y copias",
        ]:
            frame = ttk.Frame(self.content)
            frame.grid(row=0, column=0, sticky="nsew")
            self.frames[name] = frame
            frame.grid_rowconfigure(0, weight=1)
            frame.grid_columnconfigure(0, weight=1)
            canvas = tk.Canvas(frame, bg=BG, highlightthickness=0, borderwidth=0)
            scrollbar = ttk.Scrollbar(frame, orient="vertical", command=canvas.yview)
            canvas.configure(yscrollcommand=scrollbar.set)
            canvas.grid(row=0, column=0, sticky="nsew")
            scrollbar.grid(row=0, column=1, sticky="ns")
            body = ttk.Frame(canvas)
            window = canvas.create_window((0, 0), window=body, anchor="nw")
            body.bind(
                "<Configure>",
                lambda _event, target=canvas: target.configure(scrollregion=target.bbox("all")),
            )
            canvas.bind(
                "<Configure>",
                lambda event, target=canvas, item=window:
                    target.itemconfigure(item, width=event.width),
            )
            self.page_contents[name] = body
            self.page_scroll_canvases[name] = canvas
        self._build_dashboard()
        self._build_purchases()
        self._build_sales()
        self._build_expenses()
        self._build_balances("Deudas a pagar")
        self._build_balances("Clientes deudores")
        self._build_invoices()
        self._build_reports()
        self.root.bind_all("<MouseWheel>", self._scroll_page_with_wheel, add="+")

    def _scroll_page_with_wheel(self, event):
        if event.widget.winfo_class() in ("Treeview", "TCombobox"):
            return None
        widget = event.widget
        try:
            while widget is not self.root:
                if isinstance(widget, tk.Canvas):
                    if widget in self.page_scroll_canvases.values() and widget is not self.page_scroll_canvases.get(self.selected_page):
                        return None
                    if widget.cget("yscrollcommand"):
                        widget.yview_scroll(int(-event.delta / 120), "units")
                        return "break"
                if widget is self.root:
                    break
                parent = widget.winfo_parent()
                if not parent:
                    break
                widget = self.root.nametowidget(parent)
        except (tk.TclError, KeyError):
            return None
        return None

    def show_page(self, name: str):
        self.selected_page = name
        self.page_title.configure(text=PAGE_LABELS.get(name, name))
        self.frames[name].tkraise()
        canvas = self.page_scroll_canvases.get(name)
        if canvas is not None:
            canvas.yview_moveto(0)
        for label, button in self.nav_buttons.items():
            button.configure(bg="#26478D" if label == name else BLUE,
                             font=("Segoe UI", 14, "bold" if label == name else "normal"))
        self.refresh_page(name)

    def _section_header(self, parent, title: str, action: str, command):
        top = ttk.Frame(parent)
        top.pack(fill="x", pady=(0, 12))
        top.grid_columnconfigure(0, weight=1)
        heading = ttk.Label(top, text=f"{self._section_icon(title)} {title}", style="Title.TLabel")
        heading.grid(row=0, column=0, sticky="w")
        button = ttk.Button(top, text=action, style="Primary.TButton", command=command)
        button.grid(row=0, column=1, sticky="e")

        def reflow(event):
            button.grid(row=1 if event.width < 620 else 0,
                        column=0 if event.width < 620 else 1,
                        sticky="w" if event.width < 620 else "e",
                        pady=(5, 0) if event.width < 620 else 0)

        top.bind("<Configure>", reflow, add="+")

    def _make_table(self, parent, columns: list[tuple[str, str, int]], height: int = 12):
        container = ttk.Frame(parent)
        container.pack(fill="both", expand=True)
        names = [item[0] for item in columns]
        tree = ttk.Treeview(container, columns=names, show="headings", height=height)
        for key, title, width in columns:
            tree.heading(key, text=title)
            tree.column(key, width=width, minwidth=80, anchor="w")
        vertical = ttk.Scrollbar(container, orient="vertical", command=tree.yview)
        horizontal = ttk.Scrollbar(container, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        vertical.pack(side="right", fill="y")
        horizontal.pack(side="bottom", fill="x")
        tree.pack(side="left", fill="both", expand=True)
        return tree

    def _quick_panel(self, parent, form_key: str, fields: list[dict],
                     save_action, success: str, title: str = "Carga rápida",
                     columns: int = 3):
        panel = ttk.LabelFrame(parent, text=title, padding=14)
        panel.pack(fill="x", pady=(0, 12))
        for column in range(columns):
            panel.grid_columnconfigure(column, weight=1)
        variables, widgets, blocks, option_maps = {}, {}, {}, {}
        error_text = tk.StringVar(value="")

        for index, field in enumerate(fields):
            key = field["key"]
            cell = ttk.Frame(panel)
            row, column = divmod(index, columns)
            cell.grid(row=row, column=column, sticky="ew", padx=6, pady=5)
            cell.grid_columnconfigure(0, weight=1)
            ttk.Label(cell, text=f"{self._field_icon(field)} {field['label']}"
                      + (" *" if field.get("required") else ""),
                      font=("Segoe UI", 13, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 3))
            variable = tk.StringVar(value=field.get("default", ""))
            variables[key] = variable

            values = []
            if field.get("options_source"):
                options = field["options_source"]()
                if isinstance(options, dict):
                    option_maps[key] = options
                values = list(options)
            elif field.get("suggestions_source"):
                values = self._name_values(*field["suggestions_source"])
            elif field.get("options") is not None:
                values = field["options"]

            if field.get("options") is not None or field.get("options_source") or field.get("suggestions_source"):
                widget = ttk.Combobox(
                    cell, textvariable=variable, values=values,
                    state="readonly" if field.get("readonly") or field.get("options") is not None else "normal",
                    font=("Segoe UI", 14), style="TCombobox",
                )
            else:
                widget = ttk.Entry(cell, textvariable=variable, font=("Segoe UI", 14))
            widget.grid(row=1, column=0, sticky="ew", ipady=3)
            widget.bind("<Return>", self._quick_submit_binding(form_key))
            widgets[key], blocks[key] = widget, cell
            guidance = self._field_guidance(field)
            if guidance:
                hint = ttk.Label(
                    cell, text=guidance, style="Muted.TLabel",
                    wraplength=240, justify="left",
                )
                hint.grid(row=2, column=0, sticky="w", pady=(3, 0))
                self._bind_responsive_wrap(hint, cell, min_width=120)
            if field.get("category_type"):
                def category_added(name, target_form=form_key, target_variable=variable):
                    self._refresh_quick_panel(target_form)
                    target_variable.set(name)

                ttk.Button(
                    cell, text="+ Nueva categoría", style="Small.TButton",
                    command=lambda current=field, callback=category_added:
                        self._prompt_add_category(current["category_type"], callback),
                ).grid(row=3, column=0, sticky="w", pady=(4, 0))

        button_row = (len(fields) + columns - 1) // columns
        csv_checkbox = ttk.Checkbutton(
            panel, text="Descargar CSV automáticamente al guardar",
            variable=self.csv_export_enabled,
        )
        csv_checkbox.grid(
            row=button_row, column=0, columnspan=columns,
            sticky="w", padx=6, pady=(5, 0),
        )
        message = ttk.Label(panel, textvariable=error_text, foreground=RED,
                            wraplength=700, font=FONT_SMALL)
        message.grid(
            row=button_row + 1, column=0, columnspan=columns - 1,
            sticky="w", padx=6, pady=(7, 0),
        )
        save_button = ttk.Button(panel, text="Guardar rápido", style="Primary.TButton")
        save_button.grid(
            row=button_row + 1, column=columns - 1,
            sticky="e", padx=6, pady=(5, 0),
        )
        current_columns = {"value": columns}

        def reflow(event):
            width = event.width
            if columns == 5:
                visible_columns = 5 if width >= 1120 else 3 if width >= 700 else 2 if width >= 440 else 1
            else:
                visible_columns = 3 if width >= 850 else 2 if width >= 560 else 1
            if visible_columns == current_columns["value"]:
                return
            current_columns["value"] = visible_columns
            for column_index in range(max(columns, visible_columns)):
                panel.grid_columnconfigure(
                    column_index, weight=1 if column_index < visible_columns else 0
                )
            for field_index, current_field in enumerate(fields):
                blocks[current_field["key"]].grid_configure(
                    row=field_index // visible_columns,
                    column=field_index % visible_columns,
                )
            button_row = (len(fields) + visible_columns - 1) // visible_columns
            csv_checkbox.grid_configure(
                row=button_row, column=0, columnspan=visible_columns,
            )
            if visible_columns == 1:
                message.grid_configure(
                    row=button_row + 1, column=0, columnspan=1, sticky="w",
                    padx=6, pady=(7, 0),
                )
                save_button.grid_configure(
                    row=button_row + 2, column=0, sticky="ew", padx=6, pady=(5, 0)
                )
            else:
                message.grid_configure(
                    row=button_row + 1, column=0, columnspan=visible_columns - 1,
                    sticky="w", padx=6, pady=(7, 0),
                )
                save_button.grid_configure(
                    row=button_row + 1, column=visible_columns - 1,
                    sticky="e", padx=6, pady=(5, 0),
                )

        panel.bind("<Configure>", reflow, add="+")
        self._bind_responsive_wrap(message, panel, min_width=180)

        form_data = {
            "fields": fields, "variables": variables, "widgets": widgets,
            "blocks": blocks, "option_maps": option_maps, "message": error_text,
            "save_action": save_action, "success": success,
        }
        self.quick_forms[form_key] = form_data

        def update_visibility(*_args):
            for field in fields:
                condition = field.get("show_when")
                if not condition:
                    continue
                visible = variables[condition["field"]].get() == condition["value"]
                if visible:
                    blocks[field["key"]].grid()
                else:
                    blocks[field["key"]].grid_remove()
                    variables[field["key"]].set("")

        for field in fields:
            condition = field.get("show_when")
            if condition:
                variables[condition["field"]].trace_add("write", update_visibility)
            if field.get("key") in ("state", "method"):
                widgets[field["key"]].bind("<<ComboboxSelected>>", update_visibility, add="+")
        update_visibility()

        def submit(_event=None):
            values = {key: variable.get().strip() for key, variable in variables.items()}
            missing = []
            for field in fields:
                required = field.get("required", False)
                required_when = field.get("required_when")
                if required_when:
                    required = values.get(required_when["field"]) == required_when["value"]
                if required and not values[field["key"]]:
                    missing.append(field["label"])
            if missing:
                error_text.set("Completá: " + ", ".join(missing))
                return "break"
            try:
                saved_record = save_action(values, option_maps)
            except (ValueError, sqlite3.Error, OSError) as exc:
                error_text.set(str(exc))
                self._set_status(f"No se guardó: {exc}", error=True)
                return "break"

            for field in fields:
                if field.get("clear_on_save", True):
                    variables[field["key"]].set(field.get("default", ""))
            update_visibility()
            feedback, csv_error = self._csv_export_result(saved_record, success)
            error_text.set(feedback)
            self._set_status(feedback, error=csv_error)
            self.refresh_all()
            return "break"

        form_data["submit"] = submit
        save_button.configure(command=submit)
        return panel

    def _csv_export_result(self, saved_record, success: str) -> tuple[str, bool]:
        if not saved_record or not self.csv_export_enabled.get():
            return success, False
        table, record_id = saved_record
        try:
            path = exportar_registro_csv(
                self.db, table, record_id, self.csv_download_dir
            )
        except (ValueError, sqlite3.Error, OSError) as exc:
            return (
                f"{success} El registro quedó guardado, pero no se pudo generar "
                f"el CSV: {exc}",
                True,
            )
        return f"{success} CSV descargado: {path.name}", False

    def _quick_submit_binding(self, form_key: str):
        def submit(_event):
            form = self.quick_forms.get(form_key)
            if form:
                return form["submit"]()
            return "break"
        return submit

    def _refresh_quick_panel(self, form_key: str):
        form = self.quick_forms.get(form_key)
        if not form:
            return
        for field in form["fields"]:
            key = field["key"]
            if field.get("suggestions_source"):
                values = self._name_values(*field["suggestions_source"])
                form["widgets"][key].configure(values=values)
            elif field.get("options_source"):
                options = field["options_source"]()
                if isinstance(options, dict):
                    form["option_maps"][key] = options
                form["widgets"][key].configure(values=list(options))

    def _prompt_add_category(self, category_type: str, on_saved):
        name = simpledialog.askstring(
            "Nueva categoría", "Escribí el nombre de la categoría:", parent=self.root
        )
        if name is None:
            return
        try:
            saved_name = self.db.add_category(category_type, name)
        except (ValueError, sqlite3.Error) as exc:
            messagebox.showerror("No se pudo guardar la categoría", str(exc), parent=self.root)
            self._set_status(f"No se guardó la categoría: {exc}", error=True)
            return
        on_saved(saved_name)
        self._set_status(f"Categoría «{saved_name}» guardada para futuras cargas.")

    def _period_controls(self, parent):
        bar = ttk.Frame(parent)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        label = ttk.Label(bar, text="Consultar:", font=("Segoe UI", 12, "bold"))
        label.grid(row=0, column=0, sticky="w", padx=(0, 5))
        kind = ttk.Combobox(bar, textvariable=self.period_kind, state="readonly",
                            values=["Día", "Semana", "Mes"], width=10)
        kind.grid(row=0, column=1, sticky="ew", padx=3)
        kind.bind("<<ComboboxSelected>>", lambda _event: self.refresh_period())
        previous = ttk.Button(
            bar, text="◀ Anterior", style="Period.TButton",
            command=lambda: self.move_period(-1),
        )
        previous.grid(row=0, column=2, padx=4)
        entry = ttk.Entry(bar, textvariable=self.period_date, width=14)
        entry.grid(row=0, column=3, sticky="ew", padx=3)
        entry.bind("<Return>", lambda _event: self.refresh_period())
        following = ttk.Button(
            bar, text="Siguiente ▶", style="Period.TButton",
            command=lambda: self.move_period(1),
        )
        following.grid(row=0, column=4, padx=4)
        help_label = ttk.Label(bar, text="Fecha: DD/MM/AAAA", style="Muted.TLabel")
        help_label.grid(row=0, column=5, sticky="w", padx=(6, 0))

        def reflow(event):
            for column in range(6):
                bar.grid_columnconfigure(column, weight=0)
            if event.width < 620:
                label.grid(row=0, column=0, sticky="w", padx=(0, 5))
                kind.grid(row=0, column=1, sticky="ew", padx=3)
                entry.grid(row=0, column=2, sticky="ew", padx=3)
                previous.grid(row=1, column=0, sticky="w", padx=(0, 4), pady=(4, 0))
                following.grid(row=1, column=1, sticky="w", padx=4, pady=(4, 0))
                help_label.grid(
                    row=1, column=2, sticky="w", padx=(6, 0), pady=(4, 0)
                )
                bar.grid_columnconfigure(2, weight=1)
            elif event.width < 760:
                label.grid(row=0, column=0, sticky="w", padx=(0, 5))
                kind.grid(row=0, column=1, sticky="ew", padx=3)
                previous.grid(row=0, column=2, padx=4)
                entry.grid(row=0, column=3, sticky="ew", padx=3)
                following.grid(row=0, column=4, padx=4)
                help_label.grid(
                    row=1, column=0, columnspan=5, sticky="w", padx=0, pady=(3, 0)
                )
                bar.grid_columnconfigure(3, weight=1)
            else:
                label.grid(row=0, column=0, sticky="w", padx=(0, 5))
                kind.grid(row=0, column=1, sticky="ew", padx=3)
                previous.grid(row=0, column=2, padx=4)
                entry.grid(row=0, column=3, sticky="ew", padx=3)
                following.grid(row=0, column=4, padx=4)
                help_label.grid(row=0, column=5, sticky="w", padx=(6, 0))
                bar.grid_columnconfigure(3, weight=1)

        bar.bind("<Configure>", reflow, add="+")
        return bar

    def period_range(self):
        try:
            current = date.fromisoformat(parse_date(self.period_date.get()))
        except ValueError as exc:
            raise ValueError("La fecha debe escribirse como DD/MM/AAAA.") from exc
        if self.period_kind.get() == "Día":
            return current.isoformat(), current.isoformat()
        if self.period_kind.get() == "Semana":
            start = current - timedelta(days=current.weekday())
            return start.isoformat(), (start + timedelta(days=6)).isoformat()
        start = current.replace(day=1)
        next_month = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        return start.isoformat(), (next_month - timedelta(days=1)).isoformat()

    def move_period(self, step: int):
        try:
            current = date.fromisoformat(parse_date(self.period_date.get()))
        except ValueError as exc:
            self._set_status(str(exc), error=True)
            return
        if self.period_kind.get() == "Día":
            current += timedelta(days=step)
        elif self.period_kind.get() == "Semana":
            current += timedelta(days=7 * step)
        else:
            current = current.replace(day=1)
            if step > 0:
                current = (current.replace(day=28) + timedelta(days=4)).replace(day=1)
            else:
                current = (current - timedelta(days=1)).replace(day=1)
        self.period_date.set(current.strftime("%d/%m/%Y"))
        self.refresh_period()

    def refresh_period(self):
        self.refresh_dashboard()
        if self.selected_page != "Inicio":
            self.refresh_page(self.selected_page)

    def _build_dashboard(self):
        frame = self.page_contents["Inicio"]
        self.metric_area = ttk.Frame(frame)
        self.metric_area.pack(fill="x", pady=(0, 14))
        self.metric_labels = {}
        self.metric_cards = []
        for i, key in enumerate(["sales", "purchases", "expenses", "net"]):
            card = ttk.Frame(self.metric_area, style="Card.TFrame", padding=(15, 12))
            card.grid(row=0, column=i, sticky="ew", padx=(0, 10))
            self.metric_cards.append(card)
            self.metric_area.grid_columnconfigure(i, weight=1)
            title = {"sales": "Ventas del período", "purchases": "Compras", "expenses": "Gastos",
                     "net": "Resultado estimado"}[key]
            ttk.Label(card, text=title, style="CardTitle.TLabel").pack(anchor="w")
            value = ttk.Label(card, text="$ 0,00", style="CardValue.TLabel")
            value.pack(anchor="w", pady=(6, 0))
            self.metric_labels[key] = value
        self.metric_area.bind("<Configure>", self._layout_dashboard_metrics, add="+")
        tools = ttk.Frame(frame)
        tools.pack(fill="x", pady=(0, 10))
        buttons = [
            ttk.Button(tools, text="Cargar venta", style="Primary.TButton",
                       command=self.open_sale_form),
            ttk.Button(tools, text="Registrar retiro", command=self.open_withdrawal_form),
            ttk.Button(tools, text="Cerrar caja y descargar PDF",
                       command=self.open_daily_close),
        ]
        for index, button in enumerate(buttons):
            button.grid(row=0, column=index, sticky="w", padx=(0, 8), pady=(0, 6))

        def reflow_tools(event):
            columns = 3 if event.width >= 940 else 2 if event.width >= 560 else 1
            for index, button in enumerate(buttons):
                button.grid_configure(row=index // columns, column=index % columns)
            for column in range(3):
                tools.grid_columnconfigure(column, weight=1 if column < columns else 0)

        tools.bind("<Configure>", reflow_tools, add="+")
        self.dashboard_alert_panel = ttk.LabelFrame(
            frame, text="⏰ Deudas próximas a vencer", style="Alert.TLabelframe"
        )
        self.dashboard_alert_text = tk.StringVar(value="")
        self.dashboard_alert_label = ttk.Label(
            self.dashboard_alert_panel, textvariable=self.dashboard_alert_text,
            style="Alert.TLabel", justify="left", wraplength=950,
        )
        self.dashboard_alert_label.pack(fill="x")
        self._bind_responsive_wrap(self.dashboard_alert_label, frame)
        ttk.Label(frame, text="⏰ Pagos por vencer · vencidos, hoy y próximos 7 días",
                  font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=(8, 8))
        self.alert_table = self._make_table(frame, [
            ("kind", "Tipo", 130), ("person", "Persona", 220),
            ("amount", "Monto", 140), ("due", "Vencimiento", 130), ("state", "Estado", 160),
        ], height=5)

    def _bind_responsive_wrap(self, label, parent, min_width=280):
        def resize(event):
            label.configure(wraplength=max(min_width, event.width - 24))

        parent.bind("<Configure>", resize, add="+")

    def _layout_dashboard_metrics(self, event):
        columns = 4 if event.width >= 1200 else 2
        for index, card in enumerate(self.metric_cards):
            card.grid_configure(
                row=index // columns, column=index % columns,
                padx=(0, 10), pady=(0, 8),
            )
        for column in range(4):
            self.metric_area.grid_columnconfigure(column, weight=1 if column < columns else 0)

    def refresh_dashboard(self):
        try:
            start, end = self.period_range()
        except ValueError as exc:
            self._set_status(str(exc), error=True)
            return
        totals = self.db.period_totals(start, end)
        values = {
            "sales": totals["sales"], "purchases": totals["purchases"],
            "expenses": totals["expenses"],
            "net": totals["sales"] - totals["purchases"] - totals["expenses"],
        }
        for key, value in values.items():
            self.metric_labels[key].configure(text=format_currency(value))
        payable_alerts = self._payable_alerts(7)
        if payable_alerts:
            self.dashboard_alert_text.set(self._alert_banner_text(payable_alerts))
            self.dashboard_alert_panel.pack(
                fill="x", pady=(0, 8), before=self.alert_table.master
            )
        else:
            self.dashboard_alert_panel.pack_forget()
        for item in self.alert_table.get_children():
            self.alert_table.delete(item)
        for row in self.db.alerts():
            self.alert_table.insert("", "end", values=(row["kind"], row["person"],
                format_currency(row["amount_cents"]), format_date(row["due_date"]),
                self._alert_status(row["days"])))
        self._update_footer()

    def _section_icon(self, title: str) -> str:
        normalized = title.casefold()
        if "compra" in normalized:
            return "🛒"
        if "venta" in normalized or "caja" in normalized:
            return "💰"
        if "gasto" in normalized:
            return "🧾"
        if "deuda" in normalized or "debo" in normalized or "debe" in normalized:
            return "⏰"
        if "factura" in normalized or "comprobante" in normalized:
            return "🧾"
        if "cliente" in normalized:
            return "👤"
        if "reporte" in normalized:
            return "📊"
        return "📋"

    def _field_icon(self, field: dict) -> str:
        icon = FIELD_ICONS.get(field["key"])
        if icon:
            return icon
        label = field["label"].casefold()
        if any(word in label for word in ("fecha", "día")):
            return "📅"
        if any(word in label for word in ("vence", "vencimiento")):
            return "⏰"
        if any(word in label for word in ("persona", "proveedor", "cliente", "nombre")):
            return "👤"
        if any(word in label for word in ("rubro", "categoría")):
            return "🏷️"
        if any(word in label for word in ("importe", "total", "precio", "pago", "neto")):
            return "💵"
        if any(word in label for word in ("número", "comprobante", "factura")):
            return "🧾"
        return "•"

    def _field_guidance(self, field: dict) -> str:
        if field.get("help"):
            return field["help"]
        examples = {
            "day": "Ej.: 08/12/2026.",
            "due": "Solo si queda saldo. Ej.: 15/12/2026.",
            "person": "Escribí o elegí el nombre.",
            "supplier": "Escribí o elegí el proveedor.",
            "customer": "Escribí o elegí el cliente.",
            "butcher": "Escribí o elegí el nombre.",
            "selected": "Elegí el saldo al que corresponde.",
            "category": "Elegí un rubro de la lista.",
            "amount": "Ej.: $ 1.250,50.",
            "price": "Ej.: $ 3.500,00 por kg.",
            "paid": "Ej.: $ 1.250,50.",
            "opening": "Ej.: $ 10.000,00.",
            "counted": "Contá y anotá los billetes.",
            "net": "Ej.: $ 1.250,50.",
            "vat_amount": "Ej.: $ 131,25.",
            "total": "Ej.: $ 1.381,25.",
            "rate": "Ej.: $ 1.250,50.",
            "number": "Número de factura o comprobante. Ej.: 00001-00000123 o 123.",
            "method": "Elegí cómo se pagó.",
            "kilos": "Ej.: 12,500 kg.",
            "animals": "Ej.: 1.",
            "shift": "Elegí el turno.",
            "concept": "Anotá una breve descripción.",
            "note": "Anotá un detalle breve, si hace falta.",
            "state": "Elegí Pagado o Pendiente.",
            "business_name": "Ej.: Distribuidora del Sur.",
            "cuit": "Ej.: 30-12345678-9.",
            "point_of_sale": "Ej.: 00001.",
            "invoice_type": "Elegí el tipo de comprobante.",
            "vat_rate": "Elegí 10,5%, 21% o Exento.",
        }
        return examples.get(field["key"], "Completá o elegí una opción.")

    def _payable_alerts(self, days_ahead: int = 7) -> list[dict]:
        return [
            row for row in self.db.alerts()
            if row["kind"] == "A pagar" and row["days"] <= days_ahead
        ]

    def _refresh_payable_alert_banner(self):
        if not hasattr(self, "payable_alert_text"):
            return
        alerts = self._payable_alerts(7)
        if alerts:
            self.payable_alert_text.set(self._alert_banner_text(alerts))
            urgent = any(row["days"] <= 0 for row in alerts)
            self.payable_alert_label.configure(foreground=RED if urgent else TEXT)
        else:
            self.payable_alert_text.set("No hay deudas vencidas ni con vencimiento en los próximos 7 días.")
            self.payable_alert_label.configure(foreground=GREEN)

    def _alert_status(self, days: int) -> str:
        if days < 0:
            count = abs(days)
            return f"Vencida hace {count} día{'s' if count != 1 else ''}"
        if days == 0:
            return "Vence hoy"
        horizon = "próximos 3 días" if days <= 3 else "próximos 7 días"
        return f"Vence en {days} días · {horizon}"

    def _alert_banner_text(self, alerts: list[dict], limit: int = 5) -> str:
        overdue = sum(row["days"] < 0 for row in alerts)
        today = sum(row["days"] == 0 for row in alerts)
        next_three = sum(1 <= row["days"] <= 3 for row in alerts)
        next_seven = sum(4 <= row["days"] <= 7 for row in alerts)
        summary = (
            f"{overdue} deuda{'s' if overdue != 1 else ''} vencida{'s' if overdue != 1 else ''} · "
            f"{today} vence{'n' if today != 1 else ''} hoy · "
            f"{next_three} vence{'n' if next_three != 1 else ''} en 1–3 días · "
            f"{next_seven} vence{'n' if next_seven != 1 else ''} en 4–7 días."
        )
        details = [
            f"• {row['person']} · {format_currency(row['amount_cents'])} · "
            f"{format_date(row['due_date'])} · {self._alert_status(row['days'])}"
            for row in alerts[:limit]
        ]
        if len(alerts) > limit:
            details.append(f"Y {len(alerts) - limit} deuda(s) más en la lista.")
        return summary + "\n" + "\n".join(details)

    def _notify_urgent_payables(self):
        urgent = [row for row in self._payable_alerts(3) if row["days"] <= 3]
        if not urgent:
            return
        details = [
            f"• {row['person']} · {format_currency(row['amount_cents'])} · "
            f"vence {format_date(row['due_date'])} · {self._alert_status(row['days'])}"
            for row in urgent[:8]
        ]
        if len(urgent) > 8:
            details.append(f"Y {len(urgent) - 8} deuda(s) urgente(s) más.")
        messagebox.showwarning(
            "Aviso de vencimientos urgentes",
            "Revisá estas deudas a pagar:\n\n" + "\n".join(details),
            parent=self.root,
        )

    def _build_purchases(self):
        frame = self.page_contents["Compras"]
        self._section_header(frame, "Compras de animales", "Carga avanzada", self.open_purchase_form)
        self._quick_panel(frame, "purchase", [
            self._quick_date_field(),
            {"label": "Proveedor", "key": "supplier", "required": True,
             "suggestions_source": ("purchases", "supplier")},
            {"label": "Categoría", "key": "category", "category_type": "purchase",
             "options_source": lambda: self.db.list_categories("purchase"),
             "readonly": True, "default": PURCHASE_CATEGORIES[0], "clear_on_save": False},
            {"label": "Kilos", "key": "kilos", "required": True},
            {"label": "Precio por kilo ($)", "key": "price", "required": True},
            {"label": "Estado", "key": "state", "options": ["Pagado", "Pendiente"],
             "readonly": True, "default": "Pagado", "clear_on_save": False},
            {"label": "Medio de pago", "key": "method", "options": list(PAYMENT_METHODS),
             "readonly": True, "default": "efectivo", "clear_on_save": False},
            {"label": "Vence (DD/MM/AAAA)", "key": "due", "show_when": {"field": "state", "value": "Pendiente"},
             "required_when": {"field": "state", "value": "Pendiente"}},
        ], self._quick_save_purchase, "Compra guardada.")
        self.purchase_table = self._make_table(frame, [
            ("day", "Fecha", 110), ("supplier", "Proveedor", 190), ("category", "Categoría", 145),
            ("kilos", "Kilos", 95), ("price", "Precio/kg", 130), ("total", "Total", 130),
            ("status", "Estado", 120), ("due", "Vence", 110),
        ])

    def _build_sales(self):
        frame = self.page_contents["Ventas y caja"]
        self._section_header(frame, "Ventas y caja", "Carga avanzada", self.open_sale_form)
        self._quick_panel(frame, "sale", [
            self._quick_date_field(),
            {"label": "Turno", "key": "shift", "options": ["Mañana", "Tarde", "Noche"],
             "readonly": True, "default": "Mañana", "clear_on_save": False},
            {"label": "Medio de pago", "key": "method",
             "options": ["Efectivo", "Transferencia/QR", "Débito", "Crédito", "Fiado"],
             "readonly": True, "default": "Efectivo", "clear_on_save": False},
            {"label": "Importe ($)", "key": "amount", "required": True},
            {"label": "Cliente (para fiado)", "key": "customer",
             "suggestions_source": ("receivables", "customer"),
             "show_when": {"field": "method", "value": "Fiado"},
             "required_when": {"field": "method", "value": "Fiado"}},
            {"label": "Vence (DD/MM/AAAA)", "key": "due",
             "show_when": {"field": "method", "value": "Fiado"}},
        ], self._quick_save_sale, "Venta guardada en caja.")
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(0, 12))
        sales_actions = [
            ttk.Button(buttons, text="Registrar retiro", command=self.open_withdrawal_form),
            ttk.Button(buttons, text="Cerrar caja y descargar PDF", style="Primary.TButton",
                       command=self.open_daily_close),
        ]
        for index, button in enumerate(sales_actions):
            button.grid(row=0, column=index, sticky="w", padx=(0, 8))

        def reflow_sales_actions(event):
            columns = 2 if event.width >= 620 else 1
            for index, button in enumerate(sales_actions):
                button.grid_configure(row=index // columns, column=index % columns)

        buttons.bind("<Configure>", reflow_sales_actions, add="+")
        self.sales_table = self._make_table(frame, [
            ("day", "Fecha", 110), ("shift", "Turno", 105), ("total", "Total", 130),
            ("cash", "Efectivo", 120), ("transfer", "Transf./QR", 120),
            ("debit", "Débito", 115), ("credit", "Crédito", 115),
            ("fiado", "Fiado", 115), ("customer", "Cliente", 170),
        ], height=5)

    def _build_expenses(self):
        frame = self.page_contents["Gastos"]
        self._section_header(frame, "Gastos", "Carga avanzada", self.open_expense_form)
        self._quick_panel(frame, "expense", [
            self._quick_date_field(),
            {"label": "Persona / comercio", "key": "person", "required": True,
             "suggestions_source": ("expenses", "person")},
            {"label": "Rubro", "key": "category", "category_type": "expense",
             "options_source": lambda: self.db.list_categories("expense"),
             "readonly": True, "default": "Condimentos", "clear_on_save": False},
            {"label": "Detalle (opcional)", "key": "concept"},
            {"label": "Importe ($)", "key": "amount", "required": True},
            {"label": "Estado", "key": "state", "options": ["Pagado", "Pendiente"],
             "readonly": True, "default": "Pagado", "clear_on_save": False},
            {"label": "Medio de pago", "key": "method", "options": list(PAYMENT_METHODS),
             "readonly": True, "default": "efectivo", "clear_on_save": False},
            {"label": "Vence (DD/MM/AAAA)", "key": "due",
             "show_when": {"field": "state", "value": "Pendiente"},
             "required_when": {"field": "state", "value": "Pendiente"}},
        ], self._quick_save_expense, "Gasto guardado.")
        self.expense_summary_labels = {}
        summary_cards = []
        summary = ttk.Frame(frame)
        summary.pack(fill="x", pady=(0, 12))
        for index, key in enumerate(("total", "paid", "pending")):
            card = ttk.Frame(summary, style="Card.TFrame", padding=(14, 10))
            card.grid(row=0, column=index, sticky="ew", padx=(0, 10))
            summary_cards.append(card)
            summary.grid_columnconfigure(index, weight=1)
            label = {"total": "Gastos del período", "paid": "Pagado", "pending": "Pendiente"}[key]
            ttk.Label(card, text=label, style="CardTitle.TLabel").pack(anchor="w")
            value = ttk.Label(card, text="$ 0,00", style="CardValue.TLabel")
            value.pack(anchor="w", pady=(4, 0))
            self.expense_summary_labels[key] = value

        def reflow_summary(event):
            columns = 3 if event.width >= 840 else 2 if event.width >= 500 else 1
            for index, card in enumerate(summary_cards):
                card.grid_configure(row=index // columns, column=index % columns)
            for column in range(3):
                summary.grid_columnconfigure(column, weight=1 if column < columns else 0)

        summary.bind("<Configure>", reflow_summary, add="+")
        self.expense_table = self._make_table(frame, [
            ("day", "Fecha", 110), ("person", "Persona / comercio", 210), ("category", "Rubro", 190),
            ("concept", "Detalle", 230), ("total", "Importe", 135), ("paid", "Pagado", 135),
            ("status", "Estado", 120),
            ("due", "Vence", 110),
        ])

    def _build_balances(self, name: str):
        frame = self.page_contents[name]
        action = "Registrar pago" if name == "Deudas a pagar" else "Registrar cobro"
        self._section_header(frame, PAGE_LABELS.get(name, name), action,
                             self.open_payable_form if name == "Deudas a pagar" else self.open_receivable_form)
        form_key = "payable" if name == "Deudas a pagar" else "receivable"
        if form_key == "payable":
            self.payable_alert_panel = ttk.LabelFrame(
                frame, text="⏰ Vencimientos de deudas a pagar", style="Alert.TLabelframe"
            )
            self.payable_alert_text = tk.StringVar(value="")
            self.payable_alert_label = ttk.Label(
                self.payable_alert_panel, textvariable=self.payable_alert_text,
                style="Alert.TLabel", justify="left", wraplength=950,
            )
            self.payable_alert_label.pack(fill="x")
            self._bind_responsive_wrap(self.payable_alert_label, frame)
            self.payable_alert_panel.pack(fill="x", pady=(0, 10))
            self._refresh_payable_alert_banner()
        person_label = "Acreedor / deuda" if form_key == "payable" else "Cliente / saldo"
        self._quick_panel(frame, form_key, [
            self._quick_date_field(),
            {"label": person_label, "key": "selected", "readonly": True,
             "options_source": lambda key=form_key: self._quick_balance_choices(key),
             "required": True},
            {"label": "Importe ($)", "key": "amount", "required": True},
            {"label": "Medio", "key": "method", "options": list(PAYMENT_METHODS),
             "readonly": True, "default": "efectivo", "clear_on_save": False},
        ], lambda values, maps, key=form_key: self._quick_save_balance(key, values, maps),
            "Movimiento de deuda guardado.")
        ttk.Label(frame, text="💵 Saldos pendientes", font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=(0, 5))
        table = self._make_table(frame, [
            ("person", "Persona", 220), ("concept", "Detalle", 230), ("due", "Vencimiento", 130),
            ("total", "Total original", 145), ("paid", "Pagado", 145), ("balance", "Saldo", 145),
            ("status", "Estado", 150),
        ], height=6)
        if name == "Deudas a pagar":
            self.payables_table = table
            history_label = "Historial de pagos"
            history_key = "payable_history_table"
        else:
            self.receivables_table = table
            history_label = "Historial de cobros"
            history_key = "receivable_history_table"
        history_icon = "💸" if form_key == "payable" else "💰"
        ttk.Label(frame, text=f"{history_icon} {history_label}",
                  font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=(12, 5))
        history_table = self._make_table(frame, [
            ("day", "Fecha", 110), ("person", "Persona", 190), ("concept", "Detalle", 210),
            ("amount", "Importe", 135), ("method", "Medio", 145), ("note", "Observación", 200),
        ], height=6)
        setattr(self, history_key, history_table)

    def _build_invoices(self):
        frame = self.page_contents["Facturas ARCA"]
        top = ttk.Frame(frame)
        top.pack(fill="x", pady=(0, 12))
        top.grid_columnconfigure(0, weight=1)
        invoice_title = ttk.Label(top, text="🧾 Facturas y comprobantes", style="Title.TLabel")
        invoice_title.grid(row=0, column=0, sticky="w")
        import_button = ttk.Button(top, text="Importar CSV", command=self.import_csv)
        import_button.grid(row=0, column=1, sticky="e")

        def reflow_invoice_header(event):
            import_button.grid(
                row=1 if event.width < 620 else 0,
                column=0 if event.width < 620 else 1,
                sticky="w" if event.width < 620 else "e",
                pady=(5, 0) if event.width < 620 else 0,
            )

        top.bind("<Configure>", reflow_invoice_header, add="+")
        template = self.db.get_arca_invoice_template() or {}
        self.invoice_template_vars = {
            "business_name": tk.StringVar(value=template.get("business_name", "")),
            "cuit": tk.StringVar(value=template.get("cuit", "")),
            "point_of_sale": tk.StringVar(value=template.get("point_of_sale", "")),
            "invoice_type": tk.StringVar(value=template.get("invoice_type", "A")),
            "vat_rate": tk.StringVar(value=template.get("vat_rate", "10,5%")),
        }
        template_panel = ttk.LabelFrame(
            frame, text="Datos habituales · plantilla fija", padding=12,
            style="Template.TLabelframe",
        )
        template_panel.pack(fill="x", pady=(0, 10))
        template_fields = [
            ("Proveedor / razón social", "business_name", "suggestions"),
            ("CUIT", "cuit", "entry"),
            ("Punto de venta", "point_of_sale", "entry"),
            ("Tipo de comprobante", "invoice_type", "type"),
            ("Alícuota IVA", "vat_rate", "rate"),
        ]
        template_cells = []
        for index, (label, key, kind) in enumerate(template_fields):
            row, column = divmod(index, 3)
            cell = ttk.Frame(template_panel, style="Template.TFrame")
            cell.grid(row=row, column=column, sticky="ew", padx=5, pady=4)
            template_cells.append(cell)
            template_panel.grid_columnconfigure(column, weight=1)
            template_label = ttk.Label(
                cell, text=f"{self._field_icon({'key': key, 'label': label})} {label}",
                style="Template.TLabel", wraplength=250, justify="left",
            )
            template_label.pack(anchor="w", pady=(0, 3))
            self._bind_responsive_wrap(template_label, cell, min_width=120)
            if kind in ("suggestions", "type", "rate"):
                options = self._name_values("arca_invoices", "business_name") if kind == "suggestions" else (
                    ARCA_INVOICE_TYPES if kind == "type" else ARCA_VAT_RATES
                )
                widget = ttk.Combobox(
                    cell, textvariable=self.invoice_template_vars[key], values=options,
                    state="readonly" if kind in ("type", "rate") else "normal",
                    font=("Segoe UI", 14), style="TCombobox",
                )
            else:
                widget = ttk.Entry(cell, textvariable=self.invoice_template_vars[key], font=("Segoe UI", 14))
            widget.pack(fill="x", ipady=3)
            template_hint = ttk.Label(
                cell, text=self._field_guidance({"key": key, "label": label}),
                style="TemplateMuted.TLabel", wraplength=250, justify="left",
            )
            template_hint.pack(anchor="w", pady=(3, 0))
            self._bind_responsive_wrap(template_hint, cell, min_width=120)
        template_actions = ttk.Frame(template_panel, style="Template.TFrame")
        template_actions.grid(row=2, column=0, columnspan=3, sticky="ew", padx=5, pady=(7, 0))
        template_actions.grid_columnconfigure(0, weight=1)
        self.invoice_template_status = tk.StringVar(
            value="Plantilla fija guardada en esta computadora." if template else "Sin plantilla fija."
        )
        self.invoice_template_status_label = ttk.Label(
            template_actions, textvariable=self.invoice_template_status, style="Muted.TLabel"
        )
        self.invoice_template_status_label.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        clear_template_button = ttk.Button(
            template_actions, text="Limpiar plantilla", command=self.clear_arca_invoice_template
        )
        clear_template_button.grid(row=0, column=2, sticky="e", padx=(8, 0))
        save_template_button = ttk.Button(
            template_actions, text="Guardar como plantilla fija",
            style="Primary.TButton", command=self.save_arca_invoice_template,
        )
        save_template_button.grid(row=0, column=1, sticky="e")

        def reflow_template_actions(event):
            if event.width < 500:
                self.invoice_template_status_label.grid_configure(
                    row=0, column=0, columnspan=1, sticky="ew", padx=0
                )
                save_template_button.grid_configure(
                    row=1, column=0, sticky="ew", padx=0, pady=(5, 0)
                )
                clear_template_button.grid_configure(
                    row=2, column=0, sticky="ew", padx=0, pady=(5, 0)
                )
            elif event.width < 650:
                self.invoice_template_status_label.grid_configure(
                    row=0, column=0, columnspan=2, sticky="ew", padx=0
                )
                save_template_button.grid_configure(
                    row=1, column=0, sticky="w", padx=(0, 6), pady=(5, 0)
                )
                clear_template_button.grid_configure(
                    row=1, column=1, sticky="w", padx=0, pady=(5, 0)
                )
            else:
                self.invoice_template_status_label.grid_configure(
                    row=0, column=0, columnspan=1, sticky="ew", padx=(0, 8)
                )
                save_template_button.grid_configure(
                    row=0, column=1, sticky="e", padx=0, pady=0
                )
                clear_template_button.grid_configure(
                    row=0, column=2, sticky="e", padx=(8, 0), pady=0
                )

        template_actions.bind("<Configure>", reflow_template_actions, add="+")

        def reflow_template_fields(event):
            columns = 3 if event.width >= 760 else 2 if event.width >= 480 else 1
            for index, cell in enumerate(template_cells):
                cell.grid_configure(row=index // columns, column=index % columns)
            for column in range(3):
                template_panel.grid_columnconfigure(
                    column, weight=1 if column < columns else 0
                )
            action_row = (len(template_cells) + columns - 1) // columns
            template_actions.grid_configure(
                row=action_row, column=0, columnspan=columns
            )

        template_panel.bind("<Configure>", reflow_template_fields, add="+")
        invoice_note = ttk.Label(
            frame, text="Los datos de la plantilla se usan al cargar. Registro manual o CSV; no se conecta a ARCA.",
            style="Muted.TLabel", wraplength=900, justify="left",
        )
        invoice_note.pack(fill="x", anchor="w", pady=(0, 8))
        self._bind_responsive_wrap(invoice_note, frame)
        self._quick_panel(frame, "invoice", [
            self._quick_date_field(),
            {"label": "Número", "key": "number", "required": True,
             "help": "Número de factura o comprobante. Ej.: 00001-00000123 o 123."},
            self._money_field("Neto ($)", "net"),
            self._money_field("IVA / Exento ($)", "vat_amount", False, "0"),
            self._money_field("Total ($)", "total"),
        ], self._quick_save_invoice, "Comprobante guardado. No se envió a ARCA.",
            title="Cargar nueva factura", columns=5)
        self.invoice_table = self._make_table(frame, [
            ("day", "Fecha", 110), ("type", "Tipo", 100), ("pv", "Pto. venta", 100),
            ("number", "Número", 125), ("cuit", "CUIT", 135), ("business", "Razón social", 200),
            ("net", "Neto", 120), ("vat", "IVA", 120), ("total", "Total", 130),
        ])

    def save_arca_invoice_template(self):
        try:
            self.db.save_arca_invoice_template(
                business_name=self.invoice_template_vars["business_name"].get(),
                cuit=self.invoice_template_vars["cuit"].get(),
                point_of_sale=self.invoice_template_vars["point_of_sale"].get(),
                invoice_type=self.invoice_template_vars["invoice_type"].get(),
                vat_rate=self.invoice_template_vars["vat_rate"].get(),
            )
        except (ValueError, sqlite3.Error) as exc:
            self.invoice_template_status.set(str(exc))
            self.invoice_template_status_label.configure(foreground=RED)
            self._set_status(f"No se guardó la plantilla: {exc}", error=True)
            return
        self.invoice_template_status.set("Plantilla fija guardada en esta computadora.")
        self.invoice_template_status_label.configure(foreground=GREEN)
        self._set_status("Plantilla fija de ARCA guardada.")

    def clear_arca_invoice_template(self):
        if not messagebox.askyesno(
            "Limpiar plantilla",
            "Se borrarán los datos habituales guardados. Las facturas ya cargadas no cambiarán.\n\n¿Continuar?",
            parent=self.root,
        ):
            return
        try:
            self.db.clear_arca_invoice_template()
        except sqlite3.Error as exc:
            self.invoice_template_status.set(f"No se pudo limpiar: {exc}")
            self.invoice_template_status_label.configure(foreground=RED)
            self._set_status(f"No se limpió la plantilla: {exc}", error=True)
            return
        self._load_arca_invoice_template_fields()
        self._set_status("Plantilla fija de ARCA limpiada.")

    def _load_arca_invoice_template_fields(self):
        template = self.db.get_arca_invoice_template()
        defaults = {
            "business_name": "", "cuit": "", "point_of_sale": "",
            "invoice_type": "A", "vat_rate": "10,5%",
        }
        if template:
            defaults.update(template)
        for key, value in defaults.items():
            self.invoice_template_vars[key].set(value)
        self.invoice_template_status.set(
            "Plantilla fija guardada en esta computadora." if template else "Sin plantilla fija."
        )
        self.invoice_template_status_label.configure(foreground=MUTED)

    def _build_reports(self):
        frame = self.page_contents["Reportes y copias"]
        ttk.Label(frame, text="Reportes y copias", style="Title.TLabel").pack(anchor="w", pady=(0, 14))
        report_intro = ttk.Label(
            frame,
            text="Los archivos se generan en esta computadora. Elegí otra carpeta si querés guardarlos en un pendrive.",
            wraplength=800, style="Muted.TLabel", justify="left",
        )
        report_intro.pack(fill="x", anchor="w", pady=(0, 16))
        self._bind_responsive_wrap(report_intro, frame)
        actions = [
            ("Exportar planilla Excel (.xlsx)", self.save_xlsx),
            ("Crear cierre diario PDF", self.save_daily_pdf),
            ("Crear cierre mensual PDF", self.save_monthly_pdf),
            ("Crear respaldo en carpeta elegida", self.backup_to_folder),
            ("Restaurar desde un respaldo", self.restore_backup),
        ]
        for title, command in actions:
            ttk.Button(frame, text=title, style="Primary.TButton" if "Exportar" in title else "TButton",
                       command=command).pack(anchor="w", fill="x", pady=6, ipady=3)
        self.backup_label = ttk.Label(frame, text=f"Base de datos local: {self.db.path}",
                                      style="Muted.TLabel", wraplength=900)
        self.backup_label.pack(fill="x", anchor="w", pady=(18, 5))
        self._bind_responsive_wrap(self.backup_label, frame)
        self.reports_backup_label = ttk.Label(
            frame, style="Muted.TLabel", wraplength=900, justify="left"
        )
        self.reports_backup_label.pack(fill="x", anchor="w")
        self._bind_responsive_wrap(self.reports_backup_label, frame)
        self._update_footer()

    def refresh_page(self, name: str):
        try:
            start, end = self.period_range()
        except ValueError as exc:
            self._set_status(str(exc), error=True)
            return
        if name == "Inicio":
            self.refresh_dashboard()
        elif name == "Compras":
            self._fill_table(self.purchase_table,
                """SELECT p.*,COALESCE(SUM(pp.amount_cents),0) paid FROM purchases p
                   LEFT JOIN payables a ON a.source_type='purchase' AND a.source_id=p.id
                   LEFT JOIN payable_payments pp ON pp.payable_id=a.id
                   WHERE p.day BETWEEN ? AND ? GROUP BY p.id ORDER BY p.day DESC LIMIT 300""",
                lambda r: (format_date(r["day"]), r["supplier"], r["category"],
                           f"{r['kilos_milli']/1000:.3f}", format_currency(r["price_per_kg_cents"]),
                           format_currency(r["total_cents"]),
                           "Pagado" if r["paid"] >= r["total_cents"] else "A cuenta" if r["paid"] else "Pendiente",
                           format_date(r["due_date"]) if r["due_date"] else "—"), (start, end))
            self._refresh_quick_panel("purchase")
        elif name == "Ventas y caja":
            self._fill_table(self.sales_table,
                "SELECT * FROM sales WHERE day BETWEEN ? AND ? ORDER BY day DESC,id DESC LIMIT 300",
                lambda r: (format_date(r["day"]), r["shift"], format_currency(r["total_cents"]),
                    format_currency(r["cash_cents"]), format_currency(r["transfer_cents"]),
                    format_currency(r["debit_cents"]), format_currency(r["credit_cents"]),
                    format_currency(r["fiado_cents"]), r["customer"] or "—"), (start, end))
            self._refresh_quick_panel("sale")
        elif name == "Gastos":
            self._fill_table(self.expense_table,
                """SELECT e.*,COALESCE(SUM(pp.amount_cents),0) paid FROM expenses e
                   LEFT JOIN payables a ON a.source_type='expense' AND a.source_id=e.id
                   LEFT JOIN payable_payments pp ON pp.payable_id=a.id
                   WHERE e.day BETWEEN ? AND ? GROUP BY e.id ORDER BY e.day DESC LIMIT 300""",
                lambda r: (format_date(r["day"]), r["person"], r["category"], r["concept"],
                           format_currency(r["total_cents"]), format_currency(r["paid"]),
                           "Pagado" if r["paid"] >= r["total_cents"] else "A cuenta" if r["paid"] else "Pendiente",
                           format_date(r["due_date"]) if r["due_date"] else "—"), (start, end))
            totals = self.db.rows(
                """SELECT COALESCE(SUM(total_cents),0) total,
                   COALESCE(SUM(paid_cents),0) paid,
                   COALESCE(SUM(total_cents-paid_cents),0) pending
                   FROM expenses WHERE day BETWEEN ? AND ?""", (start, end)
            )[0]
            for key in ("total", "paid", "pending"):
                self.expense_summary_labels[key].configure(text=format_currency(totals[key]))
            self._refresh_quick_panel("expense")
        elif name == "Deudas a pagar":
            self._refresh_payable_alert_banner()
            self._fill_balance_table(
                self.payables_table, self.db.balances_payable(), "person", start, end,
                filter_period=False,
            )
            self._fill_table(self.payable_history_table,
                """SELECT pp.day,p.person,p.concept,pp.amount_cents,pp.method,pp.note
                   FROM payable_payments pp JOIN payables p ON p.id=pp.payable_id
                   WHERE pp.day BETWEEN ? AND ? ORDER BY pp.day DESC,pp.id DESC LIMIT 300""",
                lambda r: (format_date(r["day"]), r["person"], r["concept"],
                           format_currency(r["amount_cents"]), r["method"], r["note"]), (start, end))
            self._refresh_quick_panel("payable")
        elif name == "Clientes deudores":
            self._fill_balance_table(self.receivables_table, self.db.balances_receivable(), "customer", start, end)
            self._fill_table(self.receivable_history_table,
                """SELECT rp.day,r.customer,r.concept,rp.amount_cents,rp.method,rp.note
                   FROM receivable_payments rp JOIN receivables r ON r.id=rp.receivable_id
                   WHERE rp.day BETWEEN ? AND ? ORDER BY rp.day DESC,rp.id DESC LIMIT 300""",
                lambda r: (format_date(r["day"]), r["customer"], r["concept"],
                           format_currency(r["amount_cents"]), r["method"], r["note"]), (start, end))
            self._refresh_quick_panel("receivable")
        elif name == "Facturas ARCA":
            self._fill_table(self.invoice_table,
                "SELECT * FROM arca_invoices WHERE day BETWEEN ? AND ? ORDER BY day DESC,id DESC LIMIT 300",
                lambda r: (format_date(r["day"]), r["invoice_type"], r["point_of_sale"], r["number"],
                           r["cuit"], r["business_name"], format_currency(r["net_cents"]),
                           format_currency(r["vat_105_cents"] + r["vat_21_cents"]),
                           format_currency(r["total_cents"])), (start, end))

    def _fill_table(self, tree, sql, formatter, params=()):
        for item in tree.get_children():
            tree.delete(item)
        for row in self.db.rows(sql, params):
            tree.insert("", "end", values=formatter(row))

    def _fill_balance_table(self, tree, rows, person_key, start, end, filter_period=True):
        for item in tree.get_children():
            tree.delete(item)
        today = date.today().isoformat()
        for row in rows:
            if filter_period and not start <= row["day"] <= end:
                continue
            due = row["due_date"]
            if not due:
                state = "Sin vencimiento"
            else:
                days = (date.fromisoformat(due) - date.fromisoformat(today)).days
                state = self._alert_status(days) if days <= 7 else "A vencer"
            tree.insert("", "end", values=(row[person_key], row["concept"],
                format_date(due) if due else "—", format_currency(row["total_cents"]),
                format_currency(row["paid_cents"]), format_currency(row["balance_cents"]), state))

    def refresh_all(self):
        self.refresh_dashboard()
        self.refresh_page(self.selected_page)

    def _set_status(self, message: str, error: bool = False):
        self.status_text.set(message)
        self.footer_status_label.configure(foreground=RED if error else GREEN)

    def _update_footer(self):
        if not hasattr(self, "footer_info_labels"):
            return
        alerts = self._payable_alerts(7)
        overdue = sum(row["days"] < 0 for row in alerts)
        today = sum(row["days"] == 0 for row in alerts)
        upcoming = sum(1 <= row["days"] <= 7 for row in alerts)
        if alerts:
            alert_summary = (
                f"Vencimientos: {overdue} vencida(s) · {today} hoy · "
                f"{upcoming} en los próximos 7 días"
            )
            alert_color = RED if overdue or today else GOLD
        else:
            alert_summary = "Vencimientos: sin avisos en los próximos 7 días"
            alert_color = GREEN
        self.backup_text.set(f"Último respaldo: {self.last_backup.name}")
        self.footer_info_labels["database"].configure(
            text=f"Base local: {self.db.path}"
        )
        self.footer_info_labels["backup"].configure(
            text=f"Respaldo: {self.last_backup.name}"
        )
        self.footer_info_labels["alerts"].configure(
            text=alert_summary, foreground=alert_color
        )
        if hasattr(self, "backup_label"):
            self.backup_label.configure(text=f"Base de datos local: {self.db.path}")
        if hasattr(self, "reports_backup_label"):
            self.reports_backup_label.configure(
                text=f"Copias automáticas al abrir y cerrar · máximo 30. "
                     f"Último respaldo: {self.last_backup.name}"
            )

    def _name_values(self, table: str, column: str):
        rows = self.db.rows(f"SELECT DISTINCT {column} AS value FROM {table} WHERE {column}<>'' ORDER BY {column}")
        return [row["value"] for row in rows]

    def _form(self, title: str, fields: list[dict], save_action, success: str):
        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.configure(bg=BG)
        dialog.transient(self.root)
        dialog.grab_set()
        screen_width = dialog.winfo_screenwidth()
        screen_height = dialog.winfo_screenheight()
        width = min(760, max(620, screen_width - 40))
        height = min(800, max(560, screen_height - 80))
        x = max(0, (screen_width - width) // 2)
        y = max(0, (screen_height - height) // 2)
        dialog.geometry(f"{width}x{height}+{x}+{y}")
        dialog.minsize(min(620, width), min(560, height))
        dialog.grid_rowconfigure(0, weight=1)
        dialog.grid_columnconfigure(0, weight=1)
        outer = ttk.Frame(dialog, padding=18)
        outer.grid(row=0, column=0, sticky="nsew")
        outer.grid_rowconfigure(1, weight=1)
        outer.grid_columnconfigure(0, weight=1)
        ttk.Label(outer, text=title, style="Title.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 12)
        )
        body = ttk.Frame(outer)
        body.grid(row=1, column=0, sticky="nsew")
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)
        canvas = tk.Canvas(body, bg=BG, highlightthickness=0)
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
        form = ttk.Frame(canvas)
        form.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        form_window = canvas.create_window((0, 0), window=form, anchor="nw")
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(form_window, width=event.width))
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        variables = {}
        errors = tk.StringVar(value="")
        first_input = None
        for field in fields:
            label, key = field["label"], field["key"]
            ttk.Label(form, text=f"{self._field_icon(field)} {label}"
                      + (" *" if field.get("required") else ""),
                      font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(9, 3))
            var = tk.StringVar(value=field.get("default", ""))
            variables[key] = var
            options = field["options_source"]() if field.get("options_source") else field.get("options")
            if options is not None:
                widget = ttk.Combobox(form, textvariable=var, values=options,
                                      state="readonly" if field.get("readonly") else "normal",
                                      font=("Segoe UI", 14), style="TCombobox")
            elif field.get("suggestions") is not None:
                widget = ttk.Combobox(form, textvariable=var, values=field["suggestions"],
                                      font=("Segoe UI", 14), style="TCombobox")
            else:
                widget = ttk.Entry(form, textvariable=var, font=("Segoe UI", 14))
            widget.pack(fill="x", ipady=8)
            widget.bind("<Return>", lambda _event: save())
            if field.get("category_type"):
                category_type = field["category_type"]

                def category_added(name, target_var=var, target_widget=widget, kind=category_type):
                    target_widget.configure(values=self.db.list_categories(kind))
                    target_var.set(name)

                ttk.Button(
                    form, text="+ Nueva categoría", style="Small.TButton",
                    command=lambda kind=category_type, callback=category_added:
                        self._prompt_add_category(kind, callback),
                ).pack(anchor="w", pady=(4, 0))
            if first_input is None:
                first_input = widget
            guidance = self._field_guidance(field)
            if guidance:
                ttk.Label(form, text=guidance, style="Muted.TLabel").pack(anchor="w", pady=(2, 0))
        ttk.Label(outer, textvariable=errors, foreground=RED,
                  wraplength=max(340, width - 80)).grid(
            row=2, column=0, sticky="w", pady=(8, 3)
        )

        def save():
            values = {key: value.get().strip() for key, value in variables.items()}
            missing = [field["label"] for field in fields
                       if field.get("required") and not values[field["key"]]]
            if missing:
                errors.set("Falta completar: " + ", ".join(missing))
                return
            try:
                saved_record = save_action(values)
            except (ValueError, sqlite3.Error, OSError) as exc:
                errors.set(str(exc))
                return
            feedback, csv_error = self._csv_export_result(saved_record, success)
            dialog.destroy()
            self._set_status(feedback, error=csv_error)
            self.refresh_all()
            if csv_error:
                messagebox.showwarning(
                    "Registro guardado, CSV no disponible", feedback, parent=self.root
                )
            else:
                messagebox.showinfo("Guardado", feedback, parent=self.root)

        actions = ttk.Frame(outer)
        actions.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        ttk.Checkbutton(
            actions, text="Descargar CSV al guardar",
            variable=self.csv_export_enabled,
        ).pack(side="left", anchor="w")
        ttk.Button(actions, text="Cancelar", command=dialog.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(actions, text="Guardar", style="Primary.TButton", command=save).pack(side="right")
        if first_input is not None:
            first_input.focus_set()
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        return dialog

    def _date_field(self, required=True):
        try:
            selected = date.fromisoformat(parse_date(self.period_date.get()))
        except ValueError:
            selected = date.today()
        return {"label": "Fecha (DD/MM/AAAA)", "key": "day", "default": selected.strftime("%d/%m/%Y"),
                "required": required}

    def _quick_date_field(self):
        return {
            "label": "Fecha (DD/MM/AAAA)", "key": "day",
            "default": date.today().strftime("%d/%m/%Y"),
            "required": True, "clear_on_save": False,
        }

    def _quick_save_purchase(self, values, _option_maps):
        day = parse_date(values["day"])
        kilos = parse_kilos_milli(values["kilos"])
        price = parse_cents(values["price"])
        total = calculate_weight_price(kilos, price)
        pending = values["state"] == "Pendiente"
        record_id = self.db.add_purchase(
            day=day, supplier=values["supplier"], category=values["category"],
            kilos_milli=kilos, price_per_kg_cents=price,
            due_date=parse_date(values["due"]) if pending else None,
            paid_cents=0 if pending else total, method=values["method"],
        )
        return "purchases", record_id

    def _quick_save_expense(self, values, _option_maps):
        pending = values["state"] == "Pendiente"
        amount = parse_cents(values["amount"])
        record_id = self.db.add_expense(
            day=parse_date(values["day"]), person=values["person"],
            category=values["category"], concept=values["concept"] or values["category"],
            amount_cents=amount, due_date=parse_date(values["due"]) if pending else None,
            paid_cents=0 if pending else amount, method=values["method"],
        )
        return "expenses", record_id

    def _quick_save_invoice(self, values, _option_maps):
        template = {key: variable.get().strip() for key, variable in self.invoice_template_vars.items()}
        if not all(template[key] for key in ("business_name", "cuit", "point_of_sale")):
            raise ValueError("Completá proveedor, CUIT y punto de venta en la plantilla.")
        if template["invoice_type"] not in ARCA_INVOICE_TYPES:
            raise ValueError("Elegí un tipo de comprobante válido en la plantilla.")
        if template["vat_rate"] not in ARCA_VAT_RATES:
            raise ValueError("Elegí una alícuota de IVA válida en la plantilla.")
        vat_amount = parse_cents(values["vat_amount"] or "0")
        vat_105 = vat_amount if template["vat_rate"] == "10,5%" else 0
        vat_21 = vat_amount if template["vat_rate"] == "21%" else 0
        exempt = vat_amount if template["vat_rate"] == "Exento" else 0
        record_id = self.db.add_invoice(
            day=parse_date(values["day"]), invoice_type=template["invoice_type"],
            point_of_sale=template["point_of_sale"], number=values["number"],
            cuit=template["cuit"], business_name=template["business_name"],
            net_cents=parse_cents(values["net"]), vat_105_cents=vat_105,
            vat_21_cents=vat_21, exempt_cents=exempt,
            total_cents=parse_cents(values["total"]),
        )
        return "arca_invoices", record_id

    def _quick_save_sale(self, values, _option_maps):
        amount = parse_cents(values["amount"])
        method_field = {
            "Efectivo": "cash_cents",
            "Transferencia/QR": "transfer_cents",
            "Débito": "debit_cents",
            "Crédito": "credit_cents",
            "Fiado": "fiado_cents",
        }[values["method"]]
        amounts = {key: 0 for key in ("cash_cents", "transfer_cents", "debit_cents", "credit_cents", "fiado_cents")}
        amounts[method_field] = amount
        record_id = self.db.add_sale(
            day=parse_date(values["day"]), shift=values["shift"], **amounts,
            customer=values["customer"],
            due_date=parse_date(values["due"]) if values["method"] == "Fiado" and values["due"] else None,
        )
        return "sales", record_id

    def _quick_balance_choices(self, form_key: str):
        rows = self.db.balances_receivable() if form_key == "receivable" else self.db.balances_payable()
        return {
            f"{row.get('customer', row.get('person'))} · {row['concept']} · {format_currency(row['balance_cents'])}": row["id"]
            for row in rows
        }

    def _quick_save_balance(self, form_key: str, values, option_maps):
        record_id = option_maps["selected"][values["selected"]]
        amount = parse_cents(values["amount"])
        day = parse_date(values["day"])
        if form_key == "payable":
            payment_id = self.db.pay_payable(
                record_id, day=day, amount_cents=amount, method=values["method"]
            )
            return "payable_payments", payment_id
        payment_id = self.db.collect_receivable(
            record_id, day=day, amount_cents=amount, method=values["method"]
        )
        return "receivable_payments", payment_id

    def _money_field(self, label, key, required=True, default=""):
        return {"label": label, "key": key, "required": required, "default": default,
                "help": "Importe en pesos. Ejemplo: 1250,50."}

    def open_purchase_form(self):
        fields = [
            self._date_field(), {"label": "Proveedor", "key": "supplier", "required": True,
                                 "suggestions": self._name_values("purchases", "supplier")},
            {"label": "Categoría", "key": "category", "required": True,
             "category_type": "purchase", "options_source": lambda: self.db.list_categories("purchase"),
             "readonly": True},
            {"label": "Kilos", "key": "kilos", "required": True},
            self._money_field("Precio por kilo", "price"),
            self._money_field("Importe abonado", "paid", False, "0"),
            {"label": "Medio de pago", "key": "method", "options": list(PAYMENT_METHODS), "readonly": True, "default": "efectivo"},
            {"label": "Vencimiento (opcional, DD/MM/AAAA)", "key": "due", "required": False},
        ]
        def save(v):
            paid = parse_cents(v["paid"] or "0")
            record_id = self.db.add_purchase(day=parse_date(v["day"]), supplier=v["supplier"], category=v["category"],
                kilos_milli=parse_kilos_milli(v["kilos"]), price_per_kg_cents=parse_cents(v["price"]),
                due_date=parse_date(v["due"]) if v["due"] else None, paid_cents=paid, method=v["method"])
            return "purchases", record_id
        self._form("Nueva compra", fields, save, "Compra guardada; la parte pendiente quedó en deudas a pagar.")

    def open_sale_form(self):
        fields = [
            self._date_field(),
            {"label": "Turno", "key": "shift", "options": ["Mañana", "Tarde", "Noche"], "readonly": False, "default": "Mañana"},
            self._money_field("Efectivo", "cash", False, "0"),
            self._money_field("Transferencia / QR", "transfer", False, "0"),
            self._money_field("Débito", "debit", False, "0"),
            self._money_field("Crédito", "credit", False, "0"),
            self._money_field("Fiado", "fiado", False, "0"),
            {"label": "Cliente (si hubo fiado)", "key": "customer", "required": False,
             "suggestions": self._name_values("receivables", "customer")},
            {"label": "Vencimiento del fiado (opcional)", "key": "due", "required": False},
        ]
        def save(v):
            record_id = self.db.add_sale(day=parse_date(v["day"]), shift=v["shift"],
                cash_cents=parse_cents(v["cash"] or "0"), transfer_cents=parse_cents(v["transfer"] or "0"),
                debit_cents=parse_cents(v["debit"] or "0"), credit_cents=parse_cents(v["credit"] or "0"),
                fiado_cents=parse_cents(v["fiado"] or "0"), customer=v["customer"],
                due_date=parse_date(v["due"]) if v["due"] else None)
            return "sales", record_id
        self._form("Nueva venta", fields, save, "Venta guardada y registrada en la caja.")

    def open_withdrawal_form(self):
        fields = [
            self._date_field(),
            {"label": "Persona que retira", "key": "person", "required": True,
             "suggestions": self._name_values("cash_movements", "person")},
            {"label": "Motivo", "key": "concept", "required": True},
            self._money_field("Importe", "amount"),
        ]
        def save(v):
            record_id = self.db.add_withdrawal(
                day=parse_date(v["day"]), person=v["person"], concept=v["concept"],
                amount_cents=parse_cents(v["amount"]),
            )
            return "cash_movements", record_id
        self._form("Registrar retiro de caja", fields, save, "Retiro registrado y descontado de la caja.")

    def open_daily_close(self):
        fields = [
            self._date_field(),
            self._money_field("Efectivo inicial", "opening", False, "0"),
            self._money_field("Efectivo contado", "counted"),
        ]
        def save(v):
            day = parse_date(v["day"])
            close = self.db.close_cash(day=day, shift="Día",
                opening_cents=parse_cents(v["opening"] or "0"),
                counted_cents=parse_cents(v["counted"]))
            record_id = self.db.rows(
                "SELECT id FROM cash_closings WHERE day=? AND shift='Día'", (day,)
            )[0]["id"]
            pdf = self.pdf_dir / f"faustina_cierre_diario_{day}.pdf"
            exportar_cierre_diario(self.db, pdf, day, close["opening_cents"],
                                   close["counted_cents"], self.logo_path, "Día")
            if messagebox.askyesno("Cierre listo", f"El cierre se guardó en:\n{pdf}\n\n¿Abrir la carpeta?", parent=self.root):
                import os
                os.startfile(str(pdf.parent))
            return "cash_closings", record_id
        self._form("Cierre de caja", fields, save, "Cierre guardado. Se creó el PDF diario.")

    def open_expense_form(self):
        fields = [
            self._date_field(),
            {"label": "Persona o comercio", "key": "person", "required": True,
             "suggestions": self._name_values("expenses", "person")},
            {"label": "Rubro", "key": "category", "category_type": "expense",
             "options_source": lambda: self.db.list_categories("expense"),
             "readonly": True, "required": True},
            {"label": "Detalle", "key": "concept", "required": True},
            self._money_field("Importe", "amount"),
            self._money_field("Importe abonado", "paid", False, "0"),
            {"label": "Medio de pago", "key": "method", "options": list(PAYMENT_METHODS), "readonly": True, "default": "efectivo"},
            {"label": "Vencimiento (opcional)", "key": "due", "required": False},
        ]
        def save(v):
            record_id = self.db.add_expense(day=parse_date(v["day"]), person=v["person"], category=v["category"],
                concept=v["concept"], amount_cents=parse_cents(v["amount"]),
                due_date=parse_date(v["due"]) if v["due"] else None,
                paid_cents=parse_cents(v["paid"] or "0"), method=v["method"])
            return "expenses", record_id
        self._form("Nuevo gasto", fields, save, "Gasto guardado y saldo pendiente actualizado.")

    def _debt_options(self, receivable: bool):
        rows = self.db.balances_receivable() if receivable else self.db.balances_payable()
        self.balance_selection = {f"#{row['id']} · {row.get('customer', row.get('person'))} · {format_currency(row['balance_cents'])}": row["id"] for row in rows}
        return list(self.balance_selection)

    def open_payable_form(self):
        labels = self._debt_options(False)
        if not labels:
            messagebox.showinfo("Sin saldos pendientes", "No hay deudas pendientes para pagar.", parent=self.root)
            return
        fields = [
            self._date_field(), {"label": "Deuda", "key": "selected", "options": labels,
                                 "readonly": True, "required": True},
            self._money_field("Importe del pago", "amount"),
            {"label": "Medio de pago", "key": "method", "options": list(PAYMENT_METHODS), "readonly": True, "default": "efectivo"},
            {"label": "Detalle opcional", "key": "note", "required": False},
        ]
        def save(v):
            record_id = self.db.pay_payable(
                self.balance_selection[v["selected"]], day=parse_date(v["day"]),
                amount_cents=parse_cents(v["amount"]), method=v["method"], note=v["note"],
            )
            return "payable_payments", record_id
        self._form("Pagar una deuda", fields, save, "Pago registrado; el saldo de la deuda fue actualizado.")

    def open_receivable_form(self):
        labels = self._debt_options(True)
        if not labels:
            messagebox.showinfo("Sin clientes deudores", "No hay saldos de clientes pendientes para cobrar.", parent=self.root)
            return
        fields = [
            self._date_field(), {"label": "Cuenta del cliente", "key": "selected", "options": labels,
                                 "readonly": True, "required": True},
            self._money_field("Importe del cobro", "amount"),
            {"label": "Medio de cobro", "key": "method", "options": list(PAYMENT_METHODS), "readonly": True, "default": "efectivo"},
            {"label": "Detalle opcional", "key": "note", "required": False},
        ]
        def save(v):
            record_id = self.db.collect_receivable(
                self.balance_selection[v["selected"]], day=parse_date(v["day"]),
                amount_cents=parse_cents(v["amount"]), method=v["method"], note=v["note"],
            )
            return "receivable_payments", record_id
        self._form("Registrar cobro de cliente", fields, save,
                   "Cobro registrado y sumado a caja según el medio de pago.")

    def import_csv(self):
        source = filedialog.askopenfilename(parent=self.root, title="Elegir CSV de comprobantes",
                                            filetypes=[("Archivos CSV", "*.csv"), ("Todos los archivos", "*.*")])
        if not source:
            return
        try:
            count = importar_comprobantes_csv(self.db, source)
        except (ValueError, OSError) as exc:
            messagebox.showerror("No se pudo importar", str(exc), parent=self.root)
            self._set_status(f"Error al importar: {exc}", error=True)
            return
        self._set_status(f"Importación terminada: {count} comprobante(s).")
        messagebox.showinfo("Importación terminada", f"Se importaron {count} comprobante(s).", parent=self.root)
        self.refresh_all()

    def save_xlsx(self):
        start, end = self.period_range()
        destination = filedialog.asksaveasfilename(parent=self.root, title="Guardar planilla",
            initialfile=f"faustina_{start}_{end}.xlsx", defaultextension=".xlsx",
            filetypes=[("Excel", "*.xlsx")])
        if not destination:
            return
        try:
            path = exportar_xlsx(self.db, destination, start, end)
        except (OSError, ImportError, ValueError) as exc:
            messagebox.showerror("No se pudo exportar", str(exc), parent=self.root)
            return
        self._set_status(f"Excel guardado: {path.name}")
        messagebox.showinfo("Planilla lista", f"Se guardó el archivo:\n{path}", parent=self.root)

    def save_daily_pdf(self):
        try:
            day = parse_date(self.period_date.get())
        except ValueError as exc:
            messagebox.showerror("Fecha inválida", str(exc), parent=self.root)
            return
        self.pdf_dir.mkdir(parents=True, exist_ok=True)
        path = filedialog.asksaveasfilename(parent=self.root, title="Guardar cierre diario PDF",
            initialdir=self.pdf_dir, initialfile=f"faustina_cierre_diario_{day}.pdf",
            defaultextension=".pdf", filetypes=[("PDF", "*.pdf")])
        if not path:
            return
        path = Path(path)
        opening = self._ask_money("Cierre diario", "¿Cuál fue el efectivo inicial?")
        if opening is None:
            return
        counted = self._ask_money("Cierre diario", "¿Cuánto efectivo contaste al cerrar?")
        if counted is None:
            return
        try:
            exportar_cierre_diario(self.db, path, day, opening, counted, self.logo_path)
        except (OSError, ImportError, ValueError) as exc:
            messagebox.showerror("No se pudo crear el cierre", str(exc), parent=self.root)
            return
        self._set_status(f"Cierre diario PDF creado: {path.name}")
        self._ask_open_folder(path)

    def save_monthly_pdf(self):
        try:
            selected = date.fromisoformat(parse_date(self.period_date.get()))
        except ValueError as exc:
            messagebox.showerror("Fecha inválida", str(exc), parent=self.root)
            return
        start = selected.replace(day=1).isoformat()
        next_month = (selected.replace(day=28) + timedelta(days=4)).replace(day=1)
        end = (next_month - timedelta(days=1)).isoformat()
        self.pdf_dir.mkdir(parents=True, exist_ok=True)
        destination = filedialog.asksaveasfilename(parent=self.root, title="Guardar cierre mensual PDF",
            initialfile=f"faustina_cierre_mensual_{start}_{end}.pdf", defaultextension=".pdf",
            initialdir=self.pdf_dir, filetypes=[("PDF", "*.pdf")])
        if not destination:
            return
        try:
            path = exportar_cierre_mensual(self.db, destination, start, end, self.logo_path)
        except (OSError, ImportError, ValueError) as exc:
            messagebox.showerror("No se pudo crear el PDF", str(exc), parent=self.root)
            return
        self._set_status(f"Cierre mensual PDF creado: {path.name}")
        self._ask_open_folder(path)

    def _ask_money(self, title, prompt):
        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.configure(bg=BG)
        dialog.transient(self.root)
        dialog.grab_set()
        ttk.Label(dialog, text=prompt, padding=16, wraplength=380).pack(fill="x")
        variable = tk.StringVar()
        entry = ttk.Entry(dialog, textvariable=variable, font=FONT)
        entry.pack(fill="x", padx=16, pady=6, ipady=6)
        result = {"value": None}
        def accept():
            try:
                result["value"] = parse_cents(variable.get())
            except ValueError as exc:
                messagebox.showerror("Importe inválido", str(exc), parent=dialog)
                return
            dialog.destroy()
        ttk.Button(dialog, text="Aceptar", style="Primary.TButton", command=accept).pack(pady=12)
        entry.focus_set()
        self.root.wait_window(dialog)
        return result["value"]

    def _ask_open_folder(self, path: Path):
        if messagebox.askyesno("Reporte listo", f"Archivo guardado:\n{path}\n\n¿Abrir la carpeta?", parent=self.root):
            import os
            os.startfile(str(path.parent))

    def backup_to_folder(self):
        folder = filedialog.askdirectory(parent=self.root, title="Elegir carpeta para el respaldo")
        if not folder:
            return
        try:
            path = self.db.backup(folder)
        except OSError as exc:
            messagebox.showerror("No se pudo crear el respaldo", str(exc), parent=self.root)
            return
        self.last_backup = path
        self._update_footer()
        self._set_status(f"Respaldo creado: {path}")
        messagebox.showinfo("Respaldo creado", f"Guardado en:\n{path}", parent=self.root)

    def restore_backup(self):
        source = filedialog.askopenfilename(parent=self.root, title="Elegir respaldo para restaurar",
            filetypes=[("Base SQLite", "*.db"), ("Todos los archivos", "*.*")])
        if not source:
            return
        if not messagebox.askyesno("Confirmar restauración",
                "La base actual se reemplazará por el respaldo elegido. Se guardará una copia de la base actual antes de continuar.\n\n¿Restaurar?",
                icon="warning", parent=self.root):
            return
        try:
            self.last_backup = self.db.backup(self.backup_dir)
            self.db.restore(source)
        except (OSError, ValueError) as exc:
            messagebox.showerror("No se pudo restaurar", str(exc), parent=self.root)
            return
        self._load_arca_invoice_template_fields()
        self._update_footer()
        self._set_status("Respaldo restaurado correctamente.")
        messagebox.showinfo("Restauración completa", "La base local se reemplazó y ya está abierta.", parent=self.root)
        self.refresh_all()

    def on_close(self):
        try:
            self.db.backup(self.backup_dir)
            self.db.close()
        except (OSError, sqlite3.Error) as exc:
            if not messagebox.askyesno("Error al crear el respaldo",
                    f"No se pudo completar el respaldo al cerrar:\n{exc}\n\n¿Cerrar de todos modos?",
                    icon="warning", parent=self.root):
                return
        self.root.destroy()
