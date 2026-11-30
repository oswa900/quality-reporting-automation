# Interview preparation

Guía para explicar y defender el proyecto. **No memorices las respuestas:**
ejecuta el proyecto, revisa el código y explícalas con tus palabras.

**Sé transparente:**
- Los datos, las reglas y la planta son ficticios. No representan a ninguna empresa.
- Si te preguntan, di que usaste un asistente de IA y explica qué revisaste,
  probaste y entendiste.
- No digas que creaste el dashboard, que probaste las medidas DAX o que
  configuraste Power Automate hasta que lo hayas hecho.
- No digas cuánto tiempo ahorra: no medimos el proceso manual.

## 1. Explicación en 60 segundos

> Hice un proyecto académico, con datos sintéticos, sobre un problema común en
> Calidad: consolidar cada semana los Excel de cinco líneas de producción.
>
> Python lee y limpia los archivos, y valida cada registro. Los datos válidos se
> guardan en PostgreSQL. Los demás van a un reporte con el archivo, la fila y el
> motivo del rechazo. Después se generan reportes en Excel y datos para Power BI.
>
> Lo más importante es la trazabilidad: cada fila tiene un solo resultado y los
> totales deben coincidir. Además, puedo procesar los mismos archivos otra vez sin
> duplicar datos.
>
> Lo probé con 60 archivos y unas 4,300 inspecciones. Detectó los 123 errores que
> se insertaron a propósito, y pandas, SQL y Excel dieron los mismos indicadores.
> El siguiente paso es terminar y validar el dashboard de Power BI.

Cuando termines el dashboard, cambia la última frase por un resultado que hayas
comprobado.

## 2. 60-second explanation in English

> I worked on an academic project, using synthetic data, about a common quality
> problem: combining weekly Excel files from five production lines.
>
> Python reads, cleans, and validates each record. Valid data is stored in
> PostgreSQL. Rejected rows go to a report that shows the file, the row, and the
> reason. The system then creates Excel reports and data files for Power BI.
>
> The most important part is traceability. Every row has exactly one result, and
> the totals must match. I can also process the same files again without creating
> duplicates.
>
> I tested it with 60 files and about 4,300 inspections. It found all 123 errors
> that were added on purpose, and pandas, SQL, and Excel produced the same KPIs.
> My next step is to finish and validate the Power BI dashboard.

**Useful vocabulary:** rejected units (piezas rechazadas), lot (lote), traceability
(trazabilidad), root cause (causa raíz), reconciliation (conciliación), findings
(hallazgos), and production line (línea de producción).

## 3. Por qué elegimos cada tecnología

| Tecnología | Motivo | Alternativa |
|---|---|---|
| Python y pandas | Permiten aplicar, reutilizar y probar muchas reglas | Power Query, si las reglas son sencillas |
| openpyxl | Conserva el número real de fila de Excel | `pandas.read_excel`, con menos control sobre cada fila |
| PostgreSQL | Ofrece historial, relaciones, restricciones y transacciones | Excel o SQLite para un uso pequeño y local |
| psycopg | Permite ver y explicar cada sentencia SQL | SQLAlchemy, útil en aplicaciones más grandes |
| Excel y Power Query | Son herramientas conocidas y fáciles de actualizar | Un reporte solo en Power BI |
| Power BI *(pendiente)* | Permite filtrar y analizar tendencias | Excel, para reportes más sencillos |
| Power Automate *(diseño)* | Detecta archivos y envía avisos | Programador de tareas, para uso local |

## 4. Problemas que resolvimos

| Problema | Solución |
|---|---|
| Los formatos no son iguales | Reglas explícitas que no adivinan ni usan cero para datos inválidos |
| No se sabe por qué se rechazó una fila | Reporte con archivo, hoja, fila, valores originales y motivos |
| Los datos se duplican al repetir el proceso | Comparación con la base y código de inspección único |
| Hay dos versiones de una inspección | Las versiones nuevas van a cuarentena; nunca se sobrescribe la base |
| Un archivo dañado detiene todo | Se registra el fallo y se procesan los demás |
| Los indicadores no son confiables | Conciliación y comparación entre pandas, SQL y Excel |

## 5. Dificultades técnicas reales

### Fechas incorrectas sin ningún error
- **Situación:** al revisar un proyecto anterior (`industrial-process-etl-spc`), se
  encontró que `format="mixed", dayfirst=True` convertía `2026-10-05` en 10 de mayo
  con pandas 3.1.1.
- **Impacto:** 1,197 de 2,844 filas limpias (42 %) quedaron en otros meses.
- **Solución en este proyecto:** formatos explícitos, comparación con la semana del
  archivo y una prueba automática.
