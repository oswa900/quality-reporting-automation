# Guía para construir el dashboard

> **Estado:** los datos, las vistas SQL y los valores de referencia están
> probados. **El archivo `.pbix` todavía no existe** y la conexión entre Power BI y
> PostgreSQL no se ha probado. Constrúyelo tú con esta guía: así podrás explicar
> cada relación y cada medida en la entrevista.

Los nombres de los menús pueden cambiar según el idioma y la versión de Power BI.

## 1. Preparar el archivo

1. Ejecuta el pipeline (consulta el [README](../README.md)).
2. Abre Power BI Desktop y crea un reporte en blanco.
3. En **Archivo > Opciones y configuración > Opciones > Archivo actual > Carga de
   datos**, desactiva **Fecha y hora automáticas**. Usaremos nuestra propia tabla
   de fechas.
4. En **Vista > Temas > Buscar temas**, selecciona `powerbi/theme.json`.

## 2. Cargar los datos

Elige **una** opción. Las tablas tienen las mismas columnas en ambas.

### Opción A: archivos CSV (recomendada para empezar)

Es la opción más sencilla y no necesita PostgreSQL.

1. Selecciona **Obtener datos > Texto o CSV** y abre los seis archivos de
   `data/processed/powerbi/`, uno por uno.
2. Elige **Transformar datos** y revisa los tipos de columna.

### Opción B: PostgreSQL

1. Selecciona **Obtener datos > Base de datos PostgreSQL**.
2. Escribe el servidor `localhost:5432`, la base `quality_reporting` y elige el
   modo **Importar**.
3. Usa la autenticación **Base de datos** con el usuario del proyecto, no con
   `postgres`.
4. Selecciona las seis vistas del esquema `bi` que aparecen en la tabla siguiente.
   Las vistas `kpi_*` sirven para comprobar resultados; no las agregues al modelo.

Si la conexión falla, usa la opción A. **No desactives la seguridad de PostgreSQL
para resolverlo.**

### Nombres y tipos

| Origen | Nombre en Power BI | Tipos que debes revisar |
|---|---|---|
| `dim_date` | `DimDate` | `date` y `week_start`: Fecha; `iso_week`: Texto |
| `dim_line` | `DimLine` | Todo: Texto |
| `dim_product` | `DimProduct` | Todo: Texto |
| `dim_defect_type` | `DimDefectType` | Todo: Texto |
| `fact_inspections` | `FactInspections` | `inspection_date`: Fecha; `shift`: Texto; `qty_*`: Número entero |
| `fact_defects` | `FactDefects` | `inspection_date`: Fecha; `defect_qty`: Número entero |

Selecciona **Cerrar y aplicar**. Las fechas de los CSV usan el formato
`aaaa-mm-dd`. Confirma que `2026-09-07` aparezca como 7 de septiembre.

## 3. Crear el modelo estrella

En la **Vista de modelo**, borra las relaciones automáticas y crea estas siete.
Todas deben estar **activas**, ser de **uno a varios (1:\*)** y usar la dirección
de filtro **Única**.

| Lado uno (1) | Lado varios (\*) |
|---|---|
| `DimDate[date]` | `FactInspections[inspection_date]` |
| `DimLine[line_code]` | `FactInspections[line_code]` |
| `DimProduct[part_number]` | `FactInspections[part_number]` |
| `DimDate[date]` | `FactDefects[inspection_date]` |
| `DimLine[line_code]` | `FactDefects[line_code]` |
| `DimProduct[part_number]` | `FactDefects[part_number]` |
| `DimDefectType[defect_code]` | `FactDefects[defect_code]` |

**No relaciones `FactInspections` con `FactDefects`.** Las dimensiones compartidas
ya filtran ambas tablas.

Después:

1. Marca `DimDate` como **tabla de fechas** con la columna `date`.
2. Selecciona `DimDate[iso_week]` y usa **Ordenar por columna > `week_start`**.
3. En las tablas de hechos, oculta fecha, línea, producto y tipo de defecto. Así
   usarás siempre los campos de las dimensiones en filtros y gráficas.

## 4. Crear las medidas

1. Con **Inicio > Especificar datos**, crea una tabla vacía llamada `_Measures`.
2. Agrega las medidas de [dax_measures.md](dax_measures.md).
3. Aplica el formato indicado para cada medida.
4. Oculta la columna vacía de `_Measures`.

## 5. Diseñar la página

Usa una página de 16:9 con el título **Calidad: inspecciones y defectos** y el
subtítulo **Datos sintéticos de una planta ficticia**.

