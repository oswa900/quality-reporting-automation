# Diseño de automatización

> **Este es un diseño, no una integración en funcionamiento.** Solo está probado
> el script local `scripts/run_pipeline.ps1`. No hay flujos de Power Automate,
> tareas programadas, conexiones de correo o Teams, ni un reporte publicado en
> Power BI Service.

## Estado de cada parte

| Parte | Estado |
|---|---|
| Ejecutar el pipeline desde PowerShell y recibir el código de salida | **Probada** |
| Impedir dos ejecuciones al mismo tiempo en la misma sesión de Windows | **Probada** |
| Guardar un registro (log) y un resumen JSON, también si hay un error | **Probada** |
| Ejecutarlo con el Programador de tareas | **Posible**; no se ha configurado |
| Ejecutarlo manualmente con Power Automate Desktop | **Posible**; no se ha configurado |
| Detectar archivos con OneDrive o SharePoint | **Requiere servicio**: cuenta de trabajo o escuela y permisos |
| Iniciar un flujo de escritorio desde la nube | **Requiere licencia** y un equipo registrado |
| Actualizar el reporte en Power BI Service | **Requiere servicio**: reporte publicado, permisos y, con PostgreSQL local, un gateway |
| Notificar por Outlook o Teams | **Requiere servicio**: cuenta, conexión y permisos |

## Flujo propuesto

```mermaid
flowchart TD
    A[Llega un Excel a OneDrive o SharePoint] --> B[Flujo de nube]
    B --> C{¿Están los 5 archivos<br/>o llegó la hora límite?}
    C -- No --> D[Esperar a la siguiente revisión]
    D --> C
    C -- Sí --> E[Flujo de escritorio]
    E --> F[run_pipeline.ps1]
    F --> G{Código de salida}
    G -- 0 --> H[Actualizar Power BI]
    G -- 2 --> I[Avisar a Calidad y<br/>adjuntar rechazos]
    I --> H
    G -- 1 --> J[Alertar al responsable técnico]
    H --> K{¿Se actualizó bien?}
    K -- Sí --> L[Notificar que terminó]
    K -- No --> J
    M[Tiempo límite excedido] --> J
```

1. **Detectar:** un flujo de nube usa el disparador *When a file is created
   (properties only)* de OneDrive o SharePoint.
2. **Esperar:** comprueba que estén los cinco archivos de la semana. A la hora
   límite, continúa y avisa cuáles faltan. Si no llegó ninguno, también avisa.
3. **Procesar:** un flujo de escritorio ejecuta `run_pipeline.ps1` en un equipo con
   Python, acceso a PostgreSQL y una copia local completa de los archivos. No se
   debe procesar un archivo que todavía se esté sincronizando.
4. **Decidir:** el flujo usa el código de salida y `run_summary.json`.
5. **Actualizar:** si el resultado es 0 o 2, solicita la actualización de Power BI
   y **comprueba que termine bien**. Solicitarla no significa que ya terminó.
6. **Avisar:** envía el resultado a la persona indicada.

Con el código 2 se actualiza el reporte porque los registros aceptados son
válidos, pero el aviso debe decir cuántos faltan. Con el código 1, el pipeline
puede haber cargado otros archivos correctamente. Por seguridad, **no se
actualiza Power BI hasta que alguien lo revise**. Calidad debería confirmar ambas
reglas en una empresa real.

## Qué hace cada herramienta

| Necesidad | Power Automate (nube) | Otra herramienta |
|---|---|---|
| Detectar archivos, esperar y enviar avisos | Sí | — |
| Limpiar, validar y cargar datos | No es la mejor opción para estas reglas | Python y PostgreSQL |
| Ejecutar Python en un equipo local | No por sí solo | Flujo de escritorio o Programador de tareas |
| Calcular indicadores según los filtros | No | Power BI (DAX) |
| Iniciar la actualización del reporte | Sí, con el conector de Power BI | Actualización programada en Power BI Service |

**Alternativa en la nube:** el mismo código Python podría ejecutarse en un
servicio administrado por TI. Habría que resolver el almacenamiento, los permisos,
las contraseñas y la conexión con la base de datos. No está implementado.

## Qué aviso enviar

| Situación | Destinatario | Contenido |
|---|---|---|
| Código 0 | Responsable de Calidad | Archivos e inspecciones procesados y enlace al reporte |
| Código 2 | Calidad y la línea correspondiente | Filas en cuarentena y `rejected_records.xlsx` |
| Código 1 | Responsable técnico | Error, `files_failed` y log |
| `files_missing` contiene archivos | Responsable de esas líneas | Nombres de los archivos faltantes |
| No llegó ningún archivo | Calidad | Semana esperada y hora límite |
| El proceso no termina a tiempo | Responsable técnico | Hora de inicio y equipo |

- `files_missing` **no cambia el código de salida**; el flujo debe revisarlo aparte.
- El pipeline solo detecta archivos faltantes en semanas en las que llegó al menos
  uno. Si no llegó ninguno, debe avisar el flujo programado.
- Si el equipo está apagado, no se crea un resumen nuevo. El flujo necesita su
  propio tiempo límite y debe comprobar la hora de `finished_at`.
