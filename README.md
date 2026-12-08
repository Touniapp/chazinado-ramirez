# Faustina Ramirez

Aplicación de escritorio para la caja y contabilidad diaria de una carnicería argentina. Funciona localmente en Windows con Python, Tkinter y SQLite; no requiere internet, cuentas en la nube ni servidores.

## Requisitos

- Windows 10 u 11.
- Python 3.10 o posterior con Tcl/Tk.
- Dependencias de exportación: `openpyxl`, `reportlab`. PyInstaller se usa solo para compilar el ejecutable.

## Ejecutar desde el código

En PowerShell, desde la carpeta del proyecto:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

La ventana abre en español y activa el soporte de alta resolución de Windows. Los módulos de Gastos, Compras, Ventas y caja, Deudas a pagar y Clientes deudores incluyen un panel de carga rápida; Enter guarda el registro. Los formularios muestran iconos y ejemplos junto a sus campos. En Facturas ARCA se carga desde el panel visible usando los datos de la plantilla fija. Las fechas se completan con el día de hoy y se aceptan como `DD/MM/AAAA` (también `AAAA-MM-DD`). Los importes aceptan coma o punto decimal, por ejemplo `1250,50` o `1.250,50`.

Todas las secciones permiten desplazamiento vertical cuando el contenido no entra; las tablas tienen desplazamiento propio y las cargas rápidas reacomodan sus columnas en ventanas angostas. Los formularios avanzados conservan Guardar y Cancelar visibles mientras se desplazan los campos. El selector de período y el estado del respaldo quedan arriba; abajo se muestran la ubicación de la base local, el último respaldo y los vencimientos.

## Compilar un ejecutable Windows

```powershell
python -m PyInstaller --noconfirm --clean --windowed --name "Faustina Ramirez" --add-data "assets\logo.png;assets" main.py
```

El ejecutable queda en `dist\Faustina Ramirez\` (o en `dist\` según la opción de empaquetado). Para distribuir una carpeta portable, entregar también las dependencias de reportes ya incluidas por PyInstaller. La base y sus copias no se guardan en `_MEIPASS`: el programa usa la carpeta del ejecutable cuando es escribible y, si no lo es, reutiliza `%LOCALAPPDATA%\Chazinado Ramirez\` si ya existe; de lo contrario crea `%LOCALAPPDATA%\Faustina Ramirez\`.

## Datos, copias e informes

- Base local: `chazinado_ramirez.db` en el directorio de datos descrito arriba.
- Se crea una copia automática al iniciar y cerrar; conserva las 30 copias más recientes en `backups\`.
- En **Reportes y copias** se pueden guardar respaldos en otra carpeta o restaurar uno validado. La restauración pide confirmación y genera primero un respaldo de la base actual.
- Las categorías personalizadas de Compras y Gastos se crean desde sus paneles y quedan guardadas en la base local.
- En las cargas rápidas y formularios avanzados se puede activar o desactivar la descarga automática de un CSV por cada registro guardado; los archivos se guardan en `Descargas`.
- Las planillas XLSX tienen pestañas `Resumen`, `Compras_Animales`, `Ventas`, `Gastos`, `Deudas_A_Pagar`, `Clientes_Deudores` y `Facturas_ARCA`.
- Los cierres PDF se guardan localmente y pueden abrir su carpeta de destino.
- El tablero y **A quién le debo** señalan deudas vencidas y con vencimiento dentro de 7 días; al abrir la app aparece un aviso para las vencidas, las de hoy y las de los próximos 3 días. Los avisos se calculan con la fecha local, sin conexión.
- Las bases anteriores pueden conservar registros históricos de Carneador y sus saldos; las bases nuevas no crean esa tabla ni el módulo de carga. Las deudas históricas siguen disponibles en el módulo general de pagos.
- La interfaz y los informes usan el logo de `assets\logo.png`; la imagen de referencia visual se conserva en `assets\referencia_diseno.png`.

## ARCA

El módulo permite anotar comprobantes manualmente o importar un CSV compatible de Mis Comprobantes. No se conecta a ARCA, no presenta declaraciones y no reemplaza el asesoramiento contable.

En **Facturas ARCA** se puede guardar una plantilla fija local con proveedor, CUIT, punto de venta, tipo de comprobante y alícuota habitual. Se aplica al abrir una nueva factura y puede editarse o limpiarse desde esa misma pantalla.

## Pruebas offline

```powershell
python -m unittest discover -s tests -v
```