- **Límite:** una fecha equivocada dentro de la semana correcta no se detecta.
- **Importante:** el proyecto anterior **todavía no está corregido**. Corrígelo
  antes de decir que resolviste el error allí.

### Totales inflados por un JOIN
Una inspección puede tener varios tipos de defecto. Unir las tablas antes de sumar
daba **2,879,900** piezas en lugar de **1,015,420**. La solución fue sumar cada
tabla por separado antes de unirlas.

### Una copia en el archivo equivocado
Si una fila de la semana anterior se copia en el archivo actual, no basta con
buscar códigos repetidos: se podría conservar la copia equivocada. El proceso
compara el contenido completo y conserva la fila del archivo correcto.

### Un error a mitad de la carga
Si falla el registro de un defecto, guardar solo la inspección alteraría los
indicadores. Por eso, cada archivo se carga en una transacción. La prueba provoca
un error **después** de insertar inspecciones y comprueba que no quede nada
guardado.

## 6. Decisiones de arquitectura

1. **La inspección y sus defectos se aceptan o rechazan juntos.** Así, los
   indicadores no mezclan datos incompletos.
2. **Hay una transacción por archivo.** Un fallo no afecta a los demás archivos.
3. **El SHA-256 identifica el contenido de un archivo, pero no sirve para
   omitirlo.** Si faltaba un código en el catálogo, se puede agregar y procesar el
   mismo archivo otra vez.
4. **Hay dos modelos:** uno normalizado para guardar datos y otro estrella para
   analizarlos.
5. **Las piezas aprobadas se calculan.** Si se guardaran, podrían contradecir los
   otros datos.
6. **El generador es independiente del pipeline.** Así, las pruebas comparan los
   errores insertados con los detectados sin compartir las respuestas.
7. **El proceso devuelve 0, 1 o 2.** Así, otra herramienta puede decidir a quién
   avisar.

## 7. Preguntas técnicas y respuestas

### Python y pandas

**¿Cómo consolidaste los archivos?**
Leí cada archivo y comprobé su estructura. Después uní las tablas con `pd.concat`.
Cada fila conserva el archivo y el número de fila de origen.

**¿Qué diferencia hay entre `concat` y `merge`?**
En este proyecto, `concat` agrega las filas de varios archivos. `merge` combina
columnas de dos tablas usando claves, de forma parecida a un JOIN.

**¿Cómo manejas los valores nulos?**
No los cambio por cero: "no se sabe" es distinto de "cero piezas". Si el campo es
obligatorio, la inspección va a cuarentena con el motivo.

**¿Cómo diferencias un duplicado de un conflicto?**
Es un duplicado si coinciden el código, los datos de la inspección y sus defectos.
Si el código es igual, pero algo cambia, es un conflicto y alguien debe revisarlo.

**¿Qué es una máscara booleana?**
Una columna de verdadero o falso para seleccionar filas, como
`df[df["qty_inspected"] <= 0]`. Suele ser más rápida que recorrer las filas una por
una.

**¿Para qué sirve `validate="one_to_one"` en `merge`?**
Genera un error si alguna clave está repetida. Así, una unión incorrecta no infla
los totales sin que nadie lo note.

**¿Funciona con muchos datos?**
Lo medí con unas 100,000 inspecciones y 252,000 filas de defectos. La primera carga
tardó 83.7 segundos y usó hasta 1.4 GB en mi laptop. No es big data. Como todo se
carga en memoria, para crecer procesaría grupos más pequeños y buscaría duplicados
en la base.

### SQL y PostgreSQL

**¿Qué diferencia hay entre `INNER JOIN` y `LEFT JOIN`?**
`INNER JOIN` devuelve solo las coincidencias. `LEFT JOIN` conserva todas las filas
de la tabla izquierda. Lo uso para incluir líneas con inspecciones, pero sin
defectos.

**¿Cómo evitas inflar los totales con un JOIN?**
Reviso qué representa una fila en cada tabla. Sumo inspecciones y defectos por
separado y después uno los resultados.

**¿Qué diferencia hay entre `WHERE` y `HAVING`?**
`WHERE` filtra filas antes de agrupar; `HAVING` filtra los grupos. Por ejemplo,
para ver líneas con más de 10,000 PPM:

```sql
SELECT line_code,
       1000000.0 * SUM(qty_rejected) / SUM(qty_inspected) AS ppm
FROM bi.fact_inspections
GROUP BY line_code
HAVING 1000000.0 * SUM(qty_rejected) / SUM(qty_inspected) > 10000;
```

