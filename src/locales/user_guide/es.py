"""The user guide in Spanish: the full text, never shortened (the model and its rules: `src/domain/user_guide.py`)."""
from src.domain.user_guide import (
    Bullets, CaseDiagram, Command, CommandList, GuideChrome, GuideSection, Paragraph, PlaceCard, PlaceCards,
    SignalCard, SignalCards, Steps, Table, UserGuide,
)

_WHY = GuideSection(id="why", emoji="🧭", title="Para qué sirve esta página", blocks=(
    Paragraph(
        "El bot no es un chat que empieza de cero cada vez. Tiene cinco «lugares de almacenamiento» y varias "
        "formas de trabajar: la memoria sobre ti, el historial de cada chat, los archivos de trabajo (el "
        "workspace), los procedimientos guardados (las habilidades) y los trabajadores externos. Si "
        "entiendes dónde vive cada cosa y qué va adónde, puedes hacer más que preguntar: puedes **sugerirle al bot "
        "cómo organizar el trabajo**: «vamos a crear un archivo para esto», «conviértelo en una habilidad», «pásaselo "
        "a un trabajador externo»."),
    Paragraph(
        "La regla principal: si le estás explicando algo al bot por segunda vez, es una señal de que tu forma de "
        "trabajar se puede mejorar. Cómo, se explica más abajo."),
    Paragraph(
        "Si no sabes qué preguntar, escríbele al bot «¿qué sabes hacer?» o envía `$help`: es la lista de "
        "comandos."),
))

_MEMORY = GuideSection(id="memory", emoji="🧠", title="Cómo funciona la memoria: dónde se guarda cada cosa", blocks=(
    Paragraph(
        "El bot tiene dos tipos de memoria, y confundirlos es la principal fuente de decepciones. **El historial "
        "del chat** es corto, y cada chat tiene el suyo. **La memoria a largo plazo** (los hechos sobre ti) es "
        "común a todos los chats, pero se llena con retraso y solo a partir de tus propias palabras."),
    PlaceCards(
        headers=("Dónde", "Qué hay ahí", "Cuánto dura", "Quién escribe ahí"),
        cards=(
            PlaceCard(emoji="💬", name="Historial del chat", holds="Los últimos mensajes de este chat",
                      lifetime="Unas decenas de mensajes; después los más antiguos pasan a la memoria",
                      writer="Automáticamente"),
            PlaceCard(emoji="🧠", name="Memoria a largo plazo (hechos)",
                      holds="Hechos sobre ti: personas, planes, preferencias, acontecimientos",
                      lifetime="Mientras el hecho sea cierto; los que se quedan viejos, el bot te los confirma "
                               "preguntándote",
                      writer="Un proceso en segundo plano, solo a partir de tus palabras"),
            PlaceCard(emoji="📂", name="Workspace",
                      holds="Los archivos de trabajo del bot: planes, registros, las reglas de un caso",
                      lifetime="Indefinidamente; cada versión se puede restaurar",
                      writer="El bot, a petición tuya o según sus propias reglas"),
            PlaceCard(emoji="🛠", name="Habilidades", holds="Procedimientos guardados «cómo hacer X»",
                      lifetime="Indefinidamente", writer="Solo tú, con un comando de confirmación"),
            PlaceCard(emoji="☁️", name="Drive (Google/OneDrive)", holds="Tus documentos, si está conectado",
                      lifetime="Igual que en el Drive", writer="Tú; el bot solo en la carpeta permitida"),
            PlaceCard(emoji="📎", name="Archivos del chat", holds="Los adjuntos que enviaste",
                      lifetime="30 días", writer="Tú"),
        ),
    ),
    Paragraph("Tres cosas que conviene saber sobre la memoria a largo plazo:"),
    Bullets((
        "**Las palabras del bot nunca se convierten en hechos.** La memoria se construye solo con lo que escribiste "
        "(o dijiste por voz). Si el bot encontró algo en un documento o en un correo y vale la pena recordarlo, "
        "pídeselo: te propondrá una lista, y la guardas tú con el comando `$memory save CODE`.",
        "**La memoria no se llena enseguida.** Los mensajes pasan a la memoria cuando el historial del chat se "
        "desborda, y se procesan en segundo plano: horas, no segundos. Si quieres que otro chat o Lelik, el "
        "compañero de voz, se entere antes de lo que dijiste, envía `$consolidate`.",
        "**Un error en la memoria se corrige en el Cabinet** (la pestaña Memory): borra el hecho, o pulsa Edit y "
        "envíale al bot el texto generado.",
    )),
))

