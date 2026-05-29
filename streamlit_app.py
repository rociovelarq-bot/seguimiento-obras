import sqlite3
from datetime import date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd
import streamlit as st
import altair as alt
from openpyxl import Workbook

APP_DIR = Path(__file__).resolve().parent
DB_PATH = APP_DIR / "seguimiento_obras.db"


st.set_page_config(page_title="Seguimiento de Obras", layout="wide")


def rows(query, params=()):
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return [dict(row) for row in conn.execute(query, params).fetchall()]


def row(query, params=()):
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        result = conn.execute(query, params).fetchone()
        return dict(result) if result else None


def execute(query, params=()):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(query, params)
        conn.commit()


def migrate_db():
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
            UNIQUE (obra_id, nombre)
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
            predecesora_id INTEGER,
            recurso TEXT NOT NULL DEFAULT '',
            prioridad TEXT NOT NULL DEFAULT 'Normal',
            costo_real REAL NOT NULL DEFAULT 0,
            tipo_tarea TEXT NOT NULL DEFAULT 'Tarea'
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
            es_final INTEGER NOT NULL DEFAULT 0
        )
        """,
    ]
    with sqlite3.connect(DB_PATH) as conn:
        for statement in statements:
            conn.execute(statement)
        conn.commit()


migrate_db()


def money(value):
    return f"$ {float(value or 0):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def write_project_xlsx(path: Path, obra, rubros, items, certs):
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen"
    ws.append(["COTO C.I.C.S.A."])
    ws.append(["Obra", f"Sucursal {obra['sucursal']} - {obra['nombre']}"])
    ws.append([])
    ws.append(["Rubro", "Proveedor", "Total", "Incidencia"])
    totals = {}
    providers = {r["nombre"]: r.get("proveedor", "") for r in rubros}
    for item in items:
        totals[item["rubro"]] = totals.get(item["rubro"], 0) + (item["cantidad"] or 0) * ((item["precio_unitario"] or 0) + (item["mano_obra_unitario"] or 0))
    total_general = sum(totals.values()) or 1
    for rubro, total in totals.items():
        ws.append([rubro, providers.get(rubro, ""), total, total / total_general])

    gantt = wb.create_sheet("Gantt")
    gantt.append(["Rubro", "Item", "Descripcion", "Inicio", "Fin", "Avance", "Predecesora", "Recurso", "Prioridad", "Costo plan", "Costo real", "Desvio", "Estado"])
    for item in items:
        planned = (item["cantidad"] or 0) * ((item["precio_unitario"] or 0) + (item["mano_obra_unitario"] or 0))
        gantt.append([item["rubro"], item["item"], item["descripcion"], item["fecha_inicio"], item["fecha_fin"], item["avance"], item.get("predecesora_id"), item.get("recurso", ""), item.get("prioridad", ""), planned, item.get("costo_real", 0), f"=K{gantt.max_row + 1}-J{gantt.max_row + 1}", status_for_task(item)])

    cert_sheet = wb.create_sheet("Certificaciones")
    cert_sheet.append(["Numero", "Fecha", "Periodo", "Rubro", "Proveedor", "%", "Monto", "Estado", "Final"])
    for cert in certs:
        cert_sheet.append([cert["numero"], cert["fecha"], cert["periodo"], cert["rubro"], cert["proveedor"], cert["porcentaje"], cert["monto"], cert["estado"], "Si" if cert["es_final"] else ""])

    for rubro in [r["nombre"] for r in rubros]:
        sheet = wb.create_sheet(rubro[:31])
        sheet.append(["COTO C.I.C.S.A.", "", "PROVEEDOR", providers.get(rubro, "")])
        sheet.append(["PLANILLA DE COMPUTO Y PRESUPUESTO"])
        sheet.append([])
        sheet.append(["ITEM", "DESCRIPCION", "UN.", "COMP.", "P. UNIT MAT.", "TOTAL MAT.", "P. UNIT MO", "TOTAL MO", "TOTAL ITEM"])
        for item in [i for i in items if i["rubro"] == rubro]:
            row_num = sheet.max_row + 1
            sheet.append([item["item"], item["descripcion"], item["unidad"], item["cantidad"], item["precio_unitario"], f"=D{row_num}*E{row_num}", item["mano_obra_unitario"], f"=D{row_num}*G{row_num}", f"=F{row_num}+H{row_num}"])
    wb.save(path)


def parse_float(value):
    try:
        return float(str(value or 0).replace(",", "."))
    except ValueError:
        return 0.0


def iso(value):
    if not value:
        return ""
    if isinstance(value, str):
        return value
    return value.isoformat()


def selected_obra():
    obras = rows("SELECT * FROM obras ORDER BY sucursal, nombre")
    if not obras:
        return None, []
    labels = [f"Suc. {obra['sucursal']} | {obra['nombre']} [{obra['estado']}]" for obra in obras]
    selected = st.sidebar.selectbox("Obra", labels)
    return obras[labels.index(selected)], obras


def project_totals(obra_id):
    items = rows("SELECT * FROM presupuesto_items WHERE obra_id = ?", (obra_id,))
    certs = rows("SELECT * FROM certificaciones WHERE obra_id = ?", (obra_id,))
    planned = sum((i["cantidad"] or 0) * ((i["precio_unitario"] or 0) + (i["mano_obra_unitario"] or 0)) for i in items)
    real = sum((i["costo_real"] or 0) for i in items)
    certified = sum((c["monto"] or 0) for c in certs)
    avg_progress = sum((i["avance"] or 0) for i in items) / len(items) if items else 0
    return planned, real, certified, avg_progress


def status_for_task(task):
    start = parse_date(task.get("fecha_inicio"))
    end = parse_date(task.get("fecha_fin"))
    progress = task.get("avance") or 0
    if progress >= 100:
        return "Completada"
    if end and date.today() > end:
        return "Atrasada"
    if start and start <= date.today():
        return "En curso"
    return "Planificada"


def rerun():
    st.rerun()


st.markdown(
    """
    <style>
    .stApp { background: #f4f6f7; }
    div[data-testid="stSidebar"] { background: #ffffff; }
    .coto-header {
        background: #d71920;
        color: white;
        padding: 18px 22px;
        border-radius: 8px;
        border-bottom: 8px solid #ffd200;
        margin-bottom: 16px;
    }
    .coto-header h1 { margin: 0; font-size: 28px; }
    .coto-header p { margin: 4px 0 0 0; color: #ffe8a3; }
    </style>
    """,
    unsafe_allow_html=True,
)


st.markdown(
    """
    <div class="coto-header">
        <h1>Seguimiento de Obras</h1>
        <p>Presupuestos, certificaciones, Gantt, recursos y control de costos</p>
    </div>
    """,
    unsafe_allow_html=True,
)


with st.sidebar:
    st.subheader("Navegacion")
    page = st.radio(
        "Seccion",
        ["Obras", "Presupuestos", "Gantt", "Certificaciones", "Resumen", "Informes", "Exportar"],
        label_visibility="collapsed",
    )
    st.divider()
    obra, all_obras = selected_obra()


if page == "Obras":
    st.subheader("Obras")
    with st.expander("Nueva obra", expanded=not bool(all_obras)):
        with st.form("new_obra"):
            c1, c2 = st.columns(2)
            sucursal = c1.text_input("Sucursal")
            nombre = c2.text_input("Obra")
            cliente = c1.text_input("Cliente", value="COTO C.I.C.S.A.")
            ubicacion = c2.text_input("Ubicacion")
            inicio = c1.date_input("Inicio", value=date.today())
            fin = c2.date_input("Fin previsto", value=date.today())
            estado = st.selectbox("Estado", ["Planificada", "En curso", "Pausada", "Finalizada"])
            notas = st.text_area("Notas")
            if st.form_submit_button("Guardar obra"):
                if not sucursal or not nombre:
                    st.warning("Sucursal y obra son obligatorias.")
                else:
                    execute(
                        """
                        INSERT INTO obras (sucursal, nombre, cliente, ubicacion, inicio, fin_previsto, estado, notas)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (sucursal, nombre, cliente, ubicacion, iso(inicio), iso(fin), estado, notas),
                    )
                    st.success("Obra creada.")
                    rerun()

    if obra:
        planned, real, certified, progress = project_totals(obra["id"])
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Presupuesto", money(planned))
        m2.metric("Costo real", money(real))
        m3.metric("Certificado", money(certified))
        m4.metric("Avance promedio", f"{progress:.1f}%")
        st.dataframe(pd.DataFrame(all_obras), use_container_width=True, hide_index=True)


elif not obra:
    st.info("Crea una obra para comenzar.")


elif page == "Presupuestos":
    st.subheader(f"Presupuestos | Sucursal {obra['sucursal']} - {obra['nombre']}")
    rubros = rows("SELECT * FROM rubros WHERE obra_id = ? ORDER BY nombre", (obra["id"],))

    with st.expander("Nuevo rubro"):
        with st.form("new_rubro"):
            c1, c2 = st.columns(2)
            nombre = c1.text_input("Rubro")
            proveedor = c2.text_input("Proveedor")
            descripcion = st.text_input("Descripcion")
            avance = st.number_input("Avance rubro %", min_value=0.0, max_value=100.0, value=0.0)
            finalizado = st.checkbox("Rubro finalizado")
            if st.form_submit_button("Guardar rubro"):
                if not nombre:
                    st.warning("Indica el nombre del rubro.")
                else:
                    execute(
                        """
                        INSERT OR IGNORE INTO rubros (obra_id, nombre, proveedor, descripcion, avance, finalizado)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (obra["id"], nombre, proveedor, descripcion, avance, 1 if finalizado else 0),
                    )
                    st.success("Rubro guardado.")
                    rerun()

    if rubros:
        rubro_label = st.selectbox("Rubro", [f"{r['nombre']} - {r['proveedor']}" if r["proveedor"] else r["nombre"] for r in rubros])
        rubro = rubros[[f"{r['nombre']} - {r['proveedor']}" if r["proveedor"] else r["nombre"] for r in rubros].index(rubro_label)]

        c1, c2, c3 = st.columns([1, 1, 2])
        if c1.button("Eliminar rubro", type="secondary"):
            execute("DELETE FROM presupuesto_items WHERE obra_id = ? AND rubro = ?", (obra["id"], rubro["nombre"]))
            execute("DELETE FROM certificaciones WHERE obra_id = ? AND rubro = ?", (obra["id"], rubro["nombre"]))
            execute("DELETE FROM rubros WHERE id = ?", (rubro["id"],))
            st.success("Rubro eliminado.")
            rerun()
        with c2.popover("Editar rubro"):
            with st.form("edit_rubro"):
                new_nombre = st.text_input("Rubro", value=rubro["nombre"])
                new_proveedor = st.text_input("Proveedor", value=rubro["proveedor"])
                new_desc = st.text_input("Descripcion", value=rubro["descripcion"])
                if st.form_submit_button("Guardar cambios"):
                    old = rubro["nombre"]
                    execute("UPDATE rubros SET nombre=?, proveedor=?, descripcion=? WHERE id=?", (new_nombre, new_proveedor, new_desc, rubro["id"]))
                    execute("UPDATE presupuesto_items SET rubro=?, proveedor=? WHERE obra_id=? AND rubro=?", (new_nombre, new_proveedor, obra["id"], old))
                    execute("UPDATE certificaciones SET rubro=?, proveedor=? WHERE obra_id=? AND rubro=?", (new_nombre, new_proveedor, obra["id"], old))
                    st.success("Rubro actualizado.")
                    rerun()

        st.markdown("#### Itemizado")
        items = rows("SELECT * FROM presupuesto_items WHERE obra_id=? AND rubro=? ORDER BY id", (obra["id"], rubro["nombre"]))
        if items:
            df = pd.DataFrame(items)
            df["total_materiales"] = df["cantidad"] * df["precio_unitario"]
            df["total_mano_obra"] = df["cantidad"] * df["mano_obra_unitario"]
            df["total_item"] = df["total_materiales"] + df["total_mano_obra"]
            st.dataframe(
                df[["id", "item", "descripcion", "unidad", "cantidad", "precio_unitario", "mano_obra_unitario", "total_item", "estado"]],
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info("Este rubro todavia no tiene items.")

        with st.expander("Agregar item"):
            with st.form("new_item"):
                c1, c2, c3 = st.columns([1, 3, 1])
                item = c1.text_input("Item")
                descripcion = c2.text_input("Descripcion")
                unidad = c3.text_input("Unidad")
                c4, c5, c6 = st.columns(3)
                cantidad = c4.number_input("Computo", min_value=0.0, value=1.0)
                mat = c5.number_input("P. unit materiales", min_value=0.0, value=0.0)
                mo = c6.number_input("P. unit mano de obra", min_value=0.0, value=0.0)
                estado = st.selectbox("Estado", ["En analisis", "Adjudicada", "Descartada"])
                if st.form_submit_button("Guardar item"):
                    execute(
                        """
                        INSERT INTO presupuesto_items
                            (obra_id, rubro, proveedor, item, descripcion, cantidad, unidad, precio_unitario, mano_obra_unitario, estado)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (obra["id"], rubro["nombre"], rubro["proveedor"], item, descripcion, cantidad, unidad, mat, mo, estado),
                    )
                    st.success("Item agregado.")
                    rerun()
    else:
        st.info("Crea el primer rubro para cargar presupuesto.")


elif page == "Gantt":
    st.subheader(f"Gantt | Sucursal {obra['sucursal']} - {obra['nombre']}")
    tasks = rows("SELECT * FROM presupuesto_items WHERE obra_id=? ORDER BY rubro, fecha_inicio, id", (obra["id"],))
    if not tasks:
        st.info("Carga items en Presupuestos para planificar tareas.")
    else:
        task_options = {f"{t['id']} | {t['rubro']} | {t['item']} | {t['descripcion'][:45]}": t for t in tasks}
        selected = st.selectbox("Tarea", list(task_options.keys()))
        task = task_options[selected]
        with st.form("edit_gantt"):
            c1, c2, c3 = st.columns(3)
            start_default = parse_date(task["fecha_inicio"]) or date.today()
            end_default = parse_date(task["fecha_fin"]) or date.today()
            inicio = c1.date_input("Comienzo", value=start_default)
            fin = c2.date_input("Fin", value=end_default)
            avance = c3.number_input("% avance", min_value=0.0, max_value=100.0, value=float(task["avance"] or 0))
            c4, c5, c6 = st.columns(3)
            recurso = c4.text_input("Recurso", value=task["recurso"])
            prioridad = c5.selectbox("Prioridad", ["Baja", "Normal", "Alta", "Critica"], index=["Baja", "Normal", "Alta", "Critica"].index(task["prioridad"] or "Normal"))
            costo_real = c6.number_input("Costo real", min_value=0.0, value=float(task["costo_real"] or 0))
            pred_options = [""] + [f"{t['id']} | {t['item']} | {t['descripcion'][:40]}" for t in tasks if t["id"] != task["id"]]
            pred_value = ""
            if task["predecesora_id"]:
                pred_match = [p for p in pred_options if p.startswith(f"{task['predecesora_id']} |")]
                pred_value = pred_match[0] if pred_match else ""
            predecesora = st.selectbox("Predecesora", pred_options, index=pred_options.index(pred_value) if pred_value in pred_options else 0)
            tipo = st.selectbox("Tipo", ["Tarea", "Subtarea", "Hito", "Resumen"], index=["Tarea", "Subtarea", "Hito", "Resumen"].index(task["tipo_tarea"] or "Tarea"))
            if st.form_submit_button("Guardar planificacion"):
                pred_id = int(predecesora.split("|", 1)[0].strip()) if predecesora else None
                execute(
                    """
                    UPDATE presupuesto_items
                    SET fecha_inicio=?, fecha_fin=?, avance=?, recurso=?, prioridad=?, costo_real=?, predecesora_id=?, tipo_tarea=?
                    WHERE id=?
                    """,
                    (iso(inicio), iso(fin), avance, recurso, prioridad, costo_real, pred_id, tipo, task["id"]),
                )
                st.success("Tarea actualizada.")
                rerun()

        gantt_rows = []
        for task in tasks:
            start = parse_date(task["fecha_inicio"])
            end = parse_date(task["fecha_fin"])
            if start and end:
                gantt_rows.append(
                    {
                        "Tarea": f"{task['rubro']} | {task['item']} | {task['descripcion'][:35]}",
                        "Inicio": start,
                        "Fin": end,
                        "Avance": task["avance"],
                        "Estado": status_for_task(task),
                        "Recurso": task["recurso"],
                    }
                )
        if gantt_rows:
            gantt_df = pd.DataFrame(gantt_rows)
            chart = (
                alt.Chart(gantt_df)
                .mark_bar(cornerRadius=3)
                .encode(
                    x=alt.X("Inicio:T", title="Comienzo"),
                    x2="Fin:T",
                    y=alt.Y("Tarea:N", sort=None, title="Tarea"),
                    color=alt.Color(
                        "Estado:N",
                        scale=alt.Scale(
                            domain=["Planificada", "En curso", "Atrasada", "Completada"],
                            range=["#7aa6c2", "#2f80ed", "#d71920", "#27ae60"],
                        ),
                    ),
                    tooltip=["Tarea", "Inicio", "Fin", "Avance", "Estado", "Recurso"],
                )
                .properties(height=max(280, len(gantt_df) * 28))
            )
            st.altair_chart(chart, use_container_width=True)
            st.dataframe(gantt_df, use_container_width=True, hide_index=True)
        else:
            st.info("Todavia no hay tareas con fechas cargadas.")


elif page == "Certificaciones":
    st.subheader("Certificaciones")
    rubros = rows("SELECT * FROM rubros WHERE obra_id=? ORDER BY nombre", (obra["id"],))
    certs = rows("SELECT * FROM certificaciones WHERE obra_id=? ORDER BY rubro, fecha, id", (obra["id"],))
    if certs:
        st.dataframe(pd.DataFrame(certs), use_container_width=True, hide_index=True)
    with st.expander("Nueva certificacion"):
        with st.form("new_cert"):
            rubro_names = [r["nombre"] for r in rubros]
            rubro_name = st.selectbox("Rubro", rubro_names) if rubro_names else st.text_input("Rubro")
            rubro = next((r for r in rubros if r["nombre"] == rubro_name), {"proveedor": ""})
            c1, c2, c3 = st.columns(3)
            numero = c1.text_input("Numero", value=str(len(certs) + 1).zfill(3))
            fecha = c2.date_input("Fecha", value=date.today())
            periodo = c3.text_input("Periodo", value=date.today().strftime("%Y-%m"))
            c4, c5, c6 = st.columns(3)
            porcentaje = c4.number_input("% certificado", min_value=0.0, max_value=100.0, value=0.0)
            monto = c5.number_input("Monto", min_value=0.0, value=0.0)
            estado = c6.selectbox("Estado", ["Pendiente", "Presentada", "Aprobada", "Pagada", "Observada"])
            final = st.checkbox("Certificado final")
            if st.form_submit_button("Guardar certificacion"):
                execute(
                    """
                    INSERT INTO certificaciones (obra_id, numero, fecha, periodo, rubro, proveedor, porcentaje, monto, estado, es_final)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (obra["id"], numero, iso(fecha), periodo, rubro_name, rubro.get("proveedor", ""), porcentaje, monto, estado, 1 if final else 0),
                )
                st.success("Certificacion guardada.")
                rerun()


elif page == "Resumen":
    st.subheader("Resumen")
    items = rows("SELECT * FROM presupuesto_items WHERE obra_id=?", (obra["id"],))
    if not items:
        st.info("No hay presupuesto cargado.")
    else:
        df = pd.DataFrame(items)
        df["total"] = df["cantidad"] * (df["precio_unitario"] + df["mano_obra_unitario"])
        by_rubro = df.groupby("rubro", as_index=False)["total"].sum()
        by_rubro["incidencia"] = by_rubro["total"] / by_rubro["total"].sum()
        st.bar_chart(by_rubro, x="rubro", y="total")
        st.dataframe(by_rubro, use_container_width=True, hide_index=True)


elif page == "Informes":
    st.subheader("Informes")
    tasks = rows("SELECT * FROM presupuesto_items WHERE obra_id=?", (obra["id"],))
    planned, real, certified, progress = project_totals(obra["id"])
    delayed = [t for t in tasks if status_for_task(t) == "Atrasada"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Tareas", len(tasks))
    c2.metric("Atrasadas", len(delayed))
    c3.metric("Desvio", money(real - planned))
    c4.metric("Avance prom.", f"{progress:.1f}%")
    st.markdown("#### Tareas atrasadas")
    st.dataframe(pd.DataFrame(delayed), use_container_width=True, hide_index=True)


elif page == "Exportar":
    st.subheader("Exportar a Excel")
    rubros = rows("SELECT * FROM rubros WHERE obra_id=? ORDER BY nombre", (obra["id"],))
    items = rows("SELECT * FROM presupuesto_items WHERE obra_id=? ORDER BY rubro, id", (obra["id"],))
    certs = rows("SELECT * FROM certificaciones WHERE obra_id=? ORDER BY rubro, fecha, id", (obra["id"],))
    if st.button("Generar Excel"):
        with NamedTemporaryFile(delete=False, suffix=".xlsx") as tmp:
            path = Path(tmp.name)
        write_project_xlsx(path, obra, rubros, items, certs)
        st.download_button(
            "Descargar Excel",
            data=path.read_bytes(),
            file_name=f"obra_{obra['sucursal']}_{obra['nombre']}.xlsx".replace(" ", "_"),
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
