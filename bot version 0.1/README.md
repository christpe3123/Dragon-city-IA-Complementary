# Dragon City IA Complementaria — bot v0.1

Base experimental en Python para automatizar acciones visibles en Dragon City.
El modo local usa plantillas OpenCV; el modo Gemini anterior sigue disponible
por separado y requiere una clave API.

El modo Gemini conserva la integración anterior. El lanzador `iniciar_bot.bat`
usa el modo local por plantillas; no consulta Gemini, no lee memoria y no usa
OCR.

## Bot local por plantillas

`iniciar_local.bat` ejecuta OpenCV Template Matching y PyAutoGUI, sin IA, OCR ni
lectura de memoria. Solo hace clic cuando Dragon City está al frente y una imagen
de `assets/` supera el umbral 0.85. El orden es: cerrar pop-up, recoger oro,
recoger comida y recultivar. Tras un clic espera entre 0.5 y 1.2 segundos; el
mouse en la esquina superior izquierda y `Ctrl+C` detienen el bucle.

Debes crear `assets/` y guardar capturas pequeñas, recortadas alrededor de cada
control, con estos nombres exactos: `btn_cerrar_x.png`, `recolectar_oro.png`,
`recolectar_comida.png` y `btn_recultivar.png`. No se incluyeron plantillas
porque deben corresponder a la apariencia real de tu juego; sin ellas el bot
avisa y no hace clic. Mantén el mismo zoom y escala de interfaz que al recortar
las imágenes. Si la ventana activa no se titula exactamente `Dragon City`, el
bot espera sin hacer clic.

`config.py` contiene umbral, rutas, prioridades y tiempos. Para conservar el
modo anterior de OCR local, ejecuta `python main.py --local-ocr` o
`python main.py --local-play`.

## Guía del tutorial de Deus

Esta es la secuencia objetivo para implementar y verificar paso a paso. No
significa que el modo local ya automatice estas acciones:

1. Reclamar el huevo de Tierra en la Nidadera y colocarlo cuando el juego lo
   indique.
2. Comprar con oro un Hábitat de Tierra si el precio está visible, colocarlo en
   un espacio libre y alojar allí al dragón.
3. Construir una Granja cuando el tutorial lo pida. Elegir Campanillas solo si
   el cultivo y su costo están claramente visibles; cosechar cuando esté listo.
4. Alimentar al dragón hasta nivel 4 solo con el costo de comida visible y
   dentro del presupuesto.
5. Seguir las instrucciones visibles para obtener el Hábitat y el Dragón de
   Fuego; subirlo a nivel 4 y cruzar Tierra con Fuego en la Montaña de Cría.
   Verificar el huevo y el resultado antes de reclamarlo o alojarlo.
6. Después del tutorial, priorizar dragones y hábitats básicos de Agua, Planta,
   Eléctrico, Hielo y Metal; despejar solo obstáculos pequeños cuando el costo
   visible sea aceptable; reclamar Televisión Dragón solo si la recompensa es
   gratuita y está disponible.

No usar gemas para aceleraciones opcionales, especialmente después del tutorial.
No asumir precios, disponibilidad de edificios, resultado de cruces ni estado de
huevos: si la pantalla no permite verificar una acción y su costo, el bot debe
esperar.

## Estrategia objetivo

El desarrollo se hará por etapas, no como automatización completa de una sola
vez:

1. Avanzar el tutorial y trabajar hacia los primeros 10 dragones básicos.
2. Añadir recolección de oro, granjas/comida, cría, incubación, eclosión y
   alojamiento según las pantallas se reconozcan con seguridad.
3. Después abordar alimentación planificada, combates, eventos y alianzas.

La política deseada reserva las gemas para mejorar la incubadora hasta 4
espacios, comprar el Árbol de Cría Ultra únicamente con un descuento de al menos
50%, y desbloquear el Santuario de Cría a partir del nivel 25. El límite elegido
es 20 gemas por compra permitida. No se deben comprar dragones enjaulados ni
ofertas emergentes con gemas. Los orbes comodín se reservan para Happy Hour y se
usan solo en dragones fuertes o VIP. Se evita ganar XP innecesaria fuera de los
pasos requeridos por el tutorial.

Estas reglas son el objetivo de diseño, no funciones ya implementadas. El modo
por plantillas solo reconoce las cuatro imágenes configuradas; no interpreta
precios ni automatiza todavía el resto del tutorial. No agregues plantillas de
acciones que puedan gastar gemas o recursos que no quieras usar.

## Alcance de v0.1