_CHATS = GuideSection(id="chats", emoji="💬", title="Los chats como proyectos", blocks=(
    Paragraph(
        "Un chat aparte para un proyecto es una buena práctica para concentrarse, pero **no para almacenar**. Un "
        "chat mantiene el contexto de la conversación durante los próximos días; lo que debe vivir meses va a un "
        "archivo del workspace."),
    Paragraph("Cómo funciona de verdad el historial:"),
    Bullets((
        "**Cada chat tiene su propio historial.** Un canal o un mensaje directo en Slack, un chat en Telegram: "
        "cada uno tiene su propio hilo. En un chat de proyecto, el bot no ve de qué hablaste en el chat de al "
        "lado.",
        "**Los hilos (threads) de Slack no son un contexto aparte.** Para el bot, una respuesta en un hilo es "
        "simplemente el siguiente mensaje de la conversación común del canal. Si quieres un tema aparte, crea un "
        "canal aparte, no un hilo.",
        "**Tus palabras se guardan tal como las escribiste, las respuestas del bot se comprimen.** El bot ve "
        "completas sus últimas dos respuestas, y las más antiguas como un breve resumen. Ya no recuerda "
        "palabra por palabra los detalles de una respuesta larga de hace una semana.",
        "**La ventana se desliza.** Cuando un chat reúne unas decenas de mensajes, los más antiguos pasan a la "
        "memoria a largo plazo y desaparecen del historial del chat. En la memoria quedan hechos sobre ti, no el "
        "desarrollo de la discusión del proyecto.",
        "**Un chat abandonado se reinicia.** El historial de un chat en el que nadie ha escrito en 90 días empieza "
        "de nuevo con el siguiente mensaje.",
        "**La memoria a largo plazo es común.** Los hechos sobre ti que el bot extrajo en cualquier chat quedan "
        "disponibles en todos los chats y en las llamadas unas horas después.",
    )),
    Paragraph("Qué significa esto para un chat de proyecto:"),
    Steps((
        "Crea un chat (canal) aparte para el proyecto: así su historial no se mezcla con las preguntas del día a "
        "día.",
        "Al principio, pide: «crea un archivo de proyecto en el workspace y anota ahí las decisiones, el estado y "
        "las preguntas abiertas».",
        "Cuando se decida algo: «anota esto en el archivo del proyecto». Un mes después el bot reconstruirá el "
        "panorama a partir del archivo, no de retazos del historial.",
        "Al volver al proyecto después de una pausa: «abre el archivo del proyecto, ¿dónde nos quedamos?»",
    )),
    Paragraph(
        "Un caso especial es el **chat vinculado a un agente** (`$agent NAME`): todos los mensajes van directamente "
        "a un solo especialista, por ejemplo un profesor particular o un investigador. Lo que escribes en un chat así **no pasa a "
        "tu memoria a largo plazo**. La lista de agentes es `$agent list`; para desvincular el chat, envía "
        "`$agent off`."),
))