- `run_pipeline.ps1` también devuelve 1 si otra ejecución está en curso, si falta
  `.venv` o si Python no puede iniciar. En esos casos no actualiza el resumen. Si
  el resumen es anterior, el flujo no debe usarlo.

## Riesgos y cómo se manejan

| Riesgo | Cómo se maneja |
|---|---|
| El disparador se activa varias veces | Cargar los mismos datos no los duplica y el script bloquea ejecuciones simultáneas. Además, se debe limitar el flujo a una ejecución a la vez |
| Dos equipos o sesiones de Windows se ejecutan a la vez | El bloqueo local **no** cubre este caso. La restricción `UNIQUE` evita duplicados y el archivo en conflicto falla completo. Los reportes podrían sobrescribirse, por lo que solo un equipo debe ejecutar el proceso |
| Se mueve un archivo en lugar de crearlo | Puede que el disparador no se active. Conviene agregar una revisión programada |
| Se agregan archivos en una subcarpeta de SharePoint | El disparador no los detecta. Usa una sola carpeta o un flujo por subcarpeta |
| Un archivo de OneDrive supera 50 MB | La documentación indica que el disparador clásico lo omite. Para la versión *properties only*, hay que confirmar el límite vigente |
| Un Excel está abierto | El pipeline devuelve 1 y pide cerrarlo si no puede reemplazar una salida |
| Datos confidenciales en los avisos | Enviar enlaces con permisos en lugar de adjuntos, si la política de la empresa lo pide |

## Licencias y requisitos

Consultado en Microsoft Learn el **30 de noviembre de 2026**. Las licencias pueden
cambiar; antes de implementarlo, TI debe confirmarlas.

- **Modo atendido** (hay un usuario con sesión iniciada): el propietario de la
  conexión del flujo de escritorio necesita **Power Automate Premium**.
- **Modo desatendido** (sin usuarios): el equipo necesita una licencia **Process**
  (o el complemento de RPA desatendida). Todos los usuarios deben haber cerrado
  sesión; una sesión bloqueada impide la ejecución.
- **Desde un flujo de nube con licencia Process:** la persona dueña de la conexión
  con el flujo de escritorio también necesita Premium u otra licencia de usuario
  que incluya flujos de escritorio.
- **Power BI con datos locales:** se necesita un gateway actualizado. El servidor y
  la base deben llamarse exactamente igual en Power BI Desktop y en el gateway.
- **Errores de Power BI:** las actualizaciones iniciadas desde Power Automate **no
  envían los correos de error de Power BI**. El flujo debe revisar el resultado y
  enviar la alerta.

Que Power Automate Desktop esté instalado no significa que haya una licencia para
flujos de nube o ejecuciones desatendidas.

## Cómo probarlo en tu equipo

### PowerShell (probado)

Desde la carpeta del proyecto:

```powershell
powershell.exe -NoProfile -File .\scripts\run_pipeline.ps1 -NoDb
$LASTEXITCODE
```

Con los datos de ejemplo, el resultado esperado es **2**, porque incluyen errores a
propósito. Quita `-NoDb` para usar PostgreSQL. Los logs se guardan en
`data/processed/logs/`.

### Programador de tareas (sin probar)

1. Crea una tarea con un horario semanal.
2. En **Acciones**, elige **Iniciar un programa** y escribe `powershell.exe`.
3. En **Agregar argumentos**, escribe esto con la ruta de tu equipo:
   `-NoProfile -File "C:\ruta\quality-reporting-automation\scripts\run_pipeline.ps1"`
4. En **Configuración**, indica que no se inicie una instancia nueva si la tarea ya
   está en ejecución y agrega un tiempo límite.
5. Ejecútala manualmente y revisa el último resultado, el log y la fecha del resumen.

### Power Automate Desktop (sin probar)

Crea un flujo que ejecute `powershell.exe` con los mismos argumentos, espere a que
termine y guarde el código de salida. Después, agrega una condición para 0, 1 y 2
que muestre un mensaje. Ejecútalo manualmente.

**En la entrevista puedes decir:** "Probé el script local y diseñé la integración
con Power Automate. La parte en la nube no está configurada porque necesita
servicios, permisos y licencias".

## Fuentes

- [Iniciar flujos de escritorio desde flujos de nube](https://learn.microsoft.com/en-us/power-automate/desktop-flows/trigger-desktop-flows)
- [Ejecutar flujos de escritorio desatendidos](https://learn.microsoft.com/en-us/power-automate/desktop-flows/run-unattended-desktop-flows)
- [Preguntas frecuentes sobre licencias de Power Automate](https://learn.microsoft.com/en-us/power-platform/admin/power-automate-licensing/faqs)
- [Conector de OneDrive para la Empresa](https://learn.microsoft.com/en-us/connectors/onedriveforbusiness/)
- [Conector de SharePoint: acciones y disparadores](https://learn.microsoft.com/en-us/sharepoint/dev/business-apps/power-automate/sharepoint-connector-actions-triggers)
- [Actualización de datos en Power BI](https://learn.microsoft.com/en-us/power-bi/connect-data/refresh-data)
- [Actualización programada en Power BI](https://learn.microsoft.com/en-us/power-bi/connect-data/refresh-scheduled-refresh)
