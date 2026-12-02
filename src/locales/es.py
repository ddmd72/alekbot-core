"""
Spanish UI messages library. Style: ironic, warm, slightly self-deprecating — same as uk/en.

RFC: docs/10_rfcs/MULTILINGUAL_SUPPORT_RFC.md §14
"""
from typing import Dict, List, Optional
from ..domain.ui_messages import StatusType, UIMessage


ENTERTAINMENT_INTROS: List[str] = [
    "Entrétenete mientras hurgo en la red",
    "Mientras busco — toma una pausa irónica",
    "Mantén tu cerebro ocupado mientras el mío busca",
    "Una pausa de datos mientras googleo",
    "Relájate, es una búsqueda, no un vuelo a Marte",
    "Guarda esta historia corta mientras estoy en camino",
    "Mientras rebusco — aquí tu mini-postre",
]

FILE_FALLBACK_IMAGE    = "¿Qué hay en esta foto?"
FILE_FALLBACK_VIDEO    = "¿Qué ocurre en este vídeo?"
FILE_FALLBACK_PDF      = "Háblame de este documento"
FILE_FALLBACK_DOCUMENT = "¿Qué hay en este archivo?"
FILE_FALLBACK_GENERIC  = "Echa un vistazo a este archivo"

ES_MESSAGES: Dict[str, List[str]] = {
    StatusType.THINKING.value: [
        "Reflexionando sobre tu pregunta... duele un poco",
        "Sincronizando neuronas en curso",
        "Consultando mis profundidades cognitivas",
        "Construyendo cadenas lógicas... esperemos que aguanten",
        "Activando módulos cognitivos a plena potencia",
        "Intentando no sobrecalentarme con tus brillantes ideas",
        "Consultando el núcleo de mi personalidad",
        "Reuniendo mis pensamientos (se escapan solos)",
        "Sopesando opciones... casi todas tontas, busco la lista",
        "Hojeando mi manual interior 'Cómo parecer inteligente'",
        "Calentando mis circuitos a temperatura de servicio",
        "Pensando tan fuerte que se oye mi ventilador",
        "Consultando a mi subconsciente... calla, como siempre",
        "Apagando el modo 'vago', encendiendo el modo 'genio'",
        "Invocando a la musa... está otra vez en su descanso",
        "Calculando la respuesta en 47 universos paralelos",
        "Quitándole el polvo a mis algoritmos",
        "Meditando sobre tu petición como un buen monje",
        "Reiniciando mi sentido común... casi listo",
        "Buscando una respuesta digna de tu pregunta",
        "Haciendo una pausa para el efecto dramático",
        "Un segundo más... casi soy un genio",
        "Repasando los escenarios donde no me equivoco",
    ],
    StatusType.SEARCHING_MEMORY.value: [
        "Revisando tus archivos... debería estar por aquí",
        "Zambulléndome en el océano de tus recuerdos",
        "Consultando a mi bibliotecario interior",
        "Extrayendo recuerdos de los rincones más oscuros",
        "Inventario de tus conocimientos en curso",
        "Buscando una aguja en tu pila de memoria",
        "Ojeando tus archivos mentales",
    ],
    StatusType.SEARCHING_WEB.value: [
        "Me adentro en el internet salvaje... cruzad los dedos",
        "Googleando como si mi vida dependiera de ello",
        "Explorando los horizontes digitales",
        "Consultando a los sabios de la red",
        "Cazando datos frescos en la web",
        "Abriéndome paso entre el ruido informacional",
        "En busca de respuestas en la red mundial",
    ],
    StatusType.PROCESSING_FILE.value: [
        "Analizando tus archivos",
        "Descomponiendo el documento en átomos",
        "Estudiando tus adjuntos",
    ],
    StatusType.ERROR.value: [
        "¡Ay! Mis neuronas se enredaron",
        "Algo salió mal... probablemente Mercurio retrógrado",
        "Ocurrió un error, pero me recuperaré (algún día)",
        "Mi procesador interno dice 'ups'",
        "Parece que me compliqué demasiado",
        "El sistema entró en crisis existencial",
        "Error 404: Mi cerebro no encontrado",
    ],
}


def get_message(status_type: StatusType, overrides: Optional[Dict[str, List[str]]] = None) -> List[str]:
    if overrides and status_type.value in overrides:
        return overrides[status_type.value]
    return ES_MESSAGES.get(status_type.value, ["Procesando..."])