**¿Qué es una transacción?**
Un grupo de cambios que se guarda completo o se cancela. Si algo falla, `ROLLBACK`
cancela los cambios. Aquí hay una transacción por archivo.

**¿Para qué sirven las claves y restricciones?**
La clave primaria identifica cada fila y la foránea comprueba que exista la fila
relacionada. `UNIQUE` evita códigos repetidos y `CHECK` valida los valores. Protegen
la base aunque falle la validación de Python.

**¿Cómo evitas la inyección SQL?**
Envío los valores como parámetros, sin unirlos al texto SQL. El nombre de una vista
no puede ser un parámetro, así que solo acepto nombres de una lista fija.

**¿Por qué usas `NULLIF`?**
Para evitar una división entre cero. Si no hay piezas inspeccionadas, la tasa es
desconocida (`NULL`), no 0 %.

**¿Qué es un índice?**
Una estructura que puede acelerar búsquedas y uniones, pero ocupa espacio y hace
más lentas las escrituras. Primero revisaría las consultas con `EXPLAIN ANALYZE`.
PostgreSQL no crea índices automáticamente para las claves foráneas.

### Indicadores de calidad

**¿Qué es PPM?**
Las piezas rechazadas por cada millón de inspeccionadas. En este proyecto:
`12,288 / 1,015,420 × 1,000,000 ≈ 12,101`. Es **PPM interno**. No es PPM de cliente
ni DPMO, que mide defectos por millón de oportunidades. En una empresa, confirmaría
primero su definición.

**¿Por qué no promedias los porcentajes?**
Porque todos los lotes tendrían el mismo peso. Con 1/100 y 90/900, el promedio es
5.5 %, pero la tasa real es 91/1,000 = 9.1 %.

**¿Por qué hay más defectos que piezas rechazadas?**
Porque una pieza puede tener varios tipos de defecto. Hay 14,135 defectos en 12,288
piezas rechazadas.

**¿Qué encontraste en los datos?**
L3 subió de unos 12,000 PPM a entre 34,000 y 38,000 en las semanas 43 a 45. El
defecto principal fue "fuera de dimensión". Como los datos son sintéticos, ese
cambio se agregó a propósito. En una planta real, primero confirmaría los datos y
después Calidad y Producción investigarían la causa, por ejemplo con un diagrama de
Ishikawa o los 5 porqués.

**¿Para qué sirve un diagrama de Pareto?**
Ordena las categorías de mayor a menor para decidir cuáles analizar primero. No
demuestra la causa. También importa la severidad: un defecto poco frecuente puede
ser crítico.

### Power BI y Excel

*El dashboard está pendiente. Antes de la entrevista, constrúyelo y comprueba las
respuestas que no hayas probado.*

**¿Qué es un modelo estrella?**
Separa los hechos, como las inspecciones, de las dimensiones, como fecha, línea y
producto. Las dimensiones filtran los hechos y facilitan el análisis.

**¿Por qué tienes dos tablas de hechos?**
Porque tienen distinto nivel de detalle: una fila por inspección y una fila por
inspección y tipo de defecto. No se relacionan entre sí; comparten dimensiones.

**¿Qué diferencia hay entre una medida y una columna calculada?**
Una medida se calcula según los filtros del reporte. En el modo Importar, una
columna calculada se calcula por fila al actualizar los datos y se guarda en el
modelo. Las tasas deben ser medidas.

**¿Qué es el contexto de filtro?**
Son los filtros que se aplican a un cálculo. Si elijo L3, las medidas usan solo los
datos de L3.

**¿Por qué usas `DIVIDE`?**
Porque devuelve un valor en blanco, en lugar de un error, si el denominador es cero
o está vacío.

**¿Por qué las tasas no cambian al filtrar por tipo de defecto?**
Porque una pieza puede tener varios defectos. Repartir las piezas rechazadas entre
los tipos daría un resultado engañoso.

**¿Cuándo usarías Power Query en lugar de Python?**
Power Query, para archivos estables y transformaciones sencillas que Calidad pueda
mantener. Python, si hay muchas reglas, pruebas automáticas, transacciones o
errores que deben tener trazabilidad. Con los mismos archivos, ambos leyeron 4,335
inspecciones y 10,856 defectos.

**¿Cómo calculaste PPM en una tabla dinámica?**
Con un campo calculado. Divide la suma de rechazadas entre la suma de inspeccionadas
y multiplica por un millón, así que el resultado está ponderado. Coincidió con
pandas y SQL.

### Automatización

