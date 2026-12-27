"""The user guide in Spanish: the full text, never shortened (the model and its rules: `src/domain/user_guide.py`)."""
from src.domain.user_guide import (
    Bullets, CaseDiagram, Command, CommandList, GuideChrome, GuideGroup, GuideLink, GuideSection, GuideSubsection,
    ModeCell, ModeGrid, Paragraph, PlaceCard, PlaceCards, QuickAnswer, SignalCard, SignalCards, Steps, Table, UserGuide,
)

_WHY = GuideSection(id="why", emoji="🧭", title="Para qué sirve esta página", summary=(
    "El bot no empieza de cero cada vez: te recuerda y guarda tu trabajo en unos pocos sitios. Cuando sabes qué "
    "vive dónde, puedes hacer más que preguntar — puedes sugerir cómo organizar el trabajo. Si le explicas algo "
    "al bot por segunda vez, es la señal de que tu forma de trabajar se puede mejorar."), blocks=(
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

_CONNECT_SLACK_DM = GuideSubsection(id="slack-dm", title="Mensajes directos en Slack", blocks=(
    Paragraph(
        "Es tu conversación principal con el bot. Aquí no hay nada que añadir: los mensajes directos funcionan desde "
        "el primer momento."),
    Steps((
        "En Slack, busca el bot por su nombre: con el buscador o en la lista de aplicaciones de la barra lateral.",
        "Abre tus mensajes directos con él y escribe cualquier cosa.",
        "Si el bot responde (en inglés) que primero tienes que registrarte, abre el Cabinet, entra con Google y "
        "vincula tu cuenta de Slack: Cabinet → Ajustes → Conexiones, la fila «Telegram, Slack, teléfono». El Cabinet "
        "te pide tu ID de miembro de Slack: la respuesta del bot ya lo muestra.",
    )),
    Paragraph("Cómo funciona el historial de este chat: ver Los chats."),
))

_CONNECT_SLACK_CHANNELS = GuideSubsection(id="slack-channels", title="Canales de Slack", blocks=(
    Paragraph(
        "El bot solo oye un canal de Slack si es miembro de él, y eres tú quien lo hace entrar. Lo necesitas, por "
        "ejemplo, para el canal privado de un proyecto (ver Proyectos)."),
    Steps((
        "Abre el canal, o créalo: por ejemplo, un canal privado «garden-shed».",
        "Añade el bot de una de estas dos formas. O envías `/invite @BOTNAME` en el canal (BOTNAME es el nombre del "
        "bot en tu Slack), o abres los ajustes del canal (pulsa en su nombre), vas a la pestaña de integraciones "
        "(**Integrations** en un Slack en inglés), pulsas el botón para añadir aplicaciones (**Add apps**) y eliges "
        "el bot.",
        "Mira la cabecera del canal: el bot ya tiene que estar entre los miembros. Si la cabecera sigue mostrando "
        "**1** miembro, ese miembro eres tú, y el bot todavía no está.",
        "Escribe en el canal. El bot responde.",
    )),
    Paragraph(
        "**Una mención con @ no añade el bot.** Escribir `@BOTNAME` en un canal donde el bot no está no le llega: "
        "Slack no le pasa el mensaje, y el bot se queda callado. Primero añádelo, luego escribe."),
))

_CONNECT_SLASH = GuideSubsection(id="slash-commands", title="Comandos con barra en Slack", blocks=(
    Paragraph(
        "Los comandos como `/geo` funcionan desde cualquier chat de Slack, incluso desde un canal donde el bot no "
        "está. Pero la respuesta **siempre llega a tus mensajes directos con el bot**, no adonde escribiste el "
        "comando. Así ninguna respuesta pensada para ti queda a la vista de otras personas."),
    Paragraph(
        "Por eso, que `/geo` funcione no significa que el bot esté en ese canal: un mensaje normal allí puede quedarse "
        "sin respuesta."),
    Paragraph(
        "No todos los comandos tienen forma con barra: solo los que Slack sugiere cuando escribes `/`. Todos los demás "
        "escríbelos con `$` (la lista: `$help`)."),
))

_CONNECT_PRIMARY = GuideSubsection(id="primary", title="El chat principal", blocks=(
    Paragraph(
        "El chat principal es donde el bot escribe cuando no le has preguntado nada: recordatorios, resúmenes de la "
        "mañana, avisos. Hay un solo chat principal para las dos aplicaciones de mensajería."),
    Steps((
        "Abre el chat donde quieres recibir los avisos. Normalmente son tus mensajes directos con el bot en Slack, o "
        "tu chat con él en Telegram.",
        "Envía `$primary`.",
        "El bot confirma que los avisos llegan ahora aquí.",
    )),
    Paragraph(
        "Mientras no elijas un chat principal, el bot escribe donde le escribiste por última vez. Un canal vinculado "
        "a un agente o a un proyecto no puede ser el chat principal. Sin chat principal no se puede crear un "
        "proyecto."),
))

_CONNECT_TELEGRAM = GuideSubsection(id="telegram", title="Telegram", blocks=(
    Paragraph(
        "En Telegram el bot trabaja en tu **chat privado** con él. La memoria, los recordatorios, los archivos, los "
        "mensajes de voz y los comandos con `$` funcionan igual que en Slack."),
    Steps((
        "Busca el bot en Telegram por su nombre y abre el chat.",
        "Escribe cualquier mensaje.",
        "Si el bot responde (en inglés) que primero tienes que registrarte, su respuesta incluye tu ID de Telegram. "
        "Vincúlalo (Cabinet → Ajustes → Conexiones, la fila «Telegram, Slack, teléfono») y vuelve a escribir al bot.",
    )),
    Paragraph("Los chats de grupo no son compatibles: habla con el bot solo en tu chat privado."),
    Paragraph(
        "Los proyectos y los comandos con barra solo existen en Slack (ver Proyectos). En Telegram escribe los "
        "comandos con `$`, por ejemplo `$primary` o `$help`. En lugar de `$geo`, envía tu ubicación: el menú 📎, "
        "luego Ubicación."),
))

_CONNECT_PROBLEMS = GuideSubsection(id="problems", title="Si algo no va bien", blocks=(
    Table(
        headers=("Señal", "Qué hacer"),
        rows=(
            ("El bot no dice nada en un canal",
             "Mira los miembros del canal. Si el bot no está, añádelo: `/invite @BOTNAME`, o los ajustes del canal, "
             "la pestaña de integraciones, añadir aplicaciones"),
            ("Mencioné al bot y no dice nada",
             "Una mención no añade el bot a un canal. Primero añádelo"),
            ("La respuesta llegó a mis mensajes directos, no al canal",
             "Era un comando con barra (`/geo`): siempre responde en tus mensajes directos con el bot"),
            ("El bot respondió que primero tengo que registrarme",
             "Entra en el Cabinet y vincula esta cuenta: Cabinet → Ajustes → Conexiones"),
            ("Un recordatorio llegó a otro sitio", "Envía `$primary` en el chat donde quieres recibirlos"),
            ("`$project` no funciona en Telegram", "Los proyectos solo existen en Slack"),
        ),
    ),
))

_CONNECT = GuideSection(id="connect", emoji="🔌", title="Conectar el bot: Slack y Telegram", summary=(
    "El bot solo oye los chats de los que es miembro. Los mensajes directos con él funcionan desde el primer "
    "momento. A un canal de Slack lo añades tú: una mención con @ no lo añade. En Telegram, solo el chat privado."),
    blocks=(
    Paragraph(
        "**La regla principal.** El bot no lee todo Slack. Solo ve los chats a los que lo añadieron. Si el bot no está "
        "entre los miembros de un canal, se queda callado, escribas lo que escribas allí."),
), more=(
    Paragraph(
        "**Quién puede hablar con el bot.** Solo una persona cuyo correo está en la lista de acceso y que ha entrado "
        "una vez en el Cabinet con Google. Ahí mismo (Cabinet → Ajustes → Conexiones, la fila «Telegram, Slack, "
        "teléfono») se vinculan contigo tus cuentas de Slack y Telegram, y por ese vínculo te reconoce el bot. A "
        "cualquier otra persona, tanto en Slack como en Telegram, el bot solo le responde (en inglés) que primero tiene "
        "que registrarse, con un enlace al Cabinet y su propio ID de Slack o de Telegram, el que debe dar a quien la "
        "añade en el Cabinet. "
        "Una persona nueva consigue acceso así: el administrador añade su correo a la lista, y luego ella entra en el "
        "Cabinet y vincula su Slack o su Telegram."),
), parts=(
    _CONNECT_SLACK_DM,
    _CONNECT_SLACK_CHANNELS,
    _CONNECT_SLASH,
    _CONNECT_PRIMARY,
    _CONNECT_TELEGRAM,
    _CONNECT_PROBLEMS,
))

_MEMORY_QUESTIONS = GuideSubsection(id="questions", title="Cuando el bot pregunta si un hecho sigue siendo cierto", blocks=(
    Paragraph(
        "Los hechos envejecen: cambia un número de teléfono, se cancela un plan. Cuando el bot no sabe si un hecho "
        "antiguo sigue siendo cierto, te lo pregunta. Así la memoria sigue siendo cierta sin que tengas que "
        "revisarla tú."),
    Bullets((
        "El bot hace **una sola pregunta cada vez** y cita el hecho.",
        "Responde con un solo dígito, como respuesta a su pregunta: **1** sí, sigue siendo cierto; **2** ya no; **3** "
        "nunca lo fue; **4** no lo recuerdo. Tus propias palabras en una respuesta también sirven.",
        "En Slack puedes pulsar un botón bajo la pregunta en su lugar.",
        "Las preguntas pendientes también están en el Cabinet (Cabinet → Memoria): cada hecho completo, con sus "
        "botones.",
        "Una vez por semana el bot envía la lista de los hechos que apartó. Para recuperar uno, dile al bot en el "
        "chat que sigue siendo cierto.",
    )),
))

_MEMORY_ASSISTANTS = GuideSubsection(id="from-assistants", title="Memoria de tus otros asistentes de IA", blocks=(
    Paragraph(
        "Puede que también hables con otros asistentes de IA. Si los conectas al buzón de memoria del bot (un "
        "conector aparte, que añades tú), pueden enviarle al bot lo que aprendieron sobre ti, y no tienes que contar "
        "lo mismo dos veces. Nada de lo que envían se convierte en memoria por sí solo: tú confirmas cada elemento."),
    Steps((
        "Los asistentes envían lo que aprendieron. Una vez al día el bot lo ordena y se queda solo con lo que vale la "
        "pena recordar.",
        "Cada elemento te espera en Cabinet → Memoria → De tus asistentes. Corrige la redacción o las fechas si hace "
        "falta, y luego pulsa «Verdad» o «Falso».",
        "Más o menos una hora después de tu último «Verdad», los elementos confirmados pasan a la memoria como "
        "cualquier otro hecho.",
    )),
), more=(
    Bullets((
        "Un elemento que dejas sin responder durante 30 días caduca.",
        "Qué asistentes están conectados, cada cuánto ordena el bot lo que envían (cada día, cada 2 o 3 días, una "
        "vez por semana) y «Revocar», que corta a un asistente al instante: Cabinet → Ajustes → Conexiones → "
        "Memoria de los asistentes.",
    )),
))

_MEMORY_DATA = GuideSubsection(id="your-data", title="Una copia de tus datos", blocks=(
    Paragraph(
        "Tus datos son tuyos. Puedes descargar una copia cuando quieras y recuperar tus hechos desde esa copia."),
    Bullets((
        "En el Cabinet (Cabinet → Ajustes → Más → Datos y privacidad), el botón «Descargar mis datos» da un solo "
        "archivo ZIP: la memoria, las conversaciones, los recordatorios y el índice de tu correo y tu Drive. Si "
        "pusiste un PIN de la Memoria, el Cabinet te lo pide primero. También puedes cerrar el archivo con una "
        "contraseña propia.",
        "«Restaurar desde un archivo», en el mismo sitio, devuelve los hechos de la memoria desde un archivo que "
        "descargaste. Pregunta qué restaurar, y la memoria solo se restaura si la eliges. Añade los hechos que "
        "faltan, y los que ya están en la memoria se quedan como están.",
    )),
))

_CHATS_VOICE = GuideSubsection(id="voice", title="Mensajes de voz", blocks=(
    Paragraph(
        "Cuando escribir es incómodo, graba un mensaje de voz en Slack o Telegram. El bot lo convierte en texto y lo "
        "trata exactamente como si lo hubieras escrito: funciona con todo lo demás y entra en la memoria igual."),
    Bullets((
        "Dile al bot qué idiomas hablas en Cabinet → Ajustes → Perfil → Idiomas de los mensajes de voz. Puedes elegir "
        "varios, así que cambiar de idioma a mitad de frase no es problema.",
        "Si el bot no entiende una grabación, lo dice en vez de adivinar.",
        "Un archivo de audio que subes es otra cosa: sigue siendo un adjunto, y el bot lo lee como un archivo.",
    )),
))

_CHATS_LANGUAGE = GuideSubsection(id="language", title="En qué idioma responde el bot", blocks=(
    Paragraph("Lo deciden dos ajustes, ambos en Cabinet → Ajustes → Perfil."),
    Bullets((
        "**Idioma de la interfaz**: el idioma del propio Cabinet.",
        "**Idioma de respuesta**: el idioma de las respuestas del bot. «Como escribo» (por defecto): el bot responde "
        "en el idioma en que escribiste. «Siempre en …»: el bot responde siempre en el idioma de la interfaz, "
        "escribas en el idioma que escribas.",
    )),
))

_CHATS_GEO = GuideSubsection(id="geo", title="Compartir dónde estás", blocks=(
    Paragraph(
        "A veces la respuesta depende de dónde estás: la farmacia más cercana, si llegarás a tiempo. Puedes decirle "
        "al bot tu posición a propósito. La guarda en la conversación y puede tenerla en cuenta después («si sigues "
        "en el gimnasio»)."),
    Bullets((
        "**Slack**, en tus mensajes directos con el bot: envía `$geo`. El bot responde con un enlace de un solo uso "
        "que vale 10 minutos. Ábrelo en el móvil o el ordenador, y la página comparte tu posición. `$geo ¿sigue "
        "abierto el gimnasio Iron Temple?` hace la pregunta junto con el lugar.",
        "**Telegram**: envía una ubicación (el menú 📎, luego Ubicación). El bot anota el punto y la dirección más "
        "cercana, y responde si escribiste texto con ella.",
        "**Una llamada con Lelik** desde el navegador: pulsa el botón de ubicación de la página de la llamada.",
        "Tu ubicación de casa no cambia por nada de esto.",
        "**Desde la app del iPhone**: durante una llamada pulsa «Dónde estoy», o deja que la app envíe tu ubicación "
        "al empezar una llamada (ver La app del iPhone › Llamar a Lelik).",
    )),
))

_CHATS_CALLS = GuideSubsection(id="calls", title="Llamadas con Lelik", blocks=(
    Paragraph(
        "A veces hablar es más fácil que escribir. En una llamada hablas con Lelik, el compañero de voz del bot. Sabe "
        "lo que el bot sabe de ti, incluido vuestro chat reciente, y puedes interrumpirlo como a una persona."),
    Bullets((
        "**Por teléfono**: marca el número del bot desde tu teléfono vinculado (Cabinet → Ajustes → Conexiones, la "
        "fila «Telegram, Slack, teléfono»). El bot cuelga y te devuelve la llamada en unos segundos. La llamada de "
        "vuelta demuestra que eres tú, así que no hay PIN.",
        "**Desde el navegador**: el botón de llamada en la primera pantalla del Cabinet. Sin marcar ni llamada de "
        "vuelta, y el sonido es más claro. Cómo se abre la pantalla de la llamada se ajusta en Cabinet → Ajustes → "
        "Voz → Modos de llamada.",
        "**Cursos de idiomas**: una lección tiene dos partes, una en el chat y después una llamada con Lelik, de unos diez "
        "minutos, esa misma tarde o cuando te venga bien. Al colgar, envía la llamada al curso con un solo toque; la "
        "lección cuenta cuando el bot la ha leído. Un solo botón, «Tutor», sirve para todos los idiomas. Si tienes dos "
        "cursos o más, primero pregunta qué lección; toca la que quieras, luego otra vez, y la llamada empieza.",
        "**El texto de la llamada**: en el navegador y en la app del iPhone, el intérprete y el tutor muestran las palabras "
        "en la pantalla. «Ocultar el texto» las quita y «Mostrar el texto» las devuelve, con todo lo que se ha dicho "
        "mientras tanto. En una lección, así puedes entender primero de oído.",
        "Durante la llamada Lelik consulta él mismo tu memoria y datos rápidos en internet. Un encargo («recuérdame…», "
        "«mándame los enlaces») se lo pasa al bot y sigue hablando; el bot te da el resultado en el chat.",
        "Cuando cuelgas, llega al chat una nota breve si le contaste a Lelik algo que vale la pena recordar: sobre tu "
        "vida, una decisión o un plan, o una petición que quedó abierta. La nota también te espera en Cabinet → "
        "Memoria → De tus asistentes, y solo pasa a la memoria cuando pulsas «Verdad» en lo que tiene de cierto. Una "
        "llamada que fue solo una pregunta rápida, como el tiempo, no deja nota.",
        "**Desde la app del iPhone**: un toque, y la llamada sigue con la pantalla apagada (ver La app del iPhone › "
        "Llamar a Lelik).",
    )),
))

_WORKSPACE_REMINDERS = GuideSubsection(id="reminders", title="Recordatorios: qué pueden hacer", blocks=(
    Paragraph(
        "Un recordatorio es una tarea con una hora. Cuando llega la hora, el bot empieza una conversación nueva y "
        "hace lo que dice el recordatorio: busca, escribe, resume y te envía el resultado. No es solo un aviso."),
    Bullets((
        "**Cualquier horario.** Una vez, o una y otra vez: cada día, ciertos días de la semana, un día del mes, cada "
        "pocas horas. Varios días u horas caben en un solo recordatorio: «cada martes y viernes a las 8». El paso "
        "más corto es de 5 minutos.",
        "**Cuándo se detiene.** Un recordatorio repetido funciona hasta que se borra. También puedes escribirle el "
        "final: «cada 10 minutos revisa el vuelo hasta que salga».",
        "**Cada cambio se confirma.** Cada vez que se crea, cambia o borra un recordatorio, llega un mensaje al "
        "momento.",
        "**Todos los recordatorios en un sitio.** La pestaña Recordatorios del Cabinet los muestra todos, incluidos "
        "los del propio bot; ahí también puedes crearlos, cambiarlos y borrarlos.",
    )),
), more=(
    Paragraph(
        "**El bot también se pone recordatorios a sí mismo.** Por iniciativa propia puede crear, cambiar o borrar un "
        "recordatorio: para volver a algo que hablasteis, para revisar una tarea que encargó o para no perderse algo "
        "urgente. Es a propósito, no un error. Cada vez recibes el mismo mensaje que con tus propios recordatorios, "
        "así que puedes borrarlo o cambiarlo si no lo quieres."),
))

_WORKSPACE_MAKE = GuideSubsection(id="make", title="Lo que el bot puede hacer", blocks=(
    Paragraph(
        "Además de responder, el bot puede hacer cosas terminadas y enviarlas al chat. Di con tus palabras qué "
        "necesitas y para qué."),
    Bullets((
        "**Un documento de Word (DOCX)**: «escribe una carta de queja al casero por la calefacción rota, como archivo "
        "de Word».",
        "**Un PDF**: «haz una factura en PDF». Recibes el archivo y un enlace para verlo en el navegador.",
        "**Una página web**: «haz un resumen de una página de mis ahorros con gráficos». Llega como enlace, y "
        "cualquiera que tenga el enlace puede abrir la página.",
        "**Una imagen**: descríbela, o adjunta una foto y di qué cambiar. Antes el bot puede hacer un par de "
        "preguntas: el estilo, para qué es, el texto que debe aparecer.",
        "**Un vídeo corto**: descríbelo, o adjunta una foto o un vídeo y di qué hacer. Por defecto el clip dura 5 "
        "segundos con calidad estándar; pide si lo quieres más largo o más nítido. Un vídeo tarda unos minutos: el "
        "bot te dice que está en camino y lo envía aquí cuando está listo.",
    )),
), more=(
    Paragraph(
        "Los documentos también se hacen en segundo plano: el bot confirma la petición, y el archivo llega un poco "
        "después. Un archivo del chat puede ser el material: «haz un PDF con este archivo»."),
))

_SEARCH_MAIL = GuideSubsection(id="mail", title="Tu correo", blocks=(
    Paragraph(
        "Cuando Gmail está conectado (Cabinet → Ajustes → Conexiones → Gmail), el bot indexa tu buzón, y puedes "
        "trabajar con tu correo en la conversación. Hay tres niveles, que se encadenan en la misma conversación:"),
    Steps((
        "**Encontrar**: «busca los correos del colegio sobre la excursión». Por tema, remitente, fecha o contenido.",
        "**Leer el correo entero**: «enséñame el texto completo de ese correo».",
        "**Leer un adjunto**: «lee el PDF adjunto a esa factura», escaneos incluidos.",
    )),
    Paragraph(
        "Después el bot puede enviar el adjunto aquí como archivo: «mándame el PDF de esa factura»."),
))

_SEARCH_ATTACHMENTS = GuideSubsection(id="attachments", title="Los archivos que envías al chat", blocks=(
    Paragraph(
        "Envía archivos al bot directamente en el chat: documentos, PDF, hojas de cálculo, imágenes. Los guarda, así "
        "que no tienes que volver a enviar un archivo:"),
    Bullets((
        "lee un archivo en cualquier turno posterior: «¿cuál era el total de la tabla que te mandé ayer?»;",
        "usa un archivo como material para un documento nuevo: «haz un PDF con este archivo»;",
        "borra un archivo que ya no necesitas;",
        "envía de vuelta al chat cualquier archivo: uno que enviaste, un documento que hizo, un archivo de tu Drive "
        "o un adjunto de un correo.",
    )),
    Paragraph(
        "Los archivos del chat se guardan 30 días. Para guardar uno para siempre, pide: «guarda este archivo en mi "
        "Drive». El bot lee todo lo que se puede convertir en texto (DOCX, PDF, CSV, TXT, XLSX y similares) y mira "
        "las imágenes."),
))

_SEARCH_DRIVE = GuideSubsection(id="drive", title="Tu Drive", blocks=(
    Paragraph(
        "El Drive es donde tus archivos se guardan para siempre, a diferencia de los archivos del chat. Conecta "
        "Google Drive u OneDrive en el Cabinet, en la pestaña Unidades; puedes conectar varios. Después trabajas con "
        "tus archivos en la conversación:"),
    Bullets((
        "**Encontrar**: «busca el contrato de alquiler», «las fotos del viaje del agosto pasado», «todas mis hojas "
        "de cálculo». Por nombre (las erratas no importan), tipo, fecha, carpeta y lugar donde se hizo una foto.",
        "**Responder con el contenido**: «¿cuál es el plazo de preaviso de mi contrato de alquiler?». El bot lee "
        "también escaneos y tiques fotografiados, y dice de qué archivo sale la respuesta.",
        "**Grabaciones**: con la transcripción activada, el bot encuentra audio y vídeo por lo que se dijo y abre la "
        "transcripción; la grabación misma llega como enlace.",
        "**Guardar y ordenar**: «recuerda este archivo» (va a la carpeta Inbox del Drive, o a la carpeta que "
        "nombres), «apunta esto como nota», «¿qué hay en Meetings?», renombrar, mover, crear carpetas.",
        "**Borrar**: un archivo o una carpeta entera va a la papelera del Drive, y el bot escribe en el chat qué "
        "borró.",
        "**Archivos borrados**: pídele al bot que «busque en los archivos borrados». Las transcripciones de las "
        "grabaciones borradas y lo que dijiste sobre archivos borrados se guardan.",
    )),
), more=(
    Paragraph("Conviene saber:"),
    Bullets((
        "Google Docs, Sheets y Slides se leen y se buscan, pero no se editan.",
        "El bot escribe solo en la carpeta que permitiste; todo lo demás queda de solo lectura.",
        "Con varios Drives, ponle nombre a cada uno. El bot busca en todos, salvo en uno marcado para buscarse solo "
        "cuando lo nombras: entonces di «en mi Drive del trabajo».",
        "Dile al bot qué es un Drive entero: «mi Drive del trabajo son los archivos de Acme». Guarda esa nota y la "
        "usa para distinguir tus Drives.",
        "Todos los ajustes de un Drive (su nombre, las carpetas, la indexación, la transcripción, la desconexión) "
        "están en el Cabinet. En el chat el bot solo te dice dónde.",
    )),
))

_SEARCH_FILE_NOTES = GuideSubsection(id="file-notes", title="Lo que le dices al bot sobre un archivo", blocks=(
    Paragraph(
        "El nombre de un archivo a menudo dice poco. Dile al bot qué es un archivo o una carpeta: «esta es la factura "
        "de la reparación del baño», «es una factura, no un tique». El bot guarda tus palabras con ese archivo, y la "
        "búsqueda luego encuentra el archivo por ellas. No se guardan ni en el propio Drive ni en la memoria."),
    Bullets((
        "Ves exactamente qué se guardó. Puedes ampliarlo («añade el importe del IVA»), deshacer el último cambio "
        "(«deshaz eso») o quitarlo («olvida lo que dije de él»). Para borrar para siempre la nota de un archivo, con "
        "su historial, el bot envía un comando de confirmación, `$drive-notes erase CODE`: envíalo de vuelta.",
        "Lo que dijiste sobre un archivo que luego borraste también se guarda: pídele al bot que «busque en los "
        "archivos borrados» para encontrarlo.",
        "Para borrar todo lo que le dijiste al bot sobre **todos** tus archivos, presentes y borrados, con su "
        "historial, envía `$drive-notes erase-all`. El bot responde con un comando de confirmación: envíalo de "
        "vuelta, y se borra para siempre.",
    )),
))

_MEMORY = GuideSection(id="memory", emoji="🧠", title="Cómo funciona la memoria: dónde se guarda cada cosa", summary=(
    "El bot tiene dos tipos de memoria. **El historial del chat** es corto, y cada chat tiene el suyo. **La "
    "memoria a largo plazo** (los hechos sobre ti) es común a todos los chats, pero se llena solo a partir de "
    "tus propias palabras y solo al cabo de unas horas. Un hecho equivocado se corrige en el Cabinet."), blocks=(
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
), more=(
    Paragraph("Tres cosas que conviene saber sobre la memoria a largo plazo:"),
    Bullets((
        "**Las palabras del bot nunca se convierten en hechos.** La memoria se construye solo con lo que escribiste "
        "(o dijiste por voz). Si el bot encontró algo en un documento o en un correo y vale la pena recordarlo, "
        "pídeselo: te propondrá una lista, y la guardas tú con el comando `$memory save CODE`.",
        "**La memoria no se llena enseguida.** Los mensajes pasan a la memoria cuando el historial del chat se "
        "desborda, y se procesan en segundo plano: horas, no segundos. Si quieres que otro chat o Lelik, el "
        "compañero de voz, se entere antes de lo que dijiste, envía `$consolidate`.",
        "**Un error en la memoria se corrige en el Cabinet** (la pestaña Memoria): borra el hecho, o pulsa Editar y "
        "envíale al bot el texto generado.",
    )),
), parts=(
    _MEMORY_QUESTIONS,
    _MEMORY_ASSISTANTS,
    _MEMORY_DATA,
))

_CHATS = GuideSection(id="chats", emoji="💬", title="Los chats: cómo funciona el historial", summary=(
    "Cada chat ve solo sus propios mensajes, y un hilo (thread) de Slack no es un tema aparte. El bot guarda tus "
    "palabras tal como las escribiste, y sus propias respuestas antiguas solo como un resumen. Lo que debe vivir "
    "meses va a un archivo de trabajo."), blocks=(
    Paragraph(
        "Un chat mantiene el contexto de la conversación durante los próximos días; lo que debe vivir meses va a "
        "un archivo del workspace."),
    Paragraph("Cómo funciona de verdad el historial:"),
    Bullets((
        "**Cada chat tiene su propio historial.** Un canal o un mensaje directo en Slack, un chat en Telegram: "
        "cada uno tiene su propio hilo. En un chat de proyecto, el bot no ve de qué hablaste en el chat de al lado.",
        "**Los hilos (threads) de Slack no son un contexto aparte.** Para el bot, una respuesta en un hilo es "
        "simplemente el siguiente mensaje de la conversación común del canal. Si quieres un tema aparte, crea un "
        "canal aparte, no un hilo.",
        "**Tus palabras se guardan tal como las escribiste, las respuestas del bot se comprimen.** El bot ve "
        "completas sus últimas dos respuestas, y las más antiguas como un breve resumen. Ya no recuerda palabra "
        "por palabra los detalles de una respuesta larga de hace una semana.",
        "**La ventana se desliza.** Cuando un chat reúne unas decenas de mensajes, los más antiguos pasan a la "
        "memoria a largo plazo y desaparecen del historial del chat. En la memoria quedan hechos sobre ti, no el "
        "desarrollo de la discusión del proyecto.",
        "**Un chat abandonado se reinicia.** El historial de un chat en el que nadie ha escrito en 90 días empieza "
        "de nuevo con el siguiente mensaje.",
        "**La memoria a largo plazo es común.** Los hechos sobre ti que el bot extrajo en cualquier chat quedan "
        "disponibles en todos los chats y en las llamadas unas horas después.",
    )),
), more=(
    Paragraph(
        "Un caso especial es el **chat vinculado a un agente** (`$agent NAME`): todos los mensajes van "
        "directamente a un solo especialista, por ejemplo un investigador. Lo que escribes en un chat así **no "
        "pasa a tu memoria a largo plazo**. La lista de agentes es `$agent list`; para desvincular el chat, envía "
        "`$agent off`."),
), parts=(
    _CHATS_VOICE,
    _CHATS_LANGUAGE,
    _CHATS_GEO,
    _CHATS_CALLS,
))

_IPHONE_INSTALL = GuideSubsection(id="install", title="Prepararla por primera vez", blocks=(
    Paragraph(
        "Esto se hace una sola vez. Hacen falta una invitación, una cuenta de Google y un iPhone con iOS 26 o posterior."),
    Steps((
        "Pide dos cosas al administrador: una invitación a la app y que tu correo de Google esté en la lista de acceso. Si "
        "ya usas el bot, tu correo está en la lista.",
        "Instala la app gratuita **TestFlight** desde el App Store. Nuestra app se instala a través de ella.",
        "Abre la invitación en tu iPhone, toca **Accept** y luego **Install**.",
        "Abre la app nueva, **Alek**, y toca «Iniciar sesión con Google». Elige la cuenta que está en la lista de acceso.",
        "Cuando el iPhone lo pida, permite Face ID y el micrófono. Face ID confirma que eres tú antes de una llamada. Sin "
        "el micrófono no funcionan ni las llamadas ni las notas.",
        "Espera a ver la pantalla de inicio con Lelik. Ya están listas las llamadas y las notas de voz.",
    )),
    Paragraph(
        "**Abre la app una vez antes de tu primera nota de voz**, con internet. Es entonces cuando el teléfono recibe lo "
        "que necesita para cerrar tus notas de modo que solo el bot pueda abrirlas. Hasta entonces la grabación se "
        "rechaza."),
    Paragraph(
        "**La ubicación se pide más tarde**, la primera vez que una llamada la necesita. Permítela si quieres que Lelik "
        "sepa dónde estás. Todo lo demás funciona sin ella."),
))

_IPHONE_CALLS = GuideSubsection(id="calls", title="Llamar a Lelik", blocks=(
    Paragraph(
        "La app es la forma más rápida de llamar. No hay que marcar ningún número, y la llamada sigue con la pantalla "
        "apagada y el teléfono en el bolsillo."),
    Bullets((
        "**Lelik**: tócalo en la pantalla de inicio. La llamada empieza enseguida.",
        "**Intérprete** y **Tutor**: dos toques, para que un roce accidental no llame. Tras el primero, la fila "
        "dice «Toca otra vez para llamar». Tócala otra vez antes de tres segundos.",
        "**Tutor, si tienes dos cursos de idiomas o más**: el primer toque abre la página «¿Qué lección?» con tus cursos. "
        "Toca el que quieras y tócalo otra vez antes de tres segundos. La llamada va a ese curso.",
        "**Desde el icono de la app**: mantén el dedo sobre el icono y elige «Llamar a Lelik», «Intérprete» o "
        "«Tutor de idiomas». La app se abre y llama; no hace falta un segundo toque. Si tienes dos cursos de idiomas o "
        "más, «Tutor de idiomas» abre primero la página «¿Qué lección?».",
        "**Con la voz**: pídeselo a Siri (ver Frases para Siri).",
        "**Decirle a Lelik dónde estás**: pulsa «Dónde estoy» durante la llamada. En una llamada con el intérprete o el "
        "tutor, pulsa primero el botón de tres puntos.",
        "**Escuchar sin leer**: las llamadas con el intérprete y el tutor muestran las palabras en la pantalla. «Ocultar el "
        "texto», justo debajo, las quita; «Mostrar el texto» las devuelve, con todo lo que se ha dicho mientras tanto.",
    )),
    Paragraph("Si no has confirmado con Face ID en los últimos minutos, la app te lo pide antes de la llamada."),
), more=(
    Paragraph("Dos ajustes para estas llamadas están en Cabinet → Ajustes → Voz:"),
    Bullets((
        "**Enviar mi ubicación a Lelik al empezar una llamada en la app**: así Lelik sabe dónde estás desde la primera "
        "palabra. Funciona en las llamadas con Lelik y con el intérprete, no con el tutor. Está desactivado hasta que lo "
        "actives, y la app debe tener permiso para usar tu ubicación.",
        "**Idiomas del intérprete**: tu idioma y aquel al que traducir cuando la app no sabe dónde estás. Cuando lo sabe, "
        "el idioma de ese país va primero.",
    )),
))

_IPHONE_NOTES = GuideSubsection(id="notes", title="Notas de voz", blocks=(
    Paragraph(
        "Una idea suele llegar cuando tienes las manos ocupadas: paseando, en la cocina. Dila en voz alta, y el bot la "
        "guarda palabra por palabra y vuelve a ella contigo más tarde. Mientras hablas no tienes que decidir nada."),
    Bullets((
        "**En la app**: la fila «Nota de voz» en la pantalla de inicio. El primer toque la prepara y la fila dice «Toca "
        "otra vez para grabar»; el segundo, antes de tres segundos, empieza a grabar. Lelik crece desde su "
        "icono y escribe en un portapapeles. Es solo una animación, no tus palabras: el texto "
        "aparece más tarde en Cabinet → Bandeja.",
        "**Sin abrir la app**: el botón Action, un botón en Control Center o en el Lock Screen (ver El botón Action), o "
        "Siri (ver Frases para Siri). Estos empiezan a grabar enseguida, incluso con el teléfono bloqueado.",
    )),
    Paragraph("Cómo va una grabación:"),
    Steps((
        "Espera el sonido de inicio y habla. Un tic corto cada 10 segundos significa que el teléfono sigue grabando.",
        "Cuando termines, simplemente deja de hablar: tras unos 10 segundos de silencio la grabación termina sola. Para "
        "acabar antes, pulsa «Detener la grabación» en la app, «Detener» en el Lock Screen, o el mismo botón Action otra vez.",
        "El sonido final significa que la nota está guardada. El teléfono la envía solo.",
    )),
    Paragraph(
        "**Adónde va la nota.** Cuando el teléfono la ha enviado, su texto aparece en Cabinet → Bandeja. Una vez al día, "
        "por la mañana si no lo cambias, el bot repasa contigo las notas nuevas en el chat principal. Para cada una "
        "propone qué hacer: un recordatorio, algo para un proyecto, un hecho que recordar, o nada. No hace nada hasta que "
        "respondas."),
), more=(
    Paragraph("Conviene saber:"),
    Bullets((
        "Una nota dura como mucho 5 minutos. Después la grabación termina sola y la nota se guarda.",
        "Si no dices nada en los primeros 10 segundos, no se guarda nada y oyes otro sonido.",
        "Una llamada entrante termina la grabación. Lo que dijiste antes se guarda. Durante una llamada no puedes grabar "
        "una nota.",
        "**Sin internet** también puedes abrir la app y grabar. Las notas esperan en el teléfono y salen solas más tarde. "
        "Pueden esperar hasta 100 notas, o unas 35 si cada una dura 5 minutos. Las llamadas necesitan internet: en lugar "
        "del intérprete y del tutor ves «Sin conexión. Reintentar». Las filas vuelven solas con la conexión; la app puede "
        "pedir Face ID.",
        "Una nota no se puede escuchar en el teléfono: está cerrada de modo que solo el bot puede abrirla.",
        "¿No quieres esperar a la mañana? Envía `$inbox` en el chat principal, o pulsa «Procesar ahora» en Cabinet → "
        "Bandeja.",
        "Cuándo repasa el bot las notas se ajusta en Cabinet → Ajustes, en la fila «Notas de voz» del grupo «Bandeja».",
        "Si pusiste un PIN a la memoria, el Cabinet lo pide antes de mostrar la Bandeja.",
    )),
))

_IPHONE_ACTION_BUTTON = GuideSubsection(id="action-button", title="El botón Action", blocks=(
    Paragraph(
        "El botón Action es el botón pequeño del lateral del iPhone, encima de los botones de volumen. Dáselo a las notas "
        "de voz y podrás grabar sin desbloquear el teléfono ni mirarlo. No todos los iPhone tienen este botón; si el tuyo "
        "no lo tiene, usa Control Center o el Lock Screen, más abajo."),
    Steps((
        "Abre en el iPhone **Settings** → **Action Button**.",
        "Desliza hacia un lado hasta **Controls**.",
        "Toca el botón debajo de la imagen y busca **Capture**, de la app Alek (en un iPhone en español se llama "
        "«Grabar»).",
        "Pruébalo: mantén pulsado el botón Action. Oyes el sonido de inicio. Habla, y mantenlo pulsado otra vez para "
        "parar.",
    )),
    Paragraph("El mismo botón **Capture** también se puede poner aquí:"),
    Bullets((
        "**Control Center**: desliza hacia abajo desde la esquina superior derecha, toca **+** arriba a la izquierda, "
        "luego **Add a Control**, y elige **Capture**.",
        "**Lock Screen**: mantén el dedo sobre la pantalla bloqueada, toca **Customize** y luego **Lock Screen**. Quita la "
        "linterna o la cámara con el signo menos, toca el signo más, elige **Capture** y luego **Done**.",
    )),
))

_IPHONE_SIRI = GuideSubsection(id="siri", title="Frases para Siri", blocks=(
    Paragraph(
        "Con Siri no necesitas las manos para nada. Llama a Siri como siempre y di una frase: primero el comienzo, luego "
        "cualquiera de los finales. Por ejemplo: «Pídele a Alek que lo apunte»."),
    Paragraph(
        "Las frases funcionan en el idioma que tiene Siri: en el iPhone, **Settings** → **Siri** → **Language**. No hay "
        "frases en ucraniano."),
    Paragraph("Para grabar una nota de voz (funciona también con el teléfono bloqueado):"),
    Table(
        headers=("Idioma de Siri", "Comienzo", "Cualquiera de los finales"),
        rows=(
            ("Inglés", "Ask Alek",
             "to write this down; to write it down; to take this down; to jot this down; to note this down; to capture; "
             "to capture this; to remember; to remember this"),
            ("Ruso", "Попроси Алека", "записать; записать это; запомнить; запомнить это"),
            ("Francés", "Demande à Alek", "de noter ça; de retenir ça; d'écrire ça; de prendre note"),
            ("Español", "Pídele a Alek", "que lo apunte; que lo anote; que lo recuerde; que tome nota"),
        ),
    ),
    Paragraph("Para llamar a Lelik (la app se abre y Face ID confirma que eres tú):"),
    Table(
        headers=("Idioma de Siri", "Comienzo", "Cualquiera de los finales"),
        rows=(
            ("Inglés", "Ask Alek",
             "to pick up; to hop on; to chat; for a chat; for a quick chat; to talk; to talk to me; for a catch-up"),
            ("Ruso", "Попроси Алека", "поговорить; поболтать; выйти на связь"),
            ("Francés", "Demande à Alek", "de discuter; de parler; de faire un point; de papoter"),
            ("Español", "Pídele a Alek", "que hablemos; que charlemos; una charla; ponernos al día"),
        ),
    ),
    Paragraph(
        "Para una nota, di solo la frase, espera el sonido de inicio y entonces di tu idea. El intérprete y el tutor no "
        "tienen frases propias: inícialos desde la app o su icono."),
))

_IPHONE_PROBLEMS = GuideSubsection(id="problems", title="Si algo no va bien", blocks=(
    Table(
        headers=("Señal", "Qué hacer"),
        rows=(
            ("Tras actualizar a iOS 27.3, Siri dice que la app no tiene esos comandos, o **Capture** ha desaparecido del "
             "botón Action", "La nueva Siri no ve los comandos de la app. Vuelve a la Siri clásica: los pasos están más "
             "abajo"),
            ("Siri ofrece la app Notes, o pregunta qué app usar",
             "Di «Ask Alek to write it down» si Siri está en inglés, «Pídele a Alek que lo apunte» si está en español"),
            ("«No se pudo iniciar sesión, inténtalo de nuevo»", "Comprueba que elegiste la cuenta de Google que está en la "
             "lista de acceso. Si es así, comprueba internet y luego pregunta al administrador"),
            ("«Micrófono bloqueado»",
             "En el iPhone, **Settings** → **Privacy & Security** → **Microphone**: activa Alek"),
        ),
    ),
    Paragraph("Cómo volver a la Siri clásica. Esto hace que vuelvan los comandos:"),
    Steps((
        "Abre en el iPhone **Settings** → **Siri**.",
        "Toca **Turn Off Siri** y confirma.",
        "Toca **Turn On Siri** y luego **Use Siri Classic**.",
        "Prueba una frase. Si el botón Action se quedó vacío, elige **Capture** para él otra vez.",
    )),
    Paragraph("Cuando no se puede grabar una nota, el teléfono muestra el motivo. Con el teléfono bloqueado se ve solo "
              "unos segundos:"),
    Table(
        headers=("Lo que dice el teléfono", "Qué hacer"),
        rows=(
            ("«No grabado: abre la app una vez para configurar las notas»",
             "Abre Alek con internet, inicia sesión y espera a ver la pantalla de inicio. Luego graba otra vez"),
            ("«No grabado: desbloquea el teléfono una vez tras reiniciar»",
             "Desbloquea el teléfono una vez. Después ya puedes grabar de nuevo con el teléfono bloqueado"),
            ("«No grabado: el micrófono está bloqueado»",
             "En el iPhone, **Settings** → **Privacy & Security** → **Microphone**: activa Alek"),
            ("«No grabado: hay una llamada en curso»", "Termina la llamada y graba. Cuenta cualquier llamada, no solo una "
             "con Lelik"),
            ("«No grabado: hay demasiadas notas esperando para enviarse»",
             "Conéctate a internet, abre Alek y deja que salgan las notas. Si la pantalla de inicio dice «Notas no "
             "enviadas», mira más abajo: esas notas también ocupan sitio"),
        ),
    ),
    Paragraph("Una línea arriba en la pantalla de inicio de la app aparece solo cuando alguna nota aún no ha salido:"),
    Table(
        headers=("La línea en la app", "Qué hacer"),
        rows=(
            ("«Notas en espera: 3», a veces con «sin conexión»",
             "No se ha perdido nada. Las notas salen solas cuando hay internet. Abrir la app ayuda"),
            ("«Notas en espera: falta iniciar sesión»",
             "Abre la app y confirma con Face ID; si lo pide, inicia sesión con Google. Después las notas salen solas. Si la "
             "línea sigue ahí, pregunta al administrador"),
            ("«Notas no enviadas: 1»",
             "El bot no pudo aceptar estas notas, y el teléfono no volverá a intentarlo. Toca la línea y luego «Enviar "
             "informe»: envía un registro técnico de lo que pasó, sin tus palabras. «Eliminar» borra todas esas notas para "
             "siempre"),
        ),
    ),
))

_IPHONE = GuideSection(id="iphone", emoji="📱", title="La app del iPhone: llamadas y notas de voz", summary=(
    "La app **Alek** hace dos cosas: llama a Lelik con un toque y graba tu idea para el bot, incluso con el teléfono "
    "bloqueado. Prepárala una vez y ábrela antes de tu primera nota. Si Siri o el botón Action deja de funcionar, ver Si "
    "algo no va bien."), blocks=(
    Paragraph(
        "La app es para los momentos en que escribir es incómodo. Son dos, y tiene una herramienta para cada uno:"),
    Bullets((
        "**Quieres hablar.** Llama a Lelik con un toque y habla como en una llamada normal.",
        "**Llegó una idea y no quieres perderla.** Grábala en unos segundos, sin desbloquear el teléfono. El bot vuelve a "
        "ella más tarde.",
    )),
), parts=(
    _IPHONE_INSTALL,
    _IPHONE_CALLS,
    _IPHONE_NOTES,
    _IPHONE_ACTION_BUTTON,
    _IPHONE_SIRI,
    _IPHONE_PROBLEMS,
))

_PROJECTS_RULE = (
    Paragraph(
        "**Hay una sola forma de cambiar algo en un proyecto: decirlo con palabras en el canal del proyecto.** El "
        "bot enviará una propuesta con un botón. Mientras no lo pulses, nada cambia. Los comandos `$project` en sí "
        "solo sirven para pocas cosas: crear, vincular, desvincular, mirar, y también añadir un módulo, guardar un "
        "borrador y fijar el modo."),
)

_PROJECTS_MANAGER = GuideSubsection(id="manager", title="Cómo funciona un proyecto: el bot es su jefe de proyecto", blocks=(
    Paragraph(
        "En un proyecto el bot no solo responde: es el jefe del proyecto y lleva el trabajo según los ajustes del "
        "proyecto. Tú eres su cliente: dices lo que quieres y decides. También eres quien hace el trabajo: la mayoría "
        "de los pasos son tuyos."),
    Bullets((
        "Entiende lo que quieres y divide el trabajo en pasos.",
        "Planifica, sigue cómo van las cosas y te recuerda lo pendiente. Para lo que queda abierto, se pone "
        "recordatorios a sí mismo.",
        "Tiene su propio criterio: señala los riesgos cuando los ve y propone cambios en el plan, con su motivo.",
        "No se limita a darte la razón ni a pasarte lo que trae un especialista o un trabajador externo: lo sopesa "
        "frente al objetivo y te dice qué significa para el proyecto.",
    )),
), more=(
    Paragraph(
        "**Qué decide él y qué te pregunta.** Su propio trabajo lo decide él: las búsquedas, sus notas y registros, a "
        "qué especialista o trabajador externo pedir algo. Lo que cambia lo que obtienes o lo que tienes que hacer "
        "(el resultado, las fechas, tu tiempo o tu dinero) te llega como su propuesta, con el motivo. Todo lo que se "
        "hace en tu nombre, como enviar un correo, reservar o presentar un trámite, espera tu «sí», y lo mismo borrar "
        "o cancelar cualquier cosa tuya."),
    Paragraph(
        "**Con qué lo lleva.** Los ajustes del proyecto: el tipo (la forma del trabajo), el modo (cómo se lleva el "
        "trabajo ahora), los módulos (los registros extra que lleva) y el modelo; los tres primeros se explican más "
        "abajo. Y tus propias palabras para este proyecto: el brief (para qué es el proyecto y cuándo está terminado) "
        "y tus reglas."),
    Paragraph(
        "**Por defecto** el bot lleva el trabajo como está hecho para ese tipo y ese modo. Además tiene pautas "
        "integradas para las situaciones habituales de un proyecto: llega trabajo nuevo, una pregunta sobre cómo "
        "vamos, vuelve un resultado de un especialista o un trabajador externo, el primer mensaje después de un "
        "resumen."),
    Paragraph("**Puedes ajustar cómo lo lleva**, con palabras en el canal del proyecto:"),
    Bullets((
        "tus reglas para este proyecto: «añade una regla: pregunta primero por el presupuesto». Donde tus reglas se "
        "apartan del comportamiento habitual del bot, ganan las reglas;",
        "el brief: «apunta esto en el brief»;",
        "el modo: «pasemos esto a shaping»;",
        "el modelo: «propón un modelo más fuerte y dime cuánto cuesta».",
    )),
    Paragraph(
        "Para cada cosa llega un borrador o una propuesta con un botón, y nada cambia hasta que lo pulsas."),
    Paragraph(
        "**Tus habilidades también funcionan aquí.** En un proyecto responde el mismo bot, con tus habilidades, sus "
        "herramientas y sus especialistas. Cuando una habilidad y el proyecto tiran en direcciones distintas, va "
        "primero el proyecto: tus reglas para él y después la forma en que el bot lleva los proyectos. Una habilidad "
        "o un hecho que añades en otro chat llega al proyecto después de su siguiente resumen (ver Para qué sirve un "
        "proyecto)."),
    Paragraph(
        "Qué hace desde la primera conversación: ver Qué decirle al bot › Qué hace el bot como responsable del "
        "proyecto."),
))

_PROJECTS_WHY = GuideSubsection(id="why", title="Para qué sirve un proyecto", blocks=(
    Paragraph(
        "Un chat normal es una memoria corta. El bot ve las últimas decenas de mensajes, recuerda sus respuestas "
        "antiguas solo como un resumen, y lo que ha salido de la ventana se convierte en hechos breves sobre ti. Para "
        "«qué tiempo hará mañana» basta. Para un trabajo de semanas, no: los planes, las decisiones, las "
        "explicaciones y los materiales se pierden por el camino."),
    Paragraph(
        "Un proyecto es un canal de Slack aparte para un trabajo largo. Por ejemplo: montar un cobertizo en el "
        "jardín, prepararse para un examen, llevar un huerto comunitario con los vecinos. En este canal:"),
    Bullets((
        "**no se recorta nada** mientras trabajáis: el bot ve toda la conversación y todo lo que ha hecho;",
        "**después de una pausa, el bot hace el resumen él solo** y lo escribe en los archivos del proyecto. La "
        "conversación siguiente empieza donde lo dejasteis;",
        "**el bot lleva el trabajo**, no solo responde: sabe él solo qué viene después y propone pasos concretos;",
        "**nada pasa a la memoria común sobre ti.** Todo lo que se dice en el canal se queda en el proyecto.",
    )),
), more=(
    Paragraph(
        "Cuándo no hace falta un proyecto: una pregunta suelta, una tarea corta de una tarde, una charla. Para eso "
        "basta un chat normal."),
    Paragraph(
        "**Lo que no hace el canal de un proyecto.** Allí el bot no busca en tu memoria personal con cada mensaje y no "
        "ve tu lista de recordatorios: las dos cosas pertenecen al chat principal, y en un proyecto solo costarían "
        "dinero y apartarían la conversación del trabajo. Lo que el chat principal aprende sobre ti (un hecho nuevo, "
        "un deseo permanente, una habilidad nueva, dónde estás) llega al proyecto después de su siguiente resumen; "
        "hasta entonces el proyecto trabaja con lo que sabía cuando empezó su conversación. Lo mismo pasa con lo que "
        "borras de tu memoria: sale del proyecto en su siguiente resumen."),
))

_PROJECTS_STORAGE = GuideSubsection(id="storage", title="Dónde se guarda cada cosa y cuánto dura", blocks=(
    Table(
        headers=("Dónde", "Qué hay", "Cuánto dura", "Quién escribe"),
        rows=(
            ("El canal del proyecto en Slack", "Toda la conversación actual",
             "Hasta el resumen siguiente, luego pasa al archivo", "Tú, el bot y las personas que invitaste"),
            ("«Dónde estamos» (el archivo `state.md`)",
             "El brief, el foco actual, las decisiones, las preguntas abiertas, el siguiente paso, las etapas o las "
             "revisiones",
             "Mientras vive el proyecto; se actualiza en cada resumen",
             "Solo el resumen (ni el bot por su cuenta ni tú escribís ahí a mano)"),
            ("El registro (`log.md`)", "Qué se decidió, qué se midió, qué se cambió, con fechas y motivos",
             "Para siempre", "Solo el resumen"),
            ("Las notas (`notes/` en un objetivo, `topics/` en un área)",
             "Lo que ya se ha entendido de cada tema, con la fecha y la fuente",
             "Para siempre; lo antiguo no se borra, al lado se escribe una corrección", "El bot, sobre la marcha"),
            ("Los materiales (`materials/`, `files/`, la lista `materials.md`)",
             "Textos, archivos, enlaces al drive y a páginas, con una nota de «para qué es»", "Para siempre",
             "El bot, cuando le pides guardar"),
            ("Tus reglas (`rules.md`) y el brief", "Cómo quieres llevar este proyecto; qué cuenta como «terminado»",
             "Hasta que los cambies", "Solo tú, con el botón «Guardar»"),
            ("El archivo de conversaciones (`archive/`)", "Cada conversación pasada palabra por palabra, por meses",
             "Para siempre", "El resumen"),
            ("Dónde está un subproyecto (`subprojects/s1.md`, `s2.md`…)",
             "Una parte del proyecto: su brief, su foco, su siguiente paso",
             "Mientras vive el proyecto; se actualiza en cada resumen", "Solo el resumen"),
            ("Los subproyectos cerrados (`subprojects/closed.md`)",
             "Cada parte cerrada, con lo que se hizo, lo que salió de ella y cómo terminó", "Para siempre",
             "Solo el resumen"),
        ),
    ),
    Paragraph(
        "Todo esto está en los archivos de trabajo del bot, en la carpeta `projects/NAME/`. El bot también puede "
        "abrir estos archivos desde el chat principal, si se lo pides: «abre el proyecto garden-shed, ¿cómo va el "
        "siguiente paso?». El canal de un proyecto trabaja solo con sus propios archivos; todo lo demás que necesite, "
        "se lo pasas tú (mira «Pasar algo a un proyecto desde otro chat»)."),
), more=(
    Paragraph(
        "Para añadir algo a un proyecto desde otro chat, mejor pásaselo: el proyecto lo retoma en su propio canal "
        "(ver Pasar algo a un proyecto desde otro chat)."),
    Paragraph(
        "**El resumen** (dentro del sistema se llama fold) es cuando el bot vuelve a leer toda la conversación y "
        "actualiza los archivos del proyecto. La conversación en sí pasa entera al archivo, y en el canal el "
        "trabajo sigue, corto y en contexto. Esto pasa solo:"),
    Bullets((
        "cuando no escribes en el canal durante unas dos horas;",
        "cuando envías `$new` en el canal del proyecto;",
        "cuando el canal se desvincula del proyecto;",
        "cuando la conversación se vuelve demasiado larga.",
    )),
    Paragraph(
        "Si todo ha ido bien, el bot no escribe nada. Solo te avisa de lo que no se ha arreglado solo."),
))

_PROJECTS_TYPES = GuideSubsection(id="types", title="Tipos de proyecto", blocks=(
    Paragraph("El tipo se elige por la forma del trabajo, no por el tema."),
    Table(
        headers=("Tipo", "Para qué", "Qué lleva el bot ahí", "Ejemplo"),
        rows=(
            ("**Objetivo** (`goal`)", "Un trabajo hacia un resultado, que tiene un final",
             "El criterio de «terminado», las etapas con plazos, el ritmo, los riesgos, lo que esperamos de otros, "
             "las ideas aparcadas, las lecciones",
             "Un cobertizo en el jardín: seco, en pie y que cierre con llave para junio"),
            ("**Área** (`area`)", "Lo que mantienes sin final, o un tema que quieres entender",
             "El estándar (qué significa «en orden»), las revisiones periódicas con su frecuencia, las notas por "
             "tema, las ideas, los objetivos que han salido de ella",
             "El huerto comunitario con Kim y Jordan: el plan de la temporada, el bancal norte, las rosas en marzo"),
            ("**Curso de idioma** (`learning`)", "Un idioma que quieres aprender a hablar",
             "Lo que ya sabes decir, tus palabras y sus repasos, el plan de las lecciones; el bot guía y enseña. Cada "
             "lección tiene una parte en el chat y una llamada con Lelik",
             "Pedir un café y preguntar el camino en el próximo viaje"),
        ),
    ),
    Paragraph(
        "Si dentro de un área aparece un trabajo con final (por ejemplo, «rehacer el bancal norte para la "
        "primavera»), el bot propondrá convertirlo en un objetivo aparte, o en un subproyecto del área cuando ese "
        "trabajo necesita los archivos y el historial del área (ver Subproyectos)."),
))

_PROJECTS_MODES = GuideSubsection(id="modes", title="Modos: cómo se lleva el trabajo ahora", blocks=(
    Paragraph(
        "Un objetivo o un área tiene además un modo: cómo se lleva su trabajo justo ahora. El bot lleva el trabajo "
        "como pide el modo. En un modo planifica etapas y fechas y sigue los pasos; en otro, primero te ayuda a "
        "aclarar qué quieres y todavía no planifica fechas. Por eso un modo que el trabajo ya ha superado lo lleva "
        "por mal camino."),
    ModeGrid(
        title="Los cuatro modos de un objetivo",
        rows=("El resultado está claro", "El resultado aún no está claro"),
        columns=("El camino está claro", "El camino aún no está claro"),
        cells=(
            ModeCell(mode="goal-dispatcher", title="Fechas y pasos",
                     text="El bot planifica etapas y fechas y sigue los pasos."),
            ModeCell(mode="goal-engineer", title="Encontrar el camino",
                     text="El resultado se puede comprobar; el camino hasta él aún no se ha encontrado."),
            ModeCell(mode="goal-shaping", title="Aclarar qué quieres",
                     text="El bot todavía no planifica fechas: expone las opciones."),
            ModeCell(mode="goal-mapping", title="Explorar ambos",
                     text="Todavía no está claro ni el resultado ni el camino hasta él."),
        ),
        note=(
            "Un área tiene dos modos propios: `area-standard`, cuando mantienes un estándar con revisiones "
            "periódicas, y `area-topic`, cuando sigues un tema sin estándar que mantener."),
    ),
), more=(
    Table(
        headers=("Modo", "Cuándo encaja"),
        rows=(
            ("`goal-dispatcher`", "El resultado se puede comprobar, y el camino hasta él está claro"),
            ("`goal-engineer`", "El resultado se puede comprobar, pero el camino hasta él aún no se ha encontrado"),
            ("`goal-shaping`", "Cómo trabajar está claro, pero el resultado todavía hay que darle forma: aún no "
                               "puedes decir cómo será «terminado»"),
            ("`goal-mapping`", "Todavía no está claro nada: ni el resultado ni el camino hasta él"),
            ("`area-standard`", "Mantienes un estándar, con revisiones periódicas"),
            ("`area-topic`", "Sigues un tema, sin estándar que mantener"),
        ),
    ),
    Paragraph(
        "Por ejemplo: el cobertizo, con el permiso en la mano y un cobertizo seco que cierre con llave para junio, es "
        "`goal-dispatcher`. El huerto comunitario, en orden toda la temporada con revisiones periódicas, es "
        "`area-standard`. Un huerto en casa sobre unos 40 m² de césped, donde siguen abiertas tres opciones (bancales "
        "elevados, franjas a lo largo de la valla sur, o dos bancales y una jardinera de fresas), es `goal-shaping`: "
        "ahí el bot no planifica fechas, expone las opciones y lo que supondría cada una."),
    Paragraph(
        "**Cómo se elige el modo.** Cuando creas un proyecto hablando, el bot propone el modo junto con lo demás, con "
        "su «por qué». Con un comando escribes el modo en lugar del tipo: `$project garden-shed goal-dispatcher` (el "
        "nombre del modo empieza por su tipo). Cuando aún no puedes decir cómo será el resultado terminado, el bot "
        "empieza un objetivo en `goal-shaping`; cuando no está claro si en un área mantienes un estándar, la empieza "
        "en `area-topic`."),
    Paragraph(
        "**Cómo cambia el modo.** Cuando el trabajo muestra que el modo ya no encaja, el bot propone otro, con el "
        "motivo y un botón «Fijar modo». También puedes pedirlo con palabras («pasemos esto a shaping») o enviar "
        "`$project mode MODE` en el canal del proyecto. Tu pulsación o tu comando es la confirmación. No cambia nada "
        "más: los archivos, el canal y la conversación se quedan como están."),
    Paragraph(
        "Un proyecto creado antes de que existieran los modos muestra «ninguno todavía» en `$project` hasta que fijes "
        "uno. Cada cambio se guarda: el proyecto recuerda por qué modos ha pasado, y el resumen siguiente escribe en "
        "el registro una línea sobre cada cambio."),
))

_PROJECTS_MODULES = GuideSubsection(id="modules", title="Módulos: lo que se puede añadir a cualquier tipo", blocks=(
    Paragraph("Un módulo es un tipo más de fichas que el proyecto guarda de una conversación a otra."),
    Table(
        headers=("Módulo", "Para qué", "Cuándo pedirlo"),
        rows=(
            ("**Catálogo** (`catalogue`)",
             "Una línea por cada cosa con nombre de un mismo tipo: personas, lugares, fuentes, términos. Cada ficha "
             "tiene su propio número, otros nombres y los campos que elegiste",
             "Las mismas personas o cosas salen una y otra vez, y el bot se lía con quién es quién"),
            ("**Aprendizaje** (`learning`)",
             "Lo que hay que recordar (el bot organiza él solo los repasos y pone las fechas) y los errores que "
             "quieres dejar de cometer",
             "En el trabajo hay material que aprender de memoria, o se repiten los mismos errores"),
        ),
    ),
), more=(
    Paragraph(
        "Cada proyecto nuevo ya tiene un catálogo de materiales: qué es, dónde está, para qué sirve. Así no tendrás "
        "que traer el mismo archivo dos veces."),
    Paragraph(
        "El bot notará él solo cuándo el trabajo necesita un módulo y lo propondrá una vez. Si no contestas, eso "
        "también es una respuesta, y no volverá a proponerlo."),
))

_PROJECTS_SUBPROJECTS = GuideSubsection(id="subprojects", title="Subproyectos: una parte del trabajo llevada a su manera", blocks=(
    Paragraph(
        "A veces aparece dentro de un proyecto un trabajo de otro tipo. Necesita el canal, los archivos, las reglas y "
        "el historial del proyecto, pero hay que llevarlo de otra manera. Por ejemplo, dentro del objetivo "
        "garden-shed: un depósito de agua de lluvia junto al cobertizo, de hasta 300 L y desmontable. Ese trozo es un "
        "subproyecto: una parte del proyecto con su propio tipo, modo, brief y estado. Todas las partes se llevan en "
        "el canal del propio proyecto, en la misma conversación."),
), more=(
    Bullets((
        "**El bot propone, tu pulsación decide.** Cuando llega un trabajo de otro tipo, el bot lo hace, dice que es "
        "una tarea de otro tipo y propone un subproyecto con un botón «Abrir subproyecto». También puedes pedirlo tú: "
        "«haz del depósito de agua de lluvia un subproyecto». Si dices que no, el bot lo recuerda y no vuelve a "
        "proponerlo.",
        "El bot también puede proponer reestructurar las partes (abrirlas, cerrarlas o reagruparlas, mover elementos "
        "entre ellas; el botón «Reestructurar») y cerrar una parte con un balance corto: qué se hizo, qué salió de "
        "ello y cómo terminó (el botón «Cerrar subproyecto»).",
        "El archivo de una parte nueva, y los elementos que se mueven a ella, aparecen en el siguiente resumen del "
        "proyecto; hasta entonces se quedan donde estaban.",
        "Hay como mucho cinco partes abiertas a la vez, y una parte no tiene partes propias.",
        "`$project` enumera las partes abiertas con sus identificadores: S1, S2 y así sucesivamente. `$project "
        "subprojects` enumera todas las partes, las cerradas con su balance, y lo que espera al siguiente resumen. "
        "`$project mode S1 MODE` pasa la parte S1 a otro modo.",
        "Cerrar el proyecto cierra también sus partes abiertas, cada una con su propio balance.",
    )),
))

_PROJECTS_BEFORE = GuideSubsection(id="before", title="Antes del primer proyecto: una sola vez", blocks=(
    Steps((
        "Elige el chat principal, adonde llegarán los recordatorios, los resúmenes de la mañana y las alertas. "
        "Normalmente son tus mensajes directos con el bot. Envía allí `$primary`. Sin eso el proyecto no se crea: "
        "en el canal del proyecto pueden entrar otras personas, y tus avisos personales no deben llegar allí.",
        "Los proyectos solo viven en Slack. En Telegram no los hay.",
    )),
))

_PROJECTS_BY_TALKING = GuideSubsection(id="by-talking", title="Hablando (lo más fácil)", blocks=(
    Steps((
        "Crea en Slack un canal **privado** nuevo para este trabajo. No uno público, no uno compartido con otra "
        "organización y no una conversación de grupo.",
        "Invita allí al bot (ver Conectar el bot › Canales de Slack).",
        "Escribe con tus palabras de qué trabajo se trata: «para junio quiero montar en el jardín un cobertizo seco "
        "que cierre con llave; el permiso ya lo tengo».",
        "El bot enviará la propuesta entera: un nombre corto, el tipo y su modo, los módulos, el brief y el modelo "
        "con su precio. Cada punto vendrá con un «por qué».",
        "Si algo no está bien, dilo: «llámalo garden-shed», «no hacen falta módulos», «coge un modelo más barato». "
        "El bot enviará una propuesta nueva.",
        "Pulsa «Crear el proyecto aquí». Desde ese momento el canal es el espacio de trabajo del proyecto.",
    )),
    Paragraph(
        "También puedes hacerlo en el chat principal: «quiero empezar un proyecto sobre el cobertizo». Entonces el "
        "bot propondrá «Crear sin canal». El canal lo crearás tú más tarde y dirás en él: «este canal es para el "
        "proyecto del cobertizo»."),
))

_PROJECTS_BY_COMMAND = GuideSubsection(id="by-command", title="Con un comando (si sabes lo que quieres)", blocks=(
    Paragraph("En un canal privado nuevo al que está invitado el bot:"),
    Bullets((
        "`$project garden-shed goal-dispatcher`: un objetivo cuyo resultado y camino están claros los dos;",
        "`$project community-garden area-standard`: un área que se mantiene según un estándar;",
        "`$project community-garden area-standard catalogue:kind=people,fields=role,contact`: un área así con un "
        "catálogo de personas desde el principio.",
    )),
), more=(
    Paragraph(
        "La palabra después del nombre es el modo, y el modo nombra el tipo: `goal-…` o `area-…` (ver Modos). Un "
        "`goal` o un `area` a secas no bastan: el bot responde con la lista de modos."),
    Paragraph(
        "El nombre del proyecto se escribe con letras latinas minúsculas, dígitos y guiones, hasta 64 caracteres. "
        "Es el nombre de la carpeta, y no cambia nunca. En cambio, el título con tus palabras («Cobertizo del "
        "jardín») y los otros nombres se pueden cambiar en cualquier momento: «llama a este proyecto “Cobertizo de "
        "herramientas”»."),
    Paragraph("Un proyecto tiene además una descripción de una frase que lo distingue en la lista de tus proyectos; "
              "para cambiarla, dile al bot: «describe este proyecto como “un cobertizo de jardín seco, en pie y con "
              "cerradura para junio”»."),
    Paragraph(
        "Si en el canal ya había mensajes antes del proyecto, irán a tu memoria normal, como desde cualquier chat. "
        "Todo lo que escribas después de vincularlo se queda en el proyecto."),
))

_PROJECTS_LEAD = GuideSubsection(id="lead", title="Qué hace el bot como responsable del proyecto", blocks=(
    Paragraph("Tú vienes con una intención, no con un plan. El plan es cosa del bot."),
), more=(
    Paragraph(
        "**La primera conversación.** El bot propondrá él solo cómo organizar el trabajo y preguntará solo lo que "
        "únicamente sabes tú. Normalmente, por este orden:"),
    Bullets((
        "el resultado en una frase, y lo que no entra en él;",
        "un criterio de «terminado» que se pueda comprobar (un área tiene en su lugar un estándar: qué significa «en "
        "orden»);",
        "dónde estás ahora: la medición de partida;",
        "cuánto tiempo, dinero y gente tienes;",
        "las etapas con plazos (un área tiene revisiones periódicas), el ciclo semanal y el día de la revisión "
        "semanal;",
        "los dos o tres obstáculos más probables y qué hacer con cada uno;",
        "el primer paso concreto y cuándo lo darás.",
    )),
    Paragraph(
        "El bot hace una pregunta cada vez y propone él mismo opciones, y tú corriges. Si quieres ir directamente al "
        "trabajo, dilo: el bot te seguirá y terminará la configuración por el camino."),
    Paragraph(
        "**Primero el marco.** El resultado, el criterio de «terminado» y quién tiene la última palabra se fijan "
        "antes que todo lo demás, y el bot los pone en un borrador del brief. Las etapas, las fechas y el día de la "
        "revisión llegan solo después de que aceptes ese marco, guardando el brief o con un simple «sí». En "
        "`goal-shaping` y `goal-mapping` el resultado aún no está claro, así que el bot no planifica ninguna fecha: "
        "expone opciones para que reacciones, y cuando el resultado queda claro, propone el modo que ahora encaja."),
    Paragraph("**Después, cada vez.**"),
    Bullets((
        "Empieza donde lo dejasteis, no con un resumen.",
        "Mantiene el trabajo dentro del objetivo de la semana.",
        "Si el ritmo no llega al plazo, lo dice con antelación y da tres salidas: recortar el alcance, mover el "
        "plazo o añadir tiempo. Eliges tú.",
        "Apunta quién se ha encargado de qué y cuándo comprobarlo.",
        "Termina cada parte del trabajo con un siguiente paso acordado.",
        "Una vez por semana hace una revisión. En cada etapa propone un repaso corto: qué ayudó, qué estorbó, qué "
        "cambiar.",
    )),
    Paragraph(
        "**Las decisiones se apuntan solo con tu palabra.** Cuando algo se decide, el bot lo dirá en una frase para "
        "que puedas responder «sí». Una propuesta suya a la que no respondiste sigue siendo una propuesta."),
    Paragraph(
        "**Lo que queda abierto lo carga el bot.** Cuando algo no se puede terminar ahora, el bot se pone un "
        "recordatorio en el proyecto, para que el asunto vuelva en su fecha en lugar de esperar a que tú preguntes."),
    Paragraph(
        "**Recuerda por qué preguntó.** Cuando el bot te pregunta algo y espera, o empieza un trabajo cuyo resultado "
        "llega más tarde (la tarea de un ayudante, una investigación larga), se escribe una nota corta: quién tiene "
        "que responder, qué preguntó y qué pensaba hacer con la respuesta. Así tu «sí» días después sigue encontrando "
        "su pregunta, incluso después de un resumen. El resumen contrasta esas notas con la conversación y cierra las "
        "que ya tienen respuesta o ya no hacen falta."),
    Paragraph(
        "**Una pregunta ajena en el canal del proyecto** («¿qué tiempo hace en Porto?») el bot la atiende sin más y "
        "no la apunta en el proyecto."),
    Paragraph(
        "**Un recordatorio desde el canal del proyecto** sobre este trabajo salta en el canal del proyecto y continúa "
        "su conversación. Por ejemplo: «cada domingo a las 10 haz conmigo la revisión del proyecto». Los demás "
        "recordatorios llegan al chat principal."),
))

_PROJECTS_FROM_OTHER_CHATS = GuideSubsection(id="from-other-chats", title="Pasar algo a un proyecto desde otro chat", blocks=(
    Paragraph(
        "Algo para un proyecto suele ocurrírsete en otro sitio: en el chat principal, en una llamada. Pásaselo al "
        "proyecto. Espera en la bandeja de entrada del proyecto, una lista corta de lo que se le ha pasado, y el "
        "proyecto lo retoma la próxima vez que escribas en su canal. Así se entera la propia conversación del "
        "proyecto, y el resumen lo apunta."),
    Steps((
        "En el chat principal, o en una llamada con el bot, di: «pasa esto al proyecto garden-shed: Peter puede poner "
        "la cerradura el 6 de febrero». Nombra el proyecto con cualquiera de sus nombres; si las palabras no encajan "
        "exactamente con ningún proyecto, el bot pregunta a cuál te refieres.",
        "El bot confirma en una línea que el elemento está esperando. En el proyecto todavía no cambia nada, y en su "
        "canal no se publica nada.",
        "`$project` en el canal del proyecto muestra cuántos elementos nuevos esperan.",
        "Con tu siguiente mensaje en el canal del proyecto, el bot dice brevemente qué ha llegado y se ocupa de ello. "
        "Si se han acumulado muchos, toma unos pocos cada vez, y el resto llega con tu siguiente mensaje.",
    )),
), more=(
    Paragraph("Lo que conviene saber:"),
    Bullets((
        "funciona desde el chat principal (también Telegram, si es tu chat principal), desde una llamada y desde el "
        "canal de otro proyecto, donde nombras el proyecto exactamente;",
        "tus propias palabras pasan como tu petición: el proyecto la cumple y dice qué se hizo. Lo que el bot añade "
        "por su cuenta, o pasa por iniciativa propia porque el trabajo del proyecto lo necesita, pasa como su "
        "sugerencia, y el proyecto te pregunta antes de actuar;",
        "un archivo de trabajo del bot pasa como una copia guardada en la carpeta del proyecto; un archivo del drive "
        "o del chat pasa por su enlace, y si para entonces el enlace ha caducado, el bot dice que el archivo ya no "
        "está disponible;",
        "¿has cambiado de idea antes de llegar al proyecto? Di en el mismo chat: «al final no pases eso al proyecto "
        "garden-shed»;",
        "un proyecto sin canal guarda los elementos hasta que vuelva a tener uno. Un proyecto cerrado no recibe nada, "
        "y cerrar un proyecto borra lo que estaba esperando;",
        "el bot del chat principal y de las llamadas ve la lista de tus proyectos abiertos con su descripción de una "
        "frase, así que sabe a qué proyecto te refieres.",
    )),
))

_PROJECTS_BRIEF = GuideSubsection(id="brief", title="El brief y las reglas: el botón «Guardar»", blocks=(
    Paragraph(
        "El **brief** (en un área se llama «Estándar») es aquello con lo que el bot contrasta cada conversación "
        "siguiente: el resultado, el criterio de «terminado», el punto de partida, los recursos. Las **reglas** "
        "(`rules.md`) son tus propias líneas para este proyecto: «responde breve», «los precios siempre con el "
        "envío». Donde las reglas se apartan del comportamiento habitual del bot, ganan las reglas."),
    Paragraph("El bot nunca las escribe él solo, solo envía un borrador:"),
    Steps((
        "Di: «corrige el brief: el plazo es finales de junio» o «añade una regla: pregunta primero por el "
        "presupuesto». El bot también puede proponer un borrador por su cuenta cuando en la conversación se ha "
        "decidido algo así. El resumen a veces también propone un borrador.",
        "Al canal llegan: un archivo con el texto nuevo completo, una línea de «por qué» y el comando "
        "`$project save CODE` con el botón «Guardar».",
        "Lee el archivo. El bot lo seguirá palabra por palabra.",
        "Pulsa «Guardar» o pega el comando. El texto nuevo vale desde tu siguiente mensaje.",
    )),
), more=(
    Paragraph("Lo que conviene saber:"),
    Bullets((
        "un borrador dura una semana;",
        "si el texto cambió después de hacerse el borrador, el guardado se rechazará. Pide un borrador nuevo;",
        "el brief llega hasta 4000 caracteres, las reglas hasta 8000;",
        "todos en el canal ven el borrador, pero solo tú puedes guardarlo.",
    )),
))

_PROJECTS_MODEL = GuideSubsection(id="model", title="El modelo y cuánto cuesta", blocks=(
    Paragraph(
        "Un proyecto tiene un solo modelo durante toda su vida. Si se crea hablando, el bot lo nombra en la "
        "propuesta junto con su precio. Si se crea con un comando, toma el ajuste que tiene tu bot principal en ese "
        "momento. A diferencia de un chat normal, un proyecto no salta entre modelos según lo difícil que sea la "
        "pregunta. Por eso las respuestas son previsibles, y el precio depende de tu elección."),
), more=(
    Paragraph(
        "Para cambiar el modelo, di en el canal «propón un modelo más fuerte» o «vamos con uno más barato». En la "
        "propuesta habrá:"),
    Bullets((
        "**el nivel de coste**: bajo, medio, alto o muy alto;",
        "cuántas veces es más caro o más barato que tu ajuste habitual;",
        "qué ganas y qué pierdes;",
        "**un recargo único**: el primer mensaje con el modelo nuevo vuelve a leer toda la conversación desde el "
        "principio, así que cuesta más de lo normal.",
    )),
    Paragraph(
        "Hay dos botones. «Cambiar» cambia desde el siguiente mensaje. «Cambiar y empezar de nuevo» aparece cuando "
        "la conversación es larga: el bot primero hace el resumen en los archivos y luego cambia. Así el modelo nuevo "
        "lee archivos cortos, no toda la conversación. En la primera respuesta después del cambio, el bot dirá con "
        "qué modelo trabaja ahora."),
    Paragraph(
        "Sobre el precio en general: cada respuesta del bot vuelve a leer toda la conversación actual del proyecto. "
        "Cuanto más larga es la conversación, más cuesta cada respuesta. `$new` hace el resumen y vuelve a dejar "
        "corta la conversación."),
))

_PROJECTS_STATUS = GuideSubsection(id="status", title="El estado: dónde estamos", blocks=(
    Bullets((
        "`$project` en el canal del proyecto muestra qué proyecto es, su tipo y sus módulos, dónde están los "
        "archivos y con qué modelo trabaja.",
        "Debajo, `$project` muestra el modo (o «ninguno todavía»), los subproyectos abiertos con sus identificadores, "
        "lo que ha gastado el proyecto (en los últimos 7 días y desde que empezó la cuenta, repartido entre sus "
        "respuestas, mantener su conversación lista entre mensajes, y los resúmenes) y, si los hay, cuántos elementos "
        "pasados desde otros chats esperan. También puedes preguntarle al bot con palabras cuánto cuesta un proyecto, "
        "en su canal o en el chat principal.",
        "`$project list` **en el chat principal**: todos tus proyectos con sus canales, los cerrados aparte (con la "
        "fecha y el desenlace), y además los tipos y módulos disponibles. En otros chats este comando no responde, "
        "porque muestra los nombres de todos tus proyectos, y otras personas podrían leerlos.",
        "Sobre el contenido, pregunta con palabras en el canal del proyecto: «¿dónde lo dejamos?», «¿qué sigue?», "
        "«¿qué tienes previsto para el proyecto?», «¿qué es urgente esta semana?».",
    )),
))

_PROJECTS_COMMANDS = GuideSubsection(id="commands", title="Todos los comandos", blocks=(
    Paragraph(
        "Un comando es un mensaje aparte que empieza por `$`. Solo tú puedes enviarlo; el bot solo puede decirte "
        "cuál."),
    Table(
        headers=("Comando", "Dónde", "Qué hace"),
        rows=(
            ("`$primary`", "En el chat principal",
             "Hace de este chat el principal: allí llegan los recordatorios y los avisos. Hace falta antes del primer "
             "proyecto"),
            ("`$project NAME MODE`", "En un canal privado nuevo",
             "Crea un proyecto y hace del canal su espacio de trabajo. MODE nombra el tipo y cómo se lleva el "
             "trabajo: `goal-dispatcher`, `goal-engineer`, `goal-shaping`, `goal-mapping`, `area-standard` o "
             "`area-topic`"),
            ("`$project NAME MODE MODULE …`", "En el mismo sitio", "Lo mismo, con módulos desde el principio"),
            ("`$project NAME`", "En cualquier canal adecuado",
             "Vincula al canal un proyecto que ya tienes. Si estaba en otro canal, lo trae aquí; la conversación "
             "continúa"),
            ("`$project add MODULE`", "En el canal del proyecto",
             "Añade un módulo: `learning` o `catalogue:kind=people,fields=role,contact`"),
            ("`$project mode MODE`", "En el canal del proyecto",
             "Desde ahora lleva el proyecto en otro modo de su tipo; no cambia nada más"),
            ("`$project mode S1 MODE`", "En el canal del proyecto", "Lo mismo para el subproyecto S1"),
            ("`$project subprojects`", "En el canal del proyecto",
             "Todos los subproyectos, los cerrados con su balance, y lo que espera al siguiente resumen"),
            ("`$project`", "En cualquier sitio de Slack",
             "Qué proyecto hay en este canal, con qué modelo, dónde están los archivos; en el canal del proyecto, "
             "también su modo, sus subproyectos abiertos, su gasto y los elementos que esperan de otros chats"),
            ("`$project list`", "Solo en el chat principal", "Todos los proyectos, los tipos y los módulos"),
            ("`$project off`", "En el canal del proyecto",
             "El canal vuelve a ser un chat normal. El proyecto y sus archivos se quedan"),
            ("`$project save CODE`", "En cualquier sitio",
             "Guarda un borrador (el brief, las reglas, una propuesta) cuando no se puede pulsar el botón"),
            ("`$project help`", "En cualquier chat, también en Telegram",
             "La lista corta de los comandos `$project` y un enlace a esta sección"),
            ("`$new`", "En el canal del proyecto", "Hacer el resumen ahora y seguir con la conversación corta"),
            ("`$help`", "En cualquier sitio", "Todos los comandos del bot en un archivo"),
        ),
    ),
), more=(
    Paragraph(
        "Lo que **no** se hace con un comando, solo con palabras: quitar un módulo, cambiar el modelo, el brief o "
        "las reglas, renombrar, cerrar o volver a abrir un proyecto. A `$project model`, `$project brief` o "
        "`$project rules` el bot responderá que no es un comando y te pedirá que lo digas con palabras."),
    Paragraph(
        "El modo cambia de las dos maneras: con una propuesta del bot o con `$project mode`. Los subproyectos se "
        "abren, se reagrupan y se cierran solo con palabras, con el botón del bot."),
))

_PROJECTS_FINISH = GuideSubsection(id="finish", title="Cómo terminar", blocks=(
    Table(
        headers=("Qué quieres", "Qué hacer", "Qué pasa"),
        rows=(
            ("Liberar el canal y quedarte con el proyecto",
             "`$project off` o «haz de este canal un chat normal» (el botón «Desvincular»)",
             "La conversación se guarda en los archivos del proyecto, el canal pasa a ser normal. Para recuperarlo: "
             "`$project NAME` en cualquier canal"),
            ("Llevarlo a otro canal", "`$project NAME` en el canal nuevo",
             "El canal antiguo pasa a ser normal, la conversación continúa en el nuevo"),
            ("Ponerlo en pausa", "«ponemos el proyecto en pausa»",
             "El bot marca la pausa. En un objetivo es «paused», en un área «dormant». No se cierra nada"),
            ("El objetivo se ha cumplido", "«cierra el proyecto, objetivo cumplido» (el botón «Cerrar proyecto»)",
             "El proyecto pasa al archivo como «reached»"),
            ("Abandonar un objetivo", "«cierra el proyecto, lo dejo»", "Al archivo como «dropped»"),
            ("Ya no llevas un área", "«cierra esta área»", "Al archivo como «closed»"),
        ),
    ),
), more=(
    Paragraph("Qué pasa al cerrar:"),
    Bullets((
        "el canal pasa a ser un chat normal;",
        "el bot hace el resumen por última vez. En un objetivo repasa una vez más todas las lecciones, en un área "
        "apunta lo que queda por terminar;",
        "los archivos se quedan, y el bot puede seguir leyéndolos. El nombre sigue ocupado;",
        "si el proyecto tenía recordatorios, el bot los enumerará en el chat principal y preguntará cuáles mantener, "
        "mover o cancelar;",
        "sus subproyectos abiertos se cierran con él, cada uno con su propio balance, y los elementos que aún "
        "esperaban de otros chats se borran.",
    )),
    Paragraph(
        "Para volver a abrirlo: crea un canal, invita al bot (ver Conectar el bot › Canales de Slack) y di «este canal es para el proyecto del cobertizo». El "
        "bot ofrecerá el botón «Abrir aquí». Un proyecto cerrado no se puede borrar."),
))

_PROJECTS_PEOPLE = GuideSubsection(id="people", title="Otras personas en el canal", blocks=(
    Paragraph(
        "Puedes invitar al canal a un ayudante, a un vecino o a alguien de tu familia. Lo que conviene saber:"),
    Bullets((
        "**leen todo lo que el bot escribe en el canal**, también los borradores del brief y de las reglas;",
        "el bot ve sus mensajes como contexto, firmado con el nombre del autor, pero **solo te responde a ti**. Las "
        "palabras de otros son para él información, no tu decisión;",
        "para que una persona deje de escribir en el proyecto, sácala del canal.",
    )),
))

_PROJECTS_PHRASES = GuideSubsection(id="phrases", title="Qué decirle al bot", blocks=(
    SignalCards(
        headers=("Señal", "Qué proponerle al bot"),
        cards=(
            SignalCard(signal="Llevamos una semana hablando de algo y el bot pierde el hilo",
                       suggestion="«Hagamos de esto un proyecto» (en un canal privado nuevo)",
                       phrase="Hagamos de esto un proyecto", to="projects/by-talking"),
            SignalCard(signal="El trabajo terminará cuando haya un resultado",
                       suggestion="«Es un objetivo: el cobertizo tiene que estar en pie y cerrar con llave para junio»",
                       phrase="Es un objetivo: el cobertizo tiene que estar en pie y cerrar con llave para junio",
                       to="projects/types"),
            SignalCard(signal="El trabajo no termina, hay que mantenerlo",
                       suggestion="«Es un área: quiero el huerto en orden toda la temporada»",
                       phrase="Es un área: quiero el huerto en orden toda la temporada", to="projects/types"),
            SignalCard(signal="El bot planifica fechas, pero aún no sé qué quiero exactamente",
                       suggestion="«Pasemos esto a shaping»", phrase="Pasemos esto a shaping", to="projects/modes"),
            SignalCard(signal="Ha aparecido dentro del proyecto una tarea de otro tipo",
                       suggestion="«Haz de esto un subproyecto»", phrase="Haz de esto un subproyecto",
                       to="projects/subprojects"),
            SignalCard(signal="Las mismas personas, lugares o materiales salen una y otra vez",
                       suggestion="«Crea un catálogo de personas: rol y contacto»",
                       phrase="Crea un catálogo de personas: rol y contacto", to="projects/modules"),
            SignalCard(signal="Hay algo que aprender de memoria, o se repiten los mismos errores",
                       suggestion="«Activa el módulo de aprendizaje»", phrase="Activa el módulo de aprendizaje",
                       to="projects/modules"),
            SignalCard(signal="El bot vuelve a preguntar lo que ya se decidió",
                       suggestion="«Apunta esto en el brief»", phrase="Apunta esto en el brief", to="projects/brief"),
            SignalCard(signal="Quiero que en este proyecto el bot lo haga siempre a mi manera",
                       suggestion="«Añade una regla: …»", phrase="Añade una regla: …", to="projects/brief"),
            SignalCard(signal="Las respuestas se quedan cortas para esta tarea",
                       suggestion="«Propón un modelo más fuerte y dime cuánto cuesta»",
                       phrase="Propón un modelo más fuerte y dime cuánto cuesta", to="projects/model"),
            SignalCard(signal="El proyecto sale demasiado caro",
                       suggestion="«Propón un modelo más barato», o `$new` después de una parte grande del trabajo",
                       to="projects/model"),
            SignalCard(signal="La conversación se ha hecho muy larga, o empezamos un tema nuevo dentro del proyecto",
                       suggestion="`$new`", to="projects/storage"),
            SignalCard(signal="He vuelto después de un descanso",
                       suggestion="«¿Dónde lo dejamos y qué sigue?»", phrase="¿Dónde lo dejamos y qué sigue?",
                       to="projects/recipe-return"),
            SignalCard(signal="Quiero saber qué piensa hacer el bot por su cuenta",
                       suggestion="«¿Qué tienes previsto para el proyecto?»",
                       phrase="¿Qué tienes previsto para el proyecto?", to="projects/lead"),
            SignalCard(signal="He traído un documento o un enlace para el trabajo",
                       suggestion="«Guarda esto en los materiales del proyecto»",
                       phrase="Guarda esto en los materiales del proyecto", to="projects/storage"),
            SignalCard(signal="Estoy en el chat principal y me acuerdo de algo para un proyecto",
                       suggestion="«Pasa esto al proyecto garden-shed: …»",
                       phrase="Pasa esto al proyecto garden-shed: …", to="projects/from-other-chats"),
            SignalCard(signal="Necesito revisar las cosas con regularidad",
                       suggestion="«Cada domingo a las 10 haz conmigo la revisión del proyecto»",
                       phrase="Cada domingo a las 10 haz conmigo la revisión del proyecto", to="projects/lead"),
            SignalCard(signal="No recuerdo qué proyectos tengo",
                       suggestion="`$project list` en el chat principal", to="projects/status"),
            SignalCard(signal="El trabajo está hecho o abandonado",
                       suggestion="«Cierra el proyecto, objetivo cumplido» / «…, lo dejo»", to="projects/finish"),
        ),
    ),
))

_PROJECTS_RECIPE_SHED = GuideSubsection(id="recipe-shed", title="Un cobertizo en el jardín: un objetivo desde cero hasta el primer paso", blocks=(
    Steps((
        "En el chat principal envía `$primary`, si aún no lo has hecho.",
        "Crea un canal privado «garden-shed» e invita al bot (ver Conectar el bot › Canales de Slack).",
        "Escribe: «ya tengo el permiso para el cobertizo. Para junio quiero un cobertizo seco que esté en pie y "
        "cierre con llave; el tejado tiene que estar hecho antes de las lluvias».",
        "Revisa la propuesta (el tipo «objetivo» y su modo, el brief, el modelo, el precio) y pulsa «Crear el "
        "proyecto aquí».",
        "Responde a las preguntas del bot: cuántas horas a la semana, quién ayuda, si hay presupuesto. Lo demás lo "
        "propondrá él solo: las etapas, por ejemplo «el tejado antes de las lluvias» y «la cerradura y la puerta para "
        "junio», el ciclo semanal, el día de la revisión.",
        "Cuando el bot envíe un borrador del brief, léelo y pulsa «Guardar».",
        "Acordad el primer paso: «el sábado por la mañana mirar precios de tela asfáltica, 10 m²».",
    )),
))

_PROJECTS_RECIPE_RETURN = GuideSubsection(id="recipe-return", title="Volver después de un descanso", blocks=(
    Steps((
        "Escribe en el canal del proyecto: «¿dónde lo dejamos?».",
        "El bot responderá a partir de los archivos: el siguiente paso, lo urgente, lo que esperamos de otros.",
        "Si algo ha cambiado («la tela asfáltica ya está pedida»), simplemente dilo. El bot lo apuntará en el "
        "resumen siguiente.",
    )),
))

_PROJECTS_RECIPE_GARDEN = GuideSubsection(id="recipe-garden", title="El huerto comunitario: un área con los vecinos", blocks=(
    Steps((
        "Crea un canal privado «community-garden», invita al bot (ver Conectar el bot › Canales de Slack) "
        "y envía `$project community-garden area-standard`.",
        "Di: «este es nuestro huerto comunitario con Kim y Jordan. Aquí está el plan de la temporada 2026/27: el "
        "bancal norte, las rosas en marzo».",
        "El bot propondrá un estándar (qué significa «el huerto está en orden») y revisiones periódicas. Corrígelos "
        "y guarda el borrador con el botón «Guardar».",
        "Di: «crea un catálogo de personas: rol y contacto», y pulsa «Añadir módulo».",
        "Invita a Kim y a Jordan al canal. El bot tendrá en cuenta sus mensajes, y te responderá a ti.",
        "Di: «cada lunes a las 9 revisa conmigo qué toca hacer en el huerto».",
    )),
))

_PROJECTS_RECIPE_MODEL = GuideSubsection(id="recipe-model", title="Cambiar el modelo", blocks=(
    Steps((
        "En el canal del proyecto di: «propón un modelo más fuerte para este proyecto».",
        "Compara el nivel de coste y el multiplicador respecto a tu ajuste habitual.",
        "Si la conversación es larga, pulsa «Cambiar y empezar de nuevo»; si no, «Cambiar».",
    )),
))

_PROJECTS_RECIPE_CLOSE = GuideSubsection(id="recipe-close", title="Cerrar y volver a abrir", blocks=(
    Steps((
        "En el canal del proyecto di: «cierra el proyecto, objetivo cumplido», y pulsa «Cerrar proyecto».",
        "En el chat principal responde qué hacer con los recordatorios que le quedan al proyecto.",
        "Un año después quieres volver: crea un canal, invita al bot (ver Conectar el bot › Canales de Slack), "
        "di «este canal es para el proyecto del "
        "cobertizo» y pulsa «Abrir aquí».",
    )),
))

_PROJECTS = GuideSection(id="projects", emoji="📌", title="Proyectos: cómo llevar con el bot un trabajo largo", summary=(
    "Un proyecto es un canal privado de Slack para un trabajo largo. Ahí no se recorta nada: el bot ve toda la "
    "conversación, hace él solo el resumen en los archivos del proyecto y lleva el trabajo. Para cambiar "
    "cualquier cosa, dilo con palabras en el canal y pulsa el botón que envía el bot."), blocks=_PROJECTS_RULE, parts=(
    GuideGroup(id="how", title="Cómo funciona",
               summary=(
                   "Cómo lleva el bot un proyecto, para qué sirve un proyecto, dónde se guarda cada cosa, los tipos, "
                   "los modos, los módulos y los subproyectos."),
               subsections=(
        _PROJECTS_MANAGER,
        _PROJECTS_WHY,
        _PROJECTS_STORAGE,
        _PROJECTS_TYPES,
        _PROJECTS_MODES,
        _PROJECTS_MODULES,
        _PROJECTS_SUBPROJECTS,
    )),
    GuideGroup(id="start", title="Empezar",
               summary="Elige una vez el chat principal y luego crea un proyecto hablando o con un comando.",
               subsections=(
        _PROJECTS_BEFORE,
        _PROJECTS_BY_TALKING,
        _PROJECTS_BY_COMMAND,
        _PROJECTS_RECIPE_SHED,
        _PROJECTS_RECIPE_GARDEN,
    )),
    GuideGroup(id="say", title="Qué decirle al bot",
               summary=(
                   "El trabajo diario en el canal: las frases para el bot, el brief, el modelo y lo que hace el "
                   "bot como responsable."),
               subsections=(
        _PROJECTS_PHRASES,
        _PROJECTS_LEAD,
        _PROJECTS_FROM_OTHER_CHATS,
        _PROJECTS_BRIEF,
        _PROJECTS_MODEL,
        _PROJECTS_STATUS,
        _PROJECTS_PEOPLE,
        _PROJECTS_RECIPE_RETURN,
        _PROJECTS_RECIPE_MODEL,
    )),
    GuideGroup(id="reference", title="Referencia",
               summary="Todos los comandos, cómo terminar un proyecto y cómo volver a abrirlo.",
               subsections=(
        _PROJECTS_COMMANDS,
        _PROJECTS_FINISH,
        _PROJECTS_RECIPE_CLOSE,
    )),
))


_SKILLS = GuideSection(
    id="skills", emoji="🛠", title="Habilidades: procedimientos que no hay que volver a explicar", summary=(
        "Una habilidad es una instrucción guardada para un tipo de tarea. Cuando expliques los mismos pasos por "
        "segunda vez, di «conviértelo en una habilidad», lee el borrador y guárdalo con `$skill save "
        "CODE`."), blocks=(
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
    ), more=(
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

_WORKSPACE = GuideSection(id="workspace", emoji="📂", title="Workspace: los archivos de trabajo del bot", summary=(
    "El workspace es la carpeta de archivos de trabajo del bot: planes, registros, listas de comprobación — todo "
    "lo que debe sobrevivir al historial del chat. Se guarda cada versión. Junto con un recordatorio, un archivo "
    "se mantiene al día solo."), blocks=(
    Paragraph(
        "El workspace es una carpeta de archivos que el bot mantiene para su trabajo: un plan, un registro, una "
        "lista de comprobación, las reglas de un asunto. Es el lugar para todo lo que debe **sobrevivir al "
        "historial del chat**. Los archivos no entran solos en cada respuesta: el bot los abre cuando la tarea lo "
        "necesita o cuando tú lo pides."),
), more=(
    Paragraph("En qué se diferencia el workspace del resto:"),
    Bullets((
        "**No es memoria.** Los hechos sobre ti no se escriben ahí, y nada de ahí pasa a la memoria. El workspace "
        "trata del estado de los asuntos, la memoria trata de ti.",
        "**No es tu Drive.** El Drive guarda tus documentos; el workspace es la zona de trabajo del bot. Si "
        "quieres un archivo en tu Drive, pide «guárdalo en el Drive».",
        "**No se pierde nada.** Cada cambio conserva la versión anterior; un archivo borrado se puede restaurar. "
        "Puedes pedir «muestra el historial de este archivo» o «recupera la versión de ayer».",
        "**Tus asuntos y tus proyectos.** El bot guarda tus propios asuntos en su carpeta de casos; los archivos de "
        "un proyecto están en la carpeta del proyecto y cambian solo desde el canal del proyecto.",
    )),
    Paragraph("Cómo usarlo, con palabras sencillas:"),
    Bullets((
        "«crea un archivo para preparar los exámenes»",
        "«anota en el archivo del viaje que elegimos la opción B y por qué»",
        "«¿cómo vamos con el viaje?»: el bot abrirá el archivo y responderá a partir de él",
        "«muestra mi workspace»: la lista de archivos",
    )),
    Paragraph(
        "El workspace funciona mejor junto con los **recordatorios**. Un recordatorio para el bot no es un "
        "despertador, sino una tarea que el bot cumple por sí mismo a la hora fijada. Un recordatorio se puede "
        "vincular a un archivo: «cada domingo abre el archivo de entrenamiento, haz el balance de la semana y "
        "escríbeme el plan de la siguiente». Así el archivo se mantiene al día solo."),
), parts=(
    _WORKSPACE_REMINDERS,
    _WORKSPACE_MAKE,
))

_CASES = GuideSection(
    id="cases", emoji="🗂", title="La práctica de los casos: cómo llevar un asunto durante meses", summary=(
        "Un asunto que dura meses se apoya en tres cosas: un archivo del caso con sus reglas, su estado y su "
        "registro; una habilidad «cómo llevar los casos»; y, si quieres, un recordatorio. Después, simplemente "
        "hablas del asunto en el chat principal o en cualquier chat que no sea el canal de un proyecto (el canal "
        "de un proyecto trabaja solo con sus propios archivos)."), blocks=(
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
    ), more=(
        Paragraph("Cómo empezar tu primer caso:"),
        Steps((
            "Dile al bot: «quiero llevar mis asuntos como casos: para cada asunto, un archivo en el workspace con "
            "las reglas, el estado y un registro. Haz una habilidad para esto».",
            "Lee el borrador de la habilidad, corrígelo y guárdalo con el comando `$skill save CODE`.",
            "Empieza el primer caso: «nuevo caso: preparar el campamento de verano; reglas: el plazo de inscripción "
            "es el 1 de marzo, seguimos los documentos y el pago».",
            "Después, simplemente habla del asunto en el chat principal o en cualquier chat que no sea el canal de "
            "un proyecto (el canal de un proyecto trabaja solo con sus propios archivos), y el bot actualizará el "
            "archivo por sí "
            "mismo. Pregunta «¿qué pasa con el caso del campamento?», y responderá a partir del archivo.",
        )),
        Paragraph(
            "Por qué funciona: el archivo no se escapa del historial del chat, no hace falta volver a contar las "
            "reglas, y cada versión se guarda, así que puedes ver cómo iba el asunto hace una semana."),
    ))

_WORKERS = GuideSection(
    id="workers", emoji="🤝", title="Trabajadores externos: cuando el trabajo lo hace alguien que no es el bot", summary=(
        "Una tarea larga (horas, muchas fuentes) va a un trabajador externo, por ejemplo a investigación "
        "profunda. Ves el texto exacto antes de que salga y lo confirmas; el resultado vuelve como un archivo al "
        "mismo chat."), blocks=(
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
    ), more=(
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

_SEARCH = GuideSection(id="search", emoji="🔎", title="Búsqueda: dónde busca el bot y cómo orientarlo", summary=(
    "El bot elige dónde buscar: la memoria, el chat, el workspace, tu Drive, tu correo o internet. Nombra el "
    "sitio y da una pista — quién, cuándo, qué carpeta — y la respuesta será más precisa."), blocks=(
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
), more=(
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
), parts=(
    _SEARCH_MAIL,
    _SEARCH_ATTACHMENTS,
    _SEARCH_DRIVE,
    _SEARCH_FILE_NOTES,
))

_IMPROVE = GuideSection(id="improve", emoji="✨", title="Cómo notar que es hora de mejorar tu forma de trabajar", summary=(
    "Cuando algo te molesta, es una señal. Abajo, cada señal viene con la frase que hay que decirle al bot: una "
    "habilidad, un archivo, un caso o un recordatorio."), blocks=(
    Paragraph(
        "El mejor momento para mejorar algo es cuando te molesta. A veces el bot propone crear una habilidad por sí "
        "mismo, pero en general no reorganiza su propio trabajo: una habilidad o un archivo aparece cuando tú lo "
        "pides. Por eso conviene saber qué significa cada señal."),
    SignalCards(
        headers=("Señal", "Qué sugerirle al bot"),
        cards=(
            SignalCard(signal="Estoy explicando el mismo orden de acciones por segunda vez",
                       suggestion="«Conviértelo en una habilidad»", phrase="Conviértelo en una habilidad",
                       to="skills"),
            SignalCard(signal="El bot no recuerda lo que acordamos hace una semana",
                       suggestion="«Crea un archivo en el workspace y anota ahí las decisiones»",
                       phrase="Crea un archivo en el workspace y anota ahí las decisiones", to="workspace"),
            SignalCard(signal="Un asunto se alarga durante semanas y tiene sus propias reglas",
                       suggestion="«Abre un caso» (ver la práctica de los casos)", phrase="Abre un caso",
                       to="cases"),
            SignalCard(signal="Yo mismo me acuerdo a menudo de pedir lo mismo",
                       suggestion="«Cada sábado haz X y envíamelo»: una tarea de recordatorio",
                       phrase="Cada sábado haz X y envíamelo", to="workspace/reminders"),
            SignalCard(signal="Los temas se mezclaron en un chat y el bot confunde el contexto",
                       suggestion="Un canal aparte para el tema + un archivo de proyecto", to="chats"),
            SignalCard(signal="Dije algo importante en un chat y en otro el bot no lo sabe",
                       suggestion="Esperar unas horas o enviar `$consolidate`", to="memory"),
            SignalCard(signal="La pregunta es demasiado grande y la respuesta es superficial",
                       suggestion="«Pasa esto a investigación profunda» (un trabajador externo)",
                       phrase="Pasa esto a investigación profunda", to="workers"),
            SignalCard(signal="El bot busca en el lugar equivocado",
                       suggestion="Nombrar la fuente; si se repite, una habilidad «para preguntas sobre X, busca "
                                  "primero en Y»", to="search"),
            SignalCard(signal="El bot recordó algo falso sobre mí",
                       suggestion="Cabinet → Memoria: borrar o corregir el hecho", to="memory"),
            SignalCard(signal="Una habilidad se activa cuando no toca o no se activa",
                       suggestion="«Muestra la habilidad X y sugiere cómo corregir el activador»",
                       phrase="Muestra la habilidad X y sugiere cómo corregir el activador", to="skills"),
        ),
    ),
    Paragraph(
        "Una buena manera es preguntarle al propio bot: «ya es la tercera vez que hacemos esto a mano: ¿cómo "
        "simplificarlo: una habilidad, un archivo o un recordatorio?». El bot conoce sus herramientas y te propondrá "
        "una opción, y la decisión sigue siendo tuya."),
))

_COMMANDS = GuideSection(id="commands", emoji="⌨️", title="Chuleta de comandos", summary=(
    "Un comando es un mensaje aparte que empieza por `$`. Se ejecuta de inmediato, sin el modelo, y solo tú "
    "puedes enviarlo. Los ajustes están en el Cabinet."), blocks=(
    Paragraph(
        "Un comando es un mensaje aparte que empieza por `$`. Se ejecuta de inmediato, sin el modelo; el bot no "
        "puede enviar un comando por ti, solo decirte cuál."),
    CommandList(
        headers=("Comando", "Qué hace"),
        commands=(
            Command("$help", "La lista completa de comandos"),
            Command("$guide", "Esta guía como archivo, con un enlace a su página"),
            Command("$skill list", "Mis habilidades y las integradas"),
            Command("$skill NAME", "Leer una habilidad: su SKILL.md y sus archivos"),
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
            Command("$new", "Un tema nuevo en un canal de Slack vinculado a un agente; en el canal de un proyecto: "
                            "hacer el resumen ahora y seguir con la conversación corta"),
            Command("$project NAME MODE", "En un canal privado nuevo de Slack: crear un proyecto y hacer del canal "
                                          "su espacio de trabajo; MODE nombra su tipo y cómo se lleva el trabajo, "
                                          "p. ej. `goal-dispatcher` o `area-standard`"),
            Command("$project NAME", "Vincular a este canal un proyecto que ya tienes"),
            Command("$project add MODULE", "En el canal del proyecto: añadir un módulo (`learning` o `catalogue`)"),
            Command("$project mode MODE", "En el canal del proyecto: llevarlo en otro modo de su tipo"),
            Command("$project subprojects", "En el canal del proyecto: sus subproyectos, también los cerrados"),
            Command("$project / $project list",
                    "Qué proyecto tiene este canal; todos tus proyectos (solo en el chat principal)"),
            Command("$project off",
                    "El canal del proyecto vuelve a ser un chat normal; el proyecto y sus archivos se quedan"),
            Command("$project save CODE",
                    "Guardar un borrador del proyecto (el brief, las reglas) cuando no se puede pulsar su botón"),
            Command("$project help", "En cualquier chat: la lista corta de los comandos `$project` y un enlace a la "
                                     "sección de esta guía sobre los proyectos"),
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
    sections=(_WHY, _CONNECT, _MEMORY, _CHATS, _IPHONE, _PROJECTS, _SKILLS, _WORKSPACE, _CASES, _WORKERS, _SEARCH, _IMPROVE, _COMMANDS),
    chrome=GuideChrome(
        back_to_cabinet="Volver al Cabinet",
        contents="Contenido",
        copy="Copiar",
        copied="Copiado",
        file_link_line="La misma guía como página, más fácil de leer: {url}",
        home="Inicio",
        search="Buscar en la guía",
        lead=("Respuestas sobre cómo usar el bot. Empieza por cinco pasos, o encuentra tu caso más abajo o con la "
              "búsqueda."),
        start_here="Empieza aquí",
        i_want="Quiero…",
        all_sections="Todas las secciones",
        in_short="En pocas palabras",
        on_this_page="En esta página",
        common_commands="Comandos frecuentes",
        expand_all="Desplegar todo",
        collapse_all="Plegar todo",
        previous="Anterior",
        next="Siguiente",
        found="Encontrados: {n}",
        quick_answer="respuesta rápida",
        nothing_found="No se encontró nada para «{q}».",
        ask_bot="Pregúntale al bot: conoce esta guía y entiende una pregunta por su sentido, no por sus palabras.",
        copy_question="Copiar la pregunta para el bot",
        try_shorter="O prueba con una palabra más corta.",
        more="Ver más",
        less="Ver menos",
    ),
    start=(
        GuideLink(to="why", title="Qué es este bot",
                  text="No es un chat que empieza de cero: te recuerda y hace avanzar tu trabajo."),
        GuideLink(to="memory", title="Dos tipos de memoria",
                  text=("Un chat recuerda poco tiempo; la memoria a largo plazo se llena solo con tus palabras, y no "
                        "enseguida.")),
        GuideLink(to="workspace", title="Pídele que guarde las cosas",
                  text="«Anota esto en un archivo», «cada domingo, recuérdame…» — con palabras sencillas."),
        GuideLink(to="connect", title="Conecta el bot a tus chats",
                  text="Los mensajes directos funcionan enseguida; a un canal de Slack añades el bot tú."),
        GuideLink(to="commands", title="Configúralo en el Cabinet",
                  text="El idioma, la zona horaria, el correo, el Drive y un vistazo a lo que el bot recuerda."),
    ),
    quick_answers=(
        QuickAnswer(to="memory", question="Que el bot recuerde algo sobre mí",
                    answer=("Simplemente dilo con tus palabras. Llega a la memoria a largo plazo en unas horas; si "
                            "tienes prisa, envía `$consolidate`.")),
        QuickAnswer(to="memory", question="Corregir lo que el bot recordó",
                    answer="Abre el Cabinet, la pestaña Memoria: borra el hecho o corrígelo."),
        QuickAnswer(to="projects/why", question="Llevar un trabajo largo durante semanas",
                    answer="Empieza un proyecto: un canal privado de Slack y «quiero un proyecto sobre…»."),
        QuickAnswer(to="projects/manager", question="Entender cómo lleva el bot mi proyecto",
                    answer=("Es el jefe del proyecto: planifica, sigue y te recuerda lo pendiente. Cómo lo lleva lo "
                            "ajustas tú con tus reglas, el brief, el modo y el modelo.")),
        QuickAnswer(to="connect/slack-channels", question="Añadir el bot a un canal de Slack",
                    answer="Envía `/invite @BOTNAME` en el canal. Una mención con @ no lo añade."),
        QuickAnswer(to="iphone/install", question="Llamar a Lelik desde mi iPhone",
                    answer="Prepara una vez la app Alek y luego toca a Lelik en su pantalla de inicio."),
        QuickAnswer(to="iphone/notes", question="Grabar una idea sin desbloquear el teléfono",
                    answer="Pon **Capture** en el botón Action, o dile a Siri «Pídele a Alek que lo apunte»."),
        QuickAnswer(to="iphone/problems", question="Que Siri vuelva a ver la app",
                    answer="Tras actualizar a iOS 27.3, vuelve a la Siri clásica: cuatro pasos en los ajustes del "
                           "iPhone."),
        QuickAnswer(to="skills", question="Dejar de explicar lo mismo",
                    answer="Después de la primera vez, di «conviértelo en una habilidad»."),
        QuickAnswer(to="workspace", question="Un recordatorio que hace el trabajo",
                    answer=("«Cada domingo abre mi archivo de entrenamiento y escríbeme un plan»: un recordatorio "
                            "cumple una tarea, no es solo un despertador.")),
        QuickAnswer(to="search", question="Encontrar un documento, un correo o una foto",
                    answer="Di dónde buscar — «en mi Drive», «en mi correo» — y da una pista."),
        QuickAnswer(to="workers", question="Una investigación que lleva horas",
                    answer="«Pasa esto a investigación profunda: …», y luego confirma el texto."),
        QuickAnswer(to="projects/recipe-return", question="Retomar un proyecto después de un descanso",
                    answer="Escribe «¿dónde lo dejamos?» en el canal del proyecto."),
        QuickAnswer(to="projects/from-other-chats", question="Pasar algo a un proyecto desde otro chat",
                    answer=("En el chat principal di «pasa esto al proyecto garden-shed: …»; llega con tu siguiente "
                            "mensaje en el canal del proyecto.")),
        QuickAnswer(to="improve", question="Entender por qué el bot me molesta",
                    answer="La lista de señales: qué decirle al bot en cada una."),
    ),
    common_commands=("$help", "$guide", "$consolidate", "$skill list", "$new", "$primary"),
)