```text
+--------------------------------------------------------------------+
| Título                              [Fecha] [Línea] [Producto]      |
+--------------------------------------------------------------------+
| Inspecc. | Inspecc. | Aprobadas | Rechaz. | % Aprob. | % Rech. | PPM |
| (lotes)  | (piezas) |           |         |          |         |     |
+----------------------------------+---------------------------------+
| % de rechazo por semana (líneas) | PPM por línea (barras)          |
+----------------------+-----------+----------+----------------------+
| Defectos por semana  | Defectos por línea   | Defectos por tipo    |
+----------------------+----------------------+----------------------+
```

| Elemento | Campos |
|---|---|
| 3 segmentaciones | `DimDate[date]` (Entre), `DimLine[line_name]`, `DimProduct[product_name]` |
| 7 tarjetas | `Total Inspections`, `Inspected Units`, `Approved Units`, `Rejected Units`, `Approval Rate`, `Rejection Rate`, `Internal PPM` |
| Líneas: tendencia de rechazo | Eje X: `DimDate[iso_week]`; eje Y: `Rejection Rate` |
| Barras: comparación entre líneas | `DimLine[line_name]` e `Internal PPM`, de mayor a menor |
| Columnas: defectos por semana | `DimDate[iso_week]` y `Total Defects` |
| Barras: defectos por línea | `DimLine[line_name]` y `Total Defects` |
| Barras: defectos por tipo | `DimDefectType[defect_name]` y `Total Defects`, de mayor a menor; agrega `Defect Share` a la información sobre herramientas |

**Recomendaciones de diseño**
- Ordena las gráficas semanales por `iso_week` de forma ascendente.
- Usa el azul del tema para lo principal y grises para lo demás. No uses rojo y
  verde: no hay una meta que indique qué resultado es bueno o malo.
- Los ejes de las barras deben empezar en cero.
- Usa títulos claros, como *PPM interno por línea*, y agrega texto alternativo.
- Al hacer clic en un tipo de defecto, las tarjetas de tasas no cambian. **Es
  correcto:** consulta la explicación en [dax_measures.md](dax_measures.md).

## 6. Comprobar los resultados

Estos valores se calcularon en PostgreSQL con los datos de ejemplo originales. Las
tasas están redondeadas. Si generas otros datos, estos valores ya no sirven;
obtén los nuevos con las vistas `bi`.

| Filtros | Inspecciones | Piezas insp. | Rechazadas | % rechazo | PPM | Defectos |
|---|---:|---:|---:|---:|---:|---:|
| Ninguno | 4,218 | 1,015,420 | 12,288 | 1.21 % | 12,101 | 14,135 |
| L3 (Shaft Machining) | 840 | 205,080 | 3,704 | 1.81 % | 18,061 | 4,208 |
| L3 y fechas del 19/10 al 08/11/2026 | 210 | 50,820 | 1,836 | 3.61 % | 36,128 | 2,085 |
| QP-1001 (Sensor Housing A) | 728 | 174,860 | 2,038 | 1.17 % | 11,655 | 2,341 |
| L3, QP-3001 (Drive Shaft) y fechas del 19/10 al 08/11/2026 | 37 | 8,940 | 338 | 3.78 % | 37,808 | 375 |

Si algún valor no coincide, revisa en este orden: tipos de datos, relaciones,
filtros activos y medidas.

- [ ] Las cinco filas coinciden con el dashboard.
- [ ] Las semanas aparecen en orden, de W37 a W48.
- [ ] Las tres segmentaciones filtran las tarjetas y las gráficas.
- [ ] En L3 se nota el aumento de W43 a W45.
- [ ] Al quitar los filtros, regresan los valores de la primera fila.

Cuando todo coincida, guarda el archivo como
`powerbi/quality_dashboard.pbix`, agrega una captura al README y actualiza el
estado al inicio de esta guía y de `dax_measures.md`. Antes de publicar el `.pbix`,
revisa **Configuración de origen de datos**: las rutas locales pueden mostrar tu
nombre de usuario.

## 7. Qué podrás decir en la entrevista

- **Contexto de filtro:** al elegir L3, `DimLine` filtra ambas tablas de hechos y
  las medidas se vuelven a calcular.
- **Dos tablas de hechos:** tienen distinto nivel de detalle. Una tiene una fila
  por inspección; la otra, una fila por inspección y tipo de defecto.
- **Hallazgo:** el PPM de L3 subió de unos 12,000 a 34,000–38,000 en W43–W45, y
  `DIM` fue el defecto principal. Los datos muestran **qué** cambió, pero no
  **por qué**. El siguiente paso sería investigar la causa en el proceso. Aclara
  que este cambio se agregó a propósito a los datos sintéticos.

Publicar en Power BI Service y programar actualizaciones es otro paso que **no
está configurado**. Consulta [AUTOMATIZACION.md](../docs/AUTOMATIZACION.md).