**¿Power Automate puede ejecutar Python?**
Un flujo de nube no ejecuta por sí solo Python en mi equipo. Puede iniciar un flujo
de escritorio en un equipo conectado, con las licencias necesarias. Otra opción es
usar un servicio en la nube.

**¿Qué parte de la automatización funciona hoy?**
Probé un script de PowerShell que ejecuta el proceso, guarda un log, devuelve 0, 1 o
2 y evita ejecuciones simultáneas en la misma sesión de Windows. El flujo de Power
Automate es solo un diseño.

**¿Qué pasa si el flujo se activa dos veces?**
Si se ejecutan una después de otra, la segunda no duplica datos. En la misma sesión
de Windows, el bloqueo impide que se ejecuten a la vez. El flujo también debería
permitir solo una ejecución a la vez.

**¿Qué pasa si el proceso falla sin enviar un aviso?**
El flujo debe tener un tiempo límite y comprobar que el resumen sea reciente. No
basta con esperar un mensaje: el equipo podría estar apagado.

**¿Cómo se actualizaría Power BI con una base local?**
El reporte debe estar publicado, con los permisos necesarios y un gateway. Además,
el flujo debe comprobar que la actualización **terminó bien**, no solo que se
solicitó.

### Trabajo en Calidad

**¿Cómo ayuda esto en una auditoría?**
Permite saber de qué archivo se cargó cada inspección y por qué se rechazó un
registro. También guarda el historial de cargas. Aun así, es un prototipo: no
controla quién aprueba cambios y **no demuestra el cumplimiento de ninguna norma**.

**¿Qué harías en tus primeras semanas?**
Entendería quién usa cada reporte y para qué decisión. Confirmaría de dónde salen
los datos y cómo se define cada indicador. Después mediría el proceso actual y
elegiría una mejora pequeña. Antes de reemplazarlo, compararía ambos resultados
durante un periodo de prueba.

**¿Por qué te interesa este puesto?**
Prepara una respuesta personal y verdadera. Puedes conectar tu carrera en Sistemas
con tu formación técnica en **Máquinas-Herramienta**, que te ayuda a entender el
proceso detrás de los datos. También puedes mencionar tu experiencia como Product
Owner en MoneyMind: aclarar necesidades, definir prioridades y entregar por partes.

## 8. Mejoras para una versión empresarial

1. **Validar las reglas con Calidad:** indicadores, tolerancias y responsables.
2. **Controlar las correcciones:** solicitud, aprobación, motivo e historial.
3. **Proteger los datos:** permisos por función, usuario de solo lectura, conexiones
   cifradas y un gestor de secretos.
4. **Usar las fuentes oficiales:** por ejemplo, sistemas MES, ERP o de Calidad, si
   existen y TI autoriza el acceso.
5. **Supervisar el proceso:** alertas, tiempos límite y seguimiento de fallos.
6. **Mejorar el mantenimiento:** migraciones, pruebas automáticas al subir cambios,
   respaldos y pruebas de recuperación.
7. **Procesar más datos:** grupos más pequeños y pruebas con volúmenes reales.
8. **Medir el beneficio:** tiempo, errores y retrasos antes y después.

## 9. Demostración de 5 minutos

1. Abre un Excel de `data/raw` y muestra sus dos hojas.
2. Ejecuta el proceso con `--no-db`. Explica por qué devuelve el código 2.
3. Muestra un rechazo en `rejected_records.xlsx` y búscalo en el archivo original.
4. Muestra los indicadores de `quality_report.xlsx` y las tablas dinámicas.
5. Si ya configuraste PostgreSQL, procesa los archivos dos veces y muestra que la
   segunda vez no se insertan filas.
6. Ejecuta las consultas 6 y 7 de `sql/03_analysis.sql` para mostrar por qué el
   promedio simple y el JOIN directo dan resultados incorrectos.

Ten capturas preparadas por si falla la conexión o el equipo.

## 10. Lista antes de la entrevista

- [ ] Puedo explicar el proyecto en 60 segundos, en español y en inglés.
- [ ] Ejecuté el proceso con y sin PostgreSQL en mi equipo.
- [ ] Construí el dashboard y sus cinco filas de control coinciden.
- [ ] Actualicé el estado de Power BI en el README y en esta guía.
- [ ] Actualicé la plantilla de Excel con mis rutas.
- [ ] Corregí las fechas de `industrial-process-etl-spc` y agregué una prueba.
- [ ] Puedo explicar `validate_batch`, `load_file` y `calculate_by`.
- [ ] Sé calcular la tasa de rechazo y el PPM a mano.
- [ ] Puedo decir con claridad qué funciona, qué no probé y qué es solo un diseño.
