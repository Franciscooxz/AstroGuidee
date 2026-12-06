<div align="center">

# 🌌 AstroGuide

**Aprende astronomía como si fuera un juego.**
Una app estilo Duolingo para *entender el universo, no solo memorizarlo.*

![Python](https://img.shields.io/badge/Python-3.12.7-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.2-092E20?logo=django&logoColor=white)
![Tests](https://img.shields.io/badge/tests-111-3ddc84)
![PWA](https://img.shields.io/badge/PWA-installable-b18bff)
![Status](https://img.shields.io/badge/status-en%20desarrollo-ffce4d)

</div>

---

## ✨ Qué es

**AstroGuide** es una aplicación web educativa que enseña astronomía y astrofísica con **tarjetas y quizzes gamificados**, siguiendo una progresión pedagógica del cielo a simple vista hasta la cosmología. En vez de acumular datos sueltos, cada respuesta incorrecta se convierte en aprendizaje: explicaciones, repaso espaciado y práctica dirigida a tus puntos flojos.

Construida con **Django** (server-rendered) + **JavaScript vanilla**, con diseño *glassmorphism* azul/morado sobre un fondo espacial e iconos SVG propios.

> **Contenido actual:** 10 unidades · 44 lecciones · 284 preguntas, organizadas en niveles del 0 (curiosidad por el cielo) al 8 (cosmología).

---

## 📸 Capturas

> _Añade tus capturas en `docs/screenshots/` y descomenta las líneas de abajo._

<!--
| Ruta de aprendizaje | Quiz con explicación | Estadísticas |
|---|---|---|
| ![ruta](docs/screenshots/ruta.png) | ![quiz](docs/screenshots/quiz.png) | ![stats](docs/screenshots/stats.png) |

| Ligas con divisiones | Perfil / social | PWA en móvil |
|---|---|---|
| ![ligas](docs/screenshots/ligas.png) | ![perfil](docs/screenshots/perfil.png) | ![movil](docs/screenshots/movil.png) |
-->

---

## 🚀 Características

### 🎓 Aprendizaje
- **Ruta por niveles** con desbloqueo secuencial (roadmap 0 → 8).
- **Tarjetas** (flip) + **quizzes** de 3 tipos: opción múltiple, verdadero/falso y escribir la respuesta (comparación sin acentos).
- **Explicaciones en cada pregunta** — el *porqué* de la respuesta.
- **Dificultad progresiva**: el umbral de aprobado y el nº de preguntas escalan por nivel (60 % → 90 %).
- **Repaso inteligente (repetición espaciada, algoritmo SM-2)** y **práctica de temas flojos**.
- **Examen final por unidad** + **certificado** (con sello "con honores").
- **Explorar / glosario** con buscador sobre todo el contenido.

### 🎮 Gamificación
- **XP**, **racha** con congeladores, moneda **Cosmos** + tienda y cosméticos.
- **Vidas/corazones**, **meta diaria configurable**, **logros** y **rangos**.
- **Misiones semanales**, **cofres por hitos de racha**.
- **Ligas con divisiones** (Cometa → Cosmos) y **ascenso/descenso** semanal.

### 👥 Social
- **Seguir usuarios** y **perfiles públicos**.
- **Certificados verificables** por enlace público, compartibles.
- **Duelos 1v1** asíncronos (mismo set de preguntas, gana quien más acierte).

### 📊 Progreso y calidad
- **Estadísticas personales** con gráficas (precisión por unidad, actividad, temas flojos).
- **Centro de notificaciones** + toasts.
- **Reportar preguntas** + panel de calidad (preguntas más falladas).

### 📱 Plataforma
- **PWA instalable + offline** (manifest + service worker).
- **Tema claro/oscuro**, **audio** (lectura de tarjetas con Web Speech API).
- **Responsive** para móvil. Imagen astronómica del día vía **API de la NASA**.

### 🛠️ Panel de gestión propio (`/gestion/`)
CRUD de unidades, lecciones, tarjetas, quizzes, tienda y logros; estadísticas, calidad y anuncios — sin depender del admin de Django.

---

## 🧰 Stack

| Capa | Tecnología |
|---|---|
| Backend | Django 5.2.20 LTS · Python 3.12.7 |
| Base de datos | SQLite (desarrollo) |
| Frontend | Templates de Django + JavaScript vanilla (sin build step) |
| Estilos | CSS con custom properties · iconos SVG propios |
| PWA | Service worker + Web App Manifest |
| Imágenes | Pillow |
| APIs / navegador | NASA APOD · Web Speech API · Web Share API |
| Tests | Django test framework (producto, seguridad, concurrencia e integraciones) |

---

## 💡 Decisiones técnicas destacadas

- **Repetición espaciada (SM-2):** cada pregunta se reprograma según aciertes o falles, priorizando lo que estás a punto de olvidar — memoria a largo plazo real, no repetición ciega.
- **Calificación en el servidor:** el cliente nunca decide si aciertas; toda la corrección y las recompensas se validan en el backend (anti-trampa).
- **Contenido versionado:** las migraciones históricas conservan una copia congelada; las nuevas publicaciones se aplican explícitamente desde archivos JSON versionados.
- **Ligas con cierre semanal como *management command*** (`leagues_rollover`), pensado para ejecutarse por cron en producción.
- **Sin *build step*:** JavaScript vanilla + render en servidor. Decisión pragmática que prioriza velocidad de desarrollo y simplicidad de despliegue.
- **Seguridad:** `SECRET_KEY`, `DEBUG` y `ALLOWED_HOSTS` por variables de entorno; *cache-busting* de assets por versión.

---

## 🗂️ Estructura

```
apps/astro/
├── models/              # dominio: Category, Lesson, Card, Question, Profile,
│                        #   ReviewItem (SRS), Duel, Follow, UnitExam, ...
├── views/               # rutas de la app (quiz, repaso, examen, ligas, social...)
├── panel_views.py       # panel de gestión propio (/gestion/)
├── management/commands/
│   └── leagues_rollover.py   # cierre semanal de ligas (cron)
├── migrations/          # esquema + contenido sembrado (idempotente)
└── test*.py             # producto, seguridad, operaciones e integraciones
templates/astro/         # HTML (base, ruta, quiz, panel, PWA sw.js...)
static/astro/            # CSS, JS vanilla, iconos e imágenes
```

---

## ⚙️ Puesta en marcha (local)

```bash
git clone https://github.com/Franciscooxz/AstroGuidee.git
cd AstroGuidee
```

Usa Python 3.12.7, declarado en `.python-version` (también lo lee CI).

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
```

macOS/Linux, con Python 3.12.7 instalado:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
```

Con el entorno activado:

```bash
python -m pip install -r requirements-dev.txt
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py createsuperuser   # opcional, para el panel /gestion/
python manage.py runserver
```

Abre **http://localhost:8000**. En desarrollo funciona con valores por defecto; para producción define `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False` y `DJANGO_ALLOWED_HOSTS`.

### 🧪 Comprobaciones locales y CI

Con el entorno virtual activado, ejecuta las mismas comprobaciones que GitHub Actions:

```bash
python -m pip check
python -m ruff check apps/astro astroguide manage.py
python -m black --check apps/astro astroguide manage.py
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --noinput
python manage.py collectstatic --noinput
python manage.py test apps.astro --noinput
```

`collectstatic` es obligatorio antes de las pruebas en una instalación limpia y
después de añadir o cambiar archivos estáticos. Genera el manifiesto que utiliza
WhiteNoise; se conserva la comprobación estricta para detectar recursos ausentes.
Las pruebas crean una base temporal independiente de los datos locales.

CI instala las dependencias desde cero, comprueba migraciones sobre una base nueva,
genera los estáticos y ejecuta la suite. En producción instala `requirements.txt`;
las herramientas de lint y formato están en `requirements-dev.txt`.

---

## Seguridad y evaluación

Las soluciones y explicaciones se devuelven al finalizar cada tanda; no se incluyen
antes en el HTML del quiz, repaso, examen o duelo. El servidor valida los tipos del
JSON, las preguntas autorizadas, el desbloqueo y las vidas antes de guardar el quiz.
Las lecciones con quiz solo se completan al aprobarlo. Cerrar sesión requiere POST
con CSRF, y el login solo acepta destinos del mismo host.

Los límites de solicitudes se guardan en la base compartida (migración 0060), por IP
y usuario/cuenta cuando corresponde. Cubren registro, login, admin, recuperación,
evaluaciones, reportes y acciones sociales. Una respuesta 429 incluye `Retry-After`.
Ejecuta `python manage.py prune_rate_limits` diariamente para limpiar contadores
caducados. Esto no sustituye los límites del proxy frente a tráfico volumétrico.

`X-Forwarded-For` se ignora por defecto. Antes de desplegar detrás de un proxy,
configura `TRUSTED_PROXY_CIDRS` con sus redes verificadas y comprueba que añade la IP
del emisor: sin esa configuración los usuarios del mismo proxy comparten el límite
por IP. Nunca configures `0.0.0.0/0` ni `::/0`. Con Turnstile configurado, un fallo de
verificación bloquea el registro y permite volver a intentarlo.

En producción (`DJANGO_DEBUG=False`) se exige clave privada y hosts explícitos.
`.env.example` es una referencia; las variables deben exportarse al entorno o
configurarse en la plataforma, no se carga `.env` automáticamente.

### Intentos, economía y ligas (fase 3)

Cada quiz, repaso, examen y duelo tiene un intento UUID vinculado a su propietario,
preguntas y versión de contenido. Al pulsar **Continuar** se guarda la respuesta;
una respuesta guardada no se puede cambiar. Recargar recupera el avance. El enlace
con `?attempt=<UUID>` recupera también el resultado final si se perdió la conexión.
Reenviar el mismo intento devuelve ese resultado sin repetir premios, estadísticas
ni consumo de vidas. Los intentos abiertos caducan a las dos horas; un cambio de
contenido obliga a abrir uno nuevo. El progreso de invitado se reclama una sola
vez al entrar o registrarse.

Los formularios de tienda incluyen un identificador de compra, con precio y efecto
confirmados durante 30 minutos. Repetir el mismo envío no vuelve a cobrar. Para
comprar otra unidad hay que volver a abrir la tienda. Misiones, cofres, exámenes y
premios se procesan en transacciones que bloquean el perfil. Los repasos dan XP
por cada pregunta correcta una vez al día; solo la primera práctica diaria cambia
su programación. Repetir un quiz completado tampoco suma otro quiz perfecto.

La migración **0061** crea los registros de operaciones; **0062** conserva los saldos
y puntos semanales existentes como saldo inicial e historial semanal. No reconstruye
movimientos anteriores a esta fase. Haz una copia de seguridad antes de migrar.
En el administrador se pueden consultar intentos, movimientos (`BalanceEntry`),
compras (`Checkout`), puntuaciones y cierres; estos registros son de solo lectura.
Las reglas están en `domain.py`, la evaluación en `evaluation.py`, la coordinación
en `attempts.py`, las compras/recompensas en `economy.py` y las ligas en `leagues.py`.

Ejecuta los lunes, en la zona horaria configurada para Django:

```bash
python manage.py leagues_rollover
```

El comando cierra en orden las semanas terminadas pendientes, conserva los puntos
de la semana actual y registra clasificación y cambios de división. Repetirlo no
vuelve a ascender usuarios ni a enviar notificaciones. También admite
`--week YYYY-WW` para una semana terminada; rechaza cierres fuera de orden y la
semana actual. Se necesita XP para ascender y una cohorte suficientemente grande
para descender. El calendario del servidor debe ejecutar el comando: el repositorio
no configura automáticamente un cron externo.

CI tiene trabajos para SQLite y PostgreSQL, incluidas pruebas con conexiones
concurrentes. SQLite local usa transacciones `IMMEDIATE` y espera hasta 20 segundos
por escrituras; PostgreSQL usa bloqueos de filas. Para ejecutar **todas** las pruebas
locales, incluidas las concurrentes de SQLite, usa una base de pruebas en archivo:

```powershell
$env:TEST_DATABASE_NAME = "$PWD/.venv/phase3-tests.sqlite3"
python manage.py test apps.astro --noinput
Remove-Item Env:TEST_DATABASE_NAME
```

Ese archivo es exclusivo de pruebas y Django lo crea y elimina. Nunca apuntes
`TEST_DATABASE_NAME` a una base con datos que quieras conservar. Sin esta variable,
las pruebas de concurrencia se omiten en SQLite en memoria; el resto de la suite
se ejecuta normalmente. PostgreSQL no necesita este ajuste.

---

## Producción y contenido (fase 4)

El código está preparado para Render. **La URL pública no da acceso a su configuración**:
no confirma que SMTP, S3, Sentry o las tareas estén activados. El servicio conocido es
`https://astroguide-vwft.onrender.com`; `APP_BASE_URL` no debe incluir `/app/`.

### Qué revisar en Render

En el panel de Render, abre el servicio → **Environment**. Comprueba los nombres de
las variables de esta tabla sin copiar sus valores privados a un chat o al repositorio.
Si faltan, primero hay que crear/configurar el servicio correspondiente.

| Servicio | Para qué sirve | Variables |
|---|---|---|
| SMTP | Recuperación de contraseña y recordatorios | `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` |
| S3 compatible | Conservar las imágenes aunque se redespliegue la app | `MEDIA_STORAGE=s3`, `AWS_STORAGE_BUCKET_NAME`, `AWS_S3_REGION_NAME`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`; `AWS_S3_ENDPOINT_URL` para proveedores compatibles |
| Sentry | Recibir y agrupar errores | `SENTRY_DSN`, `APP_ENV=production` |
| Copias | Conservar base e imágenes fuera del servidor | `BACKUP_BUCKET`: bucket **privado distinto** al de imágenes |
| Django | Identidad, dominio y base | Mantener `DJANGO_SECRET_KEY` y `DATABASE_URL`; `DJANGO_DEBUG=False`, `DJANGO_ALLOWED_HOSTS=astroguide-vwft.onrender.com`, `APP_BASE_URL=https://astroguide-vwft.onrender.com` |

Para SMTP, por defecto se usa TLS en puerto 587. Si el proveedor requiere SSL en 465,
configura `EMAIL_USE_TLS=False` y `EMAIL_USE_SSL=True`; no actives ambas opciones.
El remitente debe estar verificado por el proveedor. El backend de consola sigue
siendo el predeterminado en desarrollo; en producción se selecciona SMTP.

Las imágenes usan un bucket privado y enlaces firmados de una hora. Los nombres no
se sobrescriben. Configura versionado y retención en el proveedor; el código no crea
buckets ni permisos automáticamente. Los intentos guardan el nombre estable de la
imagen, no la firma temporal de su URL. Las credenciales necesitan acceso solo a
los buckets y prefijos correspondientes. Los estáticos siguen en WhiteNoise.

Sentry se activa únicamente al definir su DSN, sin perfiles ni trazas de rendimiento.
Se excluyen cuerpos de peticiones, variables locales, usuarios, cookies y breadcrumbs.
Los logs de la aplicación siguen disponibles en Render. Revisa también las reglas de
filtrado de datos del proyecto Sentry antes de usar datos reales.

### Despliegue y tareas

`render.yaml` separa construcción, migración y arranque; ya no crea administradores
ni oculta sus errores. Incluye un servicio web, un cron horario y un cron de copias.
**Es una propuesta de infraestructura con planes de pago; no ha sido aplicada.**
Antes de sincronizarla, verifica nombres, región, plan, versión de PostgreSQL y base
actuales. No crees una segunda base por error ni cambies la clave secreta existente.
Para el servicio existente, configura los comandos de forma manual tras revisar el
plan; no es necesario recrearlo. `preDeployCommand` requiere un servicio de pago.
[Referencia oficial de Render](https://render.com/docs/blueprint-spec).

Crea el grupo de entorno `astroguide-production` con las variables de integraciones
y vincúlalo al web y los cron. `DATABASE_URL`, hosts y la misma clave Django deben
estar configurados también en los cron. El Blueprint no copia secretos de un servicio
a otro automáticamente. Revisa el coste en el panel antes de crear recursos.

```bash
# Build
pip install -r requirements.txt
python manage.py collectstatic --noinput
# Pre-deploy (después de una copia de seguridad)
python manage.py check --deploy
python manage.py migrate --noinput
# Arranque web
# gunicorn astroguide.wsgi:application --bind 0.0.0.0:$PORT
```

El health check es `/health/ready/`: consulta la base, responde 200 si está disponible
y 503 sin detalles internos si falla. No prueba correo o S3 en cada solicitud.
Para comprobar esas integraciones desde el entorno configurado:

```bash
python manage.py check_integrations --storage
# Solo si quieres enviar un correo al destinatario indicado:
python manage.py check_integrations --email-to TU_CORREO
```

La primera orden conecta a SMTP y escribe, lee y elimina un archivo propio de prueba
en el almacenamiento. La segunda envía un mensaje; comprueba su llegada al buzón.
Prueba también registro y recuperación con una cuenta exclusiva de pruebas.

El cron horario ejecuta `python manage.py run_scheduled_tasks` a `5 * * * *` UTC.
Procesa recordatorios, cierres pendientes de ligas y limpieza de límites; guarda
inicio, éxito, fallo y un bloqueo temporal en `JobState`. Las preferencias de hora
se interpretan en `America/Bogota`. El cron diario de copias usa `30 8 * * *` UTC
(03:30 en Bogotá). [Horarios de Render](https://render.com/docs/cronjobs).

Los recordatorios reclaman primero una entrega única por usuario y día. Si SMTP
falla no se reenvían automáticamente: un fallo de conexión puede ocurrir después de
que el proveedor aceptara el mensaje. Revisa `ReminderDelivery` y el proveedor antes
de ejecutar `python manage.py send_reminders --retry-failed`. Un registro `sending`
que quedó tras una caída requiere revisión manual; no se supone que fue entregado.

### Copias y restauración

```bash
python manage.py backup_data .venv/backups/mi-copia.zip
# Para enviar una copia cifrada en el servidor S3 al bucket privado BACKUP_BUCKET:
python manage.py backup_data --upload
# Simulacro SQLite: ambos destinos deben ser nuevos
python manage.py restore_data .venv/backups/mi-copia.zip --database-path .venv/restaurada.sqlite3 --media-directory .venv/media-restaurada
# Simulacro PostgreSQL: definir RESTORE_DATABASE_URL con OTRA base vacía
python manage.py restore_data mi-copia.zip --media-directory /ruta/nueva/media-restaurada
```

La copia contiene el volcado, las imágenes referenciadas por tarjetas/preguntas y
un manifiesto SHA-256. No incluye archivos huérfanos ni secretos de configuración.
Guarda por separado un inventario seguro de las variables de entorno. Los archivos
locales contienen datos privados: están prohibidos como destino `media` y `static`;
no los subas a Git. El bucket de copias debe ser privado, con cifrado AES256 y una
regla de retención definida por ti (por ejemplo, 30 días).

PostgreSQL necesita `pg_dump` y `pg_restore` de la misma versión principal o posterior
al servidor. El build del cron comprueba que `pg_dump` existe; verifica además su
versión en Render antes de activar el cron. Si el runtime no lo incluye, ejecuta la
copia desde un runner con ese cliente instalado y acceso autorizado a la base.
[Compatibilidad de pg_dump](https://www.postgresql.org/docs/current/app-pgdump.html).

Para una copia coherente entre la base y los archivos, pausa las ediciones de contenido
mientras se genera. Configura retención/versionado en S3 y revisa los resultados del
cron; crear un ZIP por sí solo no demuestra que podrá restaurarse. La restauración
valida hashes y solo acepta destinos nuevos. No cambia tráfico ni sobrescribe la
base activa. Comprueba login, lecciones, saldos e imágenes en el destino restaurado
antes de cualquier cambio de conexión. Render también ofrece recuperación de su base
según el plan; no sustituye el respaldo de imágenes.
[Copias en Render](https://render.com/docs/postgresql-backups).

### Publicación editorial

Las migraciones 0057/0058 usan ahora un cargador y JSON históricos congelados dentro
de `migrations/`; su contenido equivale al cargador anterior. No los edites para
publicar material nuevo. Las nuevas versiones viven en `content_versions/`:

```bash
# Valida todo y revierte la transacción (no guarda cambios)
python manage.py load_learning_path --version 2026.11.24
# Publicación explícita, después de revisar el JSON y hacer copia
python manage.py load_learning_path --version 2026.11.24 --apply
```

Cada versión tiene checksum y registro en `ContentRelease`. Reaplicarla no sobrescribe
ediciones del panel; cambiar un archivo ya aplicado se rechaza. Para otra publicación,
crea un archivo con un nuevo identificador interno y nombre. Las actualizaciones
conservan IDs de lecciones y opciones existentes por slug/posición: no reutilices una
posición para una pregunta diferente ni reordenes arbitrariamente un archivo publicado.
Las versiones completas archivan unidades antiguas sin código y desactivan los elementos
sobrantes de cada lección; revisa el diff antes de aplicar. El progreso no se elimina.

El panel expone estado de publicación, objetivos, requisitos, referencias, fecha de
comprobación y revisión. Impide publicar unidades vacías o con lecciones incompletas.
Selección requiere una sola respuesta correcta; verdadero/falso requiere ambas opciones;
texto admite una o más variantes correctas sin duplicados equivalentes. Pregunta y
opciones se guardan en una transacción. Las ediciones se registran en el historial del
administrador (`LogEntry`). Las imágenes del panel se limitan a 5 MB y 4096 px por lado.
La marca de revisión experta debe usarla únicamente quien haya realizado esa revisión.

### Comprobaciones pendientes en el servicio real

- Confirmar proveedores, variables y permisos en el panel de Render.
- Ejecutar CI PostgreSQL, incluido el simulacro de restauración en una base nueva.
- Desplegar en un servicio de pruebas y comprobar `/health/ready/`.
- Confirmar correo en un buzón real, imágenes tras redespliegue y recepción de un error en Sentry.
- Activar cron, comprobar `JobState` y revisar la primera copia privada.
- Restaurar esa copia en una base aislada y verificar la app antes de dar la fase por cerrada.

---

## 🗺️ Contenido por niveles

| Nivel | Unidad |
|:---:|---|
| 0 | Bienvenido al universo |
| 1 | El cielo a simple vista |
| 2 | Observación |
| 3 | Sistema Solar · Exoplanetas |
| 4 | Las estrellas |
| 5 | Galaxias y el cosmos |
| 7 | Objetos extremos (agujeros negros, neutrones, relatividad) |
| 8 | Cosmología |

---

## 📌 Estado y próximos pasos

🚧 **En desarrollo activo.** CI en GitHub Actions con lint, formato, migraciones,
archivos estáticos y pruebas. Pendientes: endurecimiento de seguridad y progreso,
operación de producción y revisión de experiencia visual.

---

## 👤 Autor

**Francisco** — [@Franciscooxz](https://github.com/Franciscooxz)

> Proyecto personal de aprendizaje y portfolio. Si quieres definir una licencia, añade un archivo `LICENSE` (por ejemplo, MIT).


## Diseño, accesibilidad y sonidos (fase 5)

La portada usa una identidad de observatorio, tipografía del sistema y un esquema
orbital SVG sin descargas adicionales. La primera lección incluye una guía de
pertenencia cósmica, expresamente sin escala. Los colores compartidos y los temas
claro/oscuro se definen en `static/astro/css/observatory.css`.

Las tarjetas se giran con botones nativos (Enter o espacio). La cara inactiva usa
`inert` y `aria-hidden`; el foco pasa a la cara visible. Sin JavaScript ambas caras
quedan disponibles para leer. El carrusel anuncia su posición y solo captura
flechas dentro de su área; conserva el foco al alcanzar los extremos.

El panel **Sonido** está disponible también en los cuestionarios. Los efectos son
opcionales y vienen desactivados; volumen y silencio se guardan en este navegador.
`audio.js` sintetiza tonos cortos mediante Web Audio, sin archivos ni servicios.
No crea audio antes de una interacción real, no suena durante lectura en voz alta
y detiene los efectos al silenciar o esconder la pestaña. El tono de finalización
se emite tras confirmar la respuesta del servidor, nunca al restaurar un resultado.
No expresa acierto o error: toda la información sigue disponible visualmente.

Validación local: suite Django (154 pruebas, una omitida en SQLite por requerir
PostgreSQL), sintaxis JavaScript y revisión de portada/lección con teclado,
temas claro/oscuro y viewport móvil de 390 px. La escucha en dispositivos reales
y la regresión completa de pantallas autenticadas corresponden a la fase 6.
Estos cambios no se han desplegado en Render.
