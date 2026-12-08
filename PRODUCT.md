# Product

<!-- impeccable:product-schema 1 -->

## Platform

desktop (Windows, Python/Tkinter)

## Users

Dueños y encargados de una carnicería argentina que anotan caja, compras, ventas y saldos durante el trabajo diario. La interfaz debe ser legible y directa para personas mayores.

## Product Purpose

Registrar y consultar la contabilidad operativa y la caja de una carnicería desde una computadora Windows, sin depender de internet ni servicios externos.

## Positioning

Aplicación de escritorio con base SQLite y datos bajo control local; los registros de ARCA se cargan manualmente o desde CSV, sin integración automática.

## Operating Context

Uso en mostrador/oficina de una carnicería. Se registran turnos, medios de pago, vencimientos y kilos; se emiten cierres e informes para guardar o imprimir.

## Capabilities and Constraints

- Debe operar 100% offline en Windows; no usar nube, servidor externo ni base remota.
- Importes exactos en centavos, idioma y convenciones argentinas.
- Copias de seguridad locales y exportación XLSX/PDF.
- Sin conexión automática con ARCA: solo registro manual/importación de CSV.

## Brand Commitments

Nombre: Faustina Ramirez. Usar el logo provisto `assets/logo.png` y la paleta especificada por el usuario: fondo #FAF8F5, superficies #FFFFFF/#E5DEC9, azul #102A71, rojo #C81E1E, dorado #C58B2A, terracota #E05A1E y texto #1E242B.

## Evidence on Hand

Logo adjunto en `assets/logo.png`; referencia de distribución en `assets/referencia_diseno.png`. Los informes no deben implicar presentación automática ante ARCA.

## Product Principles

- Los datos y las copias pertenecen al usuario y quedan en el equipo.
- Registrar cada movimiento una sola vez y conservar su relación con la deuda.
- Mostrar importes, faltantes y confirmaciones con claridad.
- Mantener fáciles de encontrar las tareas habituales de caja.

## Accessibility & Inclusion

Tipografía grande, contraste, botones amplios, pocos controles saturados, lenguaje directo y errores visibles; considerar personas mayores.
