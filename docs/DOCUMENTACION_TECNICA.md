# Documentación técnica

> Proyecto académico con datos sintéticos de una planta ficticia. Para instalarlo y
> ejecutarlo, consulta el [README](../README.md).

## 1. Problema y solución

Cinco líneas entregan un Excel cada semana. Consolidarlos a mano toma tiempo y
dificulta saber qué datos se corrigieron, repitieron o descartaron. El sistema
automatiza la consolidación y registra **el resultado de cada fila**.

```mermaid
flowchart TD
    A[Excel semanales] --> B[ingestion.py]
    K[Catálogos CSV] --> B
    B --> C[cleaning.py]
    C --> D[validation.py]
    D -- Válidas --> E[database.py]
    D -- En cuarentena --> H[rejected_records.xlsx]
    E -- Conflictos con la base --> H
    E --> F[(PostgreSQL)]
    F --> G[Vistas bi]
    G --> I[quality_report.xlsx]
    G --> J[CSV para Power BI]
```

`pipeline.py` coordina el proceso. Con `--no-db` omite PostgreSQL y crea los
reportes solo con los archivos de esa ejecución.

## 2. Qué hace cada módulo

### `config.py`: configuración
Define rutas y nombres de columnas. `load_database_config` lee las variables de
entorno o `.env` e indica cuáles faltan. La contraseña no aparece al imprimir la
configuración (`repr=False`).

### `ingestion.py`: lectura
| Función | Qué hace |
|---|---|
| `parse_file_name` | Obtiene la línea y el lunes de la semana ISO |
| `_read_sheet` | Revisa hoja y columnas, y conserva el número de fila de Excel |
| `read_workbook` | Lee un archivo y calcula su SHA-256. Convierte cualquier problema en `FileReadError` |
| `read_folder` | Lee la carpeta y separa los archivos correctos de los que fallaron |
| `load_catalogs` | Lee los catálogos y rechaza códigos vacíos o repetidos |

Leemos con openpyxl para conservar el número real de cada fila, aunque haya filas
vacías. Estas no se cuentan como registros. De las fórmulas se lee el **último
resultado guardado**.

### `cleaning.py`: limpieza
| Función | Ejemplo |
|---|---|
| `clean_code` | `"  qp-1001 "` → `"QP-1001"` |
| `clean_shift` | `"Turno 1"` o `"T1"` → `"1"` |
| `clean_date` | `05/10/2026` → 5 de octubre; `10/25/2026` → inválida |
| `clean_quantity` | `"5"` → `5`; `5.5` o `"N/D"` → inválida |
| `clean_frame` | Limpia la tabla y anota en `format_errors` qué columnas fallaron |

Un valor inválido queda vacío y **nunca se convierte en cero**. `Int64` (con
mayúscula) permite números enteros y valores vacíos en la misma columna.

### `validation.py`: validación
`validate_batch` revisa todos los archivos juntos:

1. Valida cada fila por separado.
2. Busca defectos sin inspección, repetidos o contradictorios.
3. Compara las piezas rechazadas con sus defectos.
4. Busca códigos repetidos. Si todo es igual, hay un duplicado; si algo cambia, hay
   un conflicto.
5. Compara la línea y la fecha con el nombre del archivo.
6. Asigna un estado a cada fila. Los defectos siguen a su inspección.

Cada regla usa una **máscara**: una columna de verdadero o falso que indica qué
filas no cumplen. `IssueLog` guarda los motivos. Una fila puede tener varios, pero
**solo un estado final**.

Los duplicados se buscan **antes** de comparar la fila con el nombre del archivo.
Así, si una fila de la semana anterior se copia por error en el archivo siguiente,
se conserva la que está en el archivo correcto. La copia se marca como duplicada y
la original no se rechaza.

