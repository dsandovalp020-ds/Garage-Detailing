# Garage Detailing

Asistente de consola en español para agendar, consultar y cancelar citas.
Funciona localmente con Python 3 y no requiere dependencias externas ni una
cuenta de un proveedor de IA.

## Uso

```sh
python3 agendador.py
```

Seleccione una opción del menú. Para agendar, indique nombre, teléfono o
contacto, servicio, fecha (`AAAA-MM-DD`) y hora (`HH:00`, formato de 24 horas).
La aplicación devuelve un número de cita que se usa para cancelarla.

Las citas se guardan en `citas.db` en el directorio desde el que se inicia el
programa. Para usar otro archivo:

```sh
python3 agendador.py --db /ruta/a/citas.db
```

La agenda usa la fecha y hora locales del equipo. Cada cita ocupa un turno de
una hora que comienza en punto, y no se permiten dos citas en el mismo turno
ni citas en el pasado. No se restringen los horarios de atención ni se envían
confirmaciones automáticas. Estos turnos son una suposición inicial, no una
configuración de los servicios reales del negocio.

La agenda contiene datos personales y no dispone de autenticación ni
sincronización. Mantenga el archivo en un lugar privado y haga copias de
seguridad seguras. Las bases nuevas se crean con permisos de lectura y escritura
solo para el usuario actual; los permisos de archivos existentes no se cambian.

## Interfaz web

```sh
python3 web.py
```

El servidor escucha en el puerto indicado por la variable de entorno `PORT`
(por defecto `8000`), de modo que puede ejecutarse como servicio web, por
ejemplo en Railway. La ruta de la base de datos SQLite se configura con la
variable de entorno `CITAS_DB` (por defecto `citas.db`):

```sh
PORT=8080 CITAS_DB=/ruta/a/citas.db python3 web.py
```

La página permite agendar citas, ver la lista de citas y cancelarlas por su
número, con las mismas reglas que la versión de consola. Al igual que esa
versión, no incluye autenticación, así que no la exponga públicamente con datos
personales reales sin protegerla.

## Pruebas

```sh
python3 -m unittest discover -s tests
```
