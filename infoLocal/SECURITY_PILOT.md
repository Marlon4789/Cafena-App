# Piloto interno: acceso y seguridad

## Alcance actual

- El inicio y cierre de sesión usan Django Auth en `/login/` y `/logout/`.
- Agricultura conserva aislamiento por propietario para fincas, lotes, ciclos, actividades y cosechas.
- Consumos agrícolas, inventario, productos, ventas, gastos, dashboard, exportaciones y producción requieren un usuario `is_staff`.
- No existe registro público. Los usuarios se crean por el mecanismo administrativo autorizado.

## Pendiente para ofrecer Cafena a otros caficultores

El modelo actual no tiene una organización o tenant que relacione productos, gastos, ventas e inventario con una finca o caficultor. Antes de habilitar múltiples clientes se necesita definir esa regla de negocio y migrar el alcance de cada dato y movimiento a una organización, además de establecer roles (propietario, operador, supervisor) y permisos por operación. También faltan una estrategia de invitaciones, recuperación de cuenta, auditoría de accesos y movimientos, y pruebas de aislamiento entre organizaciones. Hasta entonces, el ledger global permanece reservado al personal autorizado.
