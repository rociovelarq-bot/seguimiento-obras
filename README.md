# Seguimiento de Obras para Sucursales

Aplicacion de escritorio local para gestionar obras de supermercado por sucursal, con rubros, cotizaciones por proveedor, avances y certificaciones.

## Como ejecutar

Requiere Python 3 con `tkinter`, incluido normalmente en la instalacion estandar de Python para Windows.

```powershell
python app.py
```

Tambien podes abrir `INICIAR.bat` con doble clic. Si Python no esta instalado, el lanzador te lo va a indicar.

La base de datos se crea automaticamente en:

```text
seguimiento_obras.db
```

## Flujo de trabajo

1. Crear una obra indicando la sucursal, por ejemplo `189`, y el nombre de obra, por ejemplo `Ampliacion`.
2. Cargar etapas para controlar el avance fisico ponderado.
3. En la pestana `Presupuestos`, crear o importar rubros. Cada rubro queda como una subpestana propia y puede tener su proveedor asignado.
4. Dentro de cada rubro, cargar el itemizado estilo planilla Coto: item, descripcion, unidad, computo, materiales, mano de obra y total.
5. Las fechas y avances se modifican desde `Gantt`, seleccionando la tarea y usando `Editar fechas`, al estilo Microsoft Project.
6. En cada rubro se visualizan sus certificaciones: Certificado 1, Certificado 2, etc. Cada certificado puede marcarse como final.
7. Revisar `Resumen` para comparar totales por rubro/proveedor y ver la incidencia grafica circular por rubro.
8. Exportar a Excel el presupuesto, certificaciones y Gantt con formulas editables.

## Funciones incluidas

- Alta, edicion y baja de obras por sucursal.
- Registro de etapas con porcentaje planificado y avance real.
- Presupuestos por rubro, con una subpestana por rubro.
- Alta, edicion y eliminacion de rubros completos con sus items y certificaciones.
- Proveedor cargado a nivel rubro, no repetido en cada item.
- Importacion basica de planillas `.xlsx` con formato similar a la planilla Coto.
- Itemizado por rubro con materiales y mano de obra separados.
- Gantt visual por item de rubro, con edicion centralizada de comienzo, fin y porcentaje de avance.
- Certificaciones visibles dentro de cada rubro y en una pestana general.
- Resumen comparativo por rubro/proveedor con ratio de cotizacion.
- Grafico circular de incidencia por rubro.
- Exportacion `.xlsx` con hojas de resumen, Gantt, certificaciones y cada rubro.
- Certificaciones por periodo, rubro, proveedor, porcentaje, monto y estado.
- Metricas automaticas por obra:
  - Presupuesto base: suma adjudicada; si no hay adjudicados, toma la mejor oferta por rubro.
  - Avance ponderado.
  - Total certificado.
  - Saldo estimado.

## Proximas mejoras sugeridas

- Exportar certificados a PDF.
- Importar planillas de cotizacion desde Excel.
- Adjuntar fotos, planos y actas por obra.
- Curva de avance fisico-financiero.
- Reporte por sucursal, proveedor y rubro.