### `analytics.py`: indicadores
| Función | Qué hace |
|---|---|
| `add_rates` | Calcula aprobadas, porcentajes y PPM. Sin piezas inspeccionadas, la tasa queda vacía |
| `add_week` | Agrega el lunes y la semana ISO |
| `calculate_summary` | Calcula los indicadores generales |
| `calculate_by` | Los calcula por grupo, sumando cada tabla **antes** del `merge` |
| `calculate_defects_by_type` | Ordena los defectos de mayor a menor |

### `database.py`: PostgreSQL
| Función | Qué hace |
|---|---|
| `apply_schema` | Crea las tablas y vistas si hacen falta |
| `sync_catalogs` | Agrega códigos y actualiza nombres, sin borrar nada |
| `load_file` | Carga un archivo completo en una transacción |
| `record_unreadable_file` | Registra un archivo que no se pudo leer, con conteos vacíos (`NULL`) |
| `fetch_view` | Lee una vista de una lista permitida |

`load_file` compara cada inspección y sus defectos con la base:
- **No existe:** se inserta.
- **Existe y es igual:** se marca como ya cargada.
- **Existe y es diferente:** va a cuarentena; la base no cambia.

Si ocurre un error, se revierte **todo el archivo** y el fallo se registra en otra
transacción. Los valores se envían por separado con `%s`, lo que evita la inyección
SQL. Los nombres de vistas no pueden enviarse así, por lo que se comparan con una
lista fija.

### `reporting.py`: reportes
- Escribe cada reporte en un archivo temporal y reemplaza el anterior solo cuando
  está completo. Esto protege cada archivo por separado, no todos en conjunto.
- Un texto como `=1+1` se guarda como **texto**, no como fórmula. Así, los datos de
  entrada no pueden ejecutar fórmulas en los reportes de Excel. Los CSV están
  pensados para Power BI y **no tienen esta protección**; no los abras en Excel si
  los datos no son confiables.
- `build_star_tables` crea, sin base de datos, las mismas tablas que las vistas.

### `pipeline.py`: proceso completo
| Función | Qué hace |
|---|---|
| `find_missing_files` | Busca líneas faltantes en las semanas con al menos un archivo |
| `load_batch` | Carga los archivos uno por uno y une los resultados |
| `build_file_summary` | Comprueba que todas las filas tengan un resultado |
| `get_exit_code` | Devuelve 0, 1 o 2; un fallo tiene prioridad sobre la cuarentena |
| `run` / `main` | Ejecuta el proceso / maneja opciones y errores |

`run_summary.json` se escribe al final. Si el proceso falla, se reemplaza por un
resumen de error para no confundirlo con un resultado anterior. Si tampoco se
puede escribir ese resumen, el error queda en el log.

### Scripts
| Archivo | Uso |
|---|---|
| `generate_synthetic_data.py` | Crea los 60 archivos. No sobrescribe datos sin `--force` |
| `run_pipeline.ps1` | Ejecuta el proceso, bloquea ejecuciones simultáneas y guarda un log |
| `build_excel_template.ps1` | Crea en Excel las consultas y tablas dinámicas |

El generador y el pipeline no comparten código. El pipeline tampoco lee
`injected_errors.csv`, la lista de errores insertados que usan las pruebas.

## 3. Reglas de calidad