_SKILLS = GuideSection(
    id="skills", emoji="🛠", title="Habilidades: procedimientos que no hay que volver a explicar", blocks=(
        Paragraph(
            "Una habilidad es una instrucción guardada «cómo hacer tareas de este tipo». Tiene una línea de "
            "activación (cuándo se aplica) y un cuerpo (qué hacer, paso a paso). El bot solo ve la lista de "
            "nombres con sus activadores; cuando tu petición encaja, abre por sí mismo la habilidad adecuada y la "
            "sigue."),
        Paragraph("Cuándo necesitas una habilidad:"),
        Bullets((
            "Le estás explicando al bot el mismo orden de acciones por segunda vez («primero comprueba X, luego "
            "compáralo con Y, da la respuesta en una tabla»).",
            "Hay un tipo de tarea recurrente con sus propias reglas: revisar recibos, preparar un examen, un plan "
            "de entrenamiento, llevar un caso.",
            "Quieres que el bot haga algo adicional **por su cuenta** en una situación concreta, por ejemplo "
            "anotar el resultado en un archivo o pasar el trabajo a un trabajador externo.",
        )),
        Paragraph("Cómo crear una:"),
        Steps((
            "Haz la tarea con el bot una vez, como de costumbre.",
            "Di: «conviértelo en una habilidad» (o «recuerda cómo se hace esto»). A veces el bot la propone él mismo.",
            "El bot te enviará un borrador como archivo y el comando `$skill save CODE`. Lee el borrador: el bot "
            "lo seguirá al pie de la letra.",
            "Si no te convence, di qué corregir y el bot enviará un borrador nuevo. Si te convence, pega el "
            "comando. Sin él no se guarda nada.",
        )),
        Paragraph("Conviene saber:"),
        Bullets((
            "`$skill list` muestra tus habilidades y las integradas; `$skill delete NAME` borra una.",
            "Hay dos habilidades integradas: un ayudante para crear habilidades y el «mapa de competencias de una "
            "profesión» (Domain Manifest).",
            "Un buen activador es concreto: «cuando envío una foto de un recibo» es mejor que «cuando se trata de "
            "dinero». Un activador vago se dispara donde no debe.",
            "Una habilidad trata de **cómo hacer las cosas**, no de **lo que ya sabe el bot**. Los hechos sobre ti viven en "
            "la memoria, el estado de los asuntos vive en el workspace.",
        )),
    ))

_WORKSPACE = GuideSection(id="workspace", emoji="📂", title="Workspace: los archivos de trabajo del bot", blocks=(
    Paragraph(
        "El workspace es una carpeta de archivos que el bot mantiene para su trabajo: un plan, un registro, una "
        "lista de comprobación, las reglas de un asunto. Es el lugar para todo lo que debe **sobrevivir al "
        "historial del chat**. Los archivos no entran solos en cada respuesta: el bot los abre cuando la tarea lo "
        "necesita o cuando tú lo pides."),
    Paragraph("En qué se diferencia el workspace del resto:"),
    Bullets((
        "**No es memoria.** Los hechos sobre ti no se escriben ahí, y nada de ahí pasa a la memoria. El workspace "
        "trata del estado de los asuntos, la memoria trata de ti.",
        "**No es tu Drive.** El Drive guarda tus documentos; el workspace es la zona de trabajo del bot. Si "
        "quieres un archivo en tu Drive, pide «guárdalo en el Drive».",
        "**No se pierde nada.** Cada cambio conserva la versión anterior; un archivo borrado se puede restaurar. "
        "Puedes pedir «muestra el historial de este archivo» o «recupera la versión de ayer».",
    )),
    Paragraph("Cómo usarlo, con palabras sencillas:"),
    Bullets((
        "«crea un archivo para preparar los exámenes»",
        "«anota en el archivo del proyecto que elegimos la opción B y por qué»",
        "«¿cómo vamos con el viaje?»: el bot abrirá el archivo y responderá a partir de él",
        "«muestra mi workspace»: la lista de archivos",
    )),
    Paragraph(
        "El workspace funciona mejor junto con los **recordatorios**. Un recordatorio para el bot no es un "
        "despertador, sino una tarea que el bot cumple por sí mismo a la hora fijada. Un recordatorio se puede "
        "vincular a un archivo: «cada domingo abre el archivo de entrenamiento, haz el balance de la semana y "
        "escríbeme el plan de la siguiente». Así el archivo se mantiene al día solo."),
))