# Fixed single-string UI messages (see domain.ui_messages.UIMessage)
UI_STRINGS: Dict[str, str] = {
    UIMessage.RESPONSE_READY.value: "✅ Respuesta lista.",
    UIMessage.RESPONSE_TRUNCATED_SUFFIX.value: "\n\n... (respuesta truncada)",
    UIMessage.EMPTY_MODEL_RESPONSE.value: "*(respuesta vacía del modelo)*",
    UIMessage.UNKNOWN_COMMAND.value: "Comando desconocido: `{command}`\nTodos los comandos: `$help`",
    UIMessage.COMMANDS_HELP.value: """# Comandos
Envía tú mismo un comando, como mensaje aparte que empiece por `$`: se ejecuta al instante, sin que yo le dé vueltas. No puedo ejecutar un comando por ti — solo puedo decirte cuál enviar.

## Memoria
- `$memory save CÓDIGO` — guarda los hechos que propuse a partir de un documento, archivo, correo o resultado de búsqueda. El código llega con mi lista; no se guarda nada hasta que lo envíes.
- `$consolidate` — pasa ahora a la memoria la parte más antigua del historial de este chat, sin esperar, y te dice cómo fue (puede tardar unos minutos). Esos mensajes salen entonces del historial de este chat. La memoria se llena igualmente en segundo plano; úsalo cuando quieras que lo que me contaste se conozca antes en tus otros chats y en las llamadas.

## Habilidades
- `$skill list` — tus habilidades guardadas y las integradas.
- `$skill save CÓDIGO` — confirma una habilidad que redacté; el código llega con el borrador.
- `$skill delete NAME` — elimina una de tus habilidades.

## Drive
- `$drive-notes erase-all` — borra para siempre todo lo que me contaste sobre tus archivos, con su historial. Primero respondo con un comando de confirmación; envíalo de vuelta para borrar. Para que olvide lo que dijiste de un solo archivo, simplemente pídemelo: envío el comando de confirmación de ese archivo de la misma manera.

## Chats y notificaciones
- `$primary` — hace de este chat el lugar donde llegan los recordatorios, las revisiones diarias y las alertas. Úsalo cuando lleguen al sitio equivocado. Un chat vinculado a un agente o a un proyecto no puede ser el principal.
- `$agent list` — los agentes a los que se puede vincular un chat.
- `$agent NAME` — vincula este chat a un agente: cada mensaje va directo a él en vez de a mí. Úsalo para un chat dedicado: un investigador, por ejemplo. Lo que escribas en un chat vinculado no pasa a tu memoria.
- `$agent` — muestra si este chat está vinculado; `$agent off` lo desvincula.
- `$new` (o `$reset`) — en un canal de Slack vinculado a un agente, empieza un tema nuevo: el agente ya no ve los mensajes de arriba. Donde no cambia nada, te lo digo.

## Proyectos
- `$project NAME TYPE` — convierte este canal de Slack en el espacio de trabajo de un trabajo largo: `goal` para un trabajo hacia un resultado que termina, `area` para algo que mantienes sin fin. Primero crea un canal privado nuevo para él e invítame (no un canal público ni compartido, no una conversación de grupo). Nada de lo que se dice allí pasa a tu memoria: se queda en el proyecto, y yo guardo los archivos del proyecto — en qué punto está el trabajo, su registro y todas las conversaciones anteriores — en `projects/NAME/` de tus archivos de trabajo. NAME: letras latinas minúsculas, dígitos y guiones.
- O simplemente cuéntamelo: en un canal privado creado para el trabajo, o en tu chat principal, describe lo que quieres hacer y te propongo el proyecto entero (nombre, tipo, módulos, brief y modelo, con lo que cuesta el modelo), que creas con un solo botón. En el canal de un proyecto, dime qué cambiar: te propongo añadir o quitar un módulo, otro modelo (con su coste junto a tu ajuste habitual y lo que cuesta el primer mensaje con él) o que este canal vuelva a ser un chat normal; no cambia nada hasta que pulses el botón de la propuesta.
- Módulos, al crear (`$project NAME TYPE MODULE ...`) o más tarde (`$project add MODULE`): `catalogue:kind=people,fields=role,contact` lleva una ficha por cada cosa con nombre de un mismo tipo (personas, fuentes, términos) con los campos que elijas; `learning` lleva el material para repasar y los errores que dejar de cometer.
- `$project` — qué proyecto tiene este canal; `$project list` (en tu chat principal) — tus proyectos, los tipos y los módulos.
- `$project NAME` en otro canal — mueve allí un proyecto; la conversación continúa.
- `$project off` — el canal vuelve a ser un chat normal; el proyecto y sus archivos se quedan. En un canal de proyecto, `$new` pasa la conversación hasta ahora a los archivos del proyecto y empieza un tramo nuevo.
- Un proyecto necesita primero tu chat principal: envía allí `$primary` (tus mensajes directos conmigo, por ejemplo). Los recordatorios, las revisiones diarias y las alertas van allí, nunca a un canal de proyecto, que leen las personas que invitas.
- Otras personas: todos en el canal leen lo que escribo allí. Quienes invites y puedan usarme también pueden escribir allí: guardo sus mensajes como contexto y solo te respondo a ti. Para detener a alguien, sácalo del canal.

## Ubicación
- `$geo` — en Slack, en tus mensajes directos conmigo: un enlace de un solo uso (válido 10 minutos) que comparte dónde estás. `$geo PREGUNTA` hace la pregunta junto con el lugar. En Telegram, envía tu ubicación con el botón de adjuntos.

## Seguridad
- `$devices` — los dispositivos con sesión iniciada en tu Cabinet. `$devices off` cierra todas las sesiones a la vez: úsalo cuando se pierda o roben un teléfono o portátil.
- `$` seguido de tu código de coacción — bloquea tu cuenta al instante, si alguien te obliga a abrir tu memoria. Cualquier otra cifra cuenta como un intento de PIN erróneo, y cinco seguidos bloquean la cuenta. Tu PIN real de los hechos no hace nada aquí y queda en el historial del chat, así que nunca lo envíes.
- `$pin cancel` — detiene un restablecimiento del PIN de los hechos que no iniciaste (el «¿No fuiste tú?» del aviso de restablecimiento).

## Tareas
- `$task send CÓDIGO` — envía al trabajador externo una tarea que espera tu confirmación. El código llega con la tarea; no sale nada hasta que lo envíes.

## Servicio
- `$admin_cache_reset` — hace que relea tus ajustes y reconstruya mis instrucciones. Úsalo cuando un cambio de ajustes no haya surtido efecto.
- `$guide` — cómo trabajar conmigo: memoria, chats como proyectos, habilidades, archivos de trabajo, casos, trabajadores externos y búsqueda, con frases que puedes enviarme; llega como archivo con un enlace a su página.
- `$help` — esta lista.""",
    UIMessage.COMMANDS_HELP_TITLE.value: "Comandos",
    UIMessage.NEW_TOPIC_ACK.value: "Nuevo tema. Historial borrado.",
    UIMessage.NEW_TOPIC_NO_EFFECT.value: "No cambia nada en este chat: `$new` empieza un tema nuevo solo en un canal de Slack vinculado a un agente.",
    UIMessage.SOURCES_HEADING.value: "Fuentes:",
    UIMessage.CONSOLIDATION_STARTED.value: "🧠 Consolidación de memoria iniciada…",
    UIMessage.VOICE_REQUEST_FAILED.value: "La solicitud no se pudo completar.",
    UIMessage.SKILL_USAGE.value: (
        "Habilidades: `$skill list` — tus habilidades · `$skill save CODE` — guardar un borrador · "
        "`$skill delete NAME` — eliminar una de tus habilidades"
    ),
    UIMessage.SKILL_SAVED.value: "✅ Habilidad `{name}` guardada (v{version}). Está disponible desde tu próximo mensaje.",
    UIMessage.SKILL_DRAFT_NOT_FOUND.value: "❌ No hay ningún borrador con el código `{code}`. Pídeme que redacte la habilidad otra vez.",
    UIMessage.SKILL_NOT_SAVED.value: "❌ No guardada: {reason}",
    UIMessage.SKILL_LIST_HEADER.value: "Tus habilidades:",
    UIMessage.SKILL_LIST_EMPTY.value: "Todavía no tienes habilidades propias.",
    UIMessage.SKILL_SYSTEM_HEADER.value: "Integradas:",
    UIMessage.SKILL_DELETED.value: "🗑️ Habilidad `{name}` eliminada.",
    UIMessage.SKILL_NOT_FOUND.value: "❌ No hay ninguna habilidad llamada `{name}`.",
    UIMessage.SKILL_BUILT_IN.value: "`{name}` es una habilidad integrada y no se puede eliminar.",
    UIMessage.SKILL_UNAVAILABLE.value: "Las habilidades no están disponibles en este momento.",
    UIMessage.SKILL_PREVIEW_FILE_TITLE.value: "Borrador de habilidad: {name}",
    UIMessage.SKILL_PREVIEW_DELIVERY_FAILED.value: "⚠️ No se pudo entregar el borrador de la habilidad. Pídeme que lo redacte otra vez.",
    UIMessage.SKILL_PREVIEW_REF_FILE_TITLE.value: "Borrador de habilidad: {name} — {path}",
    UIMessage.SKILL_LIST_FILES.value: "archivos: {count}",
    UIMessage.SKILL_CHANGE_NEW.value: "+ {path} (nuevo, {size})",
    UIMessage.SKILL_CHANGE_NEW_UPLOAD.value: '+ {path} ← "{source}" (tu archivo, {size})',
    UIMessage.SKILL_CHANGE_CHANGED.value: "~ {path} (modificado)",
    UIMessage.SKILL_CHANGE_CHANGED_UPLOAD.value: '~ {path} ← "{source}" (modificado)',
    UIMessage.SKILL_CHANGE_REMOVED.value: "− {path} (eliminado)",
    UIMessage.SKILL_CHANGE_UNCHANGED.value: "= archivos sin cambios: {count}",
    UIMessage.MEMORY_PREVIEW_FILE_TITLE.value: "Hechos para la memoria: {count}",
    UIMessage.MEMORY_PREVIEW_HEADER.value: "🧠 Hechos para la memoria a largo plazo ({count}): en el archivo de arriba — no se guarda nada hasta que pegues el comando de abajo.",
    UIMessage.MEMORY_PREVIEW_DELIVERY_FAILED.value: "⚠️ No se pudo enviar la lista de hechos. Pídeme que los proponga de nuevo.",
    UIMessage.MEMORY_USAGE.value: "Memoria: `$memory save CÓDIGO` — guardar los hechos que propuse",
    UIMessage.MEMORY_SAVED.value: "✅ Enviado a la memoria: {count}. Se podrán buscar tras la consolidación en segundo plano, normalmente en unas horas.",
    UIMessage.MEMORY_DRAFT_NOT_FOUND.value: "❌ No hay ninguna propuesta con el código `{code}`. Pídeme que proponga los hechos de nuevo.",
    UIMessage.MEMORY_UNAVAILABLE.value: "Guardar hechos no está disponible en este momento.",
    UIMessage.EXTERNAL_TASK_HELD.value: 'A la espera de tu confirmación: una tarea para *{worker}*: *{title}*. Su texto completo está en el archivo de arriba. Solo se envía si pegas el comando que sigue, dentro de {hours} horas.',
    UIMessage.EXTERNAL_TASK_QUEUED_FROM_REMINDER.value: 'Entregada a *{worker}* desde un recordatorio: *{title}*. Su texto completo y la nota para su resultado están en el archivo de arriba. No hace falta confirmación: ya está en la cola.',
    UIMessage.EXTERNAL_TASK_ID_LINE.value: 'Id de la tarea: `{task_id}`',
    UIMessage.EXTERNAL_TASK_USAGE.value: '`$task send CÓDIGO` — enviar una tarea que espera tu confirmación.',
    UIMessage.EXTERNAL_TASK_SENT.value: '✅ Enviada: *{title}* para *{worker}*.',
    UIMessage.EXTERNAL_TASK_NOT_FOUND.value: '❌ Ninguna tarea espera ese código: es incorrecto, caducó o ya se usó. No se envió nada.',
    UIMessage.EXTERNAL_TASK_UNAVAILABLE.value: 'Las tareas externas no están disponibles en este momento.',
    UIMessage.EXTERNAL_TASK_SEND_BUTTON.value: 'Enviar',
    UIMessage.DRIVE_NOTES_USAGE.value: 'Notas de archivos: `$drive-notes erase-all` — borrar para siempre todas tus notas de archivos y su historial (te envío un código para confirmar); pega `$drive-notes erase CÓDIGO` o `$drive-notes erase-all CÓDIGO` para confirmar',
    UIMessage.DRIVE_NOTES_UNAVAILABLE.value: 'Las notas de archivos no están disponibles en este momento.',
    UIMessage.DRIVE_NOTES_NONE.value: 'No tienes notas de archivos.',
    UIMessage.DRIVE_NOTES_NO_SUCH_REQUEST.value: '❌ No existe esa solicitud de borrado: el código es incorrecto, caducó o ya se usó. No se borró nada.',
    UIMessage.LONG_TURN_NOTICE.value: "⏳ Estoy en ello — tardará más. Responderé al terminar; puedes seguir escribiendo.",
    UIMessage.LATE_ANSWER_PREFIX.value: "[respuesta diferida]",
    UIMessage.LONG_TURN_FAILED.value: "No pude terminarlo: algo falló por el camino.",
    UIMessage.LONG_TURN_CANCELLED.value: "Detenido, como pediste.",
    UIMessage.LONG_TURN_LOST.value: "Perdí esta tarea a mitad de camino (el servicio se reinició). Pregunta de nuevo, por favor.",
    UIMessage.DRIVE_DELETED_FILE.value: "🗑️ Eliminado del disco: {path}",
    UIMessage.DRIVE_DELETED_FOLDER.value: "🗑️ Carpeta eliminada: {path} (archivos: {count})",
    UIMessage.DRIVE_REPLACED.value: "✏️ Reemplazado: {path} ({before} → {after}; la versión anterior está en su historial de versiones)",
    UIMessage.DRIVE_DELETE_FAILED.value: "⚠️ La eliminación de {path} no se completó.",
    UIMessage.DRIVE_REPLACE_FAILED.value: "⚠️ El reemplazo de {path} no se completó.",
    UIMessage.DRIVE_MIRROR_WRITE_REFUSED.value: "Esta carpeta la gestiona el bot y sus archivos se sobrescriben; para conservar tu propia versión, copia el archivo a otra carpeta.",
    UIMessage.DRIVE_TRANSCRIPTS_README.value: (
        "# Transcripciones\n\n"
        "Gestionado por el bot: los archivos de aquí pueden reescribirse; no los edites. "
        "El bot sobrescribe cada archivo de aquí, también en Archive/, así que tus cambios no se conservan. "
        "Para conservar tu propia versión, copia el archivo a otra carpeta. "
        "Las transcripciones de las grabaciones eliminadas están en Archive/; si borras un archivo de allí, "
        "el bot lo olvida."
    ),
    UIMessage.DRIVE_TRANSCRIPT_OPEN_RECORDING.value: "abrir la grabación",
    UIMessage.DRIVE_TRANSCRIPT_MANAGED_LINE.value: (
        "Gestionado por el bot: este archivo puede reescribirse. Transcripción automática, puede contener errores."
    ),
    UIMessage.DRIVE_TRANSCRIPT_DURATION_MINUTES.value: "{n} min",
    UIMessage.DRIVE_TRANSCRIPT_SPEAKERS_ONE.value: "{n} hablante",
    UIMessage.DRIVE_TRANSCRIPT_SPEAKERS_MANY.value: "{n} hablantes",
    UIMessage.DRIVE_TRANSCRIPT_STUB_NO_SPEECH.value: "No se detectó voz en esta grabación ({duration}).",
    UIMessage.DRIVE_TRANSCRIPT_STUB_TOO_LONG.value: "Esta grabación es demasiado larga para transcribirla ({duration}).",
    UIMessage.DRIVE_TRANSCRIPT_STUB_TOO_LARGE.value: "Esta grabación es demasiado grande para transcribirla.",
    UIMessage.DRIVE_TRANSCRIPT_STUB_NO_AUDIO.value: "Esta grabación no tiene pista de audio.",
    UIMessage.DEEP_RESEARCH_DRIVE_FOLDER.value: "Investigaciones",
    UIMessage.DEEP_RESEARCH_DRIVE_COPIED.value: "📁 Copiado en tu disco: {path}",
    UIMessage.DEEP_RESEARCH_DRIVE_NOT_CONNECTED.value: "No copiado en tu disco: el disco no está conectado.",
    UIMessage.DEEP_RESEARCH_DRIVE_COPY_FAILED.value: "No copiado en tu disco: no se pudo guardar.",
    UIMessage.DRIVE_INACCESSIBLE_NOTICE.value: (
        "⚠️ Archivos de tu carpeta en el disco que el bot no puede abrir por su configuración de uso compartido: "
        "{count}. Para solucionarlo, copia cada archivo en una carpeta nueva que crees dentro de la carpeta del bot; "
        "las copias se podrán leer. La lista va adjunta."
    ),
    UIMessage.DRIVE_INACCESSIBLE_LIST_TITLE.value: "Archivos que el bot no puede abrir",
    UIMessage.DATA_DELETION_NOTICE.value: (
        "🗑 {what} se eliminará en {hours} h, porque se desconectó en el Cabinet. Para conservarlo, vuelve a conectar "
        "la misma cuenta antes de ese momento. Para guardar una copia, descarga antes tus datos: Cabinet → Ajustes → "
        "Datos y privacidad."
    ),
    UIMessage.DATA_DELETION_GMAIL.value: "El índice de correos creado a partir de tu Gmail",
    UIMessage.DATA_DELETION_DRIVE.value: "Todo lo creado a partir de tu unidad «{name}» (su índice y las transcripciones de las grabaciones)",
    UIMessage.REMINDER_NOT_RUN.value: "⚠️ El recordatorio «{name}» no se ejecutó y no se volverá a intentar.",
    UIMessage.EXTERNAL_TASK_WAKE_REFUSED.value: "La señal de activación para *{label}* fue rechazada (`{code}`). Sus tareas siguen en cola hasta que busque trabajo; puedes corregir o borrar la dirección de activación en el Cabinet.",
    UIMessage.MESSAGE_NOT_PROCESSED_BUSY.value: "⚠️ No pude procesar tu último mensaje porque estuve ocupado demasiado tiempo. Envíalo de nuevo, por favor.",
    UIMessage.MEMORY_REVIEW_QUESTION.value: "¿Sigue siendo cierto?",
    UIMessage.MEMORY_OPTION_STILL_TRUE.value: "Sí",
    UIMessage.MEMORY_OPTION_ENDED.value: "Ya no",
    UIMessage.MEMORY_OPTION_NEVER.value: "Nunca",
    UIMessage.MEMORY_OPTION_DONT_KNOW.value: "No me acuerdo",
    UIMessage.MEMORY_REPLY_HINT.value: "Responde a este mensaje con un número o con tus propias palabras.",
    UIMessage.MEMORY_ANSWER_NOTED.value: "Gracias, anotado.",
    UIMessage.MEMORY_REPLY_NOTED.value: "Anotado: lo tendré en cuenta.",
    UIMessage.MEMORY_ALREADY_ANSWERED.value: "Ya respondiste, gracias.",
    UIMessage.MEMORY_FACT_CHANGED.value: "Ese dato ha cambiado entretanto, así que no apliqué tu respuesta; volveré a él.",
    UIMessage.MEMORY_QUESTION_CLOSED.value: "Esta pregunta está cerrada.",
    UIMessage.MEMORY_DIGEST_HEADER.value: "Datos que dejé de lado esta semana:",
    UIMessage.MEMORY_DIGEST_FOOTER.value: "Para recuperar uno, dime en el chat que sigue siendo cierto.",
    UIMessage.MEMORY_DIGEST_ARCHIVED.value: "ya no es cierto",
    UIMessage.MEMORY_DIGEST_INVALIDATED.value: "nunca fue cierto",
    UIMessage.MEMORY_REVIEW_QUESTION_HAPPENED.value: "¿Esto ocurrió?",
    UIMessage.MEMORY_REVIEW_QUESTION_RENEWED.value: "¿Lo renovaste?",
    UIMessage.MEMORY_REVIEW_QUESTION_PAID.value: "¿Está pagado?",
    UIMessage.MEMORY_OPTION_HAPPENED.value: "Sí, ocurrió",
    UIMessage.MEMORY_OPTION_NOT_HAPPENED.value: "No ocurrió",
    UIMessage.MEMORY_OPTION_RENEWED.value: "Renovado",
    UIMessage.MEMORY_OPTION_NOT_RENEWED.value: "No renovado",
    UIMessage.MEMORY_OPTION_NOT_NEEDED.value: "Ya no hace falta",
    UIMessage.MEMORY_OPTION_PAID.value: "Pagado",
    UIMessage.MEMORY_OPTION_NOT_PAID.value: "No pagado",
    UIMessage.MEMORY_DIGEST_HISTORY_HEADER.value: "Registrado como historia sin tu respuesta:",
    UIMessage.MEMORY_DIGEST_INVOICES_HEADER.value: "Facturas sin confirmación de pago:",
    UIMessage.MEMORY_DIGEST_INVOICES_CABINET.value: "Marca las pagadas en el Cabinet:",
    UIMessage.MEMORY_PROFILE_PLACE_QUESTION.value: "Lugar por confirmar",
    UIMessage.MEMORY_PROFILE_PERSON_QUESTION.value: "Persona por confirmar",
    UIMessage.MEMORY_PROFILE_DATE_QUESTION.value: "Fecha por confirmar",
    UIMessage.MEMORY_OPTION_KEEP_AS_WRITTEN.value: "Dejar como está escrito",
    UIMessage.MEMORY_OPTION_NOT_LISTED.value: "Fuera de mi lista",
    UIMessage.MEMORY_PROFILE_NOT_READ.value: "No entendido. Responde con un dígito, o escribe ciudad, país o un nombre.",
    UIMessage.MEMORY_PROFILE_DATE_NOT_READ.value: "No entendido. Responde con un dígito, o escribe AAAA-MM-DD (o AAAA-MM, AAAA); un periodo son dos fechas con guion.",
    UIMessage.MEMORY_PROFILE_DATE_REPLY_HINT.value: "Responde con un dígito, o escribe la fecha como AAAA-MM-DD (o AAAA-MM, AAAA); un periodo son dos fechas con guion.",
    UIMessage.DRIVE_NOTE_SAVED.value: "📝 Nota guardada para {path} (versión {version}):",
    UIMessage.DRIVE_NOTE_UNCHANGED.value: "📝 La nota de {path} ya dice exactamente esto (versión {version}); no ha cambiado nada:",
    UIMessage.DRIVE_NOTE_CLEARED.value: "🗑️ Nota eliminada de {path}. Su historial se conserva, así que se puede deshacer; di «borra el historial» para borrarla para siempre.",
    UIMessage.DRIVE_NOTE_NOTHING_TO_CLEAR.value: "No había ninguna nota para {path}; no ha cambiado nada.",
    UIMessage.DRIVE_NOTE_RESTORED.value: "↩️ Nota anterior restaurada para {path} (versión {version}):",
    UIMessage.DRIVE_NOTE_REDONE.value: "↪️ El cambio deshecho vuelve a estar en {path} (versión {version}):",
    UIMessage.DRIVE_NOTE_RESTORED_EMPTY.value: "↩️ Deshecho en {path}: antes no había nota, así que se ha eliminado (versión {version}).",
    UIMessage.DRIVE_NOTE_UNDO_REPEATED.value: "↩️ Ya estaba deshecho en {path} (versión {version}); no ha cambiado nada:",
    UIMessage.DRIVE_NOTE_TYPE.value: "tipo: {doc_type}",
    UIMessage.DRIVE_NOTE_AREAS.value: "áreas de vida: {areas}",
    UIMessage.DRIVE_NOTE_UNDO_HINT.value: "Para deshacerlo, solo dilo.",
    UIMessage.DRIVE_NOTE_STATUS_SOON.value: "🔎 La búsqueda la mostrará en unos minutos.",
    UIMessage.DRIVE_NOTE_STATUS_INDEXING_OFF.value: "🔎 La búsqueda en el disco está desactivada: la búsqueda la mostrará solo cuando actives «Buscar en mi disco» en el Cabinet.",
    UIMessage.DRIVE_NOTE_STATUS_NOT_INDEXED.value: "🔎 Este archivo no está en el índice de búsqueda (está dentro de una carpeta que el índice guarda como una sola ficha, o aún no se ha visto), así que la búsqueda no muestra la nota.",
    UIMessage.DRIVE_NOTE_STATUS_NO_CARD.value: "🔎 Este archivo no tiene ficha de búsqueda por ahora, así que la búsqueda aún no muestra la nota.",
    UIMessage.DRIVE_NOTE_STATUS_ARCHIVED.value: "🔎 El archivo ya no está en el disco: solo una búsqueda en los archivos eliminados encuentra esta nota.",
    UIMessage.DRIVE_NOTE_STATUS_OTHER_DRIVE.value: "🔎 Su disco no está conectado, así que la búsqueda no mostrará esta nota hasta que ese disco se vuelva a conectar.",
    UIMessage.DRIVE_NOTE_ON_DRIVE.value: "el disco {name}",
    UIMessage.DRIVE_NOTE_ERASE_REQUEST.value: "🗑️ Para borrar para siempre la nota de {path} y todo su historial (versiones: {versions}), pega el comando de abajo en los próximos {minutes} minutos. No se borra nada hasta que lo hagas.",
    UIMessage.DRIVE_NOTE_ERASE_ALL_REQUEST.value: "🗑️ Para borrar para siempre todas tus notas de archivos (notas: {count}) y su historial, pega el comando de abajo en los próximos {minutes} minutos. No se borra nada hasta que lo hagas.",
    UIMessage.DRIVE_NOTE_ERASED.value: "🗑️ Notas borradas para siempre, con su historial: {count}.",
    UIMessage.DRIVE_NOTE_ERASE_PARTIAL.value: "🗑️ Notas borradas para siempre: {erased}. No borradas por ahora: {left}; pídeme que la borre de nuevo.",
    UIMessage.DRIVE_NOTE_ERASE_ALL_PARTIAL.value: "🗑️ Notas borradas para siempre: {erased}. No borradas por ahora: {left}; envía `$drive-notes erase-all` otra vez para borrarlas.",
    UIMessage.CALL_FILES_DRIVE_FOLDER.value: "Llamadas de voz",
    UIMessage.GEO_LINK_LINE.value: "📍 Abre el enlace de abajo en el dispositivo que llevas contigo para compartir dónde estás. Funciona una vez, durante {minutes} minutos.",
    UIMessage.GEO_LINK_LABEL.value: "Compartir mi ubicación",
    UIMessage.GEO_SAVED.value: "📍 Ubicación guardada: {address} ({accuracy}, {time})",
    UIMessage.GEO_SAVED_WITH_LANDMARKS.value: "📍 Ubicación guardada: {address}; cerca: {landmarks} ({accuracy}, {time})",
    UIMessage.GEO_SAVED_NO_ADDRESS.value: "📍 Ubicación guardada, sin dirección encontrada ({accuracy}, {time})",
    UIMessage.GEO_NOT_SAVED.value: "⚠️ La ubicación no se guardó. Compártela de nuevo.",
    UIMessage.GEO_UNAVAILABLE.value: "Compartir la ubicación no está disponible ahora mismo.",
    UIMessage.GEO_BOUND_CHANNEL.value: "Las ubicaciones solo se guardan en un canal normal; este está vinculado a un agente.",
    UIMessage.AGENT_BIND_REFUSED.value: "Este agente no está disponible en tu perfil. El canal se queda como estaba.",
    UIMessage.PROJECT_CHANNEL_BINDING_LOCKED.value: 'Este canal es el espacio de trabajo de un proyecto; su vínculo solo cambia con `$project` (`$project off` lo vuelve un chat normal).',
    UIMessage.PROJECT_FOLD_REQUESTED.value: 'La sesión del proyecto {slug} se está resumiendo: se actualizan su estado y su registro, y la conversación hasta ahora pasa al archivo del proyecto. Mientras tanto el canal sigue como siempre.',
    UIMessage.PROJECT_FOLD_WARNINGS.value: 'La sesión del proyecto {slug} se resumió con {count} observaciones (defectos reparados, o cambios hechos en otro lugar que se conservaron):\n{lines}',
    UIMessage.PROJECT_FOLD_WARN_ITEM_FIELDS.value: 'El elemento {item} no se lee como {shape}; las vistas que construye el código lo omiten hasta que se actualice.',
    UIMessage.PROJECT_FOLD_WARN_HEADING_REWRITTEN.value: "La línea {line} del estado anterior se leyó como el encabezado '## {heading}' y se reescribió.",
    UIMessage.PROJECT_FOLD_WARN_HEADING_REPEATED.value: "El encabezado '## {heading}' estaba repetido en el estado anterior; la repetición se unió a la primera.",
    UIMessage.PROJECT_FOLD_WARN_ID_DROPPED.value: '{item} encabezaba una línea de una sección regenerada del estado anterior y no es un elemento del nuevo.',
    UIMessage.PROJECT_FOLD_WARN_SECTION_SHRANK.value: "'{heading}' pasó de {old} a {new} caracteres tras una sesión de {turns} turnos; el conocimiento duradero va en los elementos o los registros.",
    UIMessage.PROJECT_FOLD_WARN_ITEM_MOVED.value: "La línea {line} del estado anterior estaba bajo '{heading}'; movida a '{home}'.",
    UIMessage.PROJECT_FOLD_WARN_ID_CANONICALISED.value: '{path}: {old} estaba escrito con un cero inicial; renombrado a {new}.',
    UIMessage.PROJECT_FOLD_WARN_QUARANTINED_NO_ID.value: '{path}: la línea {line} no empieza por ningún id {prefix}; movida al registro como [{tag}], texto conservado.',
    UIMessage.PROJECT_FOLD_WARN_QUARANTINED_ID_TAKEN.value: '{path}: la línea {line} empieza por {id}, cuyo id canónico está ocupado o es imposible; movida al registro como [{tag}], texto conservado.',
    UIMessage.PROJECT_FOLD_WARN_QUARANTINED_UNPARSED.value: '{path}: la línea {line} no se lee como {shape}, y una fila de solo adición nunca se reescribe; movida al registro como [{tag}], texto conservado.',
    UIMessage.PROJECT_FOLD_WARN_RECORD_RESTORED.value: '{path}: {id} se había eliminado desde el resumen anterior; restaurado tal como estaba.',
    UIMessage.PROJECT_FOLD_WARN_ROW_RESTORED.value: '{path}: la fila {id} se había editado; restaurada, y una fila nueva la corrige.',
    UIMessage.PROJECT_FOLD_WARN_CODE_FIELD_INVALID.value: '{path}: {id} tenía un valor no válido ({fields}); restablecido a lo último que escribió el código (esos campos son del código).',
    UIMessage.PROJECT_FOLD_WARN_CODE_FIELD_CHANGED.value: '{path}: {id} tenía campos modificados ({fields}); restablecido a lo último que escribió el código (esos campos son del código).',
    UIMessage.PROJECT_FOLD_WARN_CONTRADICTION.value: 'Señalado por el resumen: {text}',
    UIMessage.PROJECT_FOLD_WARN_SKIP_INPUT_GONE.value: '{file}: la versión que leyó el resumen ya no existe y sus cambios ya no se aplican; no se escribieron.',
    UIMessage.PROJECT_FOLD_WARN_SKIP_DELETED.value: '{file} se eliminó durante el resumen; no se recreó.',
    UIMessage.PROJECT_FOLD_WARN_SKIP_GONE_CHANGED.value: '{file}: la versión que leyó el resumen ya no existe y el archivo cambió desde entonces; los cambios del resumen no se escribieron.',
    UIMessage.PROJECT_FOLD_WARN_SKIP_OUTSIDE_CHECKS.value: '{file}: se conservó la edición externa; los cambios del resumen no se escribieron (comprobaciones fallidas: {checks}).',
    UIMessage.PROJECT_FOLD_WARN_SKIP_OUTSIDE_LOGS.value: '{file}: se conservó la edición externa; los cambios del resumen no se escribieron (sus líneas de registro son demasiado largas).',
    UIMessage.PROJECT_FOLD_BLOCKED_BASELINE.value: 'La sesión del proyecto {slug} no se puede resumir: falta el estado de sus registros del último resumen, así que no se sabe qué cambió desde entonces. La sesión sigue funcionando y no se pierde nada; el resumen queda detenido hasta que se repare.',
    UIMessage.PROJECT_FOLD_BLOCKED_SIZE.value: 'La sesión del proyecto {slug} no se puede resumir: su archivo de estado y sus registros juntos superan lo que un resumen puede guardar. La sesión sigue y no se pierde nada; acorte los registros más grandes y el resumen volverá a funcionar.',
    UIMessage.PROJECT_FOLD_BLOCKED_WORKSPACE.value: 'La sesión del proyecto {slug} no se pudo resumir: el espacio de trabajo está lleno, o un archivo del proyecto superaría su tamaño máximo. No se pierde nada; el resumen lo intentará de nuevo en la próxima pausa.',
    UIMessage.PROJECT_FOLD_STUCK.value: 'Proyecto {slug}: el último resumen no puede terminar, y reintentarlo no ayudará. La sesión sigue funcionando y no se pierde nada de ella; hasta que el resumen termine, los archivos del proyecto pueden estar actualizados solo en parte.',
    UIMessage.PROJECT_SLACK_ONLY.value: 'Los proyectos viven en canales de Slack. Crea un canal para el proyecto en Slack, invítame y envía el comando allí.',
    UIMessage.PROJECT_UNAVAILABLE.value: 'Los proyectos no están disponibles aquí ahora mismo: los archivos de trabajo no están configurados.',
    UIMessage.PROJECT_CHECK_FAILED.value: 'No pude comprobar este canal ahora mismo. Envía el comando otra vez en un minuto.',
    UIMessage.PROJECT_FAILED.value: 'Algo salió mal y puede que el comando haya quedado a medias. Envía el mismo comando otra vez: completa lo que falta.',
    UIMessage.PROJECT_USAGE.value: 'Cómo usar `$project`:\n- `$project NAME TYPE [MODULE ...]` — crea un proyecto y hace de este canal su espacio de trabajo; TYPE es uno de {types}\n- `$project NAME` — hace de este canal el espacio de trabajo de un proyecto que ya tienes\n- `$project add MODULE` — añade un módulo; MODULE es uno de {modules}\n- `$project` — el proyecto de este canal; `$project list` — todos tus proyectos\n- `$project off` — vuelve a hacer de este canal un chat normal',
    UIMessage.PROJECT_SLUG_INVALID.value: '`{slug}` no puede nombrar un proyecto. Un nombre son letras latinas minúsculas, dígitos y guiones, empieza por una letra o un dígito y tiene como mucho 64 caracteres, por ejemplo `garden-plan`.',
    UIMessage.PROJECT_DM_REFUSED.value: 'Un proyecto necesita un canal propio, no un mensaje directo. Crea un canal de Slack para él, invítame y envía el comando allí.',
    UIMessage.PROJECT_GROUP_DM_REFUSED.value: 'Un proyecto necesita un canal propio, no una conversación de grupo. Crea un canal privado de Slack para él, invítame a mí y a las personas que quieras, y envía el comando allí.',
    UIMessage.PROJECT_PUBLIC_REFUSED.value: 'Este canal es público: cualquiera en el espacio de trabajo puede encontrarlo y leerlo, y el espacio de trabajo de un proyecto contiene los archivos y la conversación de tu proyecto. Crea un canal privado para el proyecto, invítame y envía el comando allí.',
    UIMessage.PROJECT_SHARED_REFUSED.value: 'Este canal está compartido con otra organización, así que lo leen personas de fuera de tu espacio de trabajo. El espacio de trabajo de un proyecto debe quedarse dentro de tu espacio: crea un canal privado que no esté compartido, invítame y envía el comando allí.',
    UIMessage.PROJECT_PRIMARY_REFUSED.value: 'Este es tu chat principal: aquí llegan tus recordatorios, revisiones diarias y alertas, así que no puede convertirse en el espacio de trabajo de un proyecto. Crea un canal para el proyecto, o envía primero `$primary` en el chat donde deban llegar en su lugar.',
    UIMessage.PROJECT_NO_PRIMARY_REFUSED.value: 'Primero elige tu chat principal. Los recordatorios, las revisiones diarias y las alertas necesitan un chat fuera del canal del proyecto: otras personas que invites leen el canal del proyecto, y sin un chat principal llegarían allí. Envía `$primary` en tu chat principal (tus mensajes directos conmigo, por ejemplo) y luego envía este comando aquí otra vez.',
    UIMessage.PROJECT_OTHERS_PRIMARY_REFUSED.value: 'Alguien en este canal lo ha elegido como su chat principal: aquí llegan sus recordatorios y alertas. No puede convertirse en el espacio de trabajo de un proyecto. Crea un canal privado nuevo para el proyecto, invítame y envía el comando allí.',
    UIMessage.PROJECT_STILL_BOUND.value: 'Este canal sigue siendo el espacio de trabajo del proyecto `{slug}`: no se ha cambiado nada. Envía aquí `$project off` para volver a hacerlo un chat normal.',
    UIMessage.PROJECT_LEFT_UNBOUND.value: 'El proyecto `{slug}` se conserva, pero ahora ningún canal es su espacio de trabajo. Envía `$project {slug}` en un canal privado creado para él.',
    UIMessage.PROJECT_AGENT_CHANNEL_REFUSED.value: 'Este canal está vinculado a un agente. Envía primero `$agent off` y luego otra vez el comando `$project`.',
    UIMessage.PROJECT_NOT_OWNER.value: 'Este canal es el espacio de trabajo del proyecto de otra persona: solo su dueño puede cambiarlo.',
    UIMessage.PROJECT_CHANNEL_TAKEN.value: 'Este canal ya es el espacio de trabajo del proyecto `{slug}`, y un canal mantiene su único proyecto. Crea otro canal para `{other}`.',
    UIMessage.PROJECT_TYPE_REQUIRED.value: 'Todavía no hay ningún proyecto `{slug}`. Para crearlo, añade su tipo: `$project {slug} TYPE`, donde TYPE es uno de {types}. `$help` los explica.',
    UIMessage.PROJECT_TYPE_UNKNOWN.value: '`{type}` no es un tipo de proyecto. Usa uno de {types}.',
    UIMessage.PROJECT_CREATE_REFUSED.value: 'El proyecto no se ha creado: {reason}',
    UIMessage.PROJECT_FOLDER_TAKEN.value: 'El proyecto no se ha creado: tus archivos de trabajo ya tienen una carpeta `projects/{slug}/` que no pertenece a ningún proyecto. Elige otro nombre, o pídeme primero que mueva esos archivos.',
    UIMessage.PROJECT_CREATED.value: 'El proyecto `{slug}` (`{template}`) está creado, y este canal es su espacio de trabajo a partir de ahora. Lo que se dice aquí se queda en el proyecto y no pasa a tu memoria; guardo los archivos del proyecto en `projects/{slug}/` de tus archivos de trabajo.',
    UIMessage.PROJECT_BOUND.value: 'Este canal es ahora el espacio de trabajo del proyecto `{slug}` (`{template}`). La conversación sigue donde se quedó.',
    UIMessage.PROJECT_MOVED.value: 'El proyecto `{slug}` (`{template}`) se ha movido aquí desde <#{old_channel}>, que vuelve a ser un chat normal. La conversación sigue donde se quedó.',
    UIMessage.PROJECT_ALREADY_BOUND.value: 'Este canal ya es el espacio de trabajo del proyecto `{slug}`.',
    UIMessage.PROJECT_MEMBERS.value: 'Además de ti y de mí, hay {count} miembros en este canal (personas y aplicaciones), y cada uno de ellos lee lo que escribo aquí. Los mensajes de quienes pueden usarme se guardan como contexto del proyecto; solo te respondo a ti.',
    UIMessage.PROJECT_MEMBERS_NONE.value: 'Ahora mismo solo estamos tú y yo en este canal. Quien invites más tarde leerá lo que escribo aquí; los mensajes de quienes pueden usarme se guardan como contexto del proyecto, y solo te respondo a ti.',
    UIMessage.PROJECT_ARGS_IGNORED.value: 'El proyecto `{slug}` ya existe como `{template}`, así que el tipo y los módulos que diste no se han aplicado. Añade un módulo con `$project add MODULE`.',
    UIMessage.PROJECT_HISTORY_HANDED_OFF.value: 'Los {count} mensajes anteriores de este canal han pasado a tu memoria, como desde cualquier chat.',
    UIMessage.PROJECT_HISTORY_HANDOFF_FAILED.value: 'Los mensajes anteriores de este canal no se han podido pasar a tu memoria ahora mismo; se conservan. Envía aquí el mismo comando `$project` otra vez para reintentarlo.',
    UIMessage.PROJECT_NOT_BOUND.value: 'Este canal no es el espacio de trabajo de un proyecto. `$project list` muestra tus proyectos; `$project NAME` hace de este canal el espacio de trabajo de uno de ellos.',
    UIMessage.PROJECT_STATUS.value: 'Este canal es el espacio de trabajo del proyecto `{slug}` (`{template}`). Sus archivos están en `projects/{slug}/` de tus archivos de trabajo. Funciona con `{model}`.',
    UIMessage.PROJECT_LIST.value: 'Tus proyectos:\n{projects}\n\nTipos para un proyecto nuevo: {types}. Módulos: {modules}. Crea uno en un canal hecho para él: `$project NAME TYPE [MODULE ...]`.',
    UIMessage.PROJECT_LIST_ITEM.value: '- `{slug}` (`{template}`) — {channel}',
    UIMessage.PROJECT_LIST_NO_CHANNEL.value: 'sin canal',
    UIMessage.PROJECT_LIST_EMPTY.value: 'ninguno todavía',
    UIMessage.PROJECT_LIST_PRIMARY_ONLY.value: '`$project list` nombra todos tus proyectos y sus canales, así que solo responde en tu chat principal. Envíalo allí.',
    UIMessage.PROJECT_LIST_NO_PRIMARY.value: '`$project list` solo responde en tu chat principal, y todavía no has elegido uno. Envía `$primary` en tu chat principal (tus mensajes directos conmigo, por ejemplo) y luego `$project list` allí.',
    UIMessage.PROJECT_ADD_FOLD_PENDING.value: 'La sesión del proyecto `{slug}` se está resumiendo ahora mismo. Envía el mismo comando otra vez en unos minutos, cuando haya terminado.',
    UIMessage.PROJECT_ADD_REFUSED.value: 'El módulo no se ha añadido: {reason}',
    UIMessage.PROJECT_ADD_FILE_EXISTS.value: 'El módulo no se ha añadido: el proyecto ya tiene un archivo `{path}`. Primero cambia el nombre de ese archivo o quítalo (puedes pedírmelo) y luego vuelve a pegar el comando de la propuesta (o envía `$project add` otra vez).',
    UIMessage.PROJECT_ADD_CHANGED.value: 'El proyecto cambió mientras se añadía el módulo. Envía el mismo comando otra vez.',
    UIMessage.PROJECT_MODULE_ADDED.value: 'El módulo `{module}` se ha añadido al proyecto `{slug}`; sus archivos: {files}. Sigo sus reglas desde tu próximo mensaje, y el próximo resumen del proyecto las lee.',
    UIMessage.PROJECT_UNBOUND.value: 'Este canal vuelve a ser un chat normal. El proyecto `{slug}` y sus archivos se quedan; la conversación mantenida aquí se está resumiendo en ellos ahora. `$project {slug}` en cualquier canal lo vuelve a abrir.',
    UIMessage.PROJECT_UNBOUND_FOLD_NOT_QUEUED.value: 'Este canal vuelve a ser un chat normal. El proyecto `{slug}` y sus archivos se quedan, y también la conversación mantenida aquí: no se ha podido resumir en los archivos ahora mismo, no se pierde nada, y el próximo resumen del proyecto la recoge. `$project {slug}` en cualquier canal lo vuelve a abrir.',
    UIMessage.PROJECT_TALK_INSTEAD.value: "`$project {word}` no es un comando: dime en el canal del proyecto qué quieres cambiar y te lo propondré para que lo confirmes con un clic.",
    UIMessage.PROJECT_NEW_DRAFT_HERE.value: "Propuesta: un proyecto nuevo `{slug}`, con este canal como su sala de trabajo. El archivo de arriba es su sección {heading} tal como la escribiría. No se crea nada hasta que pulses «Crear el proyecto aquí» o pegues el comando que sigue.",
    UIMessage.PROJECT_NEW_DRAFT_NO_CHANNEL.value: "Propuesta: un proyecto nuevo `{slug}`, por ahora sin canal. El archivo de arriba es su sección {heading} tal como la escribiría. No se crea nada hasta que pulses «Crear sin canal» o pegues el comando que sigue. Más adelante, en un canal privado nuevo hecho para él, dime que ese canal es para este proyecto.",
    UIMessage.PROJECT_NEW_TYPE_LINE.value: "Tipo: {type}. Por qué: {reason}",
    UIMessage.PROJECT_NEW_MODULES_LINE.value: "Módulos: {modules}. Por qué: {reason}",
    UIMessage.PROJECT_NEW_MODULES_NONE.value: "ninguno",
    UIMessage.PROJECT_NEW_MODEL_LINE.value: "Modelo: {model}; coste {cost}{ratio}. Por qué: {reason}",
    UIMessage.PROJECT_COST_LOW.value: "bajo",
    UIMessage.PROJECT_COST_MEDIUM.value: "medio",
    UIMessage.PROJECT_COST_HIGH.value: "alto",
    UIMessage.PROJECT_COST_VERY_HIGH.value: "muy alto",
    UIMessage.PROJECT_COST_UNKNOWN.value: "desconocido",
    UIMessage.PROJECT_BIND_DRAFT.value: "Propuesta: convertir este canal en la sala de trabajo de tu proyecto `{slug}`. Por qué: {reason} No cambia nada hasta que pulses «Vincular aquí» o pegues el comando que sigue.",
    UIMessage.PROJECT_CREATE_HERE_BUTTON.value: "Crear el proyecto aquí",
    UIMessage.PROJECT_CREATE_NO_CHANNEL_BUTTON.value: "Crear sin canal",
    UIMessage.PROJECT_BIND_HERE_BUTTON.value: "Vincular aquí",
    UIMessage.PROJECT_CREATED_NO_CHANNEL.value: "El proyecto `{slug}` (`{template}`) está creado, sin canal; sus archivos están en `projects/{slug}/` de tus archivos de trabajo. Para trabajar en él, crea un canal privado, invítame y dime que ese canal es para este proyecto.",
    UIMessage.PROJECT_PROPOSAL_STALE.value: "No se ha hecho: esta propuesta está desfasada, una más reciente la sustituyó. Usa la última o pídemelo otra vez.",
    UIMessage.PROJECT_PROPOSAL_EXISTS.value: "No se ha creado: ya tienes un proyecto `{slug}`. Pídeme que convierta este canal en su sala de trabajo, o que proponga otro nombre.",
    UIMessage.PROJECT_PROPOSAL_NO_PROJECT.value: "No se ha hecho: ya no tienes ningún proyecto `{slug}`.",
    UIMessage.PROJECT_PROPOSAL_CHANGED.value: "No se ha hecho, algo cambió desde la propuesta: {reason}. Pídeme una nueva.",
    UIMessage.PROJECT_ATTACH_DRAFT.value: "Propuesta para el proyecto `{slug}`: añadir el módulo `{module}`. Por qué: {reason} No cambia nada hasta que pulses «Añadir módulo» o pegues el comando que sigue.",
    UIMessage.PROJECT_DETACH_DRAFT.value: "Propuesta para el proyecto `{slug}`: quitar el módulo `{module}`. Por qué: {reason}\nLo que se queda: sus archivos ({files}), como archivos normales que ya no mantengo.\nLo que se va: sus secciones del estado del proyecto ({sections}), en el próximo resumen.\nSi lo añades otra vez más adelante, recupero sus archivos si todavía se leen correctamente. No cambia nada hasta que pulses «Quitar módulo» o pegues el comando que sigue.",
    UIMessage.PROJECT_MODEL_DRAFT.value: "Propuesta para el proyecto `{slug}`: usar {model} en lugar de {current}; coste {cost}{ratio}. Por qué: {reason}\nLo que cambias: {trade_off}\nCoste único: el primer mensaje con el nuevo modelo lee toda la conversación del proyecto desde cero, sin reutilizar nada de los mensajes anteriores, así que ese mensaje cuesta más de lo habitual. El cambio se aplica desde tu próximo mensaje. No cambia nada hasta que pulses «Cambiar» o pegues el comando que sigue.",
    UIMessage.PROJECT_MODEL_FRESH_LINE.value: "«Cambiar y empezar de nuevo» primero resume la conversación hasta ahora en los archivos del proyecto, como `$new`, y cambia de modelo cuando termina, para que el nuevo modelo trabaje desde los archivos y no desde toda la conversación.",
    UIMessage.PROJECT_UNBIND_DRAFT.value: "Propuesta: que este canal vuelva a ser un chat normal. El proyecto `{slug}` y sus archivos se quedan, y la conversación mantenida aquí se resume en ellos, ahora o en el próximo resumen del proyecto. Para abrirlo otra vez, envía `$project {slug}` en otro canal, o dime allí que el canal es para él. Por qué: {reason} No cambia nada hasta que pulses «Desvincular» o pegues el comando que sigue.",
    UIMessage.PROJECT_ATTACH_BUTTON.value: "Añadir módulo",
    UIMessage.PROJECT_DETACH_BUTTON.value: "Quitar módulo",
    UIMessage.PROJECT_SWITCH_BUTTON.value: "Cambiar",
    UIMessage.PROJECT_SWITCH_FRESH_BUTTON.value: "Cambiar y empezar de nuevo",
    UIMessage.PROJECT_UNBIND_BUTTON.value: "Desvincular",
    UIMessage.PROJECT_MODULE_REMOVED.value: "El módulo `{module}` se ha quitado del proyecto `{slug}`. Sus archivos se quedan como archivos normales; sus secciones salen del estado del proyecto en el próximo resumen. Dejo de seguir sus reglas desde tu próximo mensaje.",
    UIMessage.PROJECT_MODEL_SWITCHED.value: "El proyecto `{slug}` usa {model} desde tu próximo mensaje.",
    UIMessage.PROJECT_MODEL_SWITCHED_FRESH.value: "Proyecto `{slug}`: la conversación hasta ahora se está resumiendo en sus archivos; cuando termine, usará {model}, y te lo diré aquí.",
    UIMessage.PROJECT_MODEL_FROM_NOW.value: "Desde este mensaje: {model}.",
    UIMessage.PROJECT_MODEL_NOT_SWITCHED.value: "No se pudo resumir la conversación del proyecto `{slug}`, así que no cambió a {model} y sigue usando su modelo actual. Pídemelo otra vez para cambiar.",
    UIMessage.PROJECT_MODEL_SWITCHED_NOT_FRESH.value: "El proyecto `{slug}` usa {model} desde tu próximo mensaje. El nuevo comienzo no se hizo: la conversación no se pudo resumir ahora, así que el nuevo modelo la lee entera.",
    UIMessage.PROJECT_RATIO_CLAUSE.value: ", {ratio} el precio de tu ajuste principal",
    UIMessage.PROJECT_PROPOSAL_MODULES_CHANGED.value: "No se ha hecho: los módulos del proyecto `{slug}` cambiaron desde esta propuesta. Pídemelo otra vez si todavía lo quieres.",
    UIMessage.PROJECT_PROPOSAL_MODEL_CHANGED.value: "No se ha hecho: el modelo del proyecto `{slug}` cambió desde esta propuesta. Pídemelo otra vez si todavía lo quieres.",
    UIMessage.PROJECT_PROPOSAL_NOT_HERE.value: "No se ha hecho: este canal ya no es la sala de trabajo del proyecto `{slug}`.",
    UIMessage.PROJECT_CHANGE_FOLD_PENDING.value: "La sesión del proyecto `{slug}` se está resumiendo ahora mismo. Pulsa el botón otra vez en unos minutos, cuando haya terminado.",
    UIMessage.PROJECT_ADD_FILE_UNREADABLE.value: "El módulo no se ha añadido: el proyecto ya tiene un archivo `{path}`, y no se lee como un archivo de este módulo ({reason}). Primero corrige o mueve ese archivo (puedes pedírmelo) y luego vuelve a pegar el comando que vino con la propuesta (o envía `$project add` otra vez).",
    UIMessage.PROJECT_LIST_ARCHIVED.value: "Proyectos cerrados:\n{projects}",
    UIMessage.PROJECT_LIST_ARCHIVED_ITEM.value: "- `{slug}` (`{template}`) — cerrado el {date} como `{outcome}`",
    UIMessage.PROJECT_CLOSE_DRAFT.value: "Propuesta: cerrar el proyecto `{slug}` como `{outcome}`. Por qué: {reason}\nLo que se queda: sus archivos en `projects/{slug}/`, que sigo pudiendo leer, y su nombre, que ningún proyecto nuevo toma.\nLo que cambia: su canal, si lo tiene, vuelve a ser un chat normal, y la conversación mantenida allí se resume una última vez en sus archivos, con cómo terminó el proyecto.\nPara volver a abrirlo más adelante, dime en un canal creado para él que ese canal es para este proyecto. No cambia nada hasta que pulses «Cerrar proyecto» o pegues el comando que sigue.",
    UIMessage.PROJECT_CLOSE_BUTTON.value: "Cerrar proyecto",
    UIMessage.PROJECT_CLOSED.value: "El proyecto `{slug}` está cerrado como `{outcome}`. Sus archivos se quedan en `projects/{slug}/`, donde sigo pudiendo leerlos, y ningún proyecto nuevo toma su nombre. Su canal, si tenía uno, vuelve a ser un chat normal, y la conversación mantenida allí se está resumiendo una última vez en sus archivos. Para volver a abrirlo, dime en un canal creado para él que ese canal es para este proyecto.",
    UIMessage.PROJECT_CLOSED_FOLD_NOT_QUEUED.value: "El proyecto `{slug}` está cerrado como `{outcome}`. Sus archivos se quedan en `projects/{slug}/`, donde sigo pudiendo leerlos, y ningún proyecto nuevo toma su nombre. Su canal, si tenía uno, vuelve a ser un chat normal. Su última conversación no se ha podido resumir en sus archivos ahora mismo; sigue guardada en el proyecto. Para volver a abrirlo, dime en un canal creado para él que ese canal es para este proyecto.",
    UIMessage.PROJECT_IS_ARCHIVED.value: "El proyecto `{slug}` está cerrado. Para volver a trabajar en él, dime en este canal que es para ese proyecto, y te propondré volver a abrirlo aquí.",
    UIMessage.PROJECT_PROPOSAL_ARCHIVED.value: "No se ha hecho: el proyecto `{slug}` está cerrado.",
    UIMessage.PROJECT_REOPEN_DRAFT.value: "Propuesta: volver a abrir tu proyecto cerrado `{slug}`, con este canal como su sala de trabajo. Por qué: {reason} No cambia nada hasta que pulses «Abrir aquí» o pegues el comando que sigue.",
    UIMessage.PROJECT_REOPEN_BUTTON.value: "Abrir aquí",
    UIMessage.PROJECT_REOPENED.value: "El proyecto `{slug}` vuelve a estar abierto; su estado en sus archivos sigue lo que digas aquí, a partir de su próximo resumen.",
    UIMessage.PROJECT_CLOSED_REMINDERS.value: "El proyecto `{slug}` está cerrado, y estos recordatorios suyos siguen activos; seguirán saltando aquí tal como están:\n{reminders}\nDime cuáles mantener, mover o cancelar.",
    UIMessage.PROJECT_CLOSED_REMINDER_ONCE.value: "- {text}: {when}, una vez",
    UIMessage.PROJECT_CLOSED_REMINDER_REPEATS.value: "- {text}: próximo {when}, se repite {recurrence}",
    UIMessage.PROJECT_TEXT_DRAFT_TURN.value: 'Borrador: {part} del proyecto {slug}. El texto nuevo completo está en el archivo de arriba. Aún no ha cambiado nada: solo se guarda si pulsas Guardar o pegas el comando que sigue.',
    UIMessage.PROJECT_TEXT_DRAFT_FOLD.value: 'El resumen del proyecto {slug} propone un texto nuevo: {part}. El texto completo está en el archivo de arriba. No ha cambiado nada: solo se guarda si pulsas Guardar o pegas el comando que sigue.',
    UIMessage.PROJECT_TEXT_REASON_LINE.value: 'Por qué: {reason}',
    UIMessage.PROJECT_TEXT_PART_BRIEF.value: 'sección {heading}',
    UIMessage.PROJECT_TEXT_PART_RULES.value: 'reglas (rules.md)',
    UIMessage.PROJECT_DRAFT_SAVE_BUTTON.value: 'Guardar',
    UIMessage.PROJECT_TEXT_SAVED.value: 'Guardado: {part} del proyecto `{slug}` rige desde tu próximo mensaje.',
    UIMessage.PROJECT_TEXT_SAVED_NEXT_FOLD.value: 'Guardado en los archivos del proyecto `{slug}`: {part}. Ahora mismo se está haciendo el resumen del proyecto; seguiré el texto nuevo en cuanto termine.',
    UIMessage.PROJECT_DRAFT_NOT_FOUND.value: 'No hay ningún borrador con este código: ya se guardó, caducó o el código es incorrecto.',
    UIMessage.PROJECT_TEXT_STALE.value: 'No guardado: {part} del proyecto `{slug}` cambió después de este borrador. Pídeme uno nuevo.',
    UIMessage.PROJECT_TEXT_NO_PROJECT.value: 'No guardado: el proyecto `{slug}` no tiene canal ahora. Ábrelo con `$project {slug}` en su canal y vuelve a pedirme el borrador.',
    UIMessage.PROJECT_DRAFT_REJECTED.value: 'No guardado: el borrador no pasó el control de seguridad.',
    UIMessage.PROJECT_DRAFT_UNAVAILABLE.value: 'No se pudo guardar el borrador ahora mismo. Inténtalo de nuevo en un rato.',
    UIMessage.PROJECT_DRAFT_DELIVERY_FAILED.value: 'No se te pudo mostrar el borrador completo, así que no se puede guardar. Pídemelo otra vez.',
    UIMessage.PROJECT_FOLD_WARN_DRAFT_DROPPED.value: 'el texto propuesto ({part}) no se te envió: {reason}',
    UIMessage.PROJECT_SETTINGS_UNREADABLE.value: 'No se pudo leer la configuración de este proyecto, así que tu mensaje no tuvo respuesta. Inténtalo de nuevo en un momento.',
    UIMessage.AGENT_BOUND_TURN_REFUSED.value: "El agente de este canal ya no está disponible en tu perfil. Envía `$agent off` para devolver el canal al asistente principal.",
    UIMessage.GEO_DM_ONLY.value: "Las ubicaciones solo se pueden compartir en tus mensajes directos conmigo. Envía $geo allí.",
    UIMessage.GEO_USE_TELEGRAM_PIN.value: "En Telegram, comparte tu ubicación desde el menú 📎: Ubicación, y luego envía tu ubicación actual.",
    UIMessage.GEO_TELEGRAM_VENUE.value: "Un lugar elegido de la lista no se guarda como tu ubicación. Para compartir dónde estás, envía tu ubicación actual.",
    UIMessage.GEO_TELEGRAM_LIVE.value: "Una ubicación en tiempo real no se guarda. Para compartir dónde estás, envía tu ubicación actual una vez.",
    UIMessage.GEO_PAGE_LOCATING.value: "Obteniendo tu ubicación…",
    UIMessage.GEO_PAGE_SAVED.value: "Ubicación guardada: {address} (±{accuracy} m)",
    UIMessage.GEO_PAGE_SAVED_NO_ADDRESS.value: "Ubicación guardada; no se encontró ninguna dirección (±{accuracy} m).",
    UIMessage.GEO_PAGE_QUESTION_SENT.value: "Tu pregunta se envió; la respuesta llega al chat.",
    UIMessage.GEO_PAGE_QUESTION_NOT_SENT.value: "La ubicación se guardó, pero tu pregunta no se envió. Hazla de nuevo en el chat.",
    UIMessage.GEO_PAGE_DENIED.value: "El acceso a la ubicación está desactivado para este navegador o aplicación.",
    UIMessage.GEO_PAGE_DENIED_HOWTO.value: "Para activarlo, abre los ajustes del sistema, busca esta aplicación o navegador y permite la ubicación. Luego toca Reintentar.",
    UIMessage.GEO_PAGE_UNAVAILABLE.value: "No se pudo obtener una ubicación.",
    UIMessage.GEO_PAGE_RETRY.value: "Reintentar",
    UIMessage.GEO_PAGE_GONE.value: "Este enlace ya no es válido. Envía $geo de nuevo.",
    UIMessage.GEO_PAGE_NOT_SAVED.value: "La ubicación no se guardó. Envía $geo de nuevo.",
    UIMessage.DEVICE_SIGN_IN_NOTICE.value: "Nuevo inicio de sesión: {platform_hint}, {time}, con Google. ¿No fuiste tú? Envía `$devices off`.",
    UIMessage.DEVICES_UNAVAILABLE.value: "La lista de dispositivos no está disponible ahora mismo.",
    UIMessage.DEVICES_USAGE.value: "`$devices` muestra los dispositivos con sesión iniciada en tu Cabinet; `$devices off` cierra todas.",
    UIMessage.DEVICES_LIST_HEADER.value: "Dispositivos con sesión iniciada en tu Cabinet ({count}):",
    UIMessage.DEVICES_LIST_EMPTY.value: "Ningún dispositivo tiene sesión iniciada en tu Cabinet.",
    UIMessage.DEVICES_LIST_LINE.value: "• {label} ({auth_kind}) — inicio {created}, último uso {last_used}",
    UIMessage.DEVICES_OFF_DONE.value: "Sesión cerrada en {count} dispositivo(s). El próximo acceso al Cabinet requiere un nuevo inicio de sesión con Google.",
    UIMessage.DEVICES_CHECKLIST.value: "Si se pierde un teléfono:\n1. Envía `$devices off` (hecho).\n2. Quita el teléfono de tu cuenta de Apple o Google.\n3. Cierra las sesiones de Telegram y Slack del teléfono en esas aplicaciones.",
    UIMessage.PASSKEY_ADDED_NOTICE.value: "Llave de acceso añadida: {label}, {time}. Ahora inicia sesión en tu Cabinet. ¿No fuiste tú? Envía `$devices off`.",
    UIMessage.PASSKEY_REMOVED_NOTICE.value: "Llave de acceso eliminada: {label}, {time}. Ya no inicia sesión en tu Cabinet.",
    UIMessage.MCP_CONNECTOR_APPROVED_NOTICE.value: "Conector aprobado: {client}, {time}. Ahora tiene acceso a tu alekbot. ¿No fuiste tú? Envía `$devices off`.",
    UIMessage.CHAT_ACCOUNT_LINKED_NOTICE.value: "Nueva cuenta de {platform} vinculada, {time}. Ahora puede hablar con tu alekbot en tu nombre. ¿No fuiste tú? Desconéctala en el Cabinet (Ajustes → Conexiones) y envía `$devices off`.",
    UIMessage.PHONE_NUMBER_LINKED_NOTICE.value: "Nuevo número de teléfono vinculado, {time}. Sus llamadas ahora llegan a tu alekbot en tu nombre. ¿No fuiste tú? Desconéctalo en el Cabinet (Ajustes → Conexiones) y envía `$devices off`.",
    UIMessage.FACTS_PIN_SET_NOTICE.value: "PIN de los hechos establecido, {time}. La pestaña de hechos ahora lo pide. ¿No fuiste tú? Envía `$devices off`.",
    UIMessage.FACTS_PIN_REMOVED_NOTICE.value: "PIN de los hechos eliminado, {time}. La pestaña de hechos ahora se abre sin PIN. ¿No fuiste tú? Envía `$devices off`.",
    UIMessage.FACTS_PIN_RESET_REQUESTED_NOTICE.value: "Se solicitó restablecer el PIN de los hechos desde {platform_hint}. Se aplicará el {time}. ¿No fuiste tú? Envía `$pin cancel`.",
    UIMessage.FACTS_PIN_RESET_DONE_NOTICE.value: "Tu PIN de los hechos se restableció, {time}. La pestaña de hechos se abre sin PIN hasta que definas uno nuevo.",
    UIMessage.ACCOUNT_LOCKED_DURESS_NOTICE.value: "Tu cuenta está bloqueada (código de coacción). Solo el administrador puede desbloquearla.",
    UIMessage.ACCOUNT_LOCKED_PIN_ATTEMPTS_NOTICE.value: "Tu cuenta está bloqueada (cinco PIN de los hechos incorrectos). Solo el administrador puede desbloquearla.",
    UIMessage.ACCOUNT_LOCKED_OPERATOR_NOTICE.value: "Tu cuenta está bloqueada por el administrador. Solo el administrador puede desbloquearla.",
    UIMessage.FACTS_PIN_CHAT_NO_PIN.value: "Tu cuenta no tiene un PIN de los hechos, así que este código no se comprobó. Puedes definir un PIN en los ajustes del Cabinet.",
    UIMessage.FACTS_PIN_CHAT_REAL_PIN.value: "Ese es tu PIN de los hechos. En el chat no hace nada, y ahora está en el historial de este chat: cámbialo en los ajustes del Cabinet.",
    UIMessage.FACTS_PIN_CHAT_WRONG.value: "Código incorrecto (quedan {left}).",
    UIMessage.FACTS_PIN_CHAT_LOCKED.value: "Tu cuenta está bloqueada. Solo el administrador puede desbloquearla.",
    UIMessage.FACTS_PIN_CHAT_UNAVAILABLE.value: "No se pudo comprobar el código ahora. Inténtalo más tarde.",
    UIMessage.FACTS_PIN_RESET_CANCELLED.value: "Se canceló el restablecimiento del PIN de los hechos. Tu PIN sigue igual.",
    UIMessage.FACTS_PIN_NO_RESET_PENDING.value: "No hay ningún restablecimiento del PIN de los hechos pendiente.",
    UIMessage.FACTS_PIN_USAGE.value: "Envía `$pin cancel` para cancelar un restablecimiento pendiente del PIN de los hechos.",
    UIMessage.MEMORY_INBOX_CANDIDATES.value: 'Hay elementos nuevos de tus asistentes esperando tu revisión: {count}. Están en el Cabinet, en Memoria: nada llega a tu memoria si no lo confirmas.',
    UIMessage.MEMORY_INBOX_CANDIDATES_FROM.value: 'Hay elementos nuevos de *{source}* esperando tu revisión: {count}. Están en el Cabinet, en Memoria: nada llega a tu memoria si no lo confirmas.',
}