| Código | Motivo |
|---|---|
| `MISSING_VALUE`, `INVALID_FORMAT` | Valor vacío o formato inválido |
| `NON_POSITIVE_INSPECTED` | Cero piezas inspeccionadas o menos |
| `NEGATIVE_QUANTITY` | Cantidad aprobada o rechazada negativa |
| `QUANTITY_MISMATCH` | Aprobadas + rechazadas no es igual a inspeccionadas |
| `UNKNOWN_LINE`, `UNKNOWN_PRODUCT`, `UNKNOWN_DEFECT` | El código no está en el catálogo |
| `INVALID_SHIFT` | El turno no es 1, 2 o 3 |
| `LINE_MISMATCH`, `WEEK_MISMATCH` | La línea o la semana no coincide con el nombre del archivo |
| `NON_POSITIVE_DEFECT` | Cantidad de defecto igual a cero o negativa |
| `DEFECT_EXCEEDS_REJECTED` | Un tipo de defecto afecta a más piezas que las rechazadas |
| `DEFECTS_LESS_THAN_REJECTED` | Hay piezas rechazadas sin defecto registrado |
| `DEFECTS_WITHOUT_REJECTS` | Hay defectos, pero no piezas rechazadas |
| `ORPHAN_DEFECT` | El defecto no tiene una inspección en ese archivo |
| `CONFLICTING_DEFECT`, `CONFLICTING_INSPECTION` | Mismo código con datos diferentes |
| `DATABASE_CONFLICT` | La base ya tiene ese código con otros datos |
| `INVALID_DEFECT_ROWS`, `PARENT_QUARANTINED` | El error está en la otra parte: los defectos o la inspección |
| `DUPLICATE_INSPECTION`, `DUPLICATE_DEFECT` | Copia idéntica. Es informativa (`info`), no un error |

Son reglas académicas. En una planta real, Calidad tendría que definirlas o
aprobarlas.

**Para corregir un registro rechazado:** búscalo en `rejected_records.xlsx`,
confirma el valor correcto con la persona responsable, corrige el archivo de
origen y ejecuta el proceso otra vez. Si faltaba un código válido, agrégalo al
catálogo y procesa el mismo archivo. Estos pasos no modifican inspecciones que ya
están en la base.

## 4. Conciliación

```text
leídas = insertadas + ya cargadas + duplicadas + en cuarentena + fallidas
```

Con `--no-db`, las filas válidas se cuentan como `not_loaded` en lugar de
insertadas o ya cargadas. Primera ejecución con los datos de ejemplo:

| | Leídas | Insertadas | Duplicadas | En cuarentena |
|---|---:|---:|---:|---:|
| Inspecciones | 4,335 | 4,218 | 9 | 108 |
| Defectos | 10,856 | 10,595 | 15 | 246 |

La misma regla se comprueba en Python y con `CHECK` en `file_loads`. Un archivo que
no se puede leer tiene conteos vacíos, porque **no se sabe** cuántas filas contiene.

## 5. Modelo de datos

```mermaid
erDiagram
    production_lines ||--o{ inspections : tiene
    products ||--o{ inspections : tiene
    file_loads ||--o{ inspections : carga
    inspections ||--o{ inspection_defects : contiene
    defect_types ||--o{ inspection_defects : clasifica
    file_loads ||--o{ data_quality_issues : registra
```

- **Tablas normalizadas (`quality`):** evitan datos repetidos y mantienen la
  integridad con claves primarias y foráneas, `UNIQUE` y `CHECK`.
- **Vistas (`bi`):** forman un modelo estrella, más fácil de consultar y filtrar.
- `qty_approved` no se guarda: se calcula para evitar contradicciones.
- `file_loads` y `data_quality_issues` guardan el historial. Si un archivo se
  procesa dos veces, sus incidencias se registran otra vez. `latest_file_status`
  muestra su resultado más reciente.
- `CREATE TABLE IF NOT EXISTS` no modifica tablas existentes. Para cambiar su
  estructura en una versión empresarial, se necesitan migraciones.

## 6. Indicadores