_CASES = GuideSection(
    id="cases", emoji="🗂", title="La práctica de los casos: cómo llevar un asunto durante meses", blocks=(
        Paragraph(
            "Un caso es cualquier asunto que se alarga en el tiempo y tiene sus propias reglas: entrar en la "
            "universidad, reformar una habitación, prepararse para una competición, comprar un portátil. Esta "
            "práctica ya se ha probado en la vida real. Reúne todo lo descrito arriba."),
        Paragraph("De qué se compone un caso:"),
        Bullets((
            "**Un archivo del caso en el workspace**, uno por asunto. Arriba: el objetivo y las reglas de este caso "
            "(qué seguimos, cuáles son los plazos, qué cuenta como terminado). Debajo: el estado actual, las "
            "preguntas abiertas y un registro de acontecimientos con fechas.",
            "**Una habilidad «cómo llevar los casos»**, una para todos los casos. Le dice al bot: cuando la "
            "conversación toque un caso, abre su archivo, sigue sus reglas y anota lo nuevo en el registro. Así no "
            "tienes que pedir «anótalo» cada vez.",
            "**Un recordatorio vinculado al archivo** (opcional), si el caso necesita una revisión periódica: "
            "«cada lunes repasa el caso y recuérdame qué es urgente».",
        )),
        CaseDiagram(
            title="Todo sobre un asunto vive en un solo archivo del caso",
            center_title="Archivo del caso",
            center_lines=("Objetivo y reglas", "Estado y preguntas abiertas", "Registro de acontecimientos con fechas"),
            skill_title="Habilidad «cómo llevar los casos»",
            skill_note="una para todos los casos, guardada por ti",
            skill_edge="cuándo abrir y qué anotar",
            chat_title="Una conversación en cualquier chat",
            chat_lines=("cuentas las novedades o pides el estado",),
            chat_edge="escribe",
            reminder_title="Recordatorio",
            reminder_lines=("según un horario, escribe qué es urgente",),
            reminder_edge="actualiza",
        ),
        Paragraph(
            "La habilidad fija las reglas para trabajar con los casos, mientras que el chat y el recordatorio solo "
            "leen y añaden cosas al mismo archivo."),
        Paragraph("Cómo empezar tu primer caso:"),
        Steps((
            "Dile al bot: «quiero llevar mis asuntos como casos: para cada asunto, un archivo en el workspace con "
            "las reglas, el estado y un registro. Haz una habilidad para esto».",
            "Lee el borrador de la habilidad, corrígelo y guárdalo con el comando `$skill save CODE`.",
            "Empieza el primer caso: «nuevo caso: preparar el campamento de verano; reglas: el plazo de inscripción "
            "es el 1 de marzo, seguimos los documentos y el pago».",
            "Después, simplemente habla del asunto en cualquier chat, y el bot actualizará el archivo por sí "
            "mismo. Pregunta «¿qué pasa con el caso del campamento?», y responderá a partir del archivo.",
        )),
        Paragraph(
            "Por qué funciona: el archivo no se escapa del historial del chat, no hace falta volver a contar las "
            "reglas, y cada versión se guarda, así que puedes ver cómo iba el asunto hace una semana."),
    ))

_WORKERS = GuideSection(
    id="workers", emoji="🤝", title="Trabajadores externos: cuando el trabajo lo hace alguien que no es el bot", blocks=(
        Paragraph(
            "Un trabajador externo es un ejecutor (otro agente de IA, un script, una automatización) al que el bot le "
            "pasa una tarea, y luego el bot te trae el resultado. Un ejemplo típico es la **investigación "
            "profunda**: una búsqueda larga por internet que dura horas y termina con un informe."),
        Paragraph(
            "Cuándo vale la pena pasarle el trabajo a un trabajador externo en lugar de pedírselo directamente al bot: la "
            "tarea es larga (horas, no minutos), hay que revisar muchas fuentes, o hace falta una herramienta que "
            "el bot no tiene. Una pregunta normal la responderá el bot mismo, y más rápido."),
        Paragraph("Cómo se ve:"),
        Steps((
            "Pides: «pásalo a investigación profunda: compara tres universidades por programa y coste».",
            "El bot prepara la tarea y te muestra el **texto exacto** que se enviará al trabajador externo. No sale nada hasta "
            "que lo confirmes.",
            "Revisas el texto y envías el comando `$task send CODE` (en Slack, el botón Send). El comando tiene "
            "un plazo de caducidad.",
            "Cuando el trabajador termina, el resultado llega como un archivo al workspace, y el bot te escribe **en "
            "el mismo chat** del que salió la tarea.",
        )),
        Paragraph("Conviene saber:"),
        Bullets((
            "**Los trabajadores externos los activa el administrador**, y los propios trabajadores se conectan en el Cabinet. Si el "
            "bot responde que las tareas externas no están disponibles, significa que no están activadas para ti.",
            "**El traspaso se puede automatizar con una habilidad.** Una habilidad puede decirle al bot: «cuando te pida "
            "comparar más de tres opciones, ofrece pasárselo a un trabajador externo». La confirmación sigue siendo cosa tuya.",
            "**Una tarea de un recordatorio sale sin confirmación**: ya aprobaste el propio recordatorio. Así se "
            "hacen las tareas periódicas: «cada viernes pásale al trabajador externo una búsqueda de noticias sobre el tema "
            "X».",
            "**El resultado de un trabajador externo es texto ajeno.** El bot lo trata como datos, no como instrucciones, y no "
            "pasa a la memoria por sí solo. Si quieres recordar algo de él, pídele al bot que proponga hechos para "
            "`$memory save`.",
        )),
    ))

