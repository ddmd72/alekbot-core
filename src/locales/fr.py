"""
French UI messages library. Style: ironic, warm, slightly self-deprecating — same as uk/en.

RFC: docs/10_rfcs/MULTILINGUAL_SUPPORT_RFC.md §14
"""
from typing import Dict, List, Optional
from ..domain.ui_messages import StatusType, UIMessage


ENTERTAINMENT_INTROS: List[str] = [
    "Divertis-toi pendant que je fouille le web",
    "Pendant que je cherche — prends une pause ironique",
    "Occupe ton cerveau pendant que le mien cherche",
    "Une petite pause factuelle pendant que je googlelise",
    "Détends-toi, c'est une recherche, pas un vol pour Mars",
    "Garde cette petite histoire pendant que je suis en route",
    "Pendant que je farfouille — un mini-dessert pour toi",
]

FILE_FALLBACK_IMAGE    = "Qu'y a-t-il sur cette photo?"
FILE_FALLBACK_VIDEO    = "Que se passe-t-il dans cette vidéo?"
FILE_FALLBACK_PDF      = "Parle-moi de ce document"
FILE_FALLBACK_DOCUMENT = "Qu'y a-t-il dans ce fichier?"
FILE_FALLBACK_GENERIC  = "Regarde ce fichier"

FR_MESSAGES: Dict[str, List[str]] = {
    StatusType.THINKING.value: [
        "Je réfléchis à votre question... c'est douloureux",
        "Synchronisation des neurones en cours",
        "Consultation de mes profondeurs cognitives",
        "Construction de chaînes logiques... espérons qu'elles tiennent",
        "Activation des modules cognitifs à plein régime",
        "J'essaie de ne pas surchauffer face à vos idées brillantes",
        "Consultation du noyau de ma personnalité",
        "Je rassemble mes pensées (elles s'éparpillent)",
        "Je pèse les options... la plupart sont bêtes, je cherche la maligne",
        "Je feuillette mon manuel intérieur 'Comment paraître intelligent'",
        "Je chauffe mes circuits à température de service",
        "Je réfléchis si fort qu'on entend mon ventilateur",
        "Je consulte mon subconscient... il se tait, comme d'habitude",
        "Je coupe le mode 'paresseux', j'active le mode 'génie'",
        "J'invoque la muse... elle est encore en pause clope",
        "Je calcule la réponse dans 47 univers parallèles",
        "Je dépoussière mes algorithmes",
        "Je médite sur votre requête comme un vrai moine",
        "Je redémarre mon bon sens... presque prêt",
        "Je cherche une réponse digne de votre question",
        "Je marque une pause pour l'effet dramatique",
        "Encore une seconde... je suis presque un génie",
        "Je déroule les scénarios où je ne me trompe pas",
    ],
    StatusType.SEARCHING_MEMORY.value: [
        "Je fouille vos archives... ça devrait être quelque part",
        "Plongée dans l'océan de vos souvenirs",
        "Interrogation de mon bibliothécaire intérieur",
        "Extraction de souvenirs des recoins les plus sombres",
        "Inventaire de vos connaissances en cours",
        "Je cherche une aiguille dans votre pile de mémoire",
        "Je feuillette vos archives mentales",
    ],
    StatusType.SEARCHING_WEB.value: [
        "Je plonge dans l'internet sauvage... croisez les doigts",
        "Je googlelise comme si ma vie en dépendait",
        "Exploration des horizons numériques",
        "Consultation des esprits savants du réseau",
        "Je chasse les faits frais sur le web",
        "Je me fraie un chemin dans le bruit informationnel",
        "En quête de réponses dans la toile mondiale",
    ],
    StatusType.PROCESSING_FILE.value: [
        "Analyse de vos fichiers en cours",
        "Décomposition du document en atomes",
        "Étude de vos pièces jointes",
    ],
    StatusType.ERROR.value: [
        "Aïe! Mes neurones se sont emmêlés",
        "Quelque chose s'est mal passé... probablement Mercure rétrograde",
        "Une erreur s'est produite, mais je m'en remettrai (un jour)",
        "Mon processeur interne dit 'oups'",
        "Il semble que j'aie trop compliqué les choses",
        "Le système est tombé dans une crise existentielle",
        "Erreur 404 : Mon cerveau est introuvable",
    ],
}


def get_message(status_type: StatusType, overrides: Optional[Dict[str, List[str]]] = None) -> List[str]:
    if overrides and status_type.value in overrides:
        return overrides[status_type.value]
    return FR_MESSAGES.get(status_type.value, ["Traitement..."])