- El modo Gemini puede capturar la pantalla y enviarla al modelo configurado.
- La API recomienda `wait` o un único `click` con coordenadas y una explicación.
- Valida la respuesta y comprueba que las coordenadas estén dentro de la pantalla.
- `python main.py` solo informa recomendaciones; `--execute` habilita clics.
- `iniciar_bot.bat` inicia el bot local por plantillas; `iniciar_gemini.bat`
  conserva el modo API.
- El bot local revisa las plantillas en el orden configurado y solo clickea si
  Dragon City está al frente y la coincidencia supera el umbral.
- El modo Gemini puede ejecutar hasta 10 pasos mediante `iniciar_gemini.bat`.
- La prueba limita el gasto estimado total a 5 gemas, 100 de oro y 10 de comida;
  omite clics con costo ilegible o de confianza insuficiente y se detiene si
  una acción excede esos límites.
- Si Gemini da timeout al analizar una captura, el bot reintenta ese análisis
  una vez; no vuelve a ejecutar clics. El reintento puede consumir cuota de API.
- Los resultados incluyen comprobaciones `true`/`false` para hacer visible si
  la recomendación y sus condiciones básicas son válidas.
- El bot por plantillas usa PyAutoGUI con la parada de emergencia activada;
  detén su bucle con `Ctrl+C` o llevando el mouse a la esquina superior izquierda.
- La sesión debe permanecer supervisada y Dragon City al frente.

La automatización puede estar sujeta a las reglas de la plataforma o del juego.
Úsala de forma supervisada y deténla si una acción no coincide con lo que ves.
Una recomendación visual no garantiza un uso eficiente de recursos ni alcanzar
nivel 70 o cinco estrellas.

## Instalación (Windows / PowerShell)

Para iniciar el bot local sin API, prepara las cuatro imágenes en `assets/` y
abre `iniciar_bot.bat` (o ejecuta `python main.py --template-bot`). Restaura
Dragon City y déjalo al frente durante la cuenta regresiva; el bot no cambia el
foco por su cuenta. Si no se encuentra una plantilla, la consola lo informa y
continúa sin hacer clic.

El modo local no requiere Tesseract. Para inspección OCR sin clics ejecuta
`python main.py --local-ocr`. Para usar el modo Gemini, abre
`iniciar_gemini.bat`; ese lanzador pide la clave y ejecuta hasta 10 pasos.

Los límites se aplican al costo que Gemini identifica visualmente, no a datos
del juego. Como puede equivocarse al leer una pantalla, no lo dejes sin
supervisión ni uses una cuenta con recursos que no quieras gastar. Diez pasos
no garantizan obtener diez dragones.

También puedes preparar el entorno manualmente desde PowerShell:

```powershell
cd "bot version 0.1"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Si `python` tampoco se reconoce, instala Python para Windows y activa la opción
para añadirlo al `PATH`. Después, cierra y vuelve a abrir PowerShell y comprueba
la instalación con `python --version`.

El bot usa Gemini mediante la API de Google. Crea una clave en
[Google AI Studio](https://aistudio.google.com/api-keys). El modelo
`gemini-helium` tiene cuota gratuita limitada; revisa los límites vigentes antes
de usarlo. La API gratuita puede usar las solicitudes y respuestas para mejorar
los productos de Google. Aunque el bot no guarda las interacciones en la API,
considera esto antes de enviar capturas que contengan información privada.

```powershell
$env:GEMINI_API_KEY = "tu_clave_de_gemini"
$env:DRAGON_CITY_MODEL = "gemini-helium"
```

No guardes claves en el código ni las subas al repositorio. El nivel gratuito
tiene límites de uso; al cambiar a un nivel de pago pueden aplicarse cargos.

## Uso

Primero inspecciona una sola recomendación en modo seguro:

```powershell
python main.py
```

Para permitir el clic recomendado (mantén el juego visible):

```powershell
python main.py --execute
```

Para más de una observación, especifica un límite pequeño. Cada paso vuelve a
capturar la pantalla; el valor predeterminado es uno:

```powershell
python main.py --execute --steps 3 --interval 5
```

La API debe devolver un objeto JSON con esta forma:

```json
{"action":{"type":"wait"},"reason":"La pantalla no muestra una acción segura"}
```

o:

```json
{"action":{"type":"click","x":500,"y":300},"reason":"Abrir la pantalla indicada"}
```

## Próximos pasos

Para administrar recursos de verdad, primero habrá que reconocer y validar en
pantalla las cantidades, límites y costos del juego. Después se podrá agregar
una política con presupuestos explícitos y pruebas para cada decisión. No se
debe tratar la explicación del modelo como una medición fiable del estado del
juego.