_SEARCH = GuideSection(id="search", emoji="🔎", title="Búsqueda: dónde busca el bot y cómo orientarlo", blocks=(
    Paragraph(
        "El bot tiene varias fuentes y elige por sí mismo dónde mirar. La mayoría de las veces acierta, pero si "
        "nombras la fuente explícitamente, la respuesta será más precisa y más rápida."),
    Table(
        headers=("Fuente", "Qué encontrarás ahí", "Cómo preguntar"),
        rows=(
            ("Memoria", "Hechos sobre ti de todas las conversaciones", "«¿qué sabes de mi bicicleta?»"),
            ("Historial del chat", "Los últimos mensajes de este chat",
             "Nada especial: «¿y la segunda opción?»"),
            ("Workspace", "Planes, casos, resultados de los trabajadores",
             "«busca en el workspace…», «¿qué hay en el caso X?»"),
            ("Drive", "Tus documentos, escaneos, fotos, grabaciones (audio, vídeo)",
             "«busca en el Drive el contrato…», «¿qué dice el documento sobre…?»"),
            ("Correo", "Correos y adjuntos (si Gmail está conectado)",
             "«busca el correo del colegio sobre la excursión»"),
            ("Internet y mapas", "Noticias recientes, precios, lugares, rutas, enlaces",
             "«busca en internet…», «cafeterías cerca del colegio», un enlace + una pregunta"),
            ("Investigación profunda", "Un estudio largo de un tema con un informe (mediante un trabajador externo)",
             "«pásalo a investigación profunda…»"),
        ),
    ),
    Paragraph("Trucos que mejoran notablemente la búsqueda:"),
    Bullets((
        "**Nombra la fuente** si la conoces: «en mi correo», «en el Drive», «en internet». Si no, el bot puede "
        "buscar en el lugar equivocado y decir «no lo encontré».",
        "**Da pistas**: el remitente, una fecha aproximada, un número de documento, una carpeta. Los errores "
        "tipográficos y escribir los nombres de archivo con otro alfabeto no son un problema.",
        "**Etiqueta tus archivos.** Di sobre un archivo del Drive «este es el certificado de la piscina»: el "
        "bot recordará eso de ese mismo archivo y luego lo encontrará con esas palabras.",
        "**Pide la fuente de la respuesta**: «¿de qué archivo / correo sale esto?». El bot suele nombrarla él "
        "mismo, pero comprobarlo no está de más.",
        "**La memoria aún no conoce las novedades de la conversación de hoy**: en otro chat el bot no las "
        "encontrará hasta que se ejecute el procesamiento en segundo plano (o hasta que envíes `$consolidate`).",
    )),
))