Las fórmulas están en el [README](../README.md#kpi-definitions). Tres ideas clave:

1. **Las tasas se calculan con totales.** Con 1 rechazo de 100 y 90 de 900, la tasa
   es 91/1,000 = 9.1 %. El promedio simple, 5.5 %, es incorrecto.
2. **Cada tabla se suma antes del JOIN.** En los datos de ejemplo, hacerlo después
   da 2,879,900 piezas en lugar de 1,015,420.
3. **Las semanas siguen la norma ISO.** Por ejemplo, el 1 de enero de 2027
   pertenece a `2026-W53`.

`sql/03_analysis.sql` incluye ejemplos con `JOIN`, `GROUP BY`, `COUNT`, `SUM` y
`AVG`. También compara los cálculos correctos con los incorrectos.

## 7. Python o Power Query

| Power Query suele bastar cuando... | Python y SQL convienen cuando... |
|---|---|
| Los archivos tienen una estructura estable | Hay muchas reglas o relaciones entre tablas |
| Las transformaciones son sencillas | Cada rechazo necesita un motivo |
| El equipo de Calidad mantiene el archivo | Se necesitan pruebas automáticas e historial |
| El resultado se usa en Excel o Power BI | Se necesitan transacciones y códigos de salida |

En la plantilla, Power Query lee las mismas **4,335 inspecciones y 10,856
defectos** que Python, antes de limpiarlos. Las tablas dinámicas usan los datos
aceptados y coinciden con pandas y SQL. Su PPM es un **campo calculado**: divide
las sumas, no promedia filas.

La plantilla activa `FastCombine`, que omite la revisión de niveles de privacidad
de Power Query. Es aceptable aquí porque solo usa archivos locales. **No lo
actives sin revisión si combinas datos internos y externos.**

## 8. Pruebas

| Archivo | Qué comprueba |
|---|---|
| `test_generator.py` | La misma semilla crea los mismos valores y no se sobrescriben archivos |
| `test_ingestion_cleaning.py` | Fechas, cantidades, estructura y archivos dañados |
| `test_validation.py` | Cada regla y los 123 errores insertados |
| `test_analytics.py` | Resultados calculados a mano, denominador cero y semana 53 |
| `test_database.py` | Cargas repetidas, conflictos, rollback y pandas frente a SQL |
| `test_pipeline.py` | Proceso completo, códigos de salida, reportes y catálogos |

Las **93 pruebas** pasaron con un PostgreSQL 18 temporal. Sin configurar la base de
pruebas, las 10 de PostgreSQL aparecen como **omitidas**. También se revisaron
aparte los scripts de PowerShell, la plantilla de Excel, las consultas de análisis
y la comparación de indicadores con todos los datos. Esas revisiones no forman
parte de `pytest`.

**Sin probar:** el dashboard, las medidas DAX, Power BI con PostgreSQL, Power
Automate, el Programador de tareas y `00_create_databases.sql`, que solicita una
contraseña.

## 9. Rendimiento

Medido una vez por caso con 60 archivos, 100,035 filas de inspecciones y 251,839 de
defectos. El tiempo incluye lectura, validación, carga y reportes. Equipo: Intel
Core Ultra 5 135U y 15.5 GB de RAM.

| Ejecución | Tiempo | Memoria máxima de Python |
|---|---:|---:|
| Sin base de datos | 67.9 s | 1,322 MB |
| Primera carga en PostgreSQL | 83.7 s | 1,442 MB |
| Mismos archivos otra vez | 74.3 s | 1,441 MB |

La memoria no incluye la que usa PostgreSQL. Una hoja de Excel admite hasta
1,048,576 filas, incluido el encabezado. Esta prueba **no equivale a big data**.

## 10. Limitaciones y mejoras

Consulta la lista en el [README](../README.md#known-limitations). Además:

- Una fila copiada en el archivo equivocado se reconoce como duplicada si ambos
  archivos se procesan juntos. Si solo se procesa el archivo equivocado, va a
  cuarentena por semana o línea incorrecta, aunque la original ya esté en la base.
- Si hay un conflicto entre archivos, **todas las versiones nuevas** van a
  cuarentena. La versión que ya está en la base no cambia.
- El archivo `.env` guarda la contraseña en texto plano. Una empresa debería usar
  un gestor de secretos.
- El proceso no configura el cifrado de la conexión. Con un servidor remoto, hay
  que exigir una conexión cifrada y verificar su certificado.