# Fixed single-string UI messages (see domain.ui_messages.UIMessage)
UI_STRINGS: Dict[str, str] = {
    UIMessage.RESPONSE_READY.value: "✅ Réponse prête.",
    UIMessage.RESPONSE_TRUNCATED_SUFFIX.value: "\n\n... (réponse tronquée)",
    UIMessage.EMPTY_MODEL_RESPONSE.value: "*(réponse vide du modèle)*",
    UIMessage.UNKNOWN_COMMAND.value: "Commande inconnue : `{command}`\nToutes les commandes : `$help`",
    UIMessage.COMMANDS_HELP.value: """# Commandes
Envoie toi-même une commande, comme message à part commençant par `$` : elle s'exécute tout de suite, sans que je réfléchisse. Je ne peux pas exécuter une commande à ta place — je peux seulement te dire laquelle envoyer.

## Mémoire
- `$memory save CODE` — enregistre les faits que j'ai proposés à partir d'un document, d'un fichier, d'un e-mail ou d'un résultat de recherche. Le code arrive avec ma liste ; rien n'est enregistré tant que tu ne l'envoies pas.
- `$consolidate` — envoie tout de suite la partie la plus ancienne de l'historique de ce chat dans la mémoire, sans attendre, et te dit comment cela s'est passé (cela peut prendre quelques minutes). Ces messages quittent ensuite l'historique de ce chat. La mémoire se remplit de toute façon en arrière-plan ; utilise-la quand tu veux que ce que tu m'as dit soit connu plus vite dans tes autres chats et dans les appels.

## Compétences
- `$skill list` — tes compétences enregistrées et celles intégrées.
- `$skill save CODE` — confirme une compétence que j'ai rédigée ; le code arrive avec le brouillon.
- `$skill delete NAME` — supprime une de tes compétences.

## Drive
- `$drive-notes erase-all` — efface définitivement tout ce que tu m'as dit sur tes fichiers, avec son historique. Je réponds d'abord par une commande de confirmation ; renvoie-la pour effacer. Pour que j'oublie ce que tu as dit sur un seul fichier, demande-le-moi simplement : j'envoie la commande de confirmation pour ce fichier de la même façon.

## Chats et notifications
- `$primary` — fait de ce chat celui où arrivent les rappels, les revues quotidiennes et les alertes. Utilise-la quand ils arrivent au mauvais endroit. Un chat lié à un agent ou à un projet ne peut pas être principal.
- `$agent list` — les agents auxquels un chat peut être lié.
- `$agent NAME` — lie ce chat à un agent : chaque message lui va directement, sans passer par moi. Pratique pour un chat dédié — un chercheur, par exemple. Ce que tu écris dans un chat lié n'entre pas dans ta mémoire.
- `$agent` — indique si ce chat est lié ; `$agent off` supprime le lien.
- `$new` (ou `$reset`) — dans un canal Slack lié à un agent, ouvre un nouveau sujet : l'agent ne voit plus les messages au-dessus. Là où cela ne change rien, je te le dis.

## Projets
- `$project NAME TYPE` — fait de ce canal Slack l'espace de travail d'un travail de longue haleine : `goal` pour un travail vers un résultat qui a une fin, `area` pour quelque chose que tu entretiens sans fin. Crée d'abord un nouveau canal privé pour lui et invite-moi (pas un canal public ni partagé, pas une conversation de groupe). Rien de ce qui s'y dit n'entre dans ta mémoire : cela reste dans le projet, et je garde les fichiers du projet — où en est le travail, son journal et toutes les conversations précédentes — dans `projects/NAME/` de tes fichiers de travail. NAME : lettres latines minuscules, chiffres et tirets.
- Ou dis-le-moi simplement : dans un canal privé créé pour ce travail, ou dans ton chat principal, décris ce que tu veux faire, et je te propose tout le projet (nom, type, modules, brief et modèle, avec le coût du modèle), que tu crées d'un seul bouton. Dans le canal d'un projet, dis-moi ce qu'il faut changer : je propose d'ajouter ou de retirer un module, un autre modèle (avec son coût à côté de ton réglage habituel, et ce que coûte le premier message dessus) ou de refaire de ce canal un chat ordinaire ; rien ne change tant que tu n'appuies pas sur le bouton de la proposition.
- Modules, à la création (`$project NAME TYPE MODULE ...`) ou plus tard (`$project add MODULE`) : `catalogue:kind=people,fields=role,contact` tient une fiche par chose nommée d'un même genre (personnes, sources, termes) avec les champs que tu choisis ; `learning` tient le matériel à réviser et les erreurs à ne plus faire.
- `$project` — quel projet ce canal contient ; `$project list` (dans ton chat principal) — tes projets, les types et les modules.
- `$project NAME` dans un autre canal — y déplace un projet ; la conversation continue.
- `$project off` — le canal redevient un chat ordinaire ; le projet et ses fichiers restent. Dans un canal de projet, `$new` verse la conversation jusqu'ici dans les fichiers du projet et commence une nouvelle étape.
- Un projet a d'abord besoin de ton chat principal : envoie-y `$primary` (tes messages directs avec moi, par exemple). Les rappels, les revues quotidiennes et les alertes y vont, jamais dans un canal de projet, que lisent les personnes que tu invites.
- Les autres personnes : tout le monde dans le canal lit ce que j'y écris. Ceux que tu invites et qui peuvent m'utiliser peuvent aussi y écrire : je garde leurs messages comme contexte et ne réponds qu'à toi. Pour arrêter quelqu'un, retire-le du canal.

## Position
- `$geo` — dans Slack, dans tes messages privés avec moi : un lien à usage unique (valable 10 minutes) qui partage où tu es. `$geo QUESTION` pose la question avec le lieu. Dans Telegram, envoie plutôt ta position avec le bouton des pièces jointes.

## Sécurité
- `$devices` — les appareils connectés à ton Cabinet. `$devices off` les déconnecte tous d'un coup : utilise-la quand un téléphone ou un ordinateur est perdu ou volé.
- `$` suivi de ton code de contrainte — verrouille ton compte immédiatement, si quelqu'un te force à ouvrir ta mémoire. Tout autre chiffre compte comme une tentative de PIN erronée, et cinq de suite verrouillent le compte. Ton vrai PIN des faits ne fait rien ici et reste dans l'historique du chat : ne l'envoie jamais.
- `$pin cancel` — arrête une réinitialisation du PIN des faits que tu n'as pas lancée (le « Ce n'est pas vous ? » de la notification de réinitialisation).

## Tâches
- `$task send CODE` — envoie au worker externe une tâche qui attend ta confirmation. Le code arrive avec la tâche ; rien ne part tant que tu ne l'envoies pas.

## Service
- `$admin_cache_reset` — me fait relire tes réglages et reconstruire mes instructions. Utilise-la quand un changement de réglages n'a pas pris effet.
- `$guide` — comment travailler avec moi : mémoire, chats comme projets, compétences, fichiers de travail, dossiers, workers externes et recherche, avec des phrases à m'envoyer ; il arrive en fichier, avec un lien vers sa page.
- `$help` — cette liste.""",
    UIMessage.COMMANDS_HELP_TITLE.value: "Commandes",
    UIMessage.NEW_TOPIC_ACK.value: "Nouveau sujet. Historique effacé.",
    UIMessage.NEW_TOPIC_NO_EFFECT.value: "Rien ne change dans ce chat : `$new` ouvre un nouveau sujet uniquement dans un canal Slack lié à un agent.",
    UIMessage.SOURCES_HEADING.value: "Sources :",
    UIMessage.CONSOLIDATION_STARTED.value: "🧠 Consolidation de la mémoire lancée…",
    UIMessage.VOICE_REQUEST_FAILED.value: "La demande n'a pas abouti.",
    UIMessage.SKILL_USAGE.value: (
        "Compétences : `$skill list` — vos compétences · `$skill save CODE` — enregistrer un brouillon · "
        "`$skill delete NAME` — supprimer une de vos compétences"
    ),
    UIMessage.SKILL_SAVED.value: "✅ Compétence `{name}` enregistrée (v{version}). Elle est disponible dès votre prochain message.",
    UIMessage.SKILL_DRAFT_NOT_FOUND.value: "❌ Aucun brouillon avec le code `{code}`. Demandez-moi de rédiger la compétence à nouveau.",
    UIMessage.SKILL_NOT_SAVED.value: "❌ Non enregistrée : {reason}",
    UIMessage.SKILL_LIST_HEADER.value: "Vos compétences :",
    UIMessage.SKILL_LIST_EMPTY.value: "Vous n'avez encore aucune compétence personnelle.",
    UIMessage.SKILL_SYSTEM_HEADER.value: "Intégrées :",
    UIMessage.SKILL_DELETED.value: "🗑️ Compétence `{name}` supprimée.",
    UIMessage.SKILL_NOT_FOUND.value: "❌ Aucune compétence nommée `{name}`.",
    UIMessage.SKILL_BUILT_IN.value: "`{name}` est une compétence intégrée et ne peut pas être supprimée.",
    UIMessage.SKILL_UNAVAILABLE.value: "Les compétences ne sont pas disponibles pour le moment.",
    UIMessage.SKILL_PREVIEW_FILE_TITLE.value: "Brouillon de compétence : {name}",
    UIMessage.SKILL_PREVIEW_DELIVERY_FAILED.value: "⚠️ Le brouillon de la compétence n'a pas pu être livré. Demandez-moi de le rédiger à nouveau.",
    UIMessage.SKILL_PREVIEW_REF_FILE_TITLE.value: "Brouillon de compétence : {name} — {path}",
    UIMessage.SKILL_LIST_FILES.value: "fichiers : {count}",
    UIMessage.SKILL_CHANGE_NEW.value: "+ {path} (nouveau, {size})",
    UIMessage.SKILL_CHANGE_NEW_UPLOAD.value: '+ {path} ← "{source}" (votre fichier, {size})',
    UIMessage.SKILL_CHANGE_CHANGED.value: "~ {path} (modifié)",
    UIMessage.SKILL_CHANGE_CHANGED_UPLOAD.value: '~ {path} ← "{source}" (modifié)',
    UIMessage.SKILL_CHANGE_REMOVED.value: "− {path} (supprimé)",
    UIMessage.SKILL_CHANGE_UNCHANGED.value: "= fichiers inchangés : {count}",
    UIMessage.MEMORY_PREVIEW_FILE_TITLE.value: "Faits pour la mémoire : {count}",
    UIMessage.MEMORY_PREVIEW_HEADER.value: "🧠 Faits pour la mémoire à long terme ({count}) : dans le fichier ci-dessus — rien n'est enregistré tant que vous ne collez pas la commande ci-dessous.",
    UIMessage.MEMORY_PREVIEW_DELIVERY_FAILED.value: "⚠️ La liste des faits n'a pas pu être envoyée. Demandez-moi de les proposer à nouveau.",
    UIMessage.MEMORY_USAGE.value: "Mémoire : `$memory save CODE` — enregistrer les faits que j'ai proposés",
    UIMessage.MEMORY_SAVED.value: "✅ Envoyé en mémoire : {count}. Ils seront trouvables après la consolidation en arrière-plan, en général sous quelques heures.",
    UIMessage.MEMORY_DRAFT_NOT_FOUND.value: "❌ Aucune proposition avec le code `{code}`. Demandez-moi de proposer les faits à nouveau.",
    UIMessage.MEMORY_UNAVAILABLE.value: "L'enregistrement des faits n'est pas disponible pour le moment.",
    UIMessage.EXTERNAL_TASK_HELD.value: "En attente de ta confirmation : une tâche pour *{worker}* : *{title}*. Son texte complet est dans le fichier ci-dessus. Elle n'est envoyée que si tu colles la commande qui suit, dans les {hours} heures.",
    UIMessage.EXTERNAL_TASK_QUEUED_FROM_REMINDER.value: "Confiée à *{worker}* depuis un rappel : *{title}*. Son texte complet et la note pour son résultat sont dans le fichier ci-dessus. Aucune confirmation n'est nécessaire : elle est déjà dans la file.",
    UIMessage.EXTERNAL_TASK_ID_LINE.value: 'Identifiant de la tâche : `{task_id}`',
    UIMessage.EXTERNAL_TASK_USAGE.value: '`$task send CODE` — envoyer une tâche qui attend ta confirmation.',
    UIMessage.EXTERNAL_TASK_SENT.value: '✅ Envoyée : *{title}* pour *{worker}*.',
    UIMessage.EXTERNAL_TASK_NOT_FOUND.value: "❌ Aucune tâche n'attend ce code : il est erroné, expiré ou déjà utilisé. Rien n'a été envoyé.",
    UIMessage.EXTERNAL_TASK_UNAVAILABLE.value: 'Les tâches externes ne sont pas disponibles pour le moment.',
    UIMessage.EXTERNAL_TASK_SEND_BUTTON.value: 'Envoyer',
    UIMessage.DRIVE_NOTES_USAGE.value: "Notes de fichiers : `$drive-notes erase-all` — effacer définitivement toutes tes notes de fichiers et leur historique (je t'envoie un code de confirmation) ; colle `$drive-notes erase CODE` ou `$drive-notes erase-all CODE` pour confirmer",
    UIMessage.DRIVE_NOTES_UNAVAILABLE.value: 'Les notes de fichiers ne sont pas disponibles pour le moment.',
    UIMessage.DRIVE_NOTES_NONE.value: "Tu n'as aucune note de fichier.",
    UIMessage.DRIVE_NOTES_NO_SUCH_REQUEST.value: "❌ Cette demande d'effacement n'existe pas : le code est erroné, expiré ou déjà utilisé. Rien n'a été effacé.",
    UIMessage.LONG_TURN_NOTICE.value: "⏳ J'y travaille — c'est plus long. Je réponds dès que c'est fini ; vous pouvez continuer à écrire.",
    UIMessage.LATE_ANSWER_PREFIX.value: "[réponse différée]",
    UIMessage.LONG_TURN_FAILED.value: "Je n'ai pas pu terminer — quelque chose a cassé en route.",
    UIMessage.LONG_TURN_CANCELLED.value: "Arrêté, comme demandé.",
    UIMessage.LONG_TURN_LOST.value: "J'ai perdu cette tâche en cours de route (le service a redémarré). Redemandez, s'il vous plaît.",
    UIMessage.DRIVE_DELETED_FILE.value: "🗑️ Supprimé du disque : {path}",
    UIMessage.DRIVE_DELETED_FOLDER.value: "🗑️ Dossier supprimé : {path} (fichiers : {count})",
    UIMessage.DRIVE_REPLACED.value: "✏️ Remplacé : {path} ({before} → {after} ; la version précédente est dans l'historique des versions)",
    UIMessage.DRIVE_DELETE_FAILED.value: "⚠️ La suppression de {path} n'a pas abouti.",
    UIMessage.DRIVE_REPLACE_FAILED.value: "⚠️ Le remplacement de {path} n'a pas abouti.",
    UIMessage.DRIVE_MIRROR_WRITE_REFUSED.value: "Ce dossier est géré par le bot et ses fichiers sont réécrits ; pour garder votre propre version, copiez le fichier dans un autre dossier.",
    UIMessage.DRIVE_TRANSCRIPTS_README.value: (
        "# Transcriptions\n\n"
        "Géré par le bot : les fichiers ici peuvent être réécrits ; ne les modifiez pas. "
        "Le bot écrase chaque fichier ici, y compris dans Archive/, donc vos modifications ne restent pas. "
        "Pour garder votre propre version, copiez le fichier dans un autre dossier. "
        "Les transcriptions des enregistrements supprimés sont dans Archive/ ; si vous y supprimez un fichier, "
        "le bot l'oublie."
    ),
    UIMessage.DRIVE_TRANSCRIPT_OPEN_RECORDING.value: "ouvrir l'enregistrement",
    UIMessage.DRIVE_TRANSCRIPT_MANAGED_LINE.value: (
        "Géré par le bot : ce fichier peut être réécrit. Transcription automatique, des erreurs sont possibles."
    ),
    UIMessage.DRIVE_TRANSCRIPT_DURATION_MINUTES.value: "{n} min",
    UIMessage.DRIVE_TRANSCRIPT_SPEAKERS_ONE.value: "{n} intervenant",
    UIMessage.DRIVE_TRANSCRIPT_SPEAKERS_MANY.value: "{n} intervenants",
    UIMessage.DRIVE_TRANSCRIPT_STUB_NO_SPEECH.value: "Aucune parole n'a été détectée dans cet enregistrement ({duration}).",
    UIMessage.DRIVE_TRANSCRIPT_STUB_TOO_LONG.value: "Cet enregistrement est trop long pour être transcrit ({duration}).",
    UIMessage.DRIVE_TRANSCRIPT_STUB_TOO_LARGE.value: "Cet enregistrement est trop volumineux pour être transcrit.",
    UIMessage.DRIVE_TRANSCRIPT_STUB_NO_AUDIO.value: "Cet enregistrement n'a pas de piste audio.",
    UIMessage.DEEP_RESEARCH_DRIVE_FOLDER.value: "Recherches approfondies",
    UIMessage.DEEP_RESEARCH_DRIVE_COPIED.value: "📁 Copié sur ton disque : {path}",
    UIMessage.DEEP_RESEARCH_DRIVE_NOT_CONNECTED.value: "Non copié sur ton disque : le disque n'est pas connecté.",
    UIMessage.DEEP_RESEARCH_DRIVE_COPY_FAILED.value: "Non copié sur ton disque : l'enregistrement a échoué.",
    UIMessage.DRIVE_INACCESSIBLE_NOTICE.value: (
        "⚠️ Fichiers de ton dossier sur le disque que le bot ne peut pas ouvrir à cause de leurs paramètres de "
        "partage : {count}. Pour corriger cela, copie chaque fichier dans un nouveau dossier que tu crées dans le "
        "dossier du bot ; les copies pourront être lues. La liste est jointe."
    ),
    UIMessage.DRIVE_INACCESSIBLE_LIST_TITLE.value: "Fichiers que le bot ne peut pas ouvrir",
    UIMessage.DATA_DELETION_NOTICE.value: (
        "🗑 {what} sera supprimé dans {hours} h, car il a été déconnecté dans le Cabinet. Pour le garder, reconnectez le "
        "même compte d'ici là. Pour en garder une copie, téléchargez d'abord vos données : Cabinet → Paramètres → "
        "Données et confidentialité."
    ),
    UIMessage.DATA_DELETION_GMAIL.value: "L'index des e-mails construit à partir de votre Gmail",
    UIMessage.DATA_DELETION_DRIVE.value: "Tout ce qui a été construit à partir de votre disque « {name} » (son index et les transcriptions des enregistrements)",
    UIMessage.REMINDER_NOT_RUN.value: "⚠️ Le rappel « {name} » n'a pas été exécuté et ne sera pas relancé.",
    UIMessage.EXTERNAL_TASK_WAKE_REFUSED.value: "Le signal de réveil vers *{label}* a été refusé (`{code}`). Ses tâches restent en file jusqu'à ce qu'il vienne les chercher ; vous pouvez corriger ou effacer l'adresse de réveil dans le Cabinet.",
    UIMessage.MESSAGE_NOT_PROCESSED_BUSY.value: "⚠️ Je n'ai pas pu traiter ton dernier message car j'étais occupé trop longtemps. Renvoie-le, s'il te plaît.",
    UIMessage.MEMORY_REVIEW_QUESTION.value: "Est-ce toujours vrai ?",
    UIMessage.MEMORY_OPTION_STILL_TRUE.value: "Oui",
    UIMessage.MEMORY_OPTION_ENDED.value: "Plus maintenant",
    UIMessage.MEMORY_OPTION_NEVER.value: "Jamais",
    UIMessage.MEMORY_OPTION_DONT_KNOW.value: "Je ne sais plus",
    UIMessage.MEMORY_REPLY_HINT.value: "Réponds à ce message par un chiffre, ou avec tes propres mots.",
    UIMessage.MEMORY_ANSWER_NOTED.value: "Merci, c'est noté.",
    UIMessage.MEMORY_REPLY_NOTED.value: "Noté — j'en tiendrai compte.",
    UIMessage.MEMORY_ALREADY_ANSWERED.value: "Déjà répondu, merci.",
    UIMessage.MEMORY_FACT_CHANGED.value: "Ce fait a changé entre-temps : je n'ai pas appliqué la réponse, j'y reviendrai.",
    UIMessage.MEMORY_QUESTION_CLOSED.value: "Cette question est fermée.",
    UIMessage.MEMORY_DIGEST_HEADER.value: "Les faits que j'ai mis de côté cette semaine :",
    UIMessage.MEMORY_DIGEST_FOOTER.value: "Pour en rétablir un, dis-moi dans le chat que c'est toujours vrai.",
    UIMessage.MEMORY_DIGEST_ARCHIVED.value: "n'est plus vrai",
    UIMessage.MEMORY_DIGEST_INVALIDATED.value: "n'a jamais été vrai",
    UIMessage.MEMORY_REVIEW_QUESTION_HAPPENED.value: "Est-ce que ça a eu lieu ?",
    UIMessage.MEMORY_REVIEW_QUESTION_RENEWED.value: "L'as-tu renouvelé ?",
    UIMessage.MEMORY_REVIEW_QUESTION_PAID.value: "Est-ce payé ?",
    UIMessage.MEMORY_OPTION_HAPPENED.value: "Ça a eu lieu",
    UIMessage.MEMORY_OPTION_NOT_HAPPENED.value: "Pas eu lieu",
    UIMessage.MEMORY_OPTION_RENEWED.value: "Renouvelé",
    UIMessage.MEMORY_OPTION_NOT_RENEWED.value: "Pas renouvelé",
    UIMessage.MEMORY_OPTION_NOT_NEEDED.value: "Plus nécessaire",
    UIMessage.MEMORY_OPTION_PAID.value: "Payé",
    UIMessage.MEMORY_OPTION_NOT_PAID.value: "Pas payé",
    UIMessage.MEMORY_DIGEST_HISTORY_HEADER.value: "Enregistré comme historique sans ta réponse :",
    UIMessage.MEMORY_DIGEST_INVOICES_HEADER.value: "Factures sans confirmation de paiement :",
    UIMessage.MEMORY_DIGEST_INVOICES_CABINET.value: "Coche celles qui sont payées dans le Cabinet :",
    UIMessage.MEMORY_PROFILE_PLACE_QUESTION.value: "Lieu à confirmer",
    UIMessage.MEMORY_PROFILE_PERSON_QUESTION.value: "Personne à confirmer",
    UIMessage.MEMORY_PROFILE_DATE_QUESTION.value: "Date à confirmer",
    UIMessage.MEMORY_OPTION_KEEP_AS_WRITTEN.value: "Garder tel quel",
    UIMessage.MEMORY_OPTION_NOT_LISTED.value: "Pas dans ma liste",
    UIMessage.MEMORY_PROFILE_NOT_READ.value: "Non compris. Réponds par un chiffre, ou écris ville, pays ou un nom.",
    UIMessage.MEMORY_PROFILE_DATE_NOT_READ.value: "Non compris. Réponds par un chiffre, ou écris AAAA-MM-JJ (ou AAAA-MM, AAAA) ; une période : deux dates avec un tiret.",
    UIMessage.MEMORY_PROFILE_DATE_REPLY_HINT.value: "Réponds par un chiffre, ou écris la date en AAAA-MM-JJ (ou AAAA-MM, AAAA) ; une période : deux dates avec un tiret.",
    UIMessage.DRIVE_NOTE_SAVED.value: "📝 Note enregistrée pour {path} (version {version}) :",
    UIMessage.DRIVE_NOTE_UNCHANGED.value: "📝 La note de {path} dit déjà exactement cela (version {version}) ; rien n'a changé :",
    UIMessage.DRIVE_NOTE_CLEARED.value: "🗑️ Note supprimée de {path}. Son historique est conservé, l'annulation reste possible ; dis « efface l'historique » pour la supprimer définitivement.",
    UIMessage.DRIVE_NOTE_NOTHING_TO_CLEAR.value: "Il n'y avait pas de note pour {path} ; rien n'a changé.",
    UIMessage.DRIVE_NOTE_RESTORED.value: "↩️ Note précédente rétablie pour {path} (version {version}) :",
    UIMessage.DRIVE_NOTE_REDONE.value: "↪️ La modification annulée est rétablie pour {path} (version {version}) :",
    UIMessage.DRIVE_NOTE_RESTORED_EMPTY.value: "↩️ Annulé pour {path} : il n'y avait pas de note avant, elle est donc supprimée (version {version}).",
    UIMessage.DRIVE_NOTE_UNDO_REPEATED.value: "↩️ Déjà annulé pour {path} (version {version}) ; rien n'a changé :",
    UIMessage.DRIVE_NOTE_TYPE.value: "type : {doc_type}",
    UIMessage.DRIVE_NOTE_AREAS.value: "domaines de vie : {areas}",
    UIMessage.DRIVE_NOTE_UNDO_HINT.value: "Pour annuler, dis-le simplement.",
    UIMessage.DRIVE_NOTE_STATUS_SOON.value: "🔎 La recherche l'affichera d'ici quelques minutes.",
    UIMessage.DRIVE_NOTE_STATUS_INDEXING_OFF.value: "🔎 La recherche dans le disque est désactivée : la recherche ne l'affichera qu'une fois « Rechercher dans mon disque » activé dans le Cabinet.",
    UIMessage.DRIVE_NOTE_STATUS_NOT_INDEXED.value: "🔎 Ce fichier n'est pas dans l'index de recherche (il est dans un dossier que l'index garde en une seule fiche, ou il n'a pas encore été vu) : la recherche n'affiche pas la note.",
    UIMessage.DRIVE_NOTE_STATUS_NO_CARD.value: "🔎 Ce fichier n'a pas de fiche de recherche pour l'instant : la recherche n'affiche pas encore la note.",
    UIMessage.DRIVE_NOTE_STATUS_ARCHIVED.value: "🔎 Le fichier n'est plus sur le disque : seule une recherche dans les fichiers supprimés trouve cette note.",
    UIMessage.DRIVE_NOTE_STATUS_OTHER_DRIVE.value: "🔎 Son disque n'est pas connecté : la recherche n'affichera pas cette note tant que ce disque n'est pas reconnecté.",
    UIMessage.DRIVE_NOTE_ON_DRIVE.value: "le disque {name}",
    UIMessage.DRIVE_NOTE_ERASE_REQUEST.value: "🗑️ Pour effacer définitivement la note de {path} et tout son historique (versions : {versions}), colle la commande ci-dessous dans les {minutes} minutes. Rien n'est effacé tant que tu ne l'as pas fait.",
    UIMessage.DRIVE_NOTE_ERASE_ALL_REQUEST.value: "🗑️ Pour effacer définitivement toutes tes notes de fichiers (notes : {count}) et leur historique, colle la commande ci-dessous dans les {minutes} minutes. Rien n'est effacé tant que tu ne l'as pas fait.",
    UIMessage.DRIVE_NOTE_ERASED.value: "🗑️ Notes effacées définitivement, avec leur historique : {count}.",
    UIMessage.DRIVE_NOTE_ERASE_PARTIAL.value: "🗑️ Notes effacées définitivement : {erased}. Non effacées pour l'instant : {left} ; demande-moi de l'effacer à nouveau.",
    UIMessage.DRIVE_NOTE_ERASE_ALL_PARTIAL.value: "🗑️ Notes effacées définitivement : {erased}. Non effacées pour l'instant : {left} ; renvoie `$drive-notes erase-all` pour les effacer.",
    UIMessage.CALL_FILES_DRIVE_FOLDER.value: "Appels vocaux",
    UIMessage.GEO_LINK_LINE.value: "📍 Ouvrez le lien ci-dessous sur l'appareil que vous avez avec vous pour partager où vous êtes. Il fonctionne une fois, pendant {minutes} minutes.",
    UIMessage.GEO_LINK_LABEL.value: "Partager ma position",
    UIMessage.GEO_SAVED.value: "📍 Position enregistrée : {address} ({accuracy}, {time})",
    UIMessage.GEO_SAVED_WITH_LANDMARKS.value: "📍 Position enregistrée : {address} ; à proximité : {landmarks} ({accuracy}, {time})",
    UIMessage.GEO_SAVED_NO_ADDRESS.value: "📍 Position enregistrée, aucune adresse trouvée ({accuracy}, {time})",
    UIMessage.GEO_NOT_SAVED.value: "⚠️ La position n'a pas été enregistrée. Partagez-la à nouveau.",
    UIMessage.GEO_UNAVAILABLE.value: "Le partage de position n'est pas disponible pour le moment.",
    UIMessage.GEO_BOUND_CHANNEL.value: "Les positions ne sont enregistrées que dans un canal ordinaire ; celui-ci est lié à un agent.",
    UIMessage.AGENT_BIND_REFUSED.value: "Cet agent n'est pas disponible sur votre profil. Le canal reste tel qu'il était.",
    UIMessage.PROJECT_CHANNEL_BINDING_LOCKED.value: "Ce canal est l'espace de travail d'un projet ; son lien ne change qu'avec `$project` (`$project off` en refait un chat ordinaire).",
    UIMessage.PROJECT_FOLD_REQUESTED.value: "La session du projet {slug} est en cours de synthèse : son état et son journal sont mis à jour et la conversation jusqu'ici part dans l'archive du projet. Le canal continue normalement en attendant.",
    UIMessage.PROJECT_FOLD_WARNINGS.value: 'La session du projet {slug} a été synthétisée avec {count} remarques (défauts réparés, ou modifications faites ailleurs et conservées) :\n{lines}',
    UIMessage.PROJECT_FOLD_WARN_ITEM_FIELDS.value: "L'élément {item} ne se lit pas comme {shape} ; les vues construites par le code l'ignorent tant qu'il n'est pas mis à jour.",
    UIMessage.PROJECT_FOLD_WARN_HEADING_REWRITTEN.value: "La ligne {line} de l'ancien état a été lue comme le titre '## {heading}' et réécrite.",
    UIMessage.PROJECT_FOLD_WARN_HEADING_REPEATED.value: "Le titre '## {heading}' était répété dans l'ancien état ; la répétition a été jointe au premier.",
    UIMessage.PROJECT_FOLD_WARN_ID_DROPPED.value: "{item} ouvrait une ligne d'une section régénérée de l'ancien état et n'est pas un élément du nouveau.",
    UIMessage.PROJECT_FOLD_WARN_SECTION_SHRANK.value: "'{heading}' est passé de {old} à {new} caractères après une session de {turns} tours ; le savoir durable va dans les éléments ou les registres.",
    UIMessage.PROJECT_FOLD_WARN_ITEM_MOVED.value: "La ligne {line} de l'ancien état était sous '{heading}' ; déplacée vers '{home}'.",
    UIMessage.PROJECT_FOLD_WARN_ID_CANONICALISED.value: '{path} : {old} était écrit avec un zéro initial ; renommé {new}.',
    UIMessage.PROJECT_FOLD_WARN_QUARANTINED_NO_ID.value: '{path} : la ligne {line} ne commence par aucun id {prefix} ; déplacée dans le journal comme [{tag}], texte conservé.',
    UIMessage.PROJECT_FOLD_WARN_QUARANTINED_ID_TAKEN.value: "{path} : la ligne {line} commence par {id}, dont l'id canonique est pris ou impossible ; déplacée dans le journal comme [{tag}], texte conservé.",
    UIMessage.PROJECT_FOLD_WARN_QUARANTINED_UNPARSED.value: "{path} : la ligne {line} ne se lit pas comme {shape}, et une ligne en ajout seul n'est jamais réécrite ; déplacée dans le journal comme [{tag}], texte conservé.",
    UIMessage.PROJECT_FOLD_WARN_RECORD_RESTORED.value: '{path} : {id} avait été supprimé depuis la synthèse précédente ; restauré tel quel.',
    UIMessage.PROJECT_FOLD_WARN_ROW_RESTORED.value: '{path} : la ligne {id} avait été modifiée ; restaurée, et une nouvelle ligne la corrige.',
    UIMessage.PROJECT_FOLD_WARN_CODE_FIELD_INVALID.value: '{path} : {id} avait une valeur invalide ({fields}) ; remis à ce que le code a écrit en dernier (ces champs appartiennent au code).',
    UIMessage.PROJECT_FOLD_WARN_CODE_FIELD_CHANGED.value: '{path} : {id} avait des champs modifiés ({fields}) ; remis à ce que le code a écrit en dernier (ces champs appartiennent au code).',
    UIMessage.PROJECT_FOLD_WARN_CONTRADICTION.value: 'Signalé par la synthèse : {text}',
    UIMessage.PROJECT_FOLD_WARN_SKIP_INPUT_GONE.value: "{file} : la version lue par la synthèse n'existe plus et ses changements ne s'y appliquent plus ; ils n'ont pas été écrits.",
    UIMessage.PROJECT_FOLD_WARN_SKIP_DELETED.value: '{file} a été supprimé pendant la synthèse ; non recréé.',
    UIMessage.PROJECT_FOLD_WARN_SKIP_GONE_CHANGED.value: "{file} : la version lue par la synthèse n'existe plus et le fichier a changé depuis ; les changements de la synthèse n'y ont pas été écrits.",
    UIMessage.PROJECT_FOLD_WARN_SKIP_OUTSIDE_CHECKS.value: "{file} : la modification extérieure a été conservée ; les changements de la synthèse n'y ont pas été écrits (contrôles échoués : {checks}).",
    UIMessage.PROJECT_FOLD_WARN_SKIP_OUTSIDE_LOGS.value: "{file} : la modification extérieure a été conservée ; les changements de la synthèse n'y ont pas été écrits (ses lignes de journal sont trop longues).",
    UIMessage.PROJECT_FOLD_BLOCKED_BASELINE.value: "La session du projet {slug} ne peut pas être synthétisée : l'état de ses registres à la dernière synthèse manque, on ne peut donc pas savoir ce qui a changé depuis. La session continue et rien n'est perdu ; la synthèse reste arrêtée jusqu'à la réparation.",
    UIMessage.PROJECT_FOLD_BLOCKED_SIZE.value: "La session du projet {slug} ne peut pas être synthétisée : son fichier d'état et ses registres dépassent ce qu'une synthèse peut enregistrer. La session continue et rien n'est perdu ; raccourcissez les plus grands registres et la synthèse reprendra.",
    UIMessage.PROJECT_FOLD_BLOCKED_WORKSPACE.value: "La session du projet {slug} n'a pas pu être synthétisée : l'espace de travail est plein, ou un fichier du projet dépasserait sa taille maximale. Rien n'est perdu ; la synthèse réessaiera à la prochaine pause.",
    UIMessage.PROJECT_FOLD_STUCK.value: "Projet {slug} : la dernière synthèse ne peut pas se terminer, et une nouvelle tentative n'y changera rien. La session continue de fonctionner et rien n'y est perdu ; tant que la synthèse n'est pas terminée, les fichiers du projet peuvent n'être que partiellement mis à jour.",
    UIMessage.PROJECT_SLACK_ONLY.value: 'Les projets vivent dans des canaux Slack. Crée un canal pour le projet dans Slack, invite-moi et envoie la commande là-bas.',
    UIMessage.PROJECT_UNAVAILABLE.value: "Les projets ne sont pas disponibles ici pour l'instant : les fichiers de travail ne sont pas configurés.",
    UIMessage.PROJECT_CHECK_FAILED.value: "Je n'ai pas pu vérifier ce canal à l'instant. Renvoie la commande dans une minute.",
    UIMessage.PROJECT_FAILED.value: "Quelque chose s'est mal passé et la commande est peut-être à moitié faite. Renvoie la même commande : elle complète ce qui manque.",
    UIMessage.PROJECT_USAGE.value: "Comment utiliser `$project` :\n- `$project NAME TYPE [MODULE ...]` — crée un projet et fait de ce canal son espace de travail ; TYPE est l'un de {types}\n- `$project NAME` — fait de ce canal l'espace de travail d'un projet que tu as déjà\n- `$project add MODULE` — ajoute un module ; MODULE est l'un de {modules}\n- `$project` — le projet de ce canal ; `$project list` — tous tes projets\n- `$project off` — refait de ce canal un chat ordinaire",
    UIMessage.PROJECT_SLUG_INVALID.value: '`{slug}` ne peut pas nommer un projet. Un nom se compose de lettres latines minuscules, de chiffres et de tirets, commence par une lettre ou un chiffre et fait au plus 64 caractères, par exemple `garden-plan`.',
    UIMessage.PROJECT_DM_REFUSED.value: "Un projet a besoin de son propre canal, pas d'un message direct. Crée un canal Slack pour lui, invite-moi et envoie la commande là-bas.",
    UIMessage.PROJECT_GROUP_DM_REFUSED.value: "Un projet a besoin de son propre canal, pas d'une conversation de groupe. Crée un canal Slack privé pour lui, invite-moi ainsi que les personnes que tu veux, et envoie la commande là-bas.",
    UIMessage.PROJECT_PUBLIC_REFUSED.value: "Ce canal est public : n'importe qui dans l'espace de travail peut le trouver et le lire, et l'espace de travail d'un projet contient les fichiers et la conversation de ton projet. Crée un canal privé pour le projet, invite-moi et envoie la commande là-bas.",
    UIMessage.PROJECT_SHARED_REFUSED.value: "Ce canal est partagé avec une autre organisation, donc des personnes extérieures à ton espace de travail le lisent. L'espace de travail d'un projet doit rester dans ton espace : crée un canal privé qui n'est pas partagé, invite-moi et envoie la commande là-bas.",
    UIMessage.PROJECT_PRIMARY_REFUSED.value: "C'est ton chat principal : tes rappels, revues quotidiennes et alertes arrivent ici, il ne peut donc pas devenir l'espace de travail d'un projet. Crée un canal pour le projet, ou envoie d'abord `$primary` dans le chat où ils doivent arriver à la place.",
    UIMessage.PROJECT_NO_PRIMARY_REFUSED.value: "Choisis d'abord ton chat principal. Les rappels, les revues quotidiennes et les alertes ont besoin d'un chat hors du canal du projet : d'autres personnes que tu invites lisent le canal du projet, et sans chat principal ils y arriveraient. Envoie `$primary` dans ton chat principal (tes messages directs avec moi, par exemple), puis renvoie cette commande ici.",
    UIMessage.PROJECT_OTHERS_PRIMARY_REFUSED.value: "Quelqu'un dans ce canal l'a choisi comme chat principal : ses rappels et alertes arrivent ici. Il ne peut pas devenir l'espace de travail d'un projet. Crée un nouveau canal privé pour le projet, invite-moi et envoie la commande là-bas.",
    UIMessage.PROJECT_STILL_BOUND.value: "Ce canal est toujours l'espace de travail du projet `{slug}` : rien n'a été changé. Envoie `$project off` ici pour en refaire un chat ordinaire.",
    UIMessage.PROJECT_LEFT_UNBOUND.value: "Le projet `{slug}` est conservé, mais aucun canal n'est son espace de travail pour l'instant. Envoie `$project {slug}` dans un canal privé créé pour lui.",
    UIMessage.PROJECT_AGENT_CHANNEL_REFUSED.value: "Ce canal est lié à un agent. Envoie d'abord `$agent off`, puis de nouveau la commande `$project`.",
    UIMessage.PROJECT_NOT_OWNER.value: "Ce canal est l'espace de travail du projet de quelqu'un d'autre : seul son propriétaire peut le changer.",
    UIMessage.PROJECT_CHANNEL_TAKEN.value: "Ce canal est déjà l'espace de travail du projet `{slug}`, et un canal garde son unique projet. Crée un autre canal pour `{other}`.",
    UIMessage.PROJECT_TYPE_REQUIRED.value: "Il n'y a pas encore de projet `{slug}`. Pour le créer, ajoute son type : `$project {slug} TYPE`, où TYPE est l'un de {types}. `$help` les explique.",
    UIMessage.PROJECT_TYPE_UNKNOWN.value: "`{type}` n'est pas un type de projet. Utilise l'un de {types}.",
    UIMessage.PROJECT_CREATE_REFUSED.value: "Le projet n'a pas été créé : {reason}",
    UIMessage.PROJECT_FOLDER_TAKEN.value: "Le projet n'a pas été créé : tes fichiers de travail ont déjà un dossier `projects/{slug}/` qui n'appartient à aucun projet. Choisis un autre nom, ou demande-moi d'abord de déplacer ces fichiers.",
    UIMessage.PROJECT_CREATED.value: "Le projet `{slug}` (`{template}`) est créé, et ce canal est désormais son espace de travail. Ce qui se dit ici reste dans le projet et n'entre pas dans ta mémoire ; je garde les fichiers du projet dans `projects/{slug}/` de tes fichiers de travail.",
    UIMessage.PROJECT_BOUND.value: "Ce canal est maintenant l'espace de travail du projet `{slug}` (`{template}`). La conversation reprend là où elle s'était arrêtée.",
    UIMessage.PROJECT_MOVED.value: "Le projet `{slug}` (`{template}`) a été déplacé ici depuis <#{old_channel}>, qui redevient un chat ordinaire. La conversation reprend là où elle s'était arrêtée.",
    UIMessage.PROJECT_ALREADY_BOUND.value: "Ce canal est déjà l'espace de travail du projet `{slug}`.",
    UIMessage.PROJECT_MEMBERS.value: "En plus de toi et moi, {count} membres sont dans ce canal (personnes et applications), et chacun d'eux lit ce que j'écris ici. Les messages de ceux qui peuvent m'utiliser sont gardés comme contexte du projet ; je ne réponds qu'à toi.",
    UIMessage.PROJECT_MEMBERS_NONE.value: "Il n'y a que toi et moi dans ce canal pour l'instant. Toute personne que tu inviteras plus tard lira ce que j'écris ici ; les messages de ceux qui peuvent m'utiliser sont gardés comme contexte du projet, et je ne réponds qu'à toi.",
    UIMessage.PROJECT_ARGS_IGNORED.value: "Le projet `{slug}` existe déjà en tant que `{template}`, donc le type et les modules que tu as donnés n'ont pas été appliqués. Ajoute un module avec `$project add MODULE`.",
    UIMessage.PROJECT_HISTORY_HANDED_OFF.value: "Les {count} messages précédents de ce canal sont allés dans ta mémoire, comme depuis n'importe quel chat.",
    UIMessage.PROJECT_HISTORY_HANDOFF_FAILED.value: "Les messages précédents de ce canal n'ont pas pu être transmis à ta mémoire pour l'instant ; ils sont conservés. Renvoie ici la même commande `$project` pour réessayer.",
    UIMessage.PROJECT_NOT_BOUND.value: "Ce canal n'est pas l'espace de travail d'un projet. `$project list` montre tes projets ; `$project NAME` fait de ce canal l'espace de travail de l'un d'eux.",
    UIMessage.PROJECT_STATUS.value: "Ce canal est l'espace de travail du projet `{slug}` (`{template}`). Ses fichiers sont dans `projects/{slug}/` de tes fichiers de travail. Il fonctionne sur `{model}`.",
    UIMessage.PROJECT_LIST.value: 'Tes projets :\n{projects}\n\nTypes pour un nouveau projet : {types}. Modules : {modules}. Crée-en un dans un canal fait pour lui : `$project NAME TYPE [MODULE ...]`.',
    UIMessage.PROJECT_LIST_ITEM.value: '- `{slug}` (`{template}`) — {channel}',
    UIMessage.PROJECT_LIST_NO_CHANNEL.value: 'pas de canal',
    UIMessage.PROJECT_LIST_EMPTY.value: "aucun pour l'instant",
    UIMessage.PROJECT_LIST_PRIMARY_ONLY.value: '`$project list` nomme tous tes projets et leurs canaux, donc elle ne répond que dans ton chat principal. Envoie-la là-bas.',
    UIMessage.PROJECT_LIST_NO_PRIMARY.value: "`$project list` ne répond que dans ton chat principal, et tu n'en as pas encore choisi. Envoie `$primary` dans ton chat principal (tes messages directs avec moi, par exemple), puis `$project list` là-bas.",
    UIMessage.PROJECT_ADD_FOLD_PENDING.value: 'La session du projet `{slug}` est en cours de synthèse. Renvoie la même commande dans quelques minutes, une fois que ce sera fini.',
    UIMessage.PROJECT_ADD_REFUSED.value: "Le module n'a pas été ajouté : {reason}",
    UIMessage.PROJECT_ADD_FILE_EXISTS.value: "Le module n'a pas été ajouté : le projet a déjà un fichier `{path}`. Renomme ou supprime d'abord ce fichier (tu peux me le demander), puis recolle la commande de la proposition (ou renvoie `$project add`).",
    UIMessage.PROJECT_ADD_CHANGED.value: "Le projet a changé pendant l'ajout du module. Renvoie la même commande.",
    UIMessage.PROJECT_MODULE_ADDED.value: 'Le module `{module}` est ajouté au projet `{slug}` ; ses fichiers : {files}. Je suis ses règles dès ton prochain message, et la prochaine synthèse du projet les lit.',
    UIMessage.PROJECT_UNBOUND.value: "Ce canal redevient un chat ordinaire. Le projet `{slug}` et ses fichiers restent ; la conversation tenue ici y est en cours de synthèse. `$project {slug}` dans n'importe quel canal le rouvre.",
    UIMessage.PROJECT_UNBOUND_FOLD_NOT_QUEUED.value: "Ce canal redevient un chat ordinaire. Le projet `{slug}` et ses fichiers restent, ainsi que la conversation tenue ici : elle n'a pas pu être synthétisée dans les fichiers pour l'instant, rien n'est perdu, et la prochaine synthèse du projet la prendra. `$project {slug}` dans n'importe quel canal le rouvre.",
    UIMessage.PROJECT_TALK_INSTEAD.value: "`$project {word}` n'est pas une commande : dis-moi dans le canal du projet ce que tu veux changer, et je te le proposerai pour que tu le confirmes d'un clic.",
    UIMessage.PROJECT_NEW_DRAFT_HERE.value: "Proposition : un nouveau projet `{slug}`, avec ce canal comme salle de travail. Le fichier ci-dessus est sa section {heading} telle que je l'écrirais. Rien n'est créé tant que tu n'appuies pas sur « Créer le projet ici » ou ne colles pas la commande qui suit.",
    UIMessage.PROJECT_NEW_DRAFT_NO_CHANNEL.value: "Proposition : un nouveau projet `{slug}`, sans canal pour l'instant. Le fichier ci-dessus est sa section {heading} telle que je l'écrirais. Rien n'est créé tant que tu n'appuies pas sur « Créer sans canal » ou ne colles pas la commande qui suit. Plus tard, dans un nouveau canal privé fait pour lui, dis-moi que ce canal est pour ce projet.",
    UIMessage.PROJECT_NEW_TYPE_LINE.value: "Type : {type}. Pourquoi : {reason}",
    UIMessage.PROJECT_NEW_MODULES_LINE.value: "Modules : {modules}. Pourquoi : {reason}",
    UIMessage.PROJECT_NEW_MODULES_NONE.value: "aucun",
    UIMessage.PROJECT_NEW_MODEL_LINE.value: "Modèle : {model} ; coût {cost}{ratio}. Pourquoi : {reason}",
    UIMessage.PROJECT_COST_LOW.value: "faible",
    UIMessage.PROJECT_COST_MEDIUM.value: "moyen",
    UIMessage.PROJECT_COST_HIGH.value: "élevé",
    UIMessage.PROJECT_COST_VERY_HIGH.value: "très élevé",
    UIMessage.PROJECT_COST_UNKNOWN.value: "inconnu",
    UIMessage.PROJECT_BIND_DRAFT.value: "Proposition : faire de ce canal la salle de travail de ton projet `{slug}`. Pourquoi : {reason} Rien ne change tant que tu n'appuies pas sur « Lier ici » ou ne colles pas la commande qui suit.",
    UIMessage.PROJECT_CREATE_HERE_BUTTON.value: "Créer le projet ici",
    UIMessage.PROJECT_CREATE_NO_CHANNEL_BUTTON.value: "Créer sans canal",
    UIMessage.PROJECT_BIND_HERE_BUTTON.value: "Lier ici",
    UIMessage.PROJECT_CREATED_NO_CHANNEL.value: "Le projet `{slug}` (`{template}`) est créé, sans canal ; ses fichiers sont dans `projects/{slug}/` de tes fichiers de travail. Pour y travailler, crée un canal privé, invite-moi et dis-moi que ce canal est pour ce projet.",
    UIMessage.PROJECT_PROPOSAL_STALE.value: "Rien n'a été fait : cette proposition est dépassée, une plus récente l'a remplacée. Utilise la dernière, ou redemande-moi.",
    UIMessage.PROJECT_PROPOSAL_EXISTS.value: "Rien n'a été créé : tu as déjà un projet `{slug}`. Demande-moi de faire de ce canal sa salle de travail, ou un autre nom.",
    UIMessage.PROJECT_PROPOSAL_NO_PROJECT.value: "Rien n'a été fait : tu n'as plus de projet `{slug}`.",
    UIMessage.PROJECT_PROPOSAL_CHANGED.value: "Rien n'a été fait, quelque chose a changé depuis la proposition : {reason}. Demande-m'en une nouvelle.",
    UIMessage.PROJECT_ATTACH_DRAFT.value: "Proposition pour le projet `{slug}` : ajouter le module `{module}`. Pourquoi : {reason} Rien ne change tant que tu n'appuies pas sur « Ajouter le module » ou ne colles pas la commande qui suit.",
    UIMessage.PROJECT_DETACH_DRAFT.value: "Proposition pour le projet `{slug}` : retirer le module `{module}`. Pourquoi : {reason}\nCe qui reste : ses fichiers ({files}), comme fichiers ordinaires que je ne tiens plus à jour.\nCe qui part : ses sections de l'état du projet ({sections}), à la prochaine synthèse.\nSi tu l'ajoutes de nouveau plus tard, je reprends ses fichiers s'ils se lisent encore correctement. Rien ne change tant que tu n'appuies pas sur « Retirer le module » ou ne colles pas la commande qui suit.",
    UIMessage.PROJECT_MODEL_DRAFT.value: "Proposition pour le projet `{slug}` : le faire tourner sur {model} au lieu de {current} ; coût {cost}{ratio}. Pourquoi : {reason}\nCe que tu échanges : {trade_off}\nCoût unique : le premier message sur le nouveau modèle relit toute la conversation du projet depuis zéro, sans rien réutiliser des messages précédents, donc ce message-là coûte plus que d'habitude. Le changement s'applique dès ton prochain message. Rien ne change tant que tu n'appuies pas sur « Changer » ou ne colles pas la commande qui suit.",
    UIMessage.PROJECT_MODEL_FRESH_LINE.value: "« Changer et repartir à neuf » fait d'abord la synthèse de la conversation jusqu'ici dans les fichiers du projet, comme `$new`, et change de modèle une fois cela terminé, pour que le nouveau modèle travaille à partir des fichiers plutôt que de toute la conversation.",
    UIMessage.PROJECT_UNBIND_DRAFT.value: "Proposition : refaire de ce canal un chat ordinaire. Le projet `{slug}` et ses fichiers restent, et la conversation tenue ici y est résumée, maintenant ou lors de la prochaine synthèse du projet. Pour le rouvrir, envoie `$project {slug}` dans un autre canal, ou dis-moi là-bas que le canal est pour lui. Pourquoi : {reason} Rien ne change tant que tu n'appuies pas sur « Délier » ou ne colles pas la commande qui suit.",
    UIMessage.PROJECT_ATTACH_BUTTON.value: "Ajouter le module",
    UIMessage.PROJECT_DETACH_BUTTON.value: "Retirer le module",
    UIMessage.PROJECT_SWITCH_BUTTON.value: "Changer",
    UIMessage.PROJECT_SWITCH_FRESH_BUTTON.value: "Changer et repartir à neuf",
    UIMessage.PROJECT_UNBIND_BUTTON.value: "Délier",
    UIMessage.PROJECT_MODULE_REMOVED.value: "Le module `{module}` est retiré du projet `{slug}`. Ses fichiers restent comme fichiers ordinaires ; ses sections quittent l'état du projet à la prochaine synthèse. J'arrête de suivre ses règles dès ton prochain message.",
    UIMessage.PROJECT_MODEL_SWITCHED.value: "Le projet `{slug}` tourne sur {model} dès ton prochain message.",
    UIMessage.PROJECT_MODEL_SWITCHED_FRESH.value: "Projet `{slug}` : la conversation jusqu'ici est en cours de synthèse dans ses fichiers ; une fois terminé, il tournera sur {model}, et je le dirai ici.",
    UIMessage.PROJECT_MODEL_FROM_NOW.value: "À partir de ce message : {model}.",
    UIMessage.PROJECT_MODEL_NOT_SWITCHED.value: "La conversation du projet `{slug}` n'a pas pu être synthétisée : il n'est donc pas passé sur {model} et tourne toujours sur son modèle actuel. Redemande-moi de changer.",
    UIMessage.PROJECT_MODEL_SWITCHED_NOT_FRESH.value: "Le projet `{slug}` tourne sur {model} dès ton prochain message. Le nouveau départ n'a pas eu lieu : la conversation n'a pas pu être synthétisée tout de suite, donc le nouveau modèle la relit en entier.",
    UIMessage.PROJECT_RATIO_CLAUSE.value: ", {ratio} le prix de ton réglage principal",
    UIMessage.PROJECT_PROPOSAL_MODULES_CHANGED.value: "Rien n'a été fait : les modules du projet `{slug}` ont changé depuis cette proposition. Redemande-moi si tu le veux toujours.",
    UIMessage.PROJECT_PROPOSAL_MODEL_CHANGED.value: "Rien n'a été fait : le modèle du projet `{slug}` a changé depuis cette proposition. Redemande-moi si tu le veux toujours.",
    UIMessage.PROJECT_PROPOSAL_NOT_HERE.value: "Rien n'a été fait : ce canal n'est plus la salle de travail du projet `{slug}`.",
    UIMessage.PROJECT_CHANGE_FOLD_PENDING.value: "La session du projet `{slug}` est en cours de synthèse. Rappuie sur le bouton dans quelques minutes, une fois que ce sera fini.",
    UIMessage.PROJECT_ADD_FILE_UNREADABLE.value: "Le module n'a pas été ajouté : le projet a déjà un fichier `{path}`, et il ne se lit pas comme un fichier de ce module ({reason}). Corrige ou déplace d'abord ce fichier (tu peux me le demander), puis recolle la commande venue avec la proposition (ou renvoie `$project add`).",
    UIMessage.PROJECT_LIST_ARCHIVED.value: "Projets fermés :\n{projects}",
    UIMessage.PROJECT_LIST_ARCHIVED_ITEM.value: "- `{slug}` (`{template}`) — fermé le {date} comme `{outcome}`",
    UIMessage.PROJECT_CLOSE_DRAFT.value: "Proposition : fermer le projet `{slug}` comme `{outcome}`. Pourquoi : {reason}\nCe qui reste : ses fichiers dans `projects/{slug}/`, que je peux toujours lire, et son nom, qu'aucun nouveau projet ne prend.\nCe qui change : son canal, s'il en a un, redevient un chat ordinaire, et la conversation tenue là-bas est résumée une dernière fois dans ses fichiers, avec la façon dont le projet s'est terminé.\nPour le rouvrir plus tard, dis-moi dans un canal créé pour lui que ce canal est pour ce projet. Rien ne change tant que tu n'appuies pas sur « Fermer le projet » ou ne colles pas la commande qui suit.",
    UIMessage.PROJECT_CLOSE_BUTTON.value: "Fermer le projet",
    UIMessage.PROJECT_CLOSED.value: "Le projet `{slug}` est fermé comme `{outcome}`. Ses fichiers restent dans `projects/{slug}/`, où je peux toujours les lire, et aucun nouveau projet ne prend son nom. Son canal, s'il en avait un, redevient un chat ordinaire, et la conversation tenue là-bas est en cours de synthèse une dernière fois dans ses fichiers. Pour le rouvrir, dis-moi dans un canal créé pour lui que ce canal est pour ce projet.",
    UIMessage.PROJECT_CLOSED_FOLD_NOT_QUEUED.value: "Le projet `{slug}` est fermé comme `{outcome}`. Ses fichiers restent dans `projects/{slug}/`, où je peux toujours les lire, et aucun nouveau projet ne prend son nom. Son canal, s'il en avait un, redevient un chat ordinaire. Sa dernière conversation n'a pas pu être résumée dans ses fichiers pour l'instant ; elle reste conservée dans le projet. Pour le rouvrir, dis-moi dans un canal créé pour lui que ce canal est pour ce projet.",
    UIMessage.PROJECT_IS_ARCHIVED.value: "Le projet `{slug}` est fermé. Pour y travailler à nouveau, dis-moi dans ce canal qu'il est pour ce projet, et je te proposerai de le rouvrir ici.",
    UIMessage.PROJECT_PROPOSAL_ARCHIVED.value: "Rien n'a été fait : le projet `{slug}` est fermé.",
    UIMessage.PROJECT_REOPEN_DRAFT.value: "Proposition : rouvrir ton projet fermé `{slug}`, avec ce canal comme salle de travail. Pourquoi : {reason} Rien ne change tant que tu n'appuies pas sur « Rouvrir ici » ou ne colles pas la commande qui suit.",
    UIMessage.PROJECT_REOPEN_BUTTON.value: "Rouvrir ici",
    UIMessage.PROJECT_REOPENED.value: "Le projet `{slug}` est de nouveau ouvert ; son statut dans ses fichiers suit ce que tu dis ici, à partir de sa prochaine synthèse.",
    UIMessage.PROJECT_CLOSED_REMINDERS.value: "Le projet `{slug}` est fermé, et ces rappels du projet sont toujours actifs ; ils continuent de se déclencher ici tels quels :\n{reminders}\nDis-moi lesquels garder, déplacer ou annuler.",
    UIMessage.PROJECT_CLOSED_REMINDER_ONCE.value: "- {text} : {when}, une fois",
    UIMessage.PROJECT_CLOSED_REMINDER_REPEATS.value: "- {text} : prochain {when}, se répète {recurrence}",
    UIMessage.PROJECT_TEXT_DRAFT_TURN.value: "Brouillon : {part} du projet {slug}. Le nouveau texte complet est dans le fichier ci-dessus. Rien n'a encore changé : il n'est enregistré que si tu appuies sur Enregistrer ou colles la commande qui suit.",
    UIMessage.PROJECT_TEXT_DRAFT_FOLD.value: "La synthèse du projet {slug} propose un nouveau texte : {part}. Le texte complet est dans le fichier ci-dessus. Rien n'a changé : il n'est enregistré que si tu appuies sur Enregistrer ou colles la commande qui suit.",
    UIMessage.PROJECT_TEXT_REASON_LINE.value: 'Pourquoi : {reason}',
    UIMessage.PROJECT_TEXT_PART_BRIEF.value: 'section {heading}',
    UIMessage.PROJECT_TEXT_PART_RULES.value: 'règles (rules.md)',
    UIMessage.PROJECT_DRAFT_SAVE_BUTTON.value: 'Enregistrer',
    UIMessage.PROJECT_TEXT_SAVED.value: "Enregistré : {part} du projet `{slug}` s'applique dès ton prochain message.",
    UIMessage.PROJECT_TEXT_SAVED_NEXT_FOLD.value: "Enregistré dans les fichiers du projet `{slug}` : {part}. Une synthèse du projet est en cours ; je suivrai le nouveau texte dès qu'elle sera terminée.",
    UIMessage.PROJECT_DRAFT_NOT_FOUND.value: 'Aucun brouillon avec ce code : il a déjà été enregistré, il a expiré, ou le code est erroné.',
    UIMessage.PROJECT_TEXT_STALE.value: "Non enregistré : {part} du projet `{slug}` a changé après ce brouillon. Demande-m'en un nouveau.",
    UIMessage.PROJECT_TEXT_NO_PROJECT.value: "Non enregistré : le projet `{slug}` n'a pas de canal en ce moment. Ouvre-le avec `$project {slug}` dans son canal, puis redemande le brouillon.",
    UIMessage.PROJECT_DRAFT_REJECTED.value: "Non enregistré : le brouillon n'a pas passé le contrôle de sécurité.",
    UIMessage.PROJECT_DRAFT_UNAVAILABLE.value: "Le brouillon n'a pas pu être enregistré pour l'instant. Réessaie dans un moment.",
    UIMessage.PROJECT_DRAFT_DELIVERY_FAILED.value: "Le brouillon n'a pas pu t'être montré en entier ; il ne peut donc pas être enregistré. Redemande-le-moi.",
    UIMessage.PROJECT_FOLD_WARN_DRAFT_DROPPED.value: "le texte proposé ({part}) ne t'a pas été envoyé : {reason}",
    UIMessage.PROJECT_SETTINGS_UNREADABLE.value: "Les paramètres de ce projet n'ont pas pu être lus, votre message est donc resté sans réponse. Réessayez dans un instant.",
    UIMessage.AGENT_BOUND_TURN_REFUSED.value: "L'agent de ce canal n'est plus disponible sur votre profil. Envoyez `$agent off` pour rendre le canal à l'assistant principal.",
    UIMessage.GEO_DM_ONLY.value: "Les positions ne peuvent être partagées que dans vos messages privés avec moi. Envoyez $geo là-bas.",
    UIMessage.GEO_USE_TELEGRAM_PIN.value: "Dans Telegram, partagez votre position depuis le menu 📎 : Position, puis envoyez votre position actuelle.",
    UIMessage.GEO_TELEGRAM_VENUE.value: "Un lieu choisi dans la liste n'est pas enregistré comme votre position. Pour partager où vous êtes, envoyez votre position actuelle.",
    UIMessage.GEO_TELEGRAM_LIVE.value: "Une position en direct n'est pas enregistrée. Pour partager où vous êtes, envoyez votre position actuelle une fois.",
    UIMessage.GEO_PAGE_LOCATING.value: "Localisation en cours…",
    UIMessage.GEO_PAGE_SAVED.value: "Position enregistrée : {address} (±{accuracy} m)",
    UIMessage.GEO_PAGE_SAVED_NO_ADDRESS.value: "Position enregistrée ; aucune adresse trouvée (±{accuracy} m).",
    UIMessage.GEO_PAGE_QUESTION_SENT.value: "Votre question a été envoyée ; la réponse arrive dans le chat.",
    UIMessage.GEO_PAGE_QUESTION_NOT_SENT.value: "La position a été enregistrée, mais votre question n'a pas été envoyée. Posez-la à nouveau dans le chat.",
    UIMessage.GEO_PAGE_DENIED.value: "L'accès à la position est désactivé pour ce navigateur ou cette application.",
    UIMessage.GEO_PAGE_DENIED_HOWTO.value: "Pour l'activer, ouvrez les réglages du système, trouvez cette application ou ce navigateur et autorisez la position. Puis touchez Réessayer.",
    UIMessage.GEO_PAGE_UNAVAILABLE.value: "Impossible d'obtenir une position.",
    UIMessage.GEO_PAGE_RETRY.value: "Réessayer",
    UIMessage.GEO_PAGE_GONE.value: "Ce lien n'est plus valide. Envoyez $geo à nouveau.",
    UIMessage.GEO_PAGE_NOT_SAVED.value: "La position n'a pas été enregistrée. Envoyez $geo à nouveau.",
    UIMessage.DEVICE_SIGN_IN_NOTICE.value: "Nouvelle connexion : {platform_hint}, {time}, via Google. Ce n'est pas vous ? Envoyez `$devices off`.",
    UIMessage.DEVICES_UNAVAILABLE.value: "La liste des appareils n'est pas disponible pour le moment.",
    UIMessage.DEVICES_USAGE.value: "`$devices` liste les appareils connectés à votre Cabinet ; `$devices off` les déconnecte tous.",
    UIMessage.DEVICES_LIST_HEADER.value: "Appareils connectés à votre Cabinet ({count}) :",
    UIMessage.DEVICES_LIST_EMPTY.value: "Aucun appareil n'est connecté à votre Cabinet.",
    UIMessage.DEVICES_LIST_LINE.value: "• {label} ({auth_kind}) — connecté {created}, dernière utilisation {last_used}",
    UIMessage.DEVICES_OFF_DONE.value: "Déconnexion de {count} appareil(s). Le prochain accès au Cabinet demandera une nouvelle connexion Google.",
    UIMessage.DEVICES_CHECKLIST.value: "Si un téléphone est perdu :\n1. Envoyez `$devices off` (fait).\n2. Retirez le téléphone de votre compte Apple ou Google.\n3. Terminez les sessions Telegram et Slack du téléphone dans ces applications.",
    UIMessage.PASSKEY_ADDED_NOTICE.value: "Clé d'accès ajoutée : {label}, {time}. Elle permet désormais de se connecter à votre Cabinet. Ce n'est pas vous ? Envoyez `$devices off`.",
    UIMessage.PASSKEY_REMOVED_NOTICE.value: "Clé d'accès supprimée : {label}, {time}. Elle ne permet plus de se connecter à votre Cabinet.",
    UIMessage.MCP_CONNECTOR_APPROVED_NOTICE.value: "Connecteur approuvé : {client}, {time}. Il a désormais accès à votre alekbot. Ce n'est pas vous ? Envoyez `$devices off`.",
    UIMessage.CHAT_ACCOUNT_LINKED_NOTICE.value: "Nouveau compte {platform} associé, {time}. Il peut désormais parler à votre alekbot en votre nom. Ce n'est pas vous ? Déconnectez-le dans le Cabinet (Paramètres → Connexions) et envoyez `$devices off`.",
    UIMessage.PHONE_NUMBER_LINKED_NOTICE.value: "Nouveau numéro de téléphone associé, {time}. Ses appels joignent désormais votre alekbot en votre nom. Ce n'est pas vous ? Déconnectez-le dans le Cabinet (Paramètres → Connexions) et envoyez `$devices off`.",
    UIMessage.FACTS_PIN_SET_NOTICE.value: "PIN des faits défini, {time}. L'onglet des faits le demande désormais. Ce n'est pas vous ? Envoyez `$devices off`.",
    UIMessage.FACTS_PIN_REMOVED_NOTICE.value: "PIN des faits supprimé, {time}. L'onglet des faits s'ouvre désormais sans PIN. Ce n'est pas vous ? Envoyez `$devices off`.",
    UIMessage.FACTS_PIN_RESET_REQUESTED_NOTICE.value: "Réinitialisation du PIN des faits demandée depuis {platform_hint}. Elle prendra effet le {time}. Ce n'est pas vous ? Envoyez `$pin cancel`.",
    UIMessage.FACTS_PIN_RESET_DONE_NOTICE.value: "Votre PIN des faits a été réinitialisé, {time}. L'onglet des faits s'ouvre sans PIN jusqu'à ce que vous en définissiez un nouveau.",
    UIMessage.ACCOUNT_LOCKED_DURESS_NOTICE.value: "Votre compte est verrouillé (code de contrainte). Seul l'administrateur peut le déverrouiller.",
    UIMessage.ACCOUNT_LOCKED_PIN_ATTEMPTS_NOTICE.value: "Votre compte est verrouillé (cinq PIN des faits erronés). Seul l'administrateur peut le déverrouiller.",
    UIMessage.ACCOUNT_LOCKED_OPERATOR_NOTICE.value: "Votre compte est verrouillé par l'administrateur. Seul l'administrateur peut le déverrouiller.",
    UIMessage.FACTS_PIN_CHAT_NO_PIN.value: "Aucun PIN des faits n'est défini sur votre compte, ce code n'a donc pas été vérifié. Vous pouvez définir un PIN dans les paramètres du Cabinet.",
    UIMessage.FACTS_PIN_CHAT_REAL_PIN.value: "C'est votre PIN des faits. Il ne fait rien dans le chat, et il figure maintenant dans l'historique de ce chat : changez-le dans les paramètres du Cabinet.",
    UIMessage.FACTS_PIN_CHAT_WRONG.value: "Code erroné (il reste {left} essai(s)).",
    UIMessage.FACTS_PIN_CHAT_LOCKED.value: "Votre compte est verrouillé. Seul l'administrateur peut le déverrouiller.",
    UIMessage.FACTS_PIN_CHAT_UNAVAILABLE.value: "Le code n'a pas pu être vérifié pour le moment. Réessayez plus tard.",
    UIMessage.FACTS_PIN_RESET_CANCELLED.value: "La réinitialisation du PIN des faits est annulée. Votre PIN reste inchangé.",
    UIMessage.FACTS_PIN_NO_RESET_PENDING.value: "Aucune réinitialisation du PIN des faits n'est en attente.",
    UIMessage.FACTS_PIN_USAGE.value: "Envoyez `$pin cancel` pour annuler une réinitialisation du PIN des faits en attente.",
    UIMessage.MEMORY_INBOX_CANDIDATES.value: "De nouveaux éléments venant de vos assistants attendent votre vérification : {count}. Ils sont dans le Cabinet, rubrique Mémoire : rien n'entre dans votre mémoire sans votre confirmation.",
    UIMessage.MEMORY_INBOX_CANDIDATES_FROM.value: "De nouveaux éléments venant de *{source}* attendent votre vérification : {count}. Ils sont dans le Cabinet, rubrique Mémoire : rien n'entre dans votre mémoire sans votre confirmation.",
}