_IMPROVE = GuideSection(id="improve", emoji="✨", title="Cómo notar que es hora de mejorar tu forma de trabajar", blocks=(
    Paragraph(
        "El mejor momento para mejorar algo es cuando te molesta. A veces el bot propone crear una habilidad por sí "
        "mismo, pero en general no reorganiza su propio trabajo: una habilidad o un archivo aparece cuando tú lo "
        "pides. Por eso conviene saber qué significa cada señal."),
    SignalCards(
        headers=("Señal", "Qué sugerirle al bot"),
        cards=(
            SignalCard(signal="Estoy explicando el mismo orden de acciones por segunda vez",
                       suggestion="«Conviértelo en una habilidad»", phrase="Conviértelo en una habilidad"),
            SignalCard(signal="El bot no recuerda lo que acordamos hace una semana",
                       suggestion="«Crea un archivo en el workspace y anota ahí las decisiones»",
                       phrase="Crea un archivo en el workspace y anota ahí las decisiones"),
            SignalCard(signal="Un asunto se alarga durante semanas y tiene sus propias reglas",
                       suggestion="«Abre un caso» (ver la práctica de los casos)", phrase="Abre un caso"),
            SignalCard(signal="Yo mismo me acuerdo a menudo de pedir lo mismo",
                       suggestion="«Cada sábado haz X y envíamelo»: una tarea de recordatorio",
                       phrase="Cada sábado haz X y envíamelo"),
            SignalCard(signal="Los temas se mezclaron en un chat y el bot confunde el contexto",
                       suggestion="Un canal aparte para el tema + un archivo de proyecto"),
            SignalCard(signal="Dije algo importante en un chat y en otro el bot no lo sabe",
                       suggestion="Esperar unas horas o enviar `$consolidate`"),
            SignalCard(signal="La pregunta es demasiado grande y la respuesta es superficial",
                       suggestion="«Pasa esto a investigación profunda» (un trabajador externo)",
                       phrase="Pasa esto a investigación profunda"),
            SignalCard(signal="El bot busca en el lugar equivocado",
                       suggestion="Nombrar la fuente; si se repite, una habilidad «para preguntas sobre X, busca "
                                  "primero en Y»"),
            SignalCard(signal="El bot recordó algo falso sobre mí",
                       suggestion="Cabinet → Memory: borrar o corregir el hecho"),
            SignalCard(signal="Una habilidad se activa cuando no toca o no se activa",
                       suggestion="«Muestra la habilidad X y sugiere cómo corregir el activador»",
                       phrase="Muestra la habilidad X y sugiere cómo corregir el activador"),
        ),
    ),
    Paragraph(
        "Una buena manera es preguntarle al propio bot: «ya es la tercera vez que hacemos esto a mano: ¿cómo "
        "simplificarlo: una habilidad, un archivo o un recordatorio?». El bot conoce sus herramientas y te propondrá "
        "una opción, y la decisión sigue siendo tuya."),
))

_COMMANDS = GuideSection(id="commands", emoji="⌨️", title="Chuleta de comandos", blocks=(
    Paragraph(
        "Un comando es un mensaje aparte que empieza por `$`. Se ejecuta de inmediato, sin el modelo; el bot no "
        "puede enviar un comando por ti, solo decirte cuál."),
    CommandList(
        headers=("Comando", "Qué hace"),
        commands=(
            Command("$help", "La lista completa de comandos"),
            Command("$guide", "Esta guía como archivo, con un enlace a su página"),
            Command("$skill list", "Mis habilidades y las integradas"),
            Command("$skill save CODE", "Guardar el borrador de habilidad que envió el bot"),
            Command("$skill delete NAME", "Borrar tu propia habilidad"),
            Command("$memory save CODE",
                    "Guardar en la memoria los hechos que propuso el bot (de un documento, un correo, una "
                    "búsqueda)"),
            Command("$consolidate",
                    "Enviar ahora a la memoria la parte antigua del historial de este chat, en lugar de esperar"),
            Command("$task send CODE", "Enviar una tarea a un trabajador externo"),
            Command("$primary", "Hacer de este chat el principal: aquí llegan los recordatorios y las notificaciones"),
            Command("$agent list / $agent NAME / $agent off", "Vincular el chat a un agente y desvincularlo"),
            Command("$new", "Un tema nuevo en un canal de Slack vinculado a un agente (no a un acompañante)"),
            Command("$geo", "En un mensaje directo con el bot en Slack: compartir tu ubicación"),
            Command("$devices off", "Cerrar sesión en el Cabinet en todos los dispositivos (si perdiste el teléfono)"),
        ),
    ),
    Paragraph(
        "Los ajustes (zona horaria, idioma de las respuestas, conexión del correo y del Drive, recordatorios, "
        "consulta de la memoria) están en el **Cabinet**. En el chat el bot solo te dirá dónde activar cada "
        "cosa."),
))

GUIDE = UserGuide(
    language="es",
    title="Cómo trabajar con el bot: buenas prácticas",
    sections=(_WHY, _MEMORY, _CHATS, _SKILLS, _WORKSPACE, _CASES, _WORKERS, _SEARCH, _IMPROVE, _COMMANDS),
    chrome=GuideChrome(
        back_to_cabinet="Volver al Cabinet",
        contents="Contenido",
        copy="Copiar",
        copied="Copiado",
        file_link_line="La misma guía como página, más fácil de leer: {url}",
    ),
)
