import sqlite3
import tkinter as tk
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from xml.etree import ElementTree as ET


APP_DIR = Path(__file__).resolve().parent
DB_PATH = APP_DIR / "seguimiento_obras.db"


class Database:
    def __init__(self, path: Path):
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.migrate()

    def migrate(self):
        statements = [
            """
            CREATE TABLE IF NOT EXISTS obras (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sucursal TEXT NOT NULL DEFAULT '',
                nombre TEXT NOT NULL,
                cliente TEXT NOT NULL DEFAULT '',
                ubicacion TEXT NOT NULL DEFAULT '',
                inicio TEXT NOT NULL DEFAULT '',
                fin_previsto TEXT NOT NULL DEFAULT '',
                estado TEXT NOT NULL DEFAULT 'En curso',
                notas TEXT NOT NULL DEFAULT ''
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS rubros (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                obra_id INTEGER NOT NULL,
                nombre TEXT NOT NULL,
                proveedor TEXT NOT NULL DEFAULT '',
                descripcion TEXT NOT NULL DEFAULT '',
                fecha_inicio TEXT NOT NULL DEFAULT '',
                fecha_fin TEXT NOT NULL DEFAULT '',
                avance REAL NOT NULL DEFAULT 0,
                finalizado INTEGER NOT NULL DEFAULT 0,
                UNIQUE (obra_id, nombre),
                FOREIGN KEY (obra_id) REFERENCES obras(id) ON DELETE CASCADE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS etapas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                obra_id INTEGER NOT NULL,
                nombre TEXT NOT NULL,
                porcentaje_plan REAL NOT NULL DEFAULT 0,
                avance REAL NOT NULL DEFAULT 0,
                fecha_inicio TEXT NOT NULL DEFAULT '',
                fecha_fin TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (obra_id) REFERENCES obras(id) ON DELETE CASCADE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS presupuesto_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                obra_id INTEGER NOT NULL,
                rubro TEXT NOT NULL,
                proveedor TEXT NOT NULL DEFAULT '',
                item TEXT NOT NULL DEFAULT '',
                descripcion TEXT NOT NULL DEFAULT '',
                cantidad REAL NOT NULL DEFAULT 0,
                unidad TEXT NOT NULL DEFAULT '',
                precio_unitario REAL NOT NULL DEFAULT 0,
                mano_obra_unitario REAL NOT NULL DEFAULT 0,
                estado TEXT NOT NULL DEFAULT 'En analisis',
                fecha_inicio TEXT NOT NULL DEFAULT '',
                fecha_fin TEXT NOT NULL DEFAULT '',
                avance REAL NOT NULL DEFAULT 0,
                certificado_final INTEGER NOT NULL DEFAULT 0,
                predecesora_id INTEGER,
                recurso TEXT NOT NULL DEFAULT '',
                prioridad TEXT NOT NULL DEFAULT 'Normal',
                costo_real REAL NOT NULL DEFAULT 0,
                tipo_tarea TEXT NOT NULL DEFAULT 'Tarea',
                FOREIGN KEY (obra_id) REFERENCES obras(id) ON DELETE CASCADE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS certificaciones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                obra_id INTEGER NOT NULL,
                numero TEXT NOT NULL,
                fecha TEXT NOT NULL,
                periodo TEXT NOT NULL DEFAULT '',
                rubro TEXT NOT NULL DEFAULT '',
                proveedor TEXT NOT NULL DEFAULT '',
                porcentaje REAL NOT NULL DEFAULT 0,
                monto REAL NOT NULL DEFAULT 0,
                estado TEXT NOT NULL DEFAULT 'Pendiente',
                es_final INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (obra_id) REFERENCES obras(id) ON DELETE CASCADE
            )
            """,
        ]
        for statement in statements:
            self.conn.execute(statement)
        self.ensure_column("obras", "sucursal", "TEXT NOT NULL DEFAULT ''")
        self.ensure_column("rubros", "proveedor", "TEXT NOT NULL DEFAULT ''")
        self.ensure_column("presupuesto_items", "proveedor", "TEXT NOT NULL DEFAULT ''")
        self.ensure_column("presupuesto_items", "item", "TEXT NOT NULL DEFAULT ''")
        self.ensure_column("presupuesto_items", "estado", "TEXT NOT NULL DEFAULT 'En analisis'")
        self.ensure_column("presupuesto_items", "mano_obra_unitario", "REAL NOT NULL DEFAULT 0")
        self.ensure_column("presupuesto_items", "fecha_inicio", "TEXT NOT NULL DEFAULT ''")
        self.ensure_column("presupuesto_items", "fecha_fin", "TEXT NOT NULL DEFAULT ''")
        self.ensure_column("presupuesto_items", "avance", "REAL NOT NULL DEFAULT 0")
        self.ensure_column("presupuesto_items", "certificado_final", "INTEGER NOT NULL DEFAULT 0")
        self.ensure_column("presupuesto_items", "predecesora_id", "INTEGER")
        self.ensure_column("presupuesto_items", "recurso", "TEXT NOT NULL DEFAULT ''")
        self.ensure_column("presupuesto_items", "prioridad", "TEXT NOT NULL DEFAULT 'Normal'")
        self.ensure_column("presupuesto_items", "costo_real", "REAL NOT NULL DEFAULT 0")
        self.ensure_column("presupuesto_items", "tipo_tarea", "TEXT NOT NULL DEFAULT 'Tarea'")
        self.ensure_column("certificaciones", "rubro", "TEXT NOT NULL DEFAULT ''")
        self.ensure_column("certificaciones", "proveedor", "TEXT NOT NULL DEFAULT ''")
        self.ensure_column("certificaciones", "es_final", "INTEGER NOT NULL DEFAULT 0")
        self.conn.commit()
        self.backfill_rubros()

    def ensure_column(self, table, column, definition):
        columns = [row["name"] for row in self.conn.execute(f"PRAGMA table_info({table})")]
        if column not in columns:
            self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def fetchall(self, query, params=()):
        return self.conn.execute(query, params).fetchall()

    def fetchone(self, query, params=()):
        return self.conn.execute(query, params).fetchone()

    def execute(self, query, params=()):
        cur = self.conn.execute(query, params)
        self.conn.commit()
        return cur.lastrowid

    def backfill_rubros(self):
        rows = self.fetchall("SELECT DISTINCT obra_id, rubro FROM presupuesto_items WHERE rubro <> ''")
        for row in rows:
            provider = self.fetchone(
                "SELECT proveedor FROM presupuesto_items WHERE obra_id = ? AND rubro = ? AND proveedor <> '' LIMIT 1",
                (row["obra_id"], row["rubro"]),
            )
            self.conn.execute(
                "INSERT OR IGNORE INTO rubros (obra_id, nombre, proveedor) VALUES (?, ?, ?)",
                (row["obra_id"], row["rubro"], provider["proveedor"] if provider else ""),
            )
        self.conn.commit()


class EntryDialog(tk.Toplevel):
    def __init__(self, parent, title, fields, initial=None):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.result = None
        self.fields = fields
        self.vars = {}
        initial = initial or {}

        frame = ttk.Frame(self, padding=18)
        frame.grid(row=0, column=0, sticky="nsew")

        for idx, field in enumerate(fields):
            ttk.Label(frame, text=field["label"]).grid(row=idx, column=0, sticky="w", pady=5)
            var = tk.StringVar(value=str(initial.get(field["key"], field.get("default", ""))))
            self.vars[field["key"]] = var
            if field.get("type") == "textarea":
                text = tk.Text(frame, width=42, height=5, wrap="word")
                text.insert("1.0", var.get())
                text.grid(row=idx, column=1, sticky="ew", pady=5)
                self.vars[field["key"]] = text
            elif field.get("choices"):
                combo = ttk.Combobox(frame, textvariable=var, values=field["choices"], state="readonly", width=39)
                combo.grid(row=idx, column=1, sticky="ew", pady=5)
            else:
                entry = ttk.Entry(frame, textvariable=var, width=42)
                entry.grid(row=idx, column=1, sticky="ew", pady=5)

        buttons = ttk.Frame(frame)
        buttons.grid(row=len(fields), column=0, columnspan=2, sticky="e", pady=(14, 0))
        ttk.Button(buttons, text="Cancelar", command=self.destroy).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(buttons, text="Guardar", command=self.submit).grid(row=0, column=1)

        self.bind("<Escape>", lambda _event: self.destroy())
        self.transient(parent)
        self.grab_set()
        self.wait_visibility()
        self.focus()
        self.wait_window()

    def submit(self):
        values = {}
        for field in self.fields:
            widget = self.vars[field["key"]]
            value = widget.get("1.0", "end").strip() if isinstance(widget, tk.Text) else widget.get().strip()
            if field.get("required") and not value:
                messagebox.showwarning("Dato requerido", f"Completá: {field['label']}", parent=self)
                return
            if field.get("numeric"):
                try:
                    value = float(value.replace(",", ".")) if value else 0.0
                except ValueError:
                    messagebox.showwarning("Número inválido", f"Revisá: {field['label']}", parent=self)
                    return
            values[field["key"]] = value
        self.result = values
        self.destroy()


class ObrasApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Panel de Obras - Supermercado")
        self.geometry("1280x780")
        self.minsize(1080, 680)
        self.db = Database(DB_PATH)
        self.current_obra_id = None
        self.configure(bg="#eef3f5")
        self.setup_style()
        self.build_ui()
        self.load_obras()

    def setup_style(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10))
        style.configure("App.TFrame", background="#eef3f5")
        style.configure("Header.TFrame", background="#D71920")
        style.configure("HeaderTitle.TLabel", font=("Segoe UI", 20, "bold"), background="#D71920", foreground="#ffffff")
        style.configure("HeaderSub.TLabel", font=("Segoe UI", 10), background="#D71920", foreground="#FFE8A3")
        style.configure("Title.TLabel", font=("Segoe UI", 18, "bold"), background="#eef3f5", foreground="#1c2b33")
        style.configure("Panel.TFrame", background="#ffffff", relief="flat", borderwidth=0)
        style.configure("Panel.TLabel", background="#ffffff", foreground="#1c2b33")
        style.configure("Metric.TLabel", background="#ffffff", foreground="#60717c")
        style.configure("MetricValue.TLabel", background="#ffffff", foreground="#0f1720", font=("Segoe UI", 16, "bold"))
        style.configure("TButton", padding=(10, 6))
        style.configure("Accent.TButton", padding=(12, 8), background="#FFD200", foreground="#1c2b33")
        style.map("Accent.TButton", background=[("active", "#FFE16A")], foreground=[("active", "#1c2b33")])
        style.configure("Treeview", rowheight=30, fieldbackground="#ffffff", background="#ffffff", borderwidth=0)
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"), background="#e6eef1", foreground="#1c2b33")
        style.map("Treeview", background=[("selected", "#cfe7f2")], foreground=[("selected", "#0f1720")])
        style.configure("TNotebook", background="#eef3f5", borderwidth=0)
        style.configure("TNotebook.Tab", padding=(14, 8), font=("Segoe UI", 9, "bold"))

    def build_ui(self):
        root = ttk.Frame(self, padding=14, style="App.TFrame")
        root.pack(fill="both", expand=True)
        root.columnconfigure(1, weight=1)
        root.rowconfigure(1, weight=1)

        header = ttk.Frame(root, style="Header.TFrame", padding=(18, 14))
        header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="Panel de Obras por Sucursal", style="HeaderTitle.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(header, text="Cotizaciones, avance, certificaciones y programacion visual", style="HeaderSub.TLabel").grid(row=1, column=0, sticky="w", pady=(3, 0))
        ttk.Button(header, text="+ Nueva obra", command=self.add_obra, style="Accent.TButton").grid(row=0, column=1, rowspan=2, padx=(8, 0))

        sidebar = ttk.Frame(root, style="Panel.TFrame", padding=10)
        sidebar.grid(row=1, column=0, sticky="nsw", padx=(0, 12))
        sidebar.rowconfigure(1, weight=1)
        ttk.Label(sidebar, text="Sucursales / Obras", style="Panel.TLabel", font=("Segoe UI", 12, "bold")).grid(row=0, column=0, sticky="w")
        self.obras_list = tk.Listbox(
            sidebar,
            width=32,
            height=24,
            activestyle="none",
            borderwidth=0,
            highlightthickness=0,
            bg="#ffffff",
            fg="#1c2b33",
            selectbackground="#cfe7f2",
            selectforeground="#0f1720",
            font=("Segoe UI", 10),
        )
        self.obras_list.grid(row=1, column=0, sticky="nsew", pady=8)
        self.obras_list.bind("<<ListboxSelect>>", self.on_obra_selected)
        ttk.Button(sidebar, text="Editar obra", command=self.edit_obra).grid(row=2, column=0, sticky="ew", pady=(4, 0))
        ttk.Button(sidebar, text="Eliminar obra", command=self.delete_obra).grid(row=3, column=0, sticky="ew", pady=(6, 0))

        main = ttk.Frame(root)
        main.grid(row=1, column=1, sticky="nsew")
        main.rowconfigure(2, weight=1)
        main.columnconfigure(0, weight=1)

        self.summary = ttk.Frame(main, style="Panel.TFrame", padding=12)
        self.summary.grid(row=0, column=0, sticky="ew")
        for i in range(4):
            self.summary.columnconfigure(i, weight=1)

        self.metric_labels = []
        for i, title in enumerate(["Presupuesto base", "Avance ponderado", "Certificado", "Saldo estimado"]):
            box = ttk.Frame(self.summary, style="Panel.TFrame", padding=8)
            box.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 8, 0))
            ttk.Label(box, text=title, style="Metric.TLabel").pack(anchor="w")
            value = ttk.Label(box, text="-", style="MetricValue.TLabel")
            value.pack(anchor="w", pady=(3, 0))
            self.metric_labels.append(value)

        self.detail_label = ttk.Label(main, text="Seleccioná o creá una obra para comenzar.", font=("Segoe UI", 11))
        self.detail_label.grid(row=1, column=0, sticky="ew", pady=10)

        self.tabs = ttk.Notebook(main)
        self.tabs.grid(row=2, column=0, sticky="nsew")
        self.build_etapas_tab()
        self.build_presupuesto_tab()
        self.build_gantt_tab()
        self.build_resumen_cotizaciones_tab()
        self.build_certificaciones_tab()
        self.build_informes_tab()

    def build_table_tab(self, title, columns, buttons):
        tab = ttk.Frame(self.tabs, padding=10)
        tab.rowconfigure(0, weight=1)
        tab.columnconfigure(0, weight=1)
        tree = ttk.Treeview(tab, columns=[col[0] for col in columns], show="headings", selectmode="browse")
        for key, label, width, anchor in columns:
            tree.heading(key, text=label)
            tree.column(key, width=width, anchor=anchor)
        tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(tab, orient="vertical", command=tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        tree.configure(yscrollcommand=scroll.set)
        actions = ttk.Frame(tab)
        actions.grid(row=1, column=0, columnspan=2, sticky="e", pady=(10, 0))
        for idx, (label, command) in enumerate(buttons):
            ttk.Button(actions, text=label, command=command).grid(row=0, column=idx, padx=(8 if idx else 0, 0))
        self.tabs.add(tab, text=title)
        return tree

    def build_etapas_tab(self):
        self.etapas_tree = self.build_table_tab(
            "Etapas y avances",
            [
                ("nombre", "Etapa", 230, "w"),
                ("peso", "% plan", 80, "e"),
                ("avance", "% avance", 90, "e"),
                ("ponderado", "% ponderado", 110, "e"),
                ("inicio", "Inicio", 110, "center"),
                ("fin", "Fin", 110, "center"),
            ],
            [("Agregar", self.add_etapa), ("Editar", self.edit_etapa), ("Eliminar", self.delete_etapa)],
        )

    def build_presupuesto_tab(self):
        tab = ttk.Frame(self.tabs, padding=10)
        tab.rowconfigure(1, weight=1)
        tab.columnconfigure(0, weight=1)

        toolbar = ttk.Frame(tab)
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(toolbar, text="Presupuestos por rubro", style="Panel.TLabel", font=("Segoe UI", 11, "bold")).grid(row=0, column=0, sticky="w")
        toolbar.columnconfigure(0, weight=1)
        buttons = [
            ("Nuevo rubro", self.add_rubro),
            ("Editar rubro", self.edit_rubro),
            ("Eliminar rubro", self.delete_rubro),
            ("Importar planilla", self.import_rubro_planilla),
            ("Agregar item", self.add_item),
            ("Editar item", self.edit_item),
            ("Eliminar item", self.delete_item),
            ("Exportar Excel", self.export_budget_workbook),
        ]
        for idx, (label, command) in enumerate(buttons):
            ttk.Button(toolbar, text=label, command=command).grid(row=0, column=idx + 1, padx=(8, 0))

        self.presupuesto_tabs = ttk.Notebook(tab)
        self.presupuesto_tabs.grid(row=1, column=0, sticky="nsew")
        self.rubro_trees = {}
        self.rubro_cert_trees = {}
        self.rubro_tab_names = {}
        self.tabs.add(tab, text="Presupuestos")

    def create_rubro_tree(self, parent, rubro, tab_title=None):
        frame = ttk.Frame(parent, padding=8)
        frame.rowconfigure(0, weight=3)
        frame.rowconfigure(3, weight=1)
        frame.columnconfigure(0, weight=1)
        columns = [
            ("item", "ITEM", 80, "w"),
            ("descripcion", "DESCRIPCION", 310, "w"),
            ("unidad", "UN.", 58, "center"),
            ("cantidad", "COMP.", 75, "e"),
            ("mat_unit", "P. UNIT MAT.", 105, "e"),
            ("mat_total", "TOTAL MAT.", 105, "e"),
            ("mo_unit", "P. UNIT MO", 105, "e"),
            ("mo_total", "TOTAL MO", 105, "e"),
            ("total", "TOTAL ITEM", 110, "e"),
        ]
        tree = ttk.Treeview(frame, columns=[col[0] for col in columns], show="headings", selectmode="browse")
        for key, label, width, anchor in columns:
            tree.heading(key, text=label)
            tree.column(key, width=width, anchor=anchor)
        tree.grid(row=0, column=0, sticky="nsew")
        y_scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
        x_scroll.grid(row=1, column=0, sticky="ew")
        tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)

        cert_columns = [
            ("numero", "Certificado", 95, "w"),
            ("fecha", "Fecha", 95, "center"),
            ("periodo", "Periodo", 110, "w"),
            ("porcentaje", "%", 70, "e"),
            ("monto", "Monto", 120, "e"),
            ("estado", "Estado", 110, "center"),
            ("final", "Final", 70, "center"),
        ]
        cert_tree = ttk.Treeview(frame, columns=[col[0] for col in cert_columns], show="headings", height=5, selectmode="browse")
        for key, label, width, anchor in cert_columns:
            cert_tree.heading(key, text=label)
            cert_tree.column(key, width=width, anchor=anchor)
        ttk.Label(frame, text="Certificaciones del rubro", style="Panel.TLabel", font=("Segoe UI", 9, "bold")).grid(row=2, column=0, sticky="sw", pady=(10, 3))
        cert_tree.grid(row=3, column=0, sticky="nsew")
        self.presupuesto_tabs.add(frame, text=tab_title or rubro)
        self.rubro_tab_names[tab_title or rubro] = rubro
        self.rubro_trees[rubro] = tree
        self.rubro_cert_trees[rubro] = cert_tree
        return tree

    def build_gantt_tab(self):
        tab = ttk.Frame(self.tabs, padding=10)
        tab.rowconfigure(1, weight=1)
        tab.columnconfigure(0, weight=1)
        toolbar = ttk.Frame(tab)
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(toolbar, text="Planificacion visual por itemizado", style="Panel.TLabel", font=("Segoe UI", 11, "bold")).grid(row=0, column=0, sticky="w")
        toolbar.columnconfigure(0, weight=1)
        ttk.Button(toolbar, text="Editar fechas", command=self.edit_gantt_task).grid(row=0, column=1, sticky="e")
        ttk.Button(toolbar, text="Actualizar Gantt", command=self.draw_gantt).grid(row=0, column=2, padx=(8, 0), sticky="e")
        ttk.Button(toolbar, text="Exportar Excel", command=self.export_budget_workbook).grid(row=0, column=3, padx=(8, 0), sticky="e")

        body = ttk.PanedWindow(tab, orient="horizontal")
        body.grid(row=1, column=0, sticky="nsew")

        list_frame = ttk.Frame(body)
        list_frame.rowconfigure(0, weight=1)
        list_frame.columnconfigure(0, weight=1)
        self.gantt_tree = ttk.Treeview(
            list_frame,
            columns=["rubro", "item", "nombre", "duracion", "inicio", "fin", "avance", "predecesora", "recurso", "estado"],
            show="headings",
            selectmode="browse",
        )
        for key, label, width, anchor in [
            ("rubro", "Rubro", 120, "w"),
            ("item", "Item", 65, "w"),
            ("nombre", "Nombre de tarea", 260, "w"),
            ("duracion", "Duracion", 80, "e"),
            ("inicio", "Comienzo", 95, "center"),
            ("fin", "Fin", 95, "center"),
            ("avance", "%", 60, "e"),
            ("predecesora", "Predecesora", 95, "w"),
            ("recurso", "Recurso", 120, "w"),
            ("estado", "Estado", 105, "center"),
        ]:
            self.gantt_tree.heading(key, text=label)
            self.gantt_tree.column(key, width=width, anchor=anchor)
        self.gantt_tree.grid(row=0, column=0, sticky="nsew")
        self.gantt_tree.bind("<Double-1>", lambda _event: self.edit_gantt_task())
        ttk.Scrollbar(list_frame, orient="vertical", command=self.gantt_tree.yview).grid(row=0, column=1, sticky="ns")
        body.add(list_frame, weight=3)

        canvas_frame = ttk.Frame(body)
        canvas_frame.rowconfigure(0, weight=1)
        canvas_frame.columnconfigure(0, weight=1)
        self.gantt_canvas = tk.Canvas(canvas_frame, bg="#fbfcfd", highlightthickness=0)
        self.gantt_canvas.grid(row=0, column=0, sticky="nsew")
        y_scroll = ttk.Scrollbar(canvas_frame, orient="vertical", command=self.gantt_canvas.yview)
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll = ttk.Scrollbar(canvas_frame, orient="horizontal", command=self.gantt_canvas.xview)
        x_scroll.grid(row=1, column=0, sticky="ew")
        self.gantt_canvas.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        self.gantt_canvas.bind("<Configure>", lambda _event: self.draw_gantt())
        body.add(canvas_frame, weight=4)
        self.tabs.add(tab, text="Gantt")

    def build_informes_tab(self):
        tab = ttk.Frame(self.tabs, padding=10)
        tab.rowconfigure(1, weight=1)
        tab.columnconfigure(0, weight=1)
        toolbar = ttk.Frame(tab)
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(toolbar, text="Informes del proyecto", style="Panel.TLabel", font=("Segoe UI", 11, "bold")).grid(row=0, column=0, sticky="w")
        toolbar.columnconfigure(0, weight=1)
        ttk.Button(toolbar, text="Actualizar", command=self.load_informes).grid(row=0, column=1)

        self.informes_text = tk.Text(tab, wrap="word", bg="#ffffff", fg="#1c2b33", relief="flat", padx=16, pady=14, font=("Segoe UI", 10))
        self.informes_text.grid(row=1, column=0, sticky="nsew")
        self.tabs.add(tab, text="Informes")

    def build_resumen_cotizaciones_tab(self):
        tab = ttk.Frame(self.tabs, padding=10)
        tab.rowconfigure(1, weight=1)
        tab.columnconfigure(0, weight=3)
        tab.columnconfigure(1, weight=2)
        toolbar = ttk.Frame(tab)
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        ttk.Label(toolbar, text="Resumen por rubro", style="Panel.TLabel", font=("Segoe UI", 11, "bold")).grid(row=0, column=0, sticky="w")
        toolbar.columnconfigure(0, weight=1)
        ttk.Button(toolbar, text="Actualizar", command=self.refresh_detail).grid(row=0, column=1, padx=(8, 0))
        ttk.Button(toolbar, text="Certificar proveedor", command=self.cert_from_quote).grid(row=0, column=2, padx=(8, 0))

        tree_frame = ttk.Frame(tab)
        tree_frame.grid(row=1, column=0, sticky="nsew", padx=(0, 10))
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)
        columns = [
            ("rubro", "Rubro", 180, "w"),
            ("proveedor", "Proveedor", 160, "w"),
            ("total", "Total cotizado", 130, "e"),
            ("incidencia", "Incidencia", 95, "e"),
            ("ratio", "Ratio", 90, "e"),
            ("estado", "Estado", 120, "center"),
        ]
        self.resumen_tree = ttk.Treeview(tree_frame, columns=[col[0] for col in columns], show="headings", selectmode="browse")
        for key, label, width, anchor in columns:
            self.resumen_tree.heading(key, text=label)
            self.resumen_tree.column(key, width=width, anchor=anchor)
        self.resumen_tree.grid(row=0, column=0, sticky="nsew")
        ttk.Scrollbar(tree_frame, orient="vertical", command=self.resumen_tree.yview).grid(row=0, column=1, sticky="ns")

        self.incidence_canvas = tk.Canvas(tab, bg="#ffffff", highlightthickness=0)
        self.incidence_canvas.grid(row=1, column=1, sticky="nsew")
        self.incidence_canvas.bind("<Configure>", lambda _event: self.draw_incidence_chart())
        self.tabs.add(tab, text="Resumen")

    def build_certificaciones_tab(self):
        self.cert_tree = self.build_table_tab(
            "Certificaciones",
            [
                ("numero", "Nro.", 90, "w"),
                ("fecha", "Fecha", 110, "center"),
                ("periodo", "Período", 150, "w"),
                ("rubro", "Rubro", 150, "w"),
                ("proveedor", "Proveedor", 150, "w"),
                ("porcentaje", "%", 80, "e"),
                ("monto", "Monto", 120, "e"),
                ("estado", "Estado", 120, "center"),
                ("final", "Final", 70, "center"),
            ],
            [("Agregar", self.add_cert), ("Editar", self.edit_cert), ("Eliminar", self.delete_cert), ("Exportar Excel", self.export_budget_workbook)],
        )

    def selected_tree_id(self, tree):
        selected = tree.selection()
        return int(selected[0]) if selected else None

    def require_obra(self):
        if not self.current_obra_id:
            messagebox.showinfo("Sin obra", "Primero creá o seleccioná una obra.")
            return False
        return True

    def load_obras(self, selected_id=None):
        self.obras = self.db.fetchall("SELECT * FROM obras ORDER BY sucursal, nombre")
        self.obras_list.delete(0, "end")
        select_index = 0
        for idx, obra in enumerate(self.obras):
            prefix = f"Suc. {obra['sucursal']} | " if obra["sucursal"] else ""
            self.obras_list.insert("end", f"{prefix}{obra['nombre']}  [{obra['estado']}]")
            if selected_id and obra["id"] == selected_id:
                select_index = idx
        if self.obras:
            self.obras_list.selection_set(select_index)
            self.obras_list.event_generate("<<ListboxSelect>>")
        else:
            self.current_obra_id = None
            self.refresh_detail()

    def on_obra_selected(self, _event=None):
        selection = self.obras_list.curselection()
        if not selection:
            return
        self.current_obra_id = self.obras[selection[0]]["id"]
        self.refresh_detail()

    def refresh_detail(self):
        self.clear_trees()
        if not self.current_obra_id:
            self.detail_label.configure(text="Seleccioná o creá una obra para comenzar.")
            for label in self.metric_labels:
                label.configure(text="-")
            return

        obra = self.db.fetchone("SELECT * FROM obras WHERE id = ?", (self.current_obra_id,))
        self.detail_label.configure(
            text=f"Sucursal {obra['sucursal']} | Obra: {obra['nombre']} | Cliente: {obra['cliente']} | Ubicacion: {obra['ubicacion']} | Estado: {obra['estado']}"
        )
        self.load_etapas()
        self.load_presupuesto()
        self.draw_gantt()
        self.load_resumen_cotizaciones()
        self.load_certificaciones()
        self.load_informes()
        self.refresh_metrics()

    def clear_trees(self):
        for tree in (self.etapas_tree, self.resumen_tree, self.cert_tree):
            for item in tree.get_children():
                tree.delete(item)
        if hasattr(self, "presupuesto_tabs"):
            for tab_id in self.presupuesto_tabs.tabs():
                self.presupuesto_tabs.forget(tab_id)
            self.rubro_trees = {}
            self.rubro_cert_trees = {}
            self.rubro_tab_names = {}

    def refresh_metrics(self):
        presupuesto = self.presupuesto_base()
        avance = self.db.fetchone(
            "SELECT COALESCE(SUM((porcentaje_plan * avance) / 100), 0) AS total FROM etapas WHERE obra_id = ?",
            (self.current_obra_id,),
        )["total"]
        certificado = self.db.fetchone(
            "SELECT COALESCE(SUM(monto), 0) AS total FROM certificaciones WHERE obra_id = ?",
            (self.current_obra_id,),
        )["total"]
        saldo = presupuesto - certificado
        values = [money(presupuesto), f"{avance:.1f}%", money(certificado), money(saldo)]
        for label, value in zip(self.metric_labels, values):
            label.configure(text=value)

    def load_etapas(self):
        rows = self.db.fetchall("SELECT * FROM etapas WHERE obra_id = ? ORDER BY id", (self.current_obra_id,))
        for row in rows:
            ponderado = row["porcentaje_plan"] * row["avance"] / 100
            self.etapas_tree.insert(
                "", "end", iid=row["id"],
                values=(row["nombre"], pct(row["porcentaje_plan"]), pct(row["avance"]), pct(ponderado), row["fecha_inicio"], row["fecha_fin"]),
            )

    def load_presupuesto(self):
        rubros = self.db.fetchall("SELECT * FROM rubros WHERE obra_id = ? ORDER BY nombre", (self.current_obra_id,))
        if not rubros:
            frame = ttk.Frame(self.presupuesto_tabs, padding=18)
            ttk.Label(frame, text="Crea o importa un rubro para comenzar el presupuesto.", foreground="#60717c").pack(anchor="w")
            self.presupuesto_tabs.add(frame, text="Sin rubros")
            return
        for rubro in rubros:
            tab_title = f"{rubro['nombre']} - {rubro['proveedor']}" if rubro["proveedor"] else rubro["nombre"]
            tree = self.create_rubro_tree(self.presupuesto_tabs, rubro["nombre"], tab_title)
            rows = self.db.fetchall(
                "SELECT * FROM presupuesto_items WHERE obra_id = ? AND rubro = ? ORDER BY id",
                (self.current_obra_id, rubro["nombre"]),
            )
            for row in rows:
                mat_total = row["cantidad"] * row["precio_unitario"]
                mo_unit = row["mano_obra_unitario"]
                mo_total = row["cantidad"] * row["mano_obra_unitario"]
                total = mat_total + mo_total
                tree.insert(
                    "", "end", iid=row["id"],
                    values=(
                        row["item"],
                        row["descripcion"],
                        row["unidad"],
                        qty(row["cantidad"]),
                        money(row["precio_unitario"]),
                        money(mat_total),
                        money(mo_unit),
                        money(mo_total),
                        money(total),
                    ),
                )
            cert_tree = self.rubro_cert_trees.get(rubro["nombre"])
            cert_rows = self.db.fetchall(
                "SELECT * FROM certificaciones WHERE obra_id = ? AND rubro = ? ORDER BY fecha, id",
                (self.current_obra_id, rubro["nombre"]),
            )
            if cert_tree:
                for cert in cert_rows:
                    cert_tree.insert(
                        "", "end", iid=cert["id"],
                        values=(
                            cert["numero"],
                            cert["fecha"],
                            cert["periodo"],
                            pct(cert["porcentaje"]),
                            money(cert["monto"]),
                            cert["estado"],
                            "Si" if cert["es_final"] else "",
                        ),
                    )

    def draw_gantt(self):
        if not hasattr(self, "gantt_canvas"):
            return
        canvas = self.gantt_canvas
        canvas.delete("all")
        if hasattr(self, "gantt_tree"):
            for item in self.gantt_tree.get_children():
                self.gantt_tree.delete(item)
        if not self.current_obra_id:
            canvas.create_text(28, 28, text="Selecciona una obra para ver el Gantt.", anchor="nw", fill="#60717c", font=("Segoe UI", 12))
            canvas.configure(scrollregion=(0, 0, 900, 240))
            return

        rows = self.db.fetchall(
            """
            SELECT id, rubro, proveedor, item, descripcion, fecha_inicio, fecha_fin, avance, estado,
                   predecesora_id, recurso, prioridad, costo_real, tipo_tarea
            FROM presupuesto_items
            WHERE obra_id = ?
            ORDER BY COALESCE(NULLIF(fecha_inicio, ''), '9999-12-31'), rubro, item
            """,
            (self.current_obra_id,),
        )
        tasks = []
        for row in rows:
            start = parse_date(row["fecha_inicio"])
            end = parse_date(row["fecha_fin"])
            duration = f"{(end - start).days + 1} dias" if start and end and end >= start else ""
            status = task_status(row, start, end)
            pred = self.task_label(row["predecesora_id"])
            if hasattr(self, "gantt_tree"):
                self.gantt_tree.insert(
                    "",
                    "end",
                    iid=row["id"],
                    values=(row["rubro"], row["item"], row["descripcion"], duration, row["fecha_inicio"], row["fecha_fin"], pct(row["avance"]), pred, row["recurso"], status),
                )
            if start and end:
                if end < start:
                    start, end = end, start
                tasks.append((row, start, end))

        if not tasks:
            canvas.create_text(
                28,
                28,
                text="Selecciona una tarea y usa Editar fechas para programarla.",
                anchor="nw",
                fill="#60717c",
                font=("Segoe UI", 12),
            )
            canvas.configure(scrollregion=(0, 0, 900, 240))
            return

        min_day = min(task[1] for task in tasks)
        max_day = max(task[2] for task in tasks)
        span_days = max((max_day - min_day).days + 1, 1)
        row_h = 38
        label_w = 310
        top = 54
        day_w = max(18, min(42, int((max(canvas.winfo_width(), 920) - label_w - 60) / max(span_days, 1))))
        chart_w = span_days * day_w
        total_w = label_w + chart_w + 70
        total_h = top + len(tasks) * row_h + 42

        canvas.create_rectangle(0, 0, total_w, total_h, fill="#fbfcfd", outline="")
        canvas.create_text(18, 17, text="Rubro / item", anchor="w", fill="#1c2b33", font=("Segoe UI", 10, "bold"))
        canvas.create_text(label_w, 17, text="Calendario de tareas", anchor="w", fill="#1c2b33", font=("Segoe UI", 10, "bold"))

        tick = min_day
        while tick <= max_day:
            x = label_w + (tick - min_day).days * day_w
            is_week = tick.weekday() == 0
            color = "#dbe5e9" if is_week else "#eef3f5"
            canvas.create_line(x, 42, x, total_h - 24, fill=color)
            if is_week or tick == min_day:
                canvas.create_text(x + 4, 32, text=tick.strftime("%d/%m"), anchor="w", fill="#60717c", font=("Segoe UI", 8))
            tick += timedelta(days=1)

        palette = ["#2f80ed", "#27ae60", "#f2994a", "#9b51e0", "#00a6a6", "#eb5757"]
        rubro_colors = {}
        for idx, (row, start, end) in enumerate(tasks):
            y = top + idx * row_h
            if row["rubro"] not in rubro_colors:
                rubro_colors[row["rubro"]] = palette[len(rubro_colors) % len(palette)]
            status = task_status(row, start, end)
            color = status_color(status, rubro_colors[row["rubro"]])
            bg = "#ffffff" if idx % 2 == 0 else "#f3f7f8"
            canvas.create_rectangle(0, y - 6, total_w, y + row_h - 6, fill=bg, outline="")
            label = f"{row['rubro']} | {row['item'] or row['descripcion'][:24]}"
            sub = f"{row['proveedor']} - {row['estado']}"
            canvas.create_text(18, y + 3, text=label, anchor="w", fill="#1c2b33", font=("Segoe UI", 9, "bold"))
            canvas.create_text(18, y + 20, text=sub, anchor="w", fill="#60717c", font=("Segoe UI", 8))

            x1 = label_w + (start - min_day).days * day_w + 4
            x2 = label_w + (end - min_day).days * day_w + day_w - 4
            bar_y1 = y + 5
            bar_y2 = y + 25
            canvas.create_rectangle(x1, bar_y1, x2, bar_y2, fill="#dfe8ec", outline="")
            progress_w = (x2 - x1) * clamp(row["avance"], 0, 100) / 100
            canvas.create_rectangle(x1, bar_y1, x1 + progress_w, bar_y2, fill=color, outline="")
            canvas.create_text(x2 + 8, y + 15, text=pct(row["avance"]), anchor="w", fill="#1c2b33", font=("Segoe UI", 8, "bold"))
            if row["predecesora_id"]:
                canvas.create_text(x1 - 6, y + 15, text="<", anchor="e", fill="#60717c", font=("Segoe UI", 9, "bold"))

        today = date.today()
        if min_day <= today <= max_day:
            x = label_w + (today - min_day).days * day_w + day_w / 2
            canvas.create_line(x, 42, x, total_h - 24, fill="#d64545", width=2)
            canvas.create_text(x + 5, 47, text="Hoy", anchor="w", fill="#d64545", font=("Segoe UI", 8, "bold"))

        canvas.configure(scrollregion=(0, 0, total_w, total_h))

    def task_label(self, task_id):
        if not task_id:
            return ""
        row = self.db.fetchone("SELECT item, descripcion FROM presupuesto_items WHERE id = ?", (task_id,))
        if not row:
            return ""
        return row["item"] or row["descripcion"][:18]

    def edit_gantt_task(self):
        if not self.require_obra():
            return
        item_id = self.selected_tree_id(self.gantt_tree) if hasattr(self, "gantt_tree") else None
        if not item_id:
            messagebox.showinfo("Selecciona una tarea", "Elegi una tarea del Gantt para modificar fechas.")
            return
        row = dict(self.db.fetchone("SELECT * FROM presupuesto_items WHERE id = ?", (item_id,)))
        dialog = EntryDialog(self, "Editar fechas de Gantt", gantt_fields(), row)
        if dialog.result:
            pred_id = self.resolve_predecessor(dialog.result["predecesora"], item_id)
            self.db.execute(
                """
                UPDATE presupuesto_items
                SET fecha_inicio=?, fecha_fin=?, avance=?, predecesora_id=?, recurso=?,
                    prioridad=?, costo_real=?, tipo_tarea=?
                WHERE id=?
                """,
                (
                    dialog.result["fecha_inicio"],
                    dialog.result["fecha_fin"],
                    dialog.result["avance"],
                    pred_id,
                    dialog.result["recurso"],
                    dialog.result["prioridad"],
                    dialog.result["costo_real"],
                    dialog.result["tipo_tarea"],
                    item_id,
                ),
            )
            self.refresh_detail()

    def resolve_predecessor(self, label, current_id):
        label = str(label or "").strip()
        if not label:
            return None
        rows = self.db.fetchall("SELECT id, item, descripcion FROM presupuesto_items WHERE obra_id = ? AND id <> ?", (self.current_obra_id, current_id))
        for row in rows:
            if label == str(row["id"]) or label == str(row["item"]) or label.lower() == str(row["descripcion"]).lower():
                return row["id"]
        return None

    def load_informes(self):
        if not hasattr(self, "informes_text"):
            return
        self.informes_text.configure(state="normal")
        self.informes_text.delete("1.0", "end")
        if not self.current_obra_id:
            self.informes_text.insert("end", "Selecciona una obra para ver informes.")
            self.informes_text.configure(state="disabled")
            return
        rows = self.db.fetchall("SELECT * FROM presupuesto_items WHERE obra_id = ? ORDER BY rubro, fecha_inicio, id", (self.current_obra_id,))
        total_plan = sum((r["cantidad"] or 0) * ((r["precio_unitario"] or 0) + (r["mano_obra_unitario"] or 0)) for r in rows)
        total_real = sum((r["costo_real"] or 0) for r in rows)
        scheduled = [r for r in rows if r["fecha_inicio"] and r["fecha_fin"]]
        delayed = [r for r in rows if task_status(r, parse_date(r["fecha_inicio"]), parse_date(r["fecha_fin"])) == "Atrasada"]
        completed = [r for r in rows if (r["avance"] or 0) >= 100]
        resources = {}
        for row in rows:
            if row["recurso"]:
                resources[row["recurso"]] = resources.get(row["recurso"], 0) + 1
        lines = [
            "ESTADO GENERAL",
            f"Tareas totales: {len(rows)}",
            f"Tareas programadas: {len(scheduled)}",
            f"Tareas completadas: {len(completed)}",
            f"Tareas atrasadas: {len(delayed)}",
            "",
            "PRESUPUESTO",
            f"Presupuesto planificado: {money(total_plan)}",
            f"Costo real cargado: {money(total_real)}",
            f"Desvio: {money(total_real - total_plan)}",
            "",
            "RECURSOS",
        ]
        lines.extend([f"- {name}: {count} tareas" for name, count in sorted(resources.items())] or ["- Sin recursos asignados"])
        lines.extend(["", "TAREAS ATRASADAS"])
        lines.extend([f"- {r['rubro']} | {r['item']} | {r['descripcion']} | Fin: {r['fecha_fin']} | Avance: {pct(r['avance'])}" for r in delayed] or ["- No hay tareas atrasadas"])
        self.informes_text.insert("end", "\n".join(lines))
        self.informes_text.configure(state="disabled")

    def load_resumen_cotizaciones(self):
        rows = self.db.fetchall(
            """
            SELECT
                rubro,
                proveedor,
                CASE
                    WHEN SUM(CASE WHEN estado = 'Adjudicada' THEN 1 ELSE 0 END) > 0 THEN 'Adjudicada'
                    WHEN SUM(CASE WHEN estado = 'Descartada' THEN 1 ELSE 0 END) = COUNT(*) THEN 'Descartada'
                    ELSE 'En analisis'
                END AS estado,
                SUM(cantidad * (precio_unitario + mano_obra_unitario)) AS total
            FROM presupuesto_items
            WHERE obra_id = ?
            GROUP BY rubro, proveedor
            ORDER BY rubro, total
            """,
            (self.current_obra_id,),
        )
        min_by_rubro = {}
        total_general = sum((row["total"] or 0) for row in rows)
        for row in rows:
            total = row["total"] or 0
            if row["rubro"] not in min_by_rubro or total < min_by_rubro[row["rubro"]]:
                min_by_rubro[row["rubro"]] = total
        for idx, row in enumerate(rows):
            best = min_by_rubro.get(row["rubro"], 0)
            ratio = (row["total"] / best) if best else 0
            incidence = ((row["total"] or 0) / total_general * 100) if total_general else 0
            self.resumen_tree.insert(
                "", "end", iid=f"{idx}",
                values=(row["rubro"], row["proveedor"], money(row["total"] or 0), pct(incidence), f"{ratio:.2f}", row["estado"]),
            )
        self.draw_incidence_chart()

    def draw_incidence_chart(self):
        if not hasattr(self, "incidence_canvas"):
            return
        canvas = self.incidence_canvas
        canvas.delete("all")
        if not self.current_obra_id:
            return
        rows = self.db.fetchall(
            """
            SELECT rubro, SUM(cantidad * (precio_unitario + mano_obra_unitario)) AS total
            FROM presupuesto_items
            WHERE obra_id = ?
            GROUP BY rubro
            ORDER BY total DESC
            """,
            (self.current_obra_id,),
        )
        total = sum((row["total"] or 0) for row in rows)
        w = max(canvas.winfo_width(), 360)
        h = max(canvas.winfo_height(), 320)
        canvas.create_rectangle(0, 0, w, h, fill="#ffffff", outline="")
        canvas.create_text(18, 18, text="Incidencia por rubro", anchor="w", fill="#1c2b33", font=("Segoe UI", 12, "bold"))
        if not total:
            canvas.create_text(18, 52, text="Sin montos cargados.", anchor="w", fill="#60717c", font=("Segoe UI", 10))
            return
        colors = ["#D71920", "#FFD200", "#12343B", "#2F80ED", "#27AE60", "#F2994A", "#9B51E0", "#00A6A6"]
        size = min(w - 80, h - 120, 230)
        x1 = 28
        y1 = 60
        x2 = x1 + size
        y2 = y1 + size
        start = 90
        for idx, row in enumerate(rows):
            extent = -360 * ((row["total"] or 0) / total)
            canvas.create_arc(x1, y1, x2, y2, start=start, extent=extent, fill=colors[idx % len(colors)], outline="#ffffff", width=2)
            start += extent
        legend_x = x2 + 24
        legend_y = y1
        for idx, row in enumerate(rows[:10]):
            pct_value = (row["total"] or 0) / total * 100
            y = legend_y + idx * 24
            canvas.create_rectangle(legend_x, y + 3, legend_x + 14, y + 17, fill=colors[idx % len(colors)], outline="")
            canvas.create_text(legend_x + 22, y + 10, text=f"{row['rubro']} - {pct_value:.1f}%", anchor="w", fill="#1c2b33", font=("Segoe UI", 9))

    def load_certificaciones(self):
        rows = self.db.fetchall("SELECT * FROM certificaciones WHERE obra_id = ? ORDER BY fecha, id", (self.current_obra_id,))
        for row in rows:
            self.cert_tree.insert(
                "", "end", iid=row["id"],
                values=(row["numero"], row["fecha"], row["periodo"], row["rubro"], row["proveedor"], pct(row["porcentaje"]), money(row["monto"]), row["estado"], "Si" if row["es_final"] else ""),
            )

    def presupuesto_base(self):
        adjudicado = self.db.fetchone(
            """
            SELECT COALESCE(SUM(cantidad * (precio_unitario + mano_obra_unitario)), 0) AS total
            FROM presupuesto_items
            WHERE obra_id = ? AND estado = 'Adjudicada'
            """,
            (self.current_obra_id,),
        )["total"]
        if adjudicado:
            return adjudicado
        rows = self.db.fetchall(
            """
            SELECT rubro, proveedor, SUM(cantidad * (precio_unitario + mano_obra_unitario)) AS total
            FROM presupuesto_items
            WHERE obra_id = ?
            GROUP BY rubro, proveedor
            """,
            (self.current_obra_id,),
        )
        best_by_rubro = {}
        for row in rows:
            total = row["total"] or 0
            if row["rubro"] not in best_by_rubro or total < best_by_rubro[row["rubro"]]:
                best_by_rubro[row["rubro"]] = total
        return sum(best_by_rubro.values())

    def add_obra(self):
        fields = obra_fields()
        dialog = EntryDialog(self, "Nueva obra", fields, {"inicio": iso_today(), "estado": "En curso"})
        if dialog.result:
            new_id = self.db.execute(
                "INSERT INTO obras (sucursal, nombre, cliente, ubicacion, inicio, fin_previsto, estado, notas) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                tuple(dialog.result[k] for k in ["sucursal", "nombre", "cliente", "ubicacion", "inicio", "fin_previsto", "estado", "notas"]),
            )
            self.load_obras(new_id)

    def edit_obra(self):
        if not self.require_obra():
            return
        obra = dict(self.db.fetchone("SELECT * FROM obras WHERE id = ?", (self.current_obra_id,)))
        dialog = EntryDialog(self, "Editar obra", obra_fields(), obra)
        if dialog.result:
            self.db.execute(
                "UPDATE obras SET sucursal=?, nombre=?, cliente=?, ubicacion=?, inicio=?, fin_previsto=?, estado=?, notas=? WHERE id=?",
                tuple(dialog.result[k] for k in ["sucursal", "nombre", "cliente", "ubicacion", "inicio", "fin_previsto", "estado", "notas"]) + (self.current_obra_id,),
            )
            self.load_obras(self.current_obra_id)

    def delete_obra(self):
        if not self.require_obra():
            return
        if messagebox.askyesno("Eliminar obra", "Se eliminará la obra y todos sus datos asociados. ¿Continuar?"):
            self.db.execute("DELETE FROM obras WHERE id = ?", (self.current_obra_id,))
            self.load_obras()

    def add_etapa(self):
        if not self.require_obra():
            return
        dialog = EntryDialog(self, "Nueva etapa", etapa_fields())
        if dialog.result:
            self.db.execute(
                "INSERT INTO etapas (obra_id, nombre, porcentaje_plan, avance, fecha_inicio, fecha_fin) VALUES (?, ?, ?, ?, ?, ?)",
                (self.current_obra_id, dialog.result["nombre"], dialog.result["porcentaje_plan"], dialog.result["avance"], dialog.result["fecha_inicio"], dialog.result["fecha_fin"]),
            )
            self.refresh_detail()

    def edit_etapa(self):
        item_id = self.selected_tree_id(self.etapas_tree)
        if not item_id:
            messagebox.showinfo("Seleccioná una etapa", "Elegí una etapa para editar.")
            return
        row = dict(self.db.fetchone("SELECT * FROM etapas WHERE id = ?", (item_id,)))
        dialog = EntryDialog(self, "Editar etapa", etapa_fields(), row)
        if dialog.result:
            self.db.execute(
                "UPDATE etapas SET nombre=?, porcentaje_plan=?, avance=?, fecha_inicio=?, fecha_fin=? WHERE id=?",
                (dialog.result["nombre"], dialog.result["porcentaje_plan"], dialog.result["avance"], dialog.result["fecha_inicio"], dialog.result["fecha_fin"], item_id),
            )
            self.refresh_detail()

    def delete_etapa(self):
        self.delete_selected(self.etapas_tree, "etapas", "la etapa")

    def current_rubro_name(self):
        if not hasattr(self, "presupuesto_tabs") or not self.presupuesto_tabs.tabs():
            return ""
        selected = self.presupuesto_tabs.select()
        if not selected:
            return ""
        name = self.presupuesto_tabs.tab(selected, "text")
        if name == "Sin rubros":
            return ""
        return self.rubro_tab_names.get(name, name)

    def current_budget_tree(self):
        return self.rubro_trees.get(self.current_rubro_name())

    def add_rubro(self):
        if not self.require_obra():
            return
        dialog = EntryDialog(self, "Nuevo rubro", rubro_fields())
        if dialog.result:
            self.db.execute(
                """
                INSERT OR IGNORE INTO rubros (obra_id, nombre, proveedor, descripcion, avance, finalizado)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    self.current_obra_id,
                    dialog.result["nombre"],
                    dialog.result["proveedor"],
                    dialog.result["descripcion"],
                    dialog.result["avance"],
                    1 if dialog.result["finalizado"] == "Si" else 0,
                ),
            )
            self.refresh_detail()

    def edit_rubro(self):
        if not self.require_obra():
            return
        rubro_name = self.current_rubro_name()
        if not rubro_name:
            messagebox.showinfo("Sin rubro", "Selecciona un rubro para editar.")
            return
        rubro = self.db.fetchone("SELECT * FROM rubros WHERE obra_id = ? AND nombre = ?", (self.current_obra_id, rubro_name))
        if not rubro:
            return
        old_name = rubro["nombre"]
        initial = dict(rubro)
        initial["finalizado"] = "Si" if rubro["finalizado"] else "No"
        dialog = EntryDialog(self, "Editar rubro", rubro_fields(), initial)
        if dialog.result:
            new_name = dialog.result["nombre"]
            self.db.execute(
                """
                UPDATE rubros
                SET nombre=?, proveedor=?, descripcion=?, avance=?, finalizado=?
                WHERE id=?
                """,
                (
                    new_name,
                    dialog.result["proveedor"],
                    dialog.result["descripcion"],
                    dialog.result["avance"],
                    1 if dialog.result["finalizado"] == "Si" else 0,
                    rubro["id"],
                ),
            )
            if new_name != old_name:
                self.db.execute("UPDATE presupuesto_items SET rubro=? WHERE obra_id=? AND rubro=?", (new_name, self.current_obra_id, old_name))
                self.db.execute("UPDATE certificaciones SET rubro=? WHERE obra_id=? AND rubro=?", (new_name, self.current_obra_id, old_name))
            self.db.execute("UPDATE presupuesto_items SET proveedor=? WHERE obra_id=? AND rubro=?", (dialog.result["proveedor"], self.current_obra_id, new_name))
            self.db.execute("UPDATE certificaciones SET proveedor=? WHERE obra_id=? AND rubro=?", (dialog.result["proveedor"], self.current_obra_id, new_name))
            self.refresh_detail()

    def delete_rubro(self):
        if not self.require_obra():
            return
        rubro_name = self.current_rubro_name()
        if not rubro_name:
            messagebox.showinfo("Sin rubro", "Selecciona un rubro para eliminar.")
            return
        if not messagebox.askyesno("Eliminar rubro", f"Se eliminaran el rubro '{rubro_name}', sus items y sus certificaciones. ¿Continuar?"):
            return
        self.db.execute("DELETE FROM presupuesto_items WHERE obra_id = ? AND rubro = ?", (self.current_obra_id, rubro_name))
        self.db.execute("DELETE FROM certificaciones WHERE obra_id = ? AND rubro = ?", (self.current_obra_id, rubro_name))
        self.db.execute("DELETE FROM rubros WHERE obra_id = ? AND nombre = ?", (self.current_obra_id, rubro_name))
        self.refresh_detail()

    def import_rubro_planilla(self):
        if not self.require_obra():
            return
        path = filedialog.askopenfilename(title="Importar planilla de cotizacion", filetypes=[("Excel", "*.xlsx")])
        if not path:
            return
        imported = import_quote_workbook(Path(path))
        if not imported:
            messagebox.showwarning("Sin datos", "No pude encontrar items importables en esa planilla.")
            return
        for rubro_name, items in imported.items():
            self.db.execute("INSERT OR IGNORE INTO rubros (obra_id, nombre) VALUES (?, ?)", (self.current_obra_id, rubro_name))
            for item in items:
                self.db.execute(
                    """
                    INSERT INTO presupuesto_items
                        (obra_id, rubro, proveedor, item, descripcion, cantidad, unidad, precio_unitario, mano_obra_unitario, estado, fecha_inicio, fecha_fin, avance)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        self.current_obra_id,
                        rubro_name,
                        item.get("proveedor", ""),
                        item.get("item", ""),
                        item.get("descripcion", ""),
                        item.get("cantidad", 0),
                        item.get("unidad", ""),
                        item.get("precio_unitario", 0),
                        item.get("mano_obra_unitario", 0),
                        "En analisis",
                        "",
                        "",
                        0,
                    ),
                )
        self.refresh_detail()
        messagebox.showinfo("Importacion completa", f"Se importaron {len(imported)} rubros desde la planilla.")

    def add_item(self):
        if not self.require_obra():
            return
        dialog = EntryDialog(self, "Nuevo item de presupuesto", item_fields(), {"rubro": self.current_rubro_name()})
        if dialog.result:
            self.db.execute("INSERT OR IGNORE INTO rubros (obra_id, nombre) VALUES (?, ?)", (self.current_obra_id, dialog.result["rubro"]))
            rubro = self.db.fetchone("SELECT proveedor FROM rubros WHERE obra_id = ? AND nombre = ?", (self.current_obra_id, dialog.result["rubro"]))
            proveedor = rubro["proveedor"] if rubro else ""
            self.db.execute(
                """
                INSERT INTO presupuesto_items
                    (obra_id, rubro, proveedor, item, descripcion, cantidad, unidad, precio_unitario, mano_obra_unitario, estado, fecha_inicio, fecha_fin, avance)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    self.current_obra_id,
                    dialog.result["rubro"],
                    proveedor,
                    dialog.result["item"],
                    dialog.result["descripcion"],
                    dialog.result["cantidad"],
                    dialog.result["unidad"],
                    dialog.result["precio_unitario"],
                    dialog.result["mano_obra_unitario"],
                    dialog.result["estado"],
                    "",
                    "",
                    0,
                ),
            )
            self.refresh_detail()

    def edit_item(self):
        tree = self.current_budget_tree()
        item_id = self.selected_tree_id(tree) if tree else None
        if not item_id:
            messagebox.showinfo("Selecciona un item", "Elegi un item para editar.")
            return
        row = dict(self.db.fetchone("SELECT * FROM presupuesto_items WHERE id = ?", (item_id,)))
        dialog = EntryDialog(self, "Editar ítem de presupuesto", item_fields(), row)
        if dialog.result:
            rubro = self.db.fetchone("SELECT proveedor FROM rubros WHERE obra_id = ? AND nombre = ?", (self.current_obra_id, dialog.result["rubro"]))
            proveedor = rubro["proveedor"] if rubro else row["proveedor"]
            self.db.execute(
                """
                UPDATE presupuesto_items
                SET rubro=?, proveedor=?, item=?, descripcion=?, cantidad=?, unidad=?,
                    precio_unitario=?, mano_obra_unitario=?, estado=?
                WHERE id=?
                """,
                (
                    dialog.result["rubro"],
                    proveedor,
                    dialog.result["item"],
                    dialog.result["descripcion"],
                    dialog.result["cantidad"],
                    dialog.result["unidad"],
                    dialog.result["precio_unitario"],
                    dialog.result["mano_obra_unitario"],
                    dialog.result["estado"],
                    item_id,
                ),
            )
            self.refresh_detail()

    def delete_item(self):
        tree = self.current_budget_tree()
        if not tree:
            messagebox.showinfo("Sin rubro", "Selecciona un rubro con items.")
            return
        self.delete_selected(tree, "presupuesto_items", "el item")

    def export_budget_workbook(self):
        if not self.require_obra():
            return
        obra = dict(self.db.fetchone("SELECT * FROM obras WHERE id = ?", (self.current_obra_id,)))
        rubros = [dict(row) for row in self.db.fetchall("SELECT * FROM rubros WHERE obra_id = ? ORDER BY nombre", (self.current_obra_id,))]
        items = [dict(row) for row in self.db.fetchall("SELECT * FROM presupuesto_items WHERE obra_id = ? ORDER BY rubro, id", (self.current_obra_id,))]
        certs = [dict(row) for row in self.db.fetchall("SELECT * FROM certificaciones WHERE obra_id = ? ORDER BY rubro, fecha, id", (self.current_obra_id,))]
        if not rubros and not items:
            messagebox.showinfo("Sin datos", "Carga al menos un rubro o item para exportar.")
            return
        default_name = f"obra_{obra['sucursal']}_{obra['nombre']}_presupuesto.xlsx".replace(" ", "_")
        path = filedialog.asksaveasfilename(
            title="Exportar presupuesto, certificados y Gantt",
            defaultextension=".xlsx",
            initialfile=default_name,
            filetypes=[("Excel", "*.xlsx")],
        )
        if not path:
            return
        write_project_xlsx(Path(path), obra, rubros, items, certs)
        messagebox.showinfo("Exportacion completa", f"Archivo creado:\n{path}")

    def add_cert(self):
        if not self.require_obra():
            return
        dialog = EntryDialog(self, "Nueva certificación", cert_fields(), {"fecha": iso_today(), "estado": "Pendiente"})
        if dialog.result:
            self.db.execute(
                "INSERT INTO certificaciones (obra_id, numero, fecha, periodo, rubro, proveedor, porcentaje, monto, estado, es_final) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    self.current_obra_id,
                    dialog.result["numero"],
                    dialog.result["fecha"],
                    dialog.result["periodo"],
                    dialog.result["rubro"],
                    dialog.result["proveedor"],
                    dialog.result["porcentaje"],
                    dialog.result["monto"],
                    dialog.result["estado"],
                    1 if dialog.result["es_final"] == "Si" else 0,
                ),
            )
            self.refresh_detail()

    def cert_from_quote(self):
        if not self.require_obra():
            return
        selected = self.resumen_tree.selection()
        if not selected:
            messagebox.showinfo("Selecciona una cotizacion", "Elegí un proveedor del resumen por rubro para certificar.")
            return
        values = self.resumen_tree.item(selected[0], "values")
        rubro, proveedor, total_text = values[0], values[1], values[2]
        total = parse_money(total_text)
        dialog = EntryDialog(
            self,
            "Certificar proveedor",
            cert_fields(),
            {
                "numero": next_cert_number(self.db, self.current_obra_id),
                "fecha": iso_today(),
                "periodo": date.today().strftime("%Y-%m"),
                "rubro": rubro,
                "proveedor": proveedor,
                "porcentaje": "100",
                "monto": str(total),
                "estado": "Pendiente",
                "es_final": "No",
            },
        )
        if dialog.result:
            self.db.execute(
                "INSERT INTO certificaciones (obra_id, numero, fecha, periodo, rubro, proveedor, porcentaje, monto, estado, es_final) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    self.current_obra_id,
                    dialog.result["numero"],
                    dialog.result["fecha"],
                    dialog.result["periodo"],
                    dialog.result["rubro"],
                    dialog.result["proveedor"],
                    dialog.result["porcentaje"],
                    dialog.result["monto"],
                    dialog.result["estado"],
                    1 if dialog.result["es_final"] == "Si" else 0,
                ),
            )
            self.refresh_detail()

    def edit_cert(self):
        item_id = self.selected_tree_id(self.cert_tree)
        if not item_id:
            messagebox.showinfo("Seleccioná una certificación", "Elegí una certificación para editar.")
            return
        row = dict(self.db.fetchone("SELECT * FROM certificaciones WHERE id = ?", (item_id,)))
        dialog = EntryDialog(self, "Editar certificación", cert_fields(), row)
        if dialog.result:
            self.db.execute(
                "UPDATE certificaciones SET numero=?, fecha=?, periodo=?, rubro=?, proveedor=?, porcentaje=?, monto=?, estado=?, es_final=? WHERE id=?",
                (
                    dialog.result["numero"],
                    dialog.result["fecha"],
                    dialog.result["periodo"],
                    dialog.result["rubro"],
                    dialog.result["proveedor"],
                    dialog.result["porcentaje"],
                    dialog.result["monto"],
                    dialog.result["estado"],
                    1 if dialog.result["es_final"] == "Si" else 0,
                    item_id,
                ),
            )
            self.refresh_detail()

    def delete_cert(self):
        self.delete_selected(self.cert_tree, "certificaciones", "la certificación")

    def delete_selected(self, tree, table, label):
        item_id = self.selected_tree_id(tree)
        if not item_id:
            messagebox.showinfo("Sin selección", f"Elegí {label} para eliminar.")
            return
        if messagebox.askyesno("Eliminar", f"¿Eliminar {label}?"):
            self.db.execute(f"DELETE FROM {table} WHERE id = ?", (item_id,))
            self.refresh_detail()


def obra_fields():
    return [
        {"key": "sucursal", "label": "Sucursal", "required": True},
        {"key": "nombre", "label": "Nombre de obra", "required": True},
        {"key": "cliente", "label": "Cliente"},
        {"key": "ubicacion", "label": "Ubicación"},
        {"key": "inicio", "label": "Inicio (AAAA-MM-DD)"},
        {"key": "fin_previsto", "label": "Fin previsto (AAAA-MM-DD)"},
        {"key": "estado", "label": "Estado", "choices": ["Planificada", "En curso", "Pausada", "Finalizada"]},
        {"key": "notas", "label": "Notas", "type": "textarea"},
    ]


def rubro_fields():
    return [
        {"key": "nombre", "label": "Nombre del rubro", "required": True},
        {"key": "proveedor", "label": "Proveedor"},
        {"key": "descripcion", "label": "Descripcion"},
        {"key": "avance", "label": "% avance rubro", "numeric": True, "default": "0"},
        {"key": "finalizado", "label": "Rubro finalizado", "choices": ["No", "Si"], "default": "No"},
    ]


def etapa_fields():
    return [
        {"key": "nombre", "label": "Etapa", "required": True},
        {"key": "porcentaje_plan", "label": "% del plan", "numeric": True, "default": "0"},
        {"key": "avance", "label": "% de avance", "numeric": True, "default": "0"},
        {"key": "fecha_inicio", "label": "Inicio (AAAA-MM-DD)"},
        {"key": "fecha_fin", "label": "Fin (AAAA-MM-DD)"},
    ]


def item_fields():
    return [
        {"key": "rubro", "label": "Rubro", "required": True},
        {"key": "item", "label": "Item"},
        {"key": "descripcion", "label": "Descripción"},
        {"key": "cantidad", "label": "Cantidad", "numeric": True, "default": "1"},
        {"key": "unidad", "label": "Unidad"},
        {"key": "precio_unitario", "label": "Precio unitario materiales", "numeric": True, "default": "0"},
        {"key": "mano_obra_unitario", "label": "Precio unitario mano de obra", "numeric": True, "default": "0"},
        {"key": "estado", "label": "Estado", "choices": ["En analisis", "Adjudicada", "Descartada"], "default": "En analisis"},
    ]


def gantt_fields():
    return [
        {"key": "fecha_inicio", "label": "Comienzo (AAAA-MM-DD)"},
        {"key": "fecha_fin", "label": "Fin (AAAA-MM-DD)"},
        {"key": "avance", "label": "% avance", "numeric": True, "default": "0"},
        {"key": "predecesora", "label": "Predecesora (ID, item o descripcion)"},
        {"key": "recurso", "label": "Recurso asignado"},
        {"key": "prioridad", "label": "Prioridad", "choices": ["Baja", "Normal", "Alta", "Critica"], "default": "Normal"},
        {"key": "costo_real", "label": "Costo real", "numeric": True, "default": "0"},
        {"key": "tipo_tarea", "label": "Tipo", "choices": ["Tarea", "Subtarea", "Hito", "Resumen"], "default": "Tarea"},
    ]


def cert_fields():
    return [
        {"key": "numero", "label": "Número", "required": True},
        {"key": "fecha", "label": "Fecha (AAAA-MM-DD)"},
        {"key": "periodo", "label": "Período"},
        {"key": "rubro", "label": "Rubro"},
        {"key": "proveedor", "label": "Proveedor"},
        {"key": "porcentaje", "label": "% certificado", "numeric": True, "default": "0"},
        {"key": "monto", "label": "Monto", "numeric": True, "default": "0"},
        {"key": "estado", "label": "Estado", "choices": ["Pendiente", "Presentada", "Aprobada", "Pagada", "Observada"]},
        {"key": "es_final", "label": "Certificado final", "choices": ["No", "Si"], "default": "No"},
    ]


def iso_today():
    return date.today().isoformat()


def money(value):
    return f"$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def pct(value):
    return f"{value:.1f}%"


def qty(value):
    return f"{value:g}".replace(".", ",")


def parse_money(value):
    cleaned = value.replace("$", "").replace(" ", "").replace(".", "").replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def clamp(value, minimum, maximum):
    return max(minimum, min(maximum, float(value or 0)))


def task_status(row, start, end):
    avance = float(row["avance"] or 0)
    if avance >= 100:
        return "Completada"
    if end and date.today() > end:
        return "Atrasada"
    if start and start <= date.today():
        return "En curso"
    return "Planificada"


def status_color(status, fallback):
    return {
        "Completada": "#27AE60",
        "Atrasada": "#D71920",
        "En curso": "#2F80ED",
        "Planificada": fallback,
    }.get(status, fallback)


def next_cert_number(db, obra_id):
    row = db.fetchone("SELECT COUNT(*) AS total FROM certificaciones WHERE obra_id = ?", (obra_id,))
    return str((row["total"] or 0) + 1).zfill(3)


def import_quote_workbook(path: Path):
    try:
        with zipfile.ZipFile(path) as zf:
            shared = read_shared_strings(zf)
            workbook = ET.fromstring(zf.read("xl/workbook.xml"))
            rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            rel_map = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels}
            ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main", "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
            imported = {}
            for sheet in workbook.findall("m:sheets/m:sheet", ns):
                title = sheet.attrib["name"]
                rel_id = sheet.attrib.get(f"{{{ns['r']}}}id")
                target = rel_map.get(rel_id, "")
                sheet_path = target.lstrip("/")
                if not sheet_path.startswith("xl/"):
                    sheet_path = "xl/" + sheet_path
                values = read_sheet_values(zf, sheet_path, shared)
                rubro = clean_rubro_title(title)
                rows = []
                for row in values[10:]:
                    item = cell_value(row, 0)
                    desc = cell_value(row, 1)
                    unidad = cell_value(row, 2)
                    cantidad = number_value(cell_value(row, 3))
                    mat_unit = number_value(cell_value(row, 4))
                    mo_unit = number_value(cell_value(row, 6))
                    if not item or not desc:
                        continue
                    if isinstance(item, str) and item.startswith("="):
                        item = ""
                    rows.append(
                        {
                            "item": str(item),
                            "descripcion": str(desc),
                            "unidad": str(unidad or ""),
                            "cantidad": cantidad,
                            "precio_unitario": mat_unit,
                            "mano_obra_unitario": mo_unit,
                            "proveedor": "",
                        }
                    )
                if rows:
                    imported[rubro] = rows
            return imported
    except Exception as exc:
        messagebox.showerror("Error al importar", f"No pude leer la planilla:\n{exc}")
        return {}


def read_shared_strings(zf):
    try:
        root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    strings = []
    for si in root.findall("m:si", ns):
        parts = [node.text or "" for node in si.findall(".//m:t", ns)]
        strings.append("".join(parts))
    return strings


def read_sheet_values(zf, path, shared):
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    root = ET.fromstring(zf.read(path))
    rows = []
    for row in root.findall("m:sheetData/m:row", ns):
        values = []
        for cell in row.findall("m:c", ns):
            ref = cell.attrib.get("r", "A1")
            col_idx = column_index("".join(ch for ch in ref if ch.isalpha()))
            while len(values) < col_idx:
                values.append("")
            cell_type = cell.attrib.get("t")
            formula = cell.find("m:f", ns)
            raw = cell.find("m:v", ns)
            inline = cell.find("m:is/m:t", ns)
            if formula is not None:
                value = "=" + (formula.text or "")
            elif cell_type == "s" and raw is not None:
                value = shared[int(raw.text)]
            elif inline is not None:
                value = inline.text or ""
            elif raw is not None:
                value = raw.text or ""
            else:
                value = ""
            values.append(value)
        rows.append(values)
    return rows


def clean_rubro_title(title):
    title = title.replace("CT", "").strip()
    if "-" in title:
        title = title.split("-", 1)[1].strip()
    return title or "Rubro"


def cell_value(row, index):
    return row[index] if index < len(row) else ""


def number_value(value):
    if value in (None, ""):
        return 0
    if isinstance(value, str) and value.startswith("="):
        return 0
    try:
        return float(str(value).replace(",", "."))
    except ValueError:
        return 0


def column_index(column):
    total = 0
    for char in column:
        total = total * 26 + (ord(char.upper()) - 64)
    return max(total - 1, 0)


def write_project_xlsx(path: Path, obra, rubros, items, certs):
    sheets = build_export_sheets(obra, rubros, items, certs)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml(len(sheets)))
        zf.writestr("_rels/.rels", root_rels_xml())
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels_xml(len(sheets)))
        zf.writestr("xl/workbook.xml", workbook_xml([name for name, _rows in sheets]))
        zf.writestr("xl/styles.xml", styles_xml())
        for idx, (_name, rows) in enumerate(sheets, start=1):
            zf.writestr(f"xl/worksheets/sheet{idx}.xml", worksheet_xml(rows))


def build_export_sheets(obra, rubros, items, certs):
    by_rubro = {}
    for item in items:
        by_rubro.setdefault(item["rubro"], []).append(item)
    cert_by_rubro = {}
    for cert in certs:
        cert_by_rubro.setdefault(cert["rubro"], []).append(cert)

    rubro_names = [r["nombre"] for r in rubros] or sorted(by_rubro)
    provider_by_rubro = {r["nombre"]: r.get("proveedor", "") for r in rubros}
    resumen = [["COTO C.I.C.S.A.", "", "", ""], ["Obra", f"Sucursal {obra['sucursal']} - {obra['nombre']}", "", ""], [], ["Rubro", "Proveedor", "Total", "Incidencia", "Avance"]]
    for idx, rubro in enumerate(rubro_names, start=5):
        rows = by_rubro.get(rubro, [])
        total = sum((r["cantidad"] or 0) * ((r["precio_unitario"] or 0) + (r["mano_obra_unitario"] or 0)) for r in rows)
        resumen.append([rubro, provider_by_rubro.get(rubro, ""), total, f"=C{idx}/SUM($C$5:$C${4 + len(rubro_names)})", ""])

    gantt = [["Rubro", "Item", "Descripcion", "Inicio", "Fin", "Avance", "Duracion", "Predecesora", "Recurso", "Prioridad", "Costo plan", "Costo real", "Desvio", "Estado"]]
    for row_idx, item in enumerate(items, start=2):
        costo_plan = (item["cantidad"] or 0) * ((item["precio_unitario"] or 0) + (item["mano_obra_unitario"] or 0))
        start = parse_date(item["fecha_inicio"])
        end = parse_date(item["fecha_fin"])
        gantt.append([
            item["rubro"],
            item["item"],
            item["descripcion"],
            excel_date(item["fecha_inicio"]),
            excel_date(item["fecha_fin"]),
            item["avance"] / 100 if item["avance"] else 0,
            f"=IF(OR(D{row_idx}=\"\",E{row_idx}=\"\"),\"\",E{row_idx}-D{row_idx}+1)",
            item.get("predecesora_id") or "",
            item.get("recurso", ""),
            item.get("prioridad", ""),
            costo_plan,
            item.get("costo_real", 0),
            f"=L{row_idx}-K{row_idx}",
            task_status(item, start, end),
        ])

    cert_sheet = [["Certificado", "Fecha", "Periodo", "Rubro", "Proveedor", "%", "Monto", "Estado", "Final"]]
    for cert in certs:
        cert_sheet.append([cert["numero"], cert["fecha"], cert["periodo"], cert["rubro"], cert["proveedor"], cert["porcentaje"] / 100 if cert["porcentaje"] else 0, cert["monto"], cert["estado"], "Si" if cert["es_final"] else ""])

    sheets = [("Resumen", resumen), ("Gantt", gantt), ("Certificaciones", cert_sheet)]
    for rubro in rubro_names:
        rows = [
            ["COTO C.I.C.S.A.", "", "LICITACION:", ""],
            ["", "", f"OBRA: Sucursal {obra['sucursal']} - {obra['nombre']}", ""],
            ["PLANILLA DE COMPUTO Y PRESUPUESTO", "", "PROVEEDOR:", provider_by_rubro.get(rubro, "")],
            [],
            ["ITEM", "DESCRIPCION", "UN.", "COMP.", "PRECIO UNIT MATERIALES", "TOTAL MATERIALES", "PRECIO UNIT MANO DE OBRA", "TOTAL MANO DE OBRA", "TOTAL ITEM", "RUBRO"],
        ]
        first = 6
        for idx, item in enumerate(by_rubro.get(rubro, []), start=first):
            rows.append([
                item["item"],
                item["descripcion"],
                item["unidad"],
                item["cantidad"],
                item["precio_unitario"],
                f"=D{idx}*E{idx}",
                item["mano_obra_unitario"],
                f"=D{idx}*G{idx}",
                f"=F{idx}+H{idx}",
                rubro,
            ])
        total_row = len(rows) + 1
        rows.append(["", "TOTAL RUBRO", "", "", "", "", "", "", f"=SUM(I{first}:I{total_row - 1})", ""])
        rows.append([])
        rows.append(["CERTIFICACIONES", "Fecha", "Periodo", "%", "Monto", "Estado", "Final"])
        for cert in cert_by_rubro.get(rubro, []):
            rows.append([cert["numero"], cert["fecha"], cert["periodo"], cert["porcentaje"] / 100 if cert["porcentaje"] else 0, cert["monto"], cert["estado"], "Si" if cert["es_final"] else ""])
        sheets.append((safe_sheet_name(rubro), rows))
    return sheets


def safe_sheet_name(name):
    invalid = "\\/*?:[]"
    cleaned = "".join("_" if char in invalid else char for char in name)
    return cleaned[:31] or "Rubro"


def excel_date(value):
    parsed = parse_date(value)
    if not parsed:
        return ""
    return (parsed - date(1899, 12, 30)).days


def content_types_xml(sheet_count):
    overrides = "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, sheet_count + 1))
    return f'<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>{overrides}</Types>'


def root_rels_xml():
    return '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'


def workbook_rels_xml(sheet_count):
    rels = "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, sheet_count + 1))
    return f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rels}<Relationship Id="rId{sheet_count + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>'


def workbook_xml(names):
    sheets = "".join(f'<sheet name="{xml_escape(name)}" sheetId="{idx}" r:id="rId{idx}"/>' for idx, name in enumerate(names, start=1))
    return f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>{sheets}</sheets></workbook>'


def styles_xml():
    return '<?xml version="1.0" encoding="UTF-8"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><fonts count="3"><font><sz val="10"/><name val="Calibri"/></font><font><b/><color rgb="FFFFFFFF"/><sz val="10"/><name val="Calibri"/></font><font><b/><color rgb="FF12343B"/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="4"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFD71920"/></patternFill></fill><fill><patternFill patternType="solid"><fgColor rgb="FFFFD200"/></patternFill></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFill="1" applyFont="1"/><xf numFmtId="0" fontId="2" fillId="3" borderId="0" xfId="0" applyFill="1" applyFont="1"/><xf numFmtId="4" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'


def worksheet_xml(rows):
    xml_rows = []
    for r_idx, row in enumerate(rows, start=1):
        cells = []
        for c_idx, value in enumerate(row, start=1):
            if value in (None, ""):
                continue
            ref = f"{col_letter(c_idx)}{r_idx}"
            style = "1" if r_idx in (1, 5) else "0"
            cells.append(cell_xml(ref, value, style))
        xml_rows.append(f'<row r="{r_idx}">{"".join(cells)}</row>')
    return f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{"".join(xml_rows)}</sheetData></worksheet>'


def cell_xml(ref, value, style="0"):
    if isinstance(value, str) and value.startswith("="):
        return f'<c r="{ref}" s="{style}"><f>{xml_escape(value[1:])}</f></c>'
    if isinstance(value, (int, float)):
        return f'<c r="{ref}" s="{style}"><v>{value}</v></c>'
    return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t>{xml_escape(str(value))}</t></is></c>'


def col_letter(index):
    letters = ""
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def xml_escape(value):
    return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


if __name__ == "__main__":
    app = ObrasApp()
    app.mainloop()
