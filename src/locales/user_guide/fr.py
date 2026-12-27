"""The user guide in French: the full text, never shortened (the model and its rules: `src/domain/user_guide.py`)."""
from src.domain.user_guide import (
    Bullets, CaseDiagram, Command, CommandList, GuideChrome, GuideGroup, GuideLink, GuideSection, GuideSubsection,
    ModeCell, ModeGrid, Paragraph, PlaceCard, PlaceCards, QuickAnswer, SignalCard, SignalCards, Steps, Table, UserGuide,
)

_WHY = GuideSection(id="why", emoji="🧭", title="Pourquoi cette page", summary=(
    "Le bot ne repart pas de zéro à chaque fois : il se souvient de toi et garde ton travail à quelques "
    "endroits. Quand tu sais ce qui vit où, tu peux faire plus que poser des questions — tu peux proposer "
    "comment organiser le travail. Si tu expliques quelque chose au bot pour la deuxième fois, c'est le signe "
    "que ta façon de travailler peut être améliorée."), blocks=(
    Paragraph(
        "Le bot n'est pas un chat qui repart de zéro à chaque fois. Il a cinq « lieux de stockage » et plusieurs "
        "façons de travailler : la mémoire sur toi, l'historique de chaque chat, les fichiers de travail (le "
        "workspace), les procédures enregistrées (les compétences) et les exécutants externes (les workers). Si tu "
        "comprends où vit quoi et ce qui va où, tu peux faire mieux que poser des questions : tu peux **proposer au "
        "bot comment organiser le travail** : « créons un fichier pour ça », « fais-en une compétence », « confie ça à un "
        "worker »."),
    Paragraph(
        "La règle principale : si tu expliques quelque chose au bot pour la deuxième fois, c'est le signe que "
        "ta façon de travailler peut être améliorée. Comment, c'est expliqué plus bas."),
    Paragraph(
        "Si tu ne sais pas quoi demander, écris simplement au bot « que sais-tu faire ? » ou envoie `$help` : c'est "
        "la liste des commandes."),
))

_CONNECT_SLACK_DM = GuideSubsection(id="slack-dm", title="Messages directs dans Slack", blocks=(
    Paragraph(
        "C'est ta conversation principale avec le bot. Ici, il n'y a rien à ajouter : les messages directs marchent "
        "tout de suite."),
    Steps((
        "Dans Slack, trouve le bot par son nom : avec la recherche, ou dans la liste des applications de la barre "
        "latérale.",
        "Ouvre tes messages directs avec lui et écris n'importe quoi.",
        "Si le bot répond (en anglais) qu'il faut d'abord t'inscrire, ouvre le Cabinet, connecte-toi avec Google et "
        "relie ton compte Slack : Cabinet → Paramètres → Connexions, la ligne « Telegram, Slack, téléphone ». Le "
        "Cabinet te demande ton ID de membre Slack : la réponse du bot l'affiche déjà.",
    )),
    Paragraph("Comment fonctionne l'historique de ce chat : voir Les chats."),
))

_CONNECT_SLACK_CHANNELS = GuideSubsection(id="slack-channels", title="Canaux Slack", blocks=(
    Paragraph(
        "Le bot n'entend un canal Slack que s'il en est membre, et c'est toi qui l'y fais entrer. C'est nécessaire, "
        "par exemple, pour le canal privé d'un projet (voir Les projets)."),
    Steps((
        "Ouvre le canal, ou crée-le : par exemple un canal privé « garden-shed ».",
        "Ajoute le bot de l'une de ces deux façons. Soit tu envoies `/invite @BOTNAME` dans le canal (BOTNAME est "
        "le nom du bot dans ton Slack), soit tu ouvres les paramètres du canal (clique sur son nom), tu vas dans "
        "l'onglet des intégrations (**Integrations** dans un Slack en anglais), tu appuies sur l'ajout d'applications "
        "(**Add apps**) et tu choisis le bot.",
        "Vérifie l'en-tête du canal : le bot doit maintenant faire partie des membres. Si l'en-tête affiche toujours "
        "**1** membre, ce membre, c'est toi, et le bot n'est pas encore là.",
        "Écris dans le canal. Le bot répond.",
    )),
    Paragraph(
        "**Une mention avec @ n'ajoute pas le bot.** Écrire `@BOTNAME` dans un canal où le bot n'est pas ne lui "
        "parvient pas : Slack ne lui transmet pas le message, et le bot se tait. Ajoute-le d'abord, écris ensuite."),
))

_CONNECT_SLASH = GuideSubsection(id="slash-commands", title="Les commandes slash dans Slack", blocks=(
    Paragraph(
        "Les commandes comme `/geo` marchent depuis n'importe quel chat Slack, même depuis un canal où le bot n'est "
        "pas. Mais la réponse **arrive toujours dans tes messages directs avec le bot**, pas là où tu as tapé la "
        "commande. Ainsi, aucune réponse qui t'est destinée ne tombe sous les yeux d'autres personnes."),
    Paragraph(
        "Donc, si `/geo` marche, cela ne veut pas dire que le bot est dans ce canal : un message ordinaire peut y "
        "rester sans réponse."),
    Paragraph(
        "Toutes les commandes n'ont pas de forme slash : seulement celles que Slack propose quand tu tapes `/`. "
        "Écris toutes les autres avec `$` (la liste : `$help`)."),
))

_CONNECT_PRIMARY = GuideSubsection(id="primary", title="Le chat principal", blocks=(
    Paragraph(
        "Le chat principal, c'est là où le bot écrit quand tu ne lui as rien demandé : rappels, résumés du matin, "
        "alertes. Il n'y a qu'un chat principal pour les deux messageries."),
    Steps((
        "Ouvre le chat où tu veux recevoir les notifications. D'habitude, ce sont tes messages directs avec le bot "
        "dans Slack, ou ton chat avec lui dans Telegram.",
        "Envoie `$primary`.",
        "Le bot confirme que les notifications arrivent désormais ici.",
    )),
    Paragraph(
        "Tant que tu n'as pas choisi de chat principal, le bot écrit là où tu lui as écrit en dernier. Un canal lié à "
        "un agent ou à un projet ne peut pas être le chat principal. Sans chat principal, un projet ne peut pas être "
        "créé."),
))

_CONNECT_TELEGRAM = GuideSubsection(id="telegram", title="Telegram", blocks=(
    Paragraph(
        "Dans Telegram, le bot travaille dans ton **chat privé** avec lui. La mémoire, les rappels, les fichiers, les "
        "messages vocaux et les commandes `$` marchent comme dans Slack."),
    Steps((
        "Trouve le bot dans Telegram par son nom et ouvre le chat.",
        "Écris n'importe quel message.",
        "Si le bot répond (en anglais) qu'il faut d'abord t'inscrire, sa réponse contient ton ID Telegram. Relie-le "
        "(Cabinet → Paramètres → Connexions, la ligne « Telegram, Slack, téléphone »), puis écris de nouveau au bot.",
    )),
    Paragraph("Les discussions de groupe ne sont pas prises en charge : parle au bot seulement dans ton chat privé."),
    Paragraph(
        "Les projets et les commandes slash n'existent que dans Slack (voir Les projets). Dans Telegram, écris les "
        "commandes avec `$`, par exemple `$primary` ou `$help`. Au lieu de `$geo`, envoie ta position : le menu 📎, "
        "puis Position."),
))

_CONNECT_PROBLEMS = GuideSubsection(id="problems", title="Si quelque chose ne va pas", blocks=(
    Table(
        headers=("Signal", "Que faire"),
        rows=(
            ("Le bot se tait dans un canal",
             "Vérifie les membres du canal. Si le bot n'y est pas, ajoute-le : `/invite @BOTNAME`, ou les paramètres "
             "du canal, l'onglet des intégrations, l'ajout d'applications"),
            ("J'ai mentionné le bot, et il se tait",
             "Une mention n'ajoute pas le bot à un canal. Ajoute-le d'abord"),
            ("La réponse est arrivée dans mes messages directs, pas dans le canal",
             "C'était une commande slash (`/geo`) : elle répond toujours dans tes messages directs avec le bot"),
            ("Le bot a répondu qu'il faut d'abord s'inscrire",
             "Connecte-toi au Cabinet et relie ce compte : Cabinet → Paramètres → Connexions"),
            ("Un rappel est arrivé au mauvais endroit", "Envoie `$primary` dans le chat où tu veux les recevoir"),
            ("`$project` ne marche pas dans Telegram", "Les projets n'existent que dans Slack"),
        ),
    ),
))

_CONNECT = GuideSection(id="connect", emoji="🔌", title="Connecter le bot : Slack et Telegram", summary=(
    "Le bot n'entend que les chats dont il est membre. Les messages directs avec lui marchent tout de suite. Dans un "
    "canal Slack, c'est toi qui l'ajoutes : une mention avec @ ne l'ajoute pas. Dans Telegram, seulement le chat "
    "privé."), blocks=(
    Paragraph(
        "**La règle principale.** Le bot ne lit pas tout Slack. Il ne voit que les chats où on l'a ajouté. Si le bot "
        "ne fait pas partie des membres d'un canal, il se tait, quoi que tu y écrives."),
), more=(
    Paragraph(
        "**Qui peut parler au bot.** Seule une personne dont l'adresse e-mail figure sur la liste d'accès et qui "
        "s'est connectée une fois au Cabinet avec Google. C'est là aussi (Cabinet → Paramètres → Connexions, la "
        "ligne « Telegram, Slack, téléphone ») que tes comptes Slack et Telegram te sont reliés, et c'est grâce à ce "
        "lien que le bot te reconnaît. À toute autre personne, dans Slack comme dans "
        "Telegram, le bot répond seulement (en anglais) qu'il faut d'abord s'inscrire, avec un lien vers le Cabinet "
        "et son propre ID Slack ou Telegram, celui à donner à qui l'ajoute dans le Cabinet. Une nouvelle personne obtient l'accès ainsi : l'administrateur ajoute son "
        "e-mail à la liste, puis elle se connecte au Cabinet et relie son Slack ou son Telegram."),
), parts=(
    _CONNECT_SLACK_DM,
    _CONNECT_SLACK_CHANNELS,
    _CONNECT_SLASH,
    _CONNECT_PRIMARY,
    _CONNECT_TELEGRAM,
    _CONNECT_PROBLEMS,
))

_MEMORY_QUESTIONS = GuideSubsection(id="questions", title="Quand le bot demande si un fait est toujours vrai", blocks=(
    Paragraph(
        "Les faits vieillissent : un numéro de téléphone change, un projet est annulé. Quand le bot ne peut pas dire "
        "si un fait ancien tient toujours, il te pose la question. Ainsi la mémoire reste juste sans que tu aies à la "
        "vérifier toi-même."),
    Bullets((
        "Le bot pose **une seule question à la fois** et cite le fait.",
        "Réponds par un seul chiffre, en réponse à sa question : **1** oui, toujours vrai ; **2** plus maintenant ; "
        "**3** jamais ; **4** je ne me souviens pas. Tes propres mots dans une réponse marchent aussi.",
        "Dans Slack, tu peux plutôt appuyer sur un bouton sous la question.",
        "Les questions en attente sont aussi dans le Cabinet (Cabinet → Mémoire) : chaque fait en entier, avec ses "
        "boutons.",
        "Une fois par semaine, le bot envoie la liste des faits qu'il a mis de côté. Pour en ramener un, dis au bot "
        "dans le chat qu'il est toujours vrai.",
    )),
))

_MEMORY_ASSISTANTS = GuideSubsection(id="from-assistants", title="La mémoire venue de tes autres assistants IA", blocks=(
    Paragraph(
        "Tu parles peut-être aussi à d'autres assistants IA. Si tu les connectes à la boîte de réception de la "
        "mémoire du bot (un connecteur à part, que tu ajoutes toi-même), ils peuvent envoyer au bot ce qu'ils ont "
        "appris sur toi, et tu n'as pas à raconter deux fois la même chose. Rien de ce qu'ils envoient ne devient "
        "mémoire tout seul : c'est toi qui confirmes chaque élément."),
    Steps((
        "Les assistants envoient ce qu'ils ont appris. Une fois par jour, le bot fait le tri et ne garde que ce qui "
        "vaut la peine d'être retenu.",
        "Chaque élément t'attend dans Cabinet → Mémoire → De vos assistants. Corrige la formulation ou les dates si "
        "besoin, puis appuie sur « Vrai » ou « Faux ».",
        "Environ une heure après ton dernier « Vrai », les éléments confirmés entrent dans la mémoire comme "
        "n'importe quel autre fait.",
    )),
), more=(
    Bullets((
        "Un élément laissé sans réponse pendant 30 jours expire.",
        "Quels assistants sont connectés, à quelle fréquence le bot trie ce qu'ils envoient (chaque jour, tous les "
        "2 ou 3 jours, une fois par semaine) et « Révoquer », qui coupe un assistant aussitôt : Cabinet → "
        "Paramètres → Connexions → Mémoire des assistants.",
    )),
))

_MEMORY_DATA = GuideSubsection(id="your-data", title="Une copie de tes données", blocks=(
    Paragraph(
        "Tes données t'appartiennent. Tu peux en télécharger une copie à tout moment, et récupérer tes faits depuis "
        "une telle copie."),
    Bullets((
        "Dans le Cabinet (Cabinet → Paramètres → Plus → Données et confidentialité), le bouton « Télécharger mes "
        "données » donne une seule archive ZIP : la mémoire, les conversations, les rappels et l'index de ton "
        "courrier et de ton drive. Si tu as défini un PIN de la Mémoire, le Cabinet te le demande d'abord. Tu peux "
        "aussi verrouiller le fichier avec un mot de passe à toi.",
        "« Restaurer depuis une archive », au même endroit, ramène les faits de la mémoire depuis une archive que tu "
        "as téléchargée. Il demande quoi restaurer, et la mémoire n'est restaurée que si tu la choisis. Il rajoute "
        "les faits qui manquent, et ceux qui sont déjà en mémoire restent tels quels.",
    )),
))

_CHATS_VOICE = GuideSubsection(id="voice", title="Les messages vocaux", blocks=(
    Paragraph(
        "Quand taper est peu pratique, enregistre un message vocal dans Slack ou Telegram. Le bot le transforme en "
        "texte et le traite exactement comme si tu l'avais écrit : il marche avec tout le reste et entre dans la "
        "mémoire de la même façon."),
    Bullets((
        "Indique au bot quelles langues tu parles dans Cabinet → Paramètres → Profil → Langues des messages vocaux. "
        "Tu peux en choisir plusieurs, donc changer de langue au milieu d'une phrase ne pose pas de problème.",
        "Si le bot ne comprend pas un enregistrement, il le dit au lieu de deviner.",
        "Un fichier audio que tu envoies, c'est autre chose : il reste une pièce jointe, et le bot le lit comme un "
        "fichier.",
    )),
))

_CHATS_LANGUAGE = GuideSubsection(id="language", title="Dans quelle langue le bot répond", blocks=(
    Paragraph("Deux réglages en décident, tous deux dans Cabinet → Paramètres → Profil."),
    Bullets((
        "**Langue de l'interface** : la langue du Cabinet lui-même.",
        "**Langue des réponses** : la langue des réponses du bot. « Comme j'écris » (par défaut) : le bot répond "
        "dans la langue dans laquelle tu as écrit. « Toujours en … » : le bot répond toujours dans la langue de "
        "l'interface, quelle que soit la langue dans laquelle tu écris.",
    )),
))

_CHATS_GEO = GuideSubsection(id="geo", title="Partager où tu es", blocks=(
    Paragraph(
        "Parfois la réponse dépend de l'endroit où tu es : la pharmacie la plus proche, si tu arriveras à temps. Tu "
        "peux donner exprès ta position au bot. Il la garde dans la conversation et peut s'y rapporter plus tard "
        "(« si tu es encore à la salle de sport »)."),
    Bullets((
        "**Slack**, dans tes messages directs avec le bot : envoie `$geo`. Le bot répond avec un lien à usage unique, "
        "valable 10 minutes. Ouvre-le sur ton téléphone ou ton ordinateur, et la page partage ta position. "
        "`$geo la salle Iron Temple est-elle encore ouverte ?` pose la question en même temps que l'endroit.",
        "**Telegram** : envoie une position (le menu 📎, puis Position). Le bot note le point et l'adresse la plus "
        "proche, et répond si tu as écrit un texte avec.",
        "**Un appel avec Lelik** depuis le navigateur : appuie sur le bouton de position de la page d'appel.",
        "Ton lieu de domicile ne change pas pour autant.",
        "**Depuis l'app iPhone** : pendant un appel, appuie sur « Où suis-je », ou laisse l'app envoyer ta position "
        "au début d'un appel (voir L'app iPhone › Appeler Lelik).",
    )),
))

_CHATS_CALLS = GuideSubsection(id="calls", title="Les appels avec Lelik", blocks=(
    Paragraph(
        "Parfois parler est plus simple qu'écrire. Pendant un appel, tu parles à Lelik, le partenaire vocal du bot. "
        "Il sait ce que le bot sait de toi, y compris votre chat récent, et tu peux l'interrompre comme une "
        "personne."),
    Bullets((
        "**Par téléphone** : compose le numéro du bot depuis ton téléphone relié (Cabinet → Paramètres → Connexions, "
        "la ligne « Telegram, Slack, téléphone »). Le bot raccroche et te rappelle en quelques secondes. Le rappel "
        "prouve que c'est toi, donc il n'y a pas de PIN.",
        "**Depuis le navigateur** : le bouton d'appel sur le premier écran du Cabinet. Pas de numéro à composer ni de "
        "rappel, et le son est plus net. La façon dont l'écran d'appel s'ouvre se règle dans Cabinet → Paramètres → "
        "Voix → Modes d'appel.",
        "**Cours de langue** : une leçon a deux parties, une dans le chat, puis un appel avec Lelik, d'une dizaine de "
        "minutes, le soir même ou quand cela te convient. Quand tu raccroches, envoie l'appel au cours d'une seule "
        "touche ; la leçon compte une fois que le bot l'a lu. Un seul bouton, « Tuteur », sert pour toutes les "
        "langues. Si tu as deux cours ou plus, il demande d'abord quelle leçon ; touche celle que tu veux, puis encore "
        "une fois, et l'appel commence.",
        "**Le texte de l'appel** : dans le navigateur et dans l'app iPhone, l'interprète et le tuteur affichent les mots "
        "à l'écran. « Masquer le texte » les retire et « Afficher le texte » les ramène, avec tout ce qui s'est dit "
        "entre-temps. Pendant une leçon, cela te permet de comprendre d'abord à l'oreille.",
        "Pendant l'appel, Lelik vérifie lui-même ta mémoire et des faits rapides sur internet. Une course (« rappelle-"
        "moi… », « envoie-moi les liens »), il la confie au bot et continue de parler ; le bot donne le résultat "
        "dans le chat.",
        "Quand tu raccroches, une courte note arrive dans le chat si tu as dit à Lelik quelque chose qui vaut d'être "
        "retenu : sur ta vie, une décision ou un projet, ou une demande restée ouverte. La note t'attend aussi dans "
        "Cabinet → Mémoire → De vos assistants, et elle n'entre dans la mémoire qu'une fois que tu appuies sur "
        "« Vrai » pour ce qu'elle dit de juste. Un appel qui n'était qu'une question rapide, comme la météo, ne "
        "laisse pas de note.",
        "**Depuis l'app iPhone** : une touche, et l'appel continue même écran éteint (voir L'app iPhone › Appeler "
        "Lelik).",
    )),
))

_WORKSPACE_REMINDERS = GuideSubsection(id="reminders", title="Les rappels : ce qu'ils savent faire", blocks=(
    Paragraph(
        "Un rappel, c'est une tâche avec une heure. Quand l'heure arrive, le bot ouvre une nouvelle conversation et "
        "fait ce que dit le rappel : il cherche, écrit, résume et t'envoie le résultat. Ce n'est pas qu'une "
        "sonnerie."),
    Bullets((
        "**N'importe quel horaire.** Une fois, ou encore et encore : chaque jour, certains jours de la semaine, un "
        "jour du mois, toutes les quelques heures. Plusieurs jours ou heures tiennent dans un seul rappel : « chaque "
        "mardi et vendredi à 8 h ». Le pas le plus court est de 5 minutes.",
        "**Quand il s'arrête.** Un rappel répété tourne jusqu'à ce qu'on le supprime. Tu peux aussi y écrire sa fin : "
        "« toutes les 10 minutes, vérifie le vol jusqu'à son départ ».",
        "**Chaque changement est confirmé.** À chaque fois qu'un rappel est créé, modifié ou supprimé, un message "
        "arrive aussitôt.",
        "**Tous les rappels au même endroit.** L'onglet Rappels du Cabinet les montre tous, ceux du bot compris ; tu "
        "peux aussi y en créer, modifier et supprimer.",
    )),
), more=(
    Paragraph(
        "**Le bot se fixe aussi des rappels à lui-même.** De sa propre initiative, il peut créer, modifier ou "
        "supprimer un rappel : pour revenir à un sujet dont vous avez parlé, vérifier une tâche qu'il a confiée, ou "
        "ne pas rater quelque chose d'urgent. C'est voulu, pas une erreur. Chaque fois, tu reçois le même message que "
        "pour tes propres rappels, donc tu peux le supprimer ou le modifier si tu n'en veux pas."),
))

_WORKSPACE_MAKE = GuideSubsection(id="make", title="Ce que le bot sait fabriquer", blocks=(
    Paragraph(
        "En plus de répondre, le bot sait fabriquer des choses finies et les envoyer dans le chat. Dis avec tes mots "
        "ce dont tu as besoin et à quoi ça doit servir."),
    Bullets((
        "**Un document Word (DOCX)** : « écris une lettre de réclamation au propriétaire pour le chauffage en panne, "
        "en fichier Word ».",
        "**Un PDF** : « fais une facture en PDF ». Tu reçois le fichier et un lien pour le voir dans le navigateur.",
        "**Une page web** : « fais un résumé d'une page de mon épargne avec des graphiques ». Elle arrive sous forme "
        "de lien, et toute personne qui a le lien peut ouvrir la page.",
        "**Une image** : décris-la, ou joins une photo et dis quoi changer. Le bot peut d'abord poser quelques "
        "questions : le style, à quoi elle sert, le texte qui doit y figurer.",
        "**Une courte vidéo** : décris-la, ou joins une photo ou une vidéo et dis quoi faire. Par défaut, le clip dure "
        "5 secondes en qualité standard ; demande si tu la veux plus longue ou plus nette. Une vidéo prend quelques "
        "minutes : le bot dit qu'elle est en route et l'envoie ici quand elle est prête.",
    )),
), more=(
    Paragraph(
        "Les documents se font aussi en arrière-plan : le bot confirme la demande, et le fichier arrive un peu plus "
        "tard. Un fichier du chat peut servir de matière : « fais un PDF à partir de ce fichier »."),
))

_SEARCH_MAIL = GuideSubsection(id="mail", title="Ton courrier", blocks=(
    Paragraph(
        "Quand Gmail est connecté (Cabinet → Paramètres → Connexions → Gmail), le bot indexe ta boîte, et tu peux "
        "travailler avec ton courrier dans la conversation. Il y a trois niveaux, qui s'enchaînent dans la même "
        "conversation :"),
    Steps((
        "**Trouver** : « trouve les e-mails de l'école sur la sortie scolaire ». Par sujet, expéditeur, date ou "
        "contenu.",
        "**Lire l'e-mail en entier** : « montre-moi le texte complet de cet e-mail ».",
        "**Lire une pièce jointe** : « lis le PDF joint à cette facture », scans compris.",
    )),
    Paragraph(
        "Ensuite, le bot peut envoyer la pièce jointe ici, en fichier : « envoie-moi le PDF de cette facture »."),
))

_SEARCH_ATTACHMENTS = GuideSubsection(id="attachments", title="Les fichiers que tu envoies dans le chat", blocks=(
    Paragraph(
        "Envoie des fichiers au bot directement dans le chat : documents, PDF, tableurs, images. Il les garde, donc "
        "tu n'as pas à renvoyer un fichier :"),
    Bullets((
        "il lit un fichier à n'importe quel tour suivant : « quel était le total dans le tableau que je t'ai envoyé "
        "hier ? » ;",
        "il se sert d'un fichier comme matière pour un nouveau document : « fais un PDF à partir de ce fichier » ;",
        "il supprime un fichier dont tu n'as plus besoin ;",
        "il renvoie n'importe quel fichier dans le chat : un fichier que tu as envoyé, un document qu'il a fait, un "
        "fichier de ton drive ou une pièce jointe d'un e-mail.",
    )),
    Paragraph(
        "Les fichiers du chat sont gardés 30 jours. Pour en garder un pour de bon, demande : « enregistre ce fichier "
        "sur mon drive ». Le bot lit tout ce qui peut être converti en texte (DOCX, PDF, CSV, TXT, XLSX et "
        "similaires) et regarde les images."),
))

_SEARCH_DRIVE = GuideSubsection(id="drive", title="Ton drive", blocks=(
    Paragraph(
        "Le drive, c'est là où tes fichiers sont gardés pour de bon, contrairement aux fichiers du chat. Connecte "
        "Google Drive ou OneDrive dans le Cabinet, dans l'onglet Disques ; plusieurs drives, c'est possible. Ensuite "
        "tu travailles avec tes fichiers dans la conversation :"),
    Bullets((
        "**Trouver** : « trouve le contrat de location », « les photos du voyage d'août dernier », « tous mes "
        "tableurs ». Par nom (les fautes de frappe ne gênent pas), type, date, dossier, et lieu où une photo a été "
        "prise.",
        "**Répondre d'après le contenu** : « quel est le préavis dans mon bail ? ». Le bot lit aussi les scans et "
        "les tickets photographiés, et dit de quel fichier vient la réponse.",
        "**Les enregistrements** : une fois la transcription activée, le bot trouve l'audio et la vidéo d'après ce "
        "qui y est dit et ouvre la transcription ; l'enregistrement lui-même arrive sous forme de lien.",
        "**Garder et ranger** : « garde ce fichier » (il va dans le dossier Inbox du drive, ou dans le dossier que "
        "tu nommes), « note ça », « qu'y a-t-il dans Meetings ? », renommer, déplacer, créer des dossiers.",
        "**Supprimer** : un fichier ou un dossier entier va dans la corbeille du drive, et le bot écrit dans le chat "
        "ce qu'il a supprimé.",
        "**Les fichiers supprimés** : demande au bot de « chercher dans les fichiers supprimés ». Les transcriptions "
        "des enregistrements supprimés et ce que tu as dit sur des fichiers supprimés sont gardés.",
    )),
), more=(
    Paragraph("Bon à savoir :"),
    Bullets((
        "Google Docs, Sheets et Slides sont lus et fouillés, mais pas modifiés.",
        "Le bot écrit seulement dans le dossier que tu as autorisé ; tout le reste reste en lecture seule.",
        "Avec plusieurs drives, donne un nom à chacun. Le bot cherche dans tous, sauf dans un drive marqué pour "
        "n'être fouillé que quand tu le nommes : dis alors « sur mon drive de travail ».",
        "Dis au bot ce qu'est un drive entier : « mon drive de travail, ce sont les fichiers Acme ». Il garde cette "
        "note et s'en sert pour distinguer tes drives.",
        "Tous les réglages d'un drive (son nom, les dossiers, l'indexation, la transcription, la déconnexion) sont "
        "dans le Cabinet. Dans le chat, le bot te dit seulement où.",
    )),
))

_SEARCH_FILE_NOTES = GuideSubsection(id="file-notes", title="Ce que tu dis au bot sur un fichier", blocks=(
    Paragraph(
        "Le nom d'un fichier en dit souvent peu. Dis au bot ce qu'est un fichier ou un dossier : « c'est la facture "
        "de la réparation de la salle de bain », « c'est une facture, pas un ticket de caisse ». Le bot garde tes "
        "mots avec ce fichier, et la recherche retrouve ensuite le fichier grâce à eux. Ils ne sont gardés ni sur le "
        "drive lui-même ni dans la mémoire."),
    Bullets((
        "Tu vois exactement ce qui a été gardé. Tu peux le compléter (« ajoute le montant de la TVA »), annuler le "
        "dernier changement (« annule ça ») ou l'enlever (« oublie ce que j'ai dit dessus »). Pour effacer pour de bon "
        "la note d'un fichier, avec son historique, le bot envoie une commande de confirmation, "
        "`$drive-notes erase CODE` : renvoie-la.",
        "Ce que tu as dit sur un fichier que tu as supprimé ensuite est gardé aussi : demande au bot de « chercher "
        "dans les fichiers supprimés » pour le retrouver.",
        "Pour effacer tout ce que tu as dit au bot sur **tous** tes fichiers, présents et supprimés, avec son "
        "historique, envoie `$drive-notes erase-all`. Le bot répond avec une commande de confirmation : renvoie-la, "
        "et tout est effacé pour de bon.",
    )),
))

_MEMORY = GuideSection(id="memory", emoji="🧠", title="Comment fonctionne la mémoire : où tout est gardé", summary=(
    "Le bot a deux sortes de mémoire. **L'historique du chat** est court, et chaque chat a le sien. **La mémoire "
    "à long terme** (les faits sur toi) est commune à tous les chats, mais elle se remplit seulement à partir de "
    "tes propres mots et seulement après quelques heures. Un fait erroné se corrige dans le Cabinet."), blocks=(
    Paragraph(
        "Le bot a deux sortes de mémoire, et les confondre est la première source de déception. **L'historique du "
        "chat** est court, et chaque chat a le sien. **La mémoire à long terme** (les faits sur toi) est commune à "
        "tous les chats, mais elle se remplit avec un délai et seulement à partir de tes propres mots."),
    PlaceCards(
        headers=("Où", "Ce qu'il y a", "Combien de temps ça vit", "Qui y écrit"),
        cards=(
            PlaceCard(emoji="💬", name="Historique du chat", holds="Les derniers messages de ce chat",
                      lifetime="Quelques dizaines de messages ; ensuite les plus anciens passent dans la mémoire",
                      writer="Automatiquement"),
            PlaceCard(emoji="🧠", name="Mémoire à long terme (faits)",
                      holds="Des faits sur toi : personnes, projets, préférences, événements",
                      lifetime="Tant que le fait est vrai ; le bot vérifie les faits périmés en te posant la "
                               "question",
                      writer="Un processus d'arrière-plan, uniquement à partir de tes mots"),
            PlaceCard(emoji="📂", name="Workspace",
                      holds="Les fichiers de travail du bot : plans, journaux de suivi, règles d'un cas",
                      lifetime="Sans limite ; chaque version peut être restaurée",
                      writer="Le bot, à ta demande ou selon ses propres règles"),
            PlaceCard(emoji="🛠", name="Compétences", holds="Des procédures enregistrées « comment faire X »",
                      lifetime="Sans limite", writer="Toi seul, avec une commande de confirmation"),
            PlaceCard(emoji="☁️", name="Drive (Google/OneDrive)", holds="Tes documents, s'il est connecté",
                      lifetime="Comme sur le drive", writer="Toi ; le bot seulement dans le dossier autorisé"),
            PlaceCard(emoji="📎", name="Fichiers du chat", holds="Les pièces jointes que tu as envoyées",
                      lifetime="30 jours", writer="Toi"),
        ),
    ),
), more=(
    Paragraph("Trois choses à savoir sur la mémoire à long terme :"),
    Bullets((
        "**Les mots du bot ne deviennent jamais des faits.** La mémoire se construit uniquement à partir de ce que "
        "tu as écrit (ou dit à voix haute). Si le bot a trouvé quelque chose dans un document ou un e-mail et que "
        "ça vaut la peine d'être retenu, demande-le : il te proposera une liste, et c'est toi qui l'enregistres "
        "avec la commande `$memory save CODE`.",
        "**La mémoire ne se remplit pas tout de suite.** Les messages passent dans la mémoire quand l'historique du "
        "chat déborde, et ils sont traités en arrière-plan : des heures, pas des secondes. Si tu veux qu'un autre "
        "chat ou Lelik, le compagnon vocal, apprenne plus vite ce que tu as dit, envoie `$consolidate`.",
        "**Une erreur dans la mémoire se corrige dans le Cabinet** (l'onglet Mémoire) : supprime le fait, ou clique "
        "sur Modifier et envoie au bot le texte généré.",
    )),
), parts=(
    _MEMORY_QUESTIONS,
    _MEMORY_ASSISTANTS,
    _MEMORY_DATA,
))

_CHATS = GuideSection(id="chats", emoji="💬", title="Les chats : comment fonctionne l'historique", summary=(
    "Chaque chat ne voit que ses propres messages, et un fil (thread) de Slack n'est pas un sujet à part. Le bot "
    "garde tes mots tels que tu les as écrits, et ses propres anciennes réponses seulement sous forme de résumé. "
    "Ce qui doit vivre des mois va dans un fichier de travail."), blocks=(
    Paragraph(
        "Un chat garde le contexte de la conversation pour les jours qui viennent ; ce qui doit vivre des mois va "
        "dans un fichier du workspace."),
    Paragraph("Comment l'historique fonctionne vraiment :"),
    Bullets((
        "**Chaque chat a son propre historique.** Un canal ou un message direct dans Slack, un chat dans Telegram "
        ": chacun a son propre fil. Dans un chat de projet, le bot ne voit pas ce dont tu as parlé dans le chat "
        "d'à côté.",
        "**Les fils (threads) de Slack ne sont pas un contexte séparé.** Pour le bot, une réponse dans un fil est "
        "simplement le message suivant dans le fil commun du canal. Si tu veux un sujet à part, crée un canal à "
        "part, pas un fil.",
        "**Tes mots sont gardés tels que tu les as écrits, tandis que les réponses du bot sont compressées.** Le "
        "bot voit en entier ses deux dernières réponses, et les plus anciennes sous la forme d'un court résumé. Il "
        "ne se souvient plus mot pour mot des détails d'une longue réponse d'il y a une semaine.",
        "**La fenêtre glisse.** Quand un chat accumule quelques dizaines de messages, les plus anciens passent "
        "dans la mémoire à long terme et disparaissent de l'historique du chat. Ce qui reste dans la mémoire, ce "
        "sont des faits sur toi, pas le déroulement de la discussion sur le projet.",
        "**Un chat abandonné est réinitialisé.** L'historique d'un chat où personne n'a écrit depuis 90 jours "
        "repart de zéro au message suivant.",
        "**La mémoire à long terme est commune.** Les faits sur toi que le bot a extraits dans n'importe quel chat "
        "deviennent disponibles dans tous les chats et dans les appels quelques heures plus tard.",
    )),
), more=(
    Paragraph(
        "Un cas particulier est le **chat lié à un agent** (`$agent NAME`) : tous les messages vont directement à "
        "un seul spécialiste, par exemple un chercheur. Ce que tu écris dans un tel chat **n'entre pas dans ta "
        "mémoire à long terme**. La liste des agents est `$agent list` ; pour délier le chat, envoie `$agent off`."),
), parts=(
    _CHATS_VOICE,
    _CHATS_LANGUAGE,
    _CHATS_GEO,
    _CHATS_CALLS,
))

_IPHONE_INSTALL = GuideSubsection(id="install", title="La première installation", blocks=(
    Paragraph(
        "Cela se fait une seule fois. Il faut une invitation, un compte Google et un iPhone avec iOS 26 ou plus récent."),
    Steps((
        "Demande deux choses à l'administrateur : une invitation à l'app, et ton adresse Google sur la liste d'accès. Si "
        "tu utilises déjà le bot, ton adresse est sur la liste.",
        "Installe l'app gratuite **TestFlight** depuis l'App Store. Notre app s'installe par elle.",
        "Ouvre l'invitation sur ton iPhone, touche **Accept**, puis **Install**.",
        "Ouvre la nouvelle app, **Alek**, et touche « Se connecter avec Google ». Choisis le compte qui est sur la liste "
        "d'accès.",
        "Quand l'iPhone le demande, autorise Face ID et le microphone. Face ID confirme que c'est toi avant un appel. "
        "Sans le microphone, ni les appels ni les notes ne marchent.",
        "Attends de voir l'écran d'accueil avec Lelik. Les appels et les notes vocales sont maintenant prêts.",
    )),
    Paragraph(
        "**Ouvre l'app une fois avant ta première note vocale**, avec internet. C'est à ce moment que le téléphone reçoit "
        "de quoi verrouiller tes notes pour que seul le bot puisse les ouvrir. Avant cela, l'enregistrement est refusé."),
    Paragraph(
        "**La position est demandée plus tard**, la première fois qu'un appel en a besoin. Autorise-la si tu veux que "
        "Lelik sache où tu es. Tout le reste marche sans elle."),
))

_IPHONE_CALLS = GuideSubsection(id="calls", title="Appeler Lelik", blocks=(
    Paragraph(
        "L'app est la façon la plus rapide d'appeler. Il n'y a pas de numéro à composer, et l'appel continue quand "
        "l'écran est éteint et le téléphone dans ta poche."),
    Bullets((
        "**Lelik** : touche-le sur l'écran d'accueil. L'appel commence tout de suite.",
        "**Interprète** et **Tuteur** : deux touches, pour qu'un contact accidentel n'appelle pas. Après la "
        "première, la ligne affiche « Touchez encore pour appeler ». Touche-la encore dans les trois secondes.",
        "**Tuteur, si tu as deux cours de langue ou plus** : la première touche ouvre la page « Quelle leçon ? » avec tes "
        "cours. Touche celui que tu veux, puis encore une fois dans les trois secondes. L'appel va à ce cours.",
        "**Depuis l'icône de l'app** : garde le doigt sur l'icône, puis choisis « Appeler Lelik », « Interprète » ou "
        "« Tuteur ». L'app s'ouvre et appelle ; pas besoin d'une deuxième touche. Si tu as deux cours de langue ou "
        "plus, « Tuteur » ouvre d'abord la page « Quelle leçon ? ».",
        "**À la voix** : demande à Siri (voir Les phrases pour Siri).",
        "**Dire à Lelik où tu es** : appuie sur « Où suis-je » pendant l'appel. Dans un appel avec l'interprète ou le "
        "tuteur, appuie d'abord sur le bouton à trois points.",
        "**Écouter sans lire** : les appels avec l'interprète et le tuteur affichent les mots à l'écran. « Masquer le "
        "texte », juste en dessous, les retire ; « Afficher le texte » les ramène, avec tout ce qui s'est dit entre-temps.",
    )),
    Paragraph(
        "Si tu n'as pas confirmé avec Face ID ces dernières minutes, l'app te le demande avant l'appel."),
), more=(
    Paragraph("Deux réglages pour ces appels se trouvent dans Cabinet → Paramètres → Voix :"),
    Bullets((
        "**Envoyer ma position à Lelik au début d'un appel dans l'application** : Lelik sait alors où tu es dès le "
        "premier mot. Cela marche pour les appels avec Lelik et avec l'interprète, pas avec le tuteur. C'est désactivé "
        "tant que tu ne l'actives pas, et l'app doit avoir le droit d'utiliser ta position.",
        "**Langues de l'interprète** : ta langue et celle vers laquelle traduire quand l'app ne sait pas où tu es. Quand "
        "elle le sait, la langue de ce pays passe en premier.",
    )),
))

_IPHONE_NOTES = GuideSubsection(id="notes", title="Les notes vocales", blocks=(
    Paragraph(
        "Une idée vient souvent quand tu as les mains prises : en promenade, à la cuisine. Dis-la à voix haute, et le bot "
        "la garde mot pour mot, puis y revient avec toi plus tard. Pendant que tu parles, tu n'as rien à décider."),
    Bullets((
        "**Dans l'app** : la ligne « Note vocale » sur l'écran d'accueil. La première touche la prépare, et la ligne "
        "affiche « Touchez encore pour enregistrer » ; la deuxième, dans les trois secondes, lance l'enregistrement. "
        "Lelik grandit à partir de son icône et écrit sur un porte-bloc. Ce n'est qu'une animation, pas tes mots : "
        "le texte apparaît plus tard dans Cabinet → Réception.",
        "**Sans ouvrir l'app** : le bouton Action, un bouton dans Control Center ou sur le Lock Screen (voir Le bouton "
        "Action), ou Siri (voir Les phrases pour Siri). Ils lancent l'enregistrement tout de suite, même quand le "
        "téléphone est verrouillé.",
    )),
    Paragraph("Comment se passe un enregistrement :"),
    Steps((
        "Attends le son de départ, puis parle. Un petit tic toutes les 10 secondes veut dire que le téléphone enregistre "
        "toujours.",
        "Quand tu as fini, arrête simplement de parler : après environ 10 secondes de silence, l'enregistrement se "
        "termine tout seul. Pour finir plus tôt, appuie sur « Arrêter l’enregistrement » dans l'app, sur « Arrêter » sur "
        "le Lock Screen, ou encore une fois sur le même bouton Action.",
        "Le son de fin veut dire que la note est gardée. Le téléphone l'envoie tout seul.",
    )),
    Paragraph(
        "**Où va la note.** Quand le téléphone l'a envoyée, son texte apparaît dans Cabinet → Réception. Une fois par "
        "jour, le matin si tu ne changes rien, le bot parcourt les nouvelles notes avec toi dans le chat principal. Pour "
        "chacune, il propose quoi faire : un rappel, quelque chose pour un projet, un fait à retenir, ou rien. Il ne fait "
        "rien tant que tu n'as pas répondu."),
), more=(
    Paragraph("Bon à savoir :"),
    Bullets((
        "Une note dure 5 minutes au maximum. Ensuite, l'enregistrement se termine tout seul et la note est gardée.",
        "Si tu ne dis rien pendant les 10 premières secondes, rien n'est gardé et tu entends un autre son.",
        "Un appel entrant termine l'enregistrement. Ce que tu as dit avant est gardé. Pendant un appel, tu ne peux pas "
        "enregistrer de note.",
        "**Sans internet**, tu peux quand même ouvrir l'app et enregistrer. Les notes attendent sur le téléphone et "
        "partent toutes seules plus tard. Jusqu'à 100 notes peuvent attendre, ou environ 35 si chacune dure 5 minutes. Les "
        "appels ont besoin d'internet : à la place de l'interprète et du tuteur, tu vois « Pas de connexion. Réessayer ». "
        "Les lignes reviennent toutes seules avec la connexion ; l'app peut demander Face ID.",
        "Une note ne peut pas être écoutée sur le téléphone : elle est verrouillée pour que seul le bot puisse l'ouvrir.",
        "Tu ne veux pas attendre le matin ? Envoie `$inbox` dans le chat principal, ou appuie sur « Traiter maintenant » "
        "dans Cabinet → Réception.",
        "Le moment où le bot parcourt les notes se règle dans Cabinet → Paramètres, ligne « Notes vocales » du groupe « Réception ».",
        "Si tu as mis un PIN sur la mémoire, le Cabinet le demande avant d'afficher la Réception.",
    )),
))

_IPHONE_ACTION_BUTTON = GuideSubsection(id="action-button", title="Le bouton Action", blocks=(
    Paragraph(
        "Le bouton Action est le petit bouton sur le côté de l'iPhone, au-dessus des boutons de volume. Donne-le aux notes "
        "vocales, et tu peux enregistrer sans déverrouiller le téléphone ni le regarder. Tous les iPhone n'ont pas ce "
        "bouton ; si le tien ne l'a pas, utilise Control Center ou le Lock Screen, plus bas."),
    Steps((
        "Ouvre sur l'iPhone **Settings** → **Action Button**.",
        "Fais glisser sur le côté jusqu'à **Controls**.",
        "Touche le bouton sous l'image et trouve **Capture**, de l'app Alek (sur un iPhone en français, il s'appelle "
        "« Enregistrer »).",
        "Essaie : garde le bouton Action appuyé. Tu entends le son de départ. Parle, puis garde-le appuyé encore une fois "
        "pour arrêter.",
    )),
    Paragraph("Le même bouton **Capture** peut aussi se placer ici :"),
    Bullets((
        "**Control Center** : fais glisser vers le bas depuis le coin en haut à droite, touche **+** en haut à gauche, "
        "puis **Add a Control**, et choisis **Capture**.",
        "**Lock Screen** : garde le doigt sur l'écran verrouillé, touche **Customize**, puis **Lock Screen**. Enlève la "
        "lampe ou l'appareil photo avec le signe moins, touche le signe plus, choisis **Capture**, puis **Done**.",
    )),
))

_IPHONE_SIRI = GuideSubsection(id="siri", title="Les phrases pour Siri", blocks=(
    Paragraph(
        "Avec Siri, tu n'as pas du tout besoin de tes mains. Appelle Siri comme d'habitude et dis une phrase : d'abord le "
        "début, puis une des fins, au choix. Par exemple : « Demande à Alek de noter ça »."),
    Paragraph(
        "Les phrases marchent dans la langue réglée pour Siri : sur l'iPhone, **Settings** → **Siri** → **Language**. Il "
        "n'y a pas de phrases en ukrainien."),
    Paragraph("Pour enregistrer une note vocale (marche aussi sur un téléphone verrouillé) :"),
    Table(
        headers=("Langue de Siri", "Début", "Une des fins, au choix"),
        rows=(
            ("Anglais", "Ask Alek",
             "to write this down; to write it down; to take this down; to jot this down; to note this down; to capture; "
             "to capture this; to remember; to remember this"),
            ("Russe", "Попроси Алека", "записать; записать это; запомнить; запомнить это"),
            ("Français", "Demande à Alek", "de noter ça; de retenir ça; d'écrire ça; de prendre note"),
            ("Espagnol", "Pídele a Alek", "que lo apunte; que lo anote; que lo recuerde; que tome nota"),
        ),
    ),
    Paragraph("Pour appeler Lelik (l'app s'ouvre, et Face ID confirme que c'est toi) :"),
    Table(
        headers=("Langue de Siri", "Début", "Une des fins, au choix"),
        rows=(
            ("Anglais", "Ask Alek",
             "to pick up; to hop on; to chat; for a chat; for a quick chat; to talk; to talk to me; for a catch-up"),
            ("Russe", "Попроси Алека", "поговорить; поболтать; выйти на связь"),
            ("Français", "Demande à Alek", "de discuter; de parler; de faire un point; de papoter"),
            ("Espagnol", "Pídele a Alek", "que hablemos; que charlemos; una charla; ponernos al día"),
        ),
    ),
    Paragraph(
        "Pour une note, dis seulement la phrase, attends le son de départ, puis dis ton idée. L'interprète et le tuteur "
        "n'ont pas de phrases à eux : lance-les depuis l'app ou son icône."),
))

_IPHONE_PROBLEMS = GuideSubsection(id="problems", title="Si quelque chose ne va pas", blocks=(
    Table(
        headers=("Signal", "Que faire"),
        rows=(
            ("Après la mise à jour vers iOS 27.3, Siri dit que l'app n'a pas ces commandes, ou **Capture** a disparu du "
             "bouton Action", "La nouvelle Siri ne voit pas les commandes de l'app. Reviens à la Siri classique : les "
             "étapes sont plus bas"),
            ("Siri propose l'app Notes, ou demande quelle app utiliser",
             "Dis « Ask Alek to write it down » si Siri est en anglais, « Demande à Alek de noter ça » si elle est en "
             "français"),
            ("« Connexion impossible, réessayez »", "Vérifie que tu as choisi le compte Google qui est sur la liste "
             "d'accès. Si oui, vérifie internet, puis demande à l'administrateur"),
            ("« Microphone bloqué »",
             "Sur l'iPhone, **Settings** → **Privacy & Security** → **Microphone** : active Alek"),
        ),
    ),
    Paragraph("Comment revenir à la Siri classique. Cela fait revenir les commandes :"),
    Steps((
        "Ouvre sur l'iPhone **Settings** → **Siri**.",
        "Touche **Turn Off Siri** et confirme.",
        "Touche **Turn On Siri**, puis **Use Siri Classic**.",
        "Essaie une phrase. Si le bouton Action était vide, choisis de nouveau **Capture** pour lui.",
    )),
    Paragraph("Quand une note ne peut pas être enregistrée, le téléphone affiche la raison. Sur un téléphone "
              "verrouillé, elle ne reste que quelques secondes :"),
    Table(
        headers=("Ce que dit le téléphone", "Que faire"),
        rows=(
            ("« Non enregistré : ouvrez l’app une fois pour configurer les notes »",
             "Ouvre Alek avec internet, connecte-toi et attends de voir l'écran d'accueil. Puis enregistre de nouveau"),
            ("« Non enregistré : déverrouillez le téléphone une fois après un redémarrage »",
             "Déverrouille le téléphone une fois. Ensuite, tu peux de nouveau enregistrer sur un téléphone verrouillé"),
            ("« Non enregistré : le micro est bloqué »",
             "Sur l'iPhone, **Settings** → **Privacy & Security** → **Microphone** : active Alek"),
            ("« Non enregistré : un appel est en cours »", "Termine l'appel, puis enregistre. Tous les appels comptent, "
             "pas seulement ceux avec Lelik"),
            ("« Non enregistré : trop de notes attendent d’être envoyées »",
             "Connecte-toi à internet, ouvre Alek et laisse partir les notes. Si l'écran d'accueil affiche « Notes non "
             "envoyées », vois plus bas : ces notes prennent aussi de la place"),
        ),
    ),
    Paragraph("Une ligne en haut de l'écran d'accueil de l'app n'apparaît que si une note n'est pas encore partie :"),
    Table(
        headers=("La ligne dans l'app", "Que faire"),
        rows=(
            ("« Notes en attente : 3 », parfois avec « hors ligne »",
             "Rien n'est perdu. Les notes partent toutes seules dès qu'il y a internet. Ouvrir l'app aide"),
            ("« Notes en attente : connexion requise »",
             "Ouvre l'app et confirme avec Face ID ; si elle le demande, connecte-toi avec Google. Les notes partent "
             "ensuite toutes seules. Si la ligne reste, demande à l'administrateur"),
            ("« Notes non envoyées : 1 »",
             "Le bot n'a pas pu accepter ces notes, et le téléphone ne réessaiera pas. Touche la ligne, puis « Envoyer le "
             "rapport » : il envoie un relevé technique de ce qui s'est passé, sans tes mots. « Supprimer » efface toutes "
             "ces notes pour de bon"),
        ),
    ),
))

_IPHONE = GuideSection(id="iphone", emoji="📱", title="L'app iPhone : appels et notes vocales", summary=(
    "L'app **Alek** fait deux choses : elle appelle Lelik en une touche, et elle enregistre ton idée pour le bot, même "
    "sur un téléphone verrouillé. Installe-la une fois et ouvre-la avant ta première note. Si Siri ou le bouton Action ne "
    "marche plus, voir Si quelque chose ne va pas."), blocks=(
    Paragraph(
        "L'app sert dans les moments où taper est peu pratique. Il y en a deux, et elle a un outil pour chacun :"),
    Bullets((
        "**Tu veux parler.** Appelle Lelik en une touche et parle comme dans un appel ordinaire.",
        "**Une idée est venue, et tu ne veux pas la perdre.** Enregistre-la en quelques secondes, sans déverrouiller le "
        "téléphone. Le bot y revient plus tard.",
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
        "**Il n'y a qu'une façon de changer quelque chose dans un projet : le dire avec des mots dans le canal du "
        "projet.** Le bot envoie une proposition avec un bouton. Tant que tu n'appuies pas dessus, rien ne change. "
        "Les commandes `$project` elles-mêmes ne servent qu'à peu de choses : créer, lier, délier, regarder, et aussi "
        "ajouter un module, enregistrer un brouillon et fixer le mode."),
)

_PROJECTS_MANAGER = GuideSubsection(id="manager", title="Comment marche un projet : le bot en est le chef de projet", blocks=(
    Paragraph(
        "Dans un projet, le bot ne se contente pas de répondre : il est le chef de projet et mène le travail selon les "
        "réglages du projet. Toi, tu es son client : tu dis ce que tu veux et tu décides. Tu es aussi celui qui fait "
        "l'essentiel du travail : la plupart des étapes sont les tiennes."),
    Bullets((
        "Il comprend ce que tu veux et découpe le travail en étapes.",
        "Il planifie, suit où en sont les choses et te fait des rappels. Pour ce qui reste ouvert, il se programme "
        "lui-même des rappels.",
        "Il a son propre avis : il signale les risques quand il les voit et propose des changements au plan, avec sa "
        "raison.",
        "Il ne se contente pas d'acquiescer ni de transmettre ce que rapporte un spécialiste ou un worker : il le "
        "pèse au regard de l'objectif et te dit ce que cela change pour le projet.",
    )),
), more=(
    Paragraph(
        "**Ce qu'il décide, et ce qu'il te demande.** Son propre travail, c'est à lui d'en décider : les recherches, "
        "ses notes et ses registres, à quel spécialiste ou worker s'adresser. Ce qui change ce que tu obtiens ou ce "
        "que tu dois faire (le résultat, les dates, ton temps ou ton argent) t'arrive comme sa proposition, avec la "
        "raison. Tout ce qui se fait en ton nom, comme envoyer un e-mail, réserver ou déposer un dossier, attend ton "
        "« oui », tout comme supprimer ou annuler quoi que ce soit qui t'appartient."),
    Paragraph(
        "**Sur quoi il se règle.** Les réglages du projet : le type (la forme du travail), le mode (comment le "
        "travail est mené en ce moment), les modules (les registres en plus qu'il tient) et le modèle ; les trois "
        "premiers sont expliqués plus bas. Et tes propres mots pour ce projet : le brief (à quoi sert le projet et "
        "quand il est fini) et tes règles."),
    Paragraph(
        "**Par défaut**, le bot mène le travail comme il est conçu pour ce type et ce mode. Il a aussi des repères "
        "intégrés pour les situations courantes d'un projet : un nouveau travail qui arrive, une question sur où on "
        "en est, un résultat qui revient d'un spécialiste ou d'un worker, le premier message après une synthèse."),
    Paragraph("**Tu peux régler la façon dont il mène**, avec des mots dans le canal du projet :"),
    Bullets((
        "tes règles pour ce projet : « ajoute une règle : demande d'abord le budget ». Là où tes règles s'écartent "
        "du comportement habituel du bot, ce sont les règles qui gagnent ;",
        "le brief : « note ça dans le brief » ;",
        "le mode : « passons ça en shaping » ;",
        "le modèle : « propose un modèle plus fort et dis-moi ce qu'il coûte ».",
    )),
    Paragraph(
        "Pour chacun, tu reçois un brouillon ou une proposition avec un bouton, et rien ne change tant que tu "
        "n'appuies pas dessus."),
    Paragraph(
        "**Tes compétences marchent ici aussi.** Dans un projet, c'est le même bot qui répond, avec tes compétences, "
        "ses outils et ses spécialistes. Quand une compétence et le projet tirent dans des sens différents, le projet "
        "passe d'abord : tes règles pour lui, puis la façon dont le bot mène les projets. Une compétence ou un fait "
        "que tu ajoutes dans un autre chat arrive dans le projet après sa synthèse suivante (voir À quoi sert un "
        "projet)."),
    Paragraph(
        "Ce qu'il fait dès la première conversation : voir Quoi dire au bot › Ce que fait le bot comme meneur du "
        "projet."),
))

_PROJECTS_WHY = GuideSubsection(id="why", title="À quoi sert un projet", blocks=(
    Paragraph(
        "Un chat ordinaire, c'est une mémoire courte. Le bot voit les quelques dizaines de derniers messages, ne se "
        "souvient de ses anciennes réponses que sous forme de résumé, et ce qui est sorti de la fenêtre devient de "
        "courts faits sur toi. Pour « quel temps fera-t-il demain », ça suffit. Pour un travail de plusieurs "
        "semaines, non : les plans, les décisions, les explications et les documents se perdent en route."),
    Paragraph(
        "Un projet, c'est un canal Slack séparé pour un long travail. Par exemple : monter un abri dans le jardin, "
        "préparer un examen, tenir un jardin partagé avec les voisins. Dans ce canal :"),
    Bullets((
        "**rien n'est coupé** pendant que vous travaillez : le bot voit toute la conversation et tout ce qu'il a "
        "fait ;",
        "**après une pause, le bot fait la synthèse lui-même** et l'écrit dans les fichiers du projet. La "
        "conversation suivante commence là où vous vous êtes arrêtés ;",
        "**le bot mène le travail**, il ne se contente pas de répondre : il sait lui-même ce qui vient ensuite et "
        "propose des étapes concrètes ;",
        "**rien n'entre dans la mémoire commune sur toi.** Tout ce qui est dit dans le canal reste dans le projet.",
    )),
), more=(
    Paragraph(
        "Quand un projet n'est pas utile : une question ponctuelle, une petite tâche d'un soir, une discussion en "
        "passant. Un chat ordinaire suffit pour ça."),
    Paragraph(
        "**Ce que le canal d'un projet ne fait pas.** Là, le bot ne cherche pas dans ta mémoire personnelle à chaque "
        "message et ne voit pas la liste de tes rappels : l'un comme l'autre appartiennent au chat principal, et dans "
        "un projet ils ne feraient que coûter de l'argent et détourner la conversation du travail. Ce que le chat "
        "principal apprend sur toi (un nouveau fait, un souhait durable, une nouvelle compétence, l'endroit où tu es) "
        "arrive dans le projet après sa synthèse suivante ; d'ici là, le projet travaille avec ce qu'il savait quand "
        "sa conversation a commencé. Il en va de même pour ce que tu supprimes de ta mémoire : cela quitte le projet à "
        "sa synthèse suivante."),
))

_PROJECTS_STORAGE = GuideSubsection(id="storage", title="Où les choses sont gardées et combien de temps elles vivent", blocks=(
    Table(
        headers=("Où", "Ce qu'il y a", "Combien de temps ça vit", "Qui écrit"),
        rows=(
            ("Le canal du projet dans Slack", "Toute la conversation en cours",
             "Jusqu'à la synthèse suivante, puis elle part dans l'archive",
             "Toi, le bot et les personnes que tu as invitées"),
            ("« Où on en est » (le fichier `state.md`)",
             "Le brief, le focus du moment, les décisions, les questions ouvertes, la prochaine étape, les jalons ou "
             "les contrôles",
             "Tant que le projet vit ; mis à jour à chaque synthèse",
             "Seulement la synthèse (ni le bot lui-même ni toi n'y écrivez à la main)"),
            ("Le journal (`log.md`)", "Ce qui a été décidé, mesuré, changé, avec les dates et les raisons",
             "Pour toujours", "Seulement la synthèse"),
            ("Les notes (`notes/` pour un objectif, `topics/` pour un domaine)",
             "Ce qui est déjà compris sur chaque sujet, avec la date et la source",
             "Pour toujours ; l'ancien n'est pas effacé, une correction est écrite à côté",
             "Le bot, au fil du travail"),
            ("Les documents (`materials/`, `files/`, la liste `materials.md`)",
             "Des textes, des fichiers, des liens vers le drive et vers des pages, avec une note « à quoi ça sert »",
             "Pour toujours", "Le bot, quand tu lui demandes de garder"),
            ("Tes règles (`rules.md`) et le brief", "Comment tu veux mener ce projet ; ce qui compte comme « fini »",
             "Tant que tu ne les changes pas", "Seulement toi, avec le bouton « Enregistrer »"),
            ("L'archive des conversations (`archive/`)", "Chaque conversation passée mot pour mot, par mois",
             "Pour toujours", "La synthèse"),
            ("Où en est un sous-projet (`subprojects/s1.md`, `s2.md`…)",
             "Une partie du projet : son brief, son focus, sa prochaine étape",
             "Tant que le projet vit ; mis à jour à chaque synthèse", "Seulement la synthèse"),
            ("Les sous-projets fermés (`subprojects/closed.md`)",
             "Chaque partie fermée, avec ce qui a été fait, ce qui en est sorti et comment elle s'est terminée",
             "Pour toujours", "Seulement la synthèse"),
        ),
    ),
    Paragraph(
        "Tout cela se trouve dans les fichiers de travail du bot, dans le dossier `projects/NAME/`. Le bot peut "
        "ouvrir ces fichiers depuis le chat principal aussi, si tu le demandes : « ouvre le projet garden-shed, où "
        "en est la prochaine étape ? ». Le canal d'un projet ne travaille qu'avec ses propres fichiers ; tout le "
        "reste dont il a besoin, tu le lui transmets (voir « Transmettre quelque chose à un projet depuis un autre "
        "chat »)."),
), more=(
    Paragraph(
        "Pour ajouter quelque chose à un projet depuis un autre chat, transmets-le plutôt : le projet s'en occupe "
        "dans son propre canal (voir Transmettre quelque chose à un projet depuis un autre chat)."),
    Paragraph(
        "**La synthèse** (dans le système, elle s'appelle le fold), c'est quand le bot relit toute la conversation "
        "et met à jour les fichiers du projet. La conversation elle-même part entière dans l'archive, et dans le "
        "canal le travail continue, court et dans le contexte. Cela se fait tout seul :"),
    Bullets((
        "quand tu ne dis rien dans le canal pendant environ deux heures ;",
        "quand tu envoies `$new` dans le canal du projet ;",
        "quand le canal est délié du projet ;",
        "quand la conversation devient trop longue.",
    )),
    Paragraph(
        "Si tout s'est bien passé, le bot n'écrit rien. Il ne te signale que ce qui ne s'est pas réglé tout seul."),
))

_PROJECTS_TYPES = GuideSubsection(id="types", title="Les types de projet", blocks=(
    Paragraph("Le type se choisit selon la forme du travail, pas selon le sujet."),
    Table(
        headers=("Type", "Pour quoi", "Ce que le bot y tient", "Exemple"),
        rows=(
            ("**Objectif** (`goal`)", "Un travail vers un résultat, qui a une fin",
             "Le critère « fini », les jalons avec leurs échéances, le rythme, les risques, ce qu'on attend des "
             "autres, les idées mises de côté, les leçons",
             "Un abri dans le jardin : sec, debout et qui ferme à clé d'ici juin"),
            ("**Domaine** (`area`)",
             "Ce que tu entretiens sans fin, ou un sujet que tu veux comprendre",
             "Le standard (ce que veut dire « en ordre »), les contrôles réguliers avec leur période, les notes par "
             "sujet, les idées, les objectifs qui en sont nés",
             "Le jardin partagé avec Kim et Jordan : le plan de la saison, la plate-bande nord, les roses en mars"),
            ("**Cours de langue** (`learning`)", "Une langue que tu veux apprendre à parler",
             "Ce que tu sais déjà dire, tes mots et leurs révisions, le plan des leçons ; le bot guide et enseigne. Chaque "
             "leçon a une partie dans le chat et un appel avec Lelik",
             "Commander un café et demander son chemin au prochain voyage"),
        ),
    ),
    Paragraph(
        "Si, à l'intérieur d'un domaine, apparaît un travail qui a une fin (par exemple « refaire la plate-bande nord "
        "d'ici le printemps »), le bot proposera d'en faire un objectif à part, ou un sous-projet du domaine quand ce "
        "travail a besoin des fichiers et de l'historique du domaine (voir Les sous-projets)."),
))

_PROJECTS_MODES = GuideSubsection(id="modes", title="Les modes : comment le travail est mené en ce moment", blocks=(
    Paragraph(
        "Un objectif ou un domaine a aussi un mode : la façon dont son travail est mené en ce moment. Le bot mène le "
        "travail comme le mode le demande. Dans un mode, il planifie des jalons et des dates et suit les étapes ; dans "
        "un autre, il t'aide d'abord à savoir ce que tu veux et ne planifie pas encore de dates. Un mode que le "
        "travail a dépassé le mène donc dans la mauvaise direction."),
    ModeGrid(
        title="Les quatre modes d'un objectif",
        rows=("Le résultat est clair", "Le résultat n'est pas encore clair"),
        columns=("Le chemin est clair", "Le chemin n'est pas encore clair"),
        cells=(
            ModeCell(mode="goal-dispatcher", title="Dates et étapes",
                     text="Le bot planifie des jalons et des dates et suit les étapes."),
            ModeCell(mode="goal-engineer", title="Trouver le chemin",
                     text="Le résultat peut être vérifié ; le chemin pour y arriver n'est pas encore trouvé."),
            ModeCell(mode="goal-shaping", title="Savoir ce que tu veux",
                     text="Le bot ne planifie pas encore de dates : il expose les options."),
            ModeCell(mode="goal-mapping", title="Explorer les deux",
                     text="Ni le résultat ni le chemin pour y arriver ne sont encore clairs."),
        ),
        note=(
            "Un domaine a deux modes à lui : `area-standard`, quand tu tiens un standard avec des contrôles "
            "réguliers, et `area-topic`, quand tu suis un sujet sans standard à tenir."),
    ),
), more=(
    Table(
        headers=("Mode", "Quand il convient"),
        rows=(
            ("`goal-dispatcher`", "Le résultat peut être vérifié, et le chemin pour y arriver est clair"),
            ("`goal-engineer`", "Le résultat peut être vérifié, mais le chemin pour y arriver n'est pas encore trouvé"),
            ("`goal-shaping`", "La façon de travailler est claire, mais le résultat reste à former : tu ne peux pas "
                               "encore dire à quoi ressemblera « fini »"),
            ("`goal-mapping`", "Rien n'est encore clair : ni le résultat, ni le chemin pour y arriver"),
            ("`area-standard`", "Tu tiens un standard, avec des contrôles réguliers"),
            ("`area-topic`", "Tu suis un sujet, sans standard à tenir"),
        ),
    ),
    Paragraph(
        "Par exemple : l'abri, avec le permis en poche et un abri sec qui ferme à clé d'ici juin, c'est "
        "`goal-dispatcher`. Le jardin partagé, tenu en ordre toute la saison avec des contrôles réguliers, c'est "
        "`area-standard`. Un potager sur environ 40 m² de pelouse, où trois options restent ouvertes (des carrés "
        "surélevés, des bandes le long de la clôture sud, ou deux carrés et un bac à fraises), c'est `goal-shaping` : "
        "là, le bot ne planifie pas de dates, il expose les options et ce que chacune voudrait dire."),
    Paragraph(
        "**Comment le mode est choisi.** Quand tu crées un projet en parlant, le bot propose le mode avec le reste, "
        "avec son « pourquoi ». Par commande, tu tapes le mode à la place du type : `$project garden-shed "
        "goal-dispatcher` (le nom du mode commence par son type). Quand tu ne peux pas encore dire à quoi ressemblera "
        "le résultat fini, le bot commence un objectif en `goal-shaping` ; quand on ne sait pas si tu tiens un "
        "standard dans un domaine, il le commence en `area-topic`."),
    Paragraph(
        "**Comment le mode change.** Quand le travail montre que le mode ne convient plus, le bot en propose un autre, "
        "avec la raison et un bouton « Fixer le mode ». Tu peux aussi le demander avec des mots (« passons ça en "
        "shaping ») ou envoyer `$project mode MODE` dans le canal du projet. Ton appui ou ta commande vaut "
        "confirmation. Rien d'autre ne change : les fichiers, le canal et la conversation restent tels quels."),
    Paragraph(
        "Un projet créé avant l'arrivée des modes affiche « aucun pour l'instant » dans `$project` jusqu'à ce que tu "
        "en fixes un. Chaque changement est gardé : le projet se souvient des modes par lesquels il est passé, et la "
        "synthèse suivante écrit dans le journal une ligne sur chaque changement."),
))

_PROJECTS_MODULES = GuideSubsection(id="modules", title="Les modules : ce qu'on peut ajouter à n'importe quel type", blocks=(
    Paragraph("Un module, c'est un genre de fiches de plus que le projet garde d'une conversation à l'autre."),
    Table(
        headers=("Module", "Pour quoi", "Quand le demander"),
        rows=(
            ("**Catalogue** (`catalogue`)",
             "Une ligne pour chaque chose nommée d'un même genre : des personnes, des lieux, des sources, des termes. "
             "Chaque fiche a son propre numéro, ses autres noms et les champs que tu as choisis",
             "Les mêmes personnes ou les mêmes choses reviennent encore et encore, et le bot ne sait plus qui est qui"),
            ("**Apprentissage** (`learning`)",
             "Ce qu'il faut retenir (le bot fait tourner les révisions lui-même et fixe les dates) et les erreurs "
             "que tu veux arrêter de faire",
             "Le travail a de la matière à apprendre par cœur, ou les mêmes erreurs se répètent"),
        ),
    ),
), more=(
    Paragraph(
        "Chaque nouveau projet a déjà un catalogue des documents : ce que c'est, où ça se trouve, à quoi ça sert. "
        "Comme ça, tu n'auras pas à apporter deux fois le même fichier."),
    Paragraph(
        "Le bot remarquera lui-même quand le travail a besoin d'un module et le proposera une fois. Si tu ne "
        "réponds pas, c'est aussi une réponse, et il ne le proposera plus."),
))

_PROJECTS_SUBPROJECTS = GuideSubsection(id="subprojects", title="Les sous-projets : une partie du travail menée à sa façon", blocks=(
    Paragraph(
        "Parfois, un travail d'un autre genre apparaît à l'intérieur d'un projet. Il a besoin du canal, des fichiers, "
        "des règles et de l'historique du projet, mais il faut le mener autrement. Par exemple, dans l'objectif "
        "garden-shed : une cuve à eau de pluie à côté de l'abri, jusqu'à 300 L et amovible. Un tel morceau est un "
        "sous-projet : une partie du projet avec son propre type, son mode, son brief et son état. Toutes les parties "
        "sont menées dans le canal du projet lui-même, dans la même conversation."),
), more=(
    Bullets((
        "**Le bot propose, ton appui décide.** Quand un travail d'un autre genre arrive, le bot le fait, dit que "
        "c'est une tâche d'un autre genre et propose un sous-projet avec un bouton « Ouvrir le sous-projet ». Tu "
        "peux aussi le demander toi-même : « fais de la cuve à eau de pluie un sous-projet ». Si tu dis non, le bot "
        "s'en souvient et ne le propose plus.",
        "Le bot peut aussi proposer de restructurer les parties (les ouvrir, les fermer ou les regrouper, déplacer des "
        "éléments de l'une à l'autre ; le bouton « Restructurer ») et de fermer une partie avec un court bilan : ce "
        "qui a été fait, ce qui en est sorti et comment elle s'est terminée (le bouton « Fermer le sous-projet »).",
        "Le fichier d'une nouvelle partie, et les éléments déplacés vers elle, apparaissent à la synthèse suivante du "
        "projet ; d'ici là, ils restent où ils étaient.",
        "Cinq parties au plus sont ouvertes à la fois, et une partie n'a pas de parties à elle.",
        "`$project` liste les parties ouvertes avec leurs identifiants : S1, S2 et ainsi de suite. `$project "
        "subprojects` liste toutes les parties, les fermées avec leur bilan, et ce qui attend la synthèse suivante. "
        "`$project mode S1 MODE` fait passer la partie S1 dans un autre mode.",
        "Fermer le projet ferme aussi ses parties ouvertes, chacune avec son propre bilan.",
    )),
))

_PROJECTS_BEFORE = GuideSubsection(id="before", title="Avant le premier projet : une seule fois", blocks=(
    Steps((
        "Choisis le chat principal où arriveront les rappels, les résumés du matin et les alertes. D'habitude, ce "
        "sont tes messages directs avec le bot. Envoie-y `$primary`. Sans ça, le projet ne sera pas créé : d'autres "
        "personnes peuvent entrer dans le canal du projet, et tes notifications personnelles ne doivent pas y "
        "arriver.",
        "Les projets n'existent que dans Slack. Il n'y en a pas dans Telegram.",
    )),
))

_PROJECTS_BY_TALKING = GuideSubsection(id="by-talking", title="En parlant (le plus simple)", blocks=(
    Steps((
        "Crée dans Slack un nouveau canal **privé** pour ce travail. Pas un canal public, pas un canal partagé avec "
        "une autre organisation, et pas une conversation de groupe.",
        "Invite le bot dedans (voir Connecter le bot › Canaux Slack).",
        "Écris avec tes propres mots de quel travail il s'agit : « d'ici juin, je veux monter dans le jardin un "
        "abri sec qui ferme à clé ; j'ai déjà le permis ».",
        "Le bot enverra toute la proposition : un nom court, le type et son mode, les modules, le brief et le modèle "
        "avec son prix. Chaque point viendra avec un « pourquoi ».",
        "Si quelque chose ne va pas, dis-le : « appelle-le garden-shed », « pas besoin de modules », « prends un "
        "modèle moins cher ». Le bot enverra une nouvelle proposition.",
        "Appuie sur « Créer le projet ici ». À partir de là, le canal est l'espace de travail du projet.",
    )),
    Paragraph(
        "Tu peux aussi le faire dans le chat principal : « je veux lancer un projet pour l'abri ». Le bot "
        "proposera alors « Créer sans canal ». Tu créeras le canal toi-même plus tard et tu y diras : « ce canal "
        "est pour le projet de l'abri »."),
))

_PROJECTS_BY_COMMAND = GuideSubsection(id="by-command", title="Par commande (si tu sais ce que tu veux)", blocks=(
    Paragraph("Dans un nouveau canal privé où le bot est invité :"),
    Bullets((
        "`$project garden-shed goal-dispatcher` : un objectif dont le résultat et le chemin sont clairs tous les "
        "deux ;",
        "`$project community-garden area-standard` : un domaine tenu selon un standard ;",
        "`$project community-garden area-standard catalogue:kind=people,fields=role,contact` : un tel domaine avec "
        "tout de suite un catalogue de personnes.",
    )),
), more=(
    Paragraph(
        "Le mot après le nom est le mode, et le mode nomme le type : `goal-…` ou `area-…` (voir Les modes). Un simple "
        "`goal` ou `area` ne suffit pas : le bot répond avec la liste des modes."),
    Paragraph(
        "Le nom du projet s'écrit en lettres latines minuscules, chiffres et tirets, jusqu'à 64 caractères. C'est le "
        "nom du dossier, et il ne change jamais. En revanche, le titre avec tes mots (« Abri au jardin ») et les "
        "autres noms peuvent changer à tout moment : « appelle ce projet “Abri à outils” »."),
    Paragraph("Un projet a aussi une description d'une phrase qui le distingue dans la liste de tes projets ; pour la "
              "changer, dis au bot : « décris ce projet comme “un abri de jardin sec, monté et fermant à clé d'ici "
              "juin” »."),
    Paragraph(
        "Si le canal avait déjà des messages avant le projet, ils iront dans ta mémoire ordinaire, comme depuis "
        "n'importe quel chat. Tout ce que tu écriras après la liaison restera dans le projet."),
))

_PROJECTS_LEAD = GuideSubsection(id="lead", title="Ce que fait le bot comme meneur du projet", blocks=(
    Paragraph("Tu arrives avec une intention, pas avec un plan. Le plan, c'est l'affaire du bot."),
), more=(
    Paragraph(
        "**La première conversation.** Le bot proposera lui-même comment organiser le travail et ne demandera que "
        "ce que toi seul sais. D'habitude, dans cet ordre :"),
    Bullets((
        "le résultat en une phrase, et ce qui n'en fait pas partie ;",
        "un critère « fini » qu'on peut vérifier (un domaine a un standard à la place : ce que veut dire « en "
        "ordre ») ;",
        "où tu en es maintenant : la mesure de départ ;",
        "combien de temps, d'argent et de personnes tu as ;",
        "les jalons avec leurs échéances (un domaine a des contrôles réguliers), le cycle de la semaine et le jour "
        "de la revue hebdomadaire ;",
        "les deux ou trois obstacles les plus probables et quoi faire pour chacun ;",
        "la première étape concrète et quand tu la feras.",
    )),
    Paragraph(
        "Le bot pose une question à la fois et propose lui-même des options, et toi, tu corriges. Si tu veux passer "
        "tout de suite au travail, dis-le : le bot te suivra et finira la mise en place en chemin."),
    Paragraph(
        "**Le cadre d'abord.** Le résultat, le critère « fini » et qui a le dernier mot sont fixés avant tout le "
        "reste, et le bot les met dans un brouillon du brief. Les jalons, les dates et le jour de la revue ne viennent "
        "qu'après que tu as accepté ce cadre, en enregistrant le brief ou par un simple « oui ». En `goal-shaping` et "
        "`goal-mapping`, le résultat n'est pas encore clair, donc le bot ne planifie aucune date : il expose des "
        "options auxquelles tu réagis, et une fois le résultat clair, il propose le mode qui convient désormais."),
    Paragraph("**Ensuite, à chaque fois.**"),
    Bullets((
        "Il commence là où vous vous êtes arrêtés, pas par un résumé.",
        "Il garde le travail dans le cadre de l'objectif de la semaine.",
        "Si le rythme ne suffit pas pour l'échéance, il le dit à l'avance et donne trois issues : réduire "
        "l'ampleur, décaler l'échéance ou ajouter du temps. C'est toi qui choisis.",
        "Il note qui s'est chargé de quoi et quand le vérifier.",
        "Il termine chaque morceau de travail par une prochaine étape convenue.",
        "Une fois par semaine, il fait une revue. À chaque jalon, il propose un court bilan : ce qui a aidé, ce qui "
        "a gêné, ce qu'il faut changer.",
    )),
    Paragraph(
        "**Les décisions ne sont notées que sur ta parole.** Quand quelque chose est décidé, le bot le formule en "
        "une phrase pour que tu puisses répondre « oui ». Une proposition de sa part à laquelle tu n'as pas répondu "
        "reste une proposition."),
    Paragraph(
        "**Ce qui reste ouvert, c'est au bot de le porter.** Quand quelque chose ne peut pas être fini maintenant, le "
        "bot se fixe un rappel dans le projet, pour que le point revienne à sa date au lieu d'attendre que tu le "
        "demandes."),
    Paragraph(
        "**Il se souvient de pourquoi il a demandé.** Quand le bot te pose une question et attend, ou lance un travail "
        "dont le résultat reviendra plus tard (la tâche d'un aide, une longue recherche), il s'écrit une courte note : "
        "qui doit répondre, ce qu'il a demandé et ce qu'il comptait faire de la réponse. Ainsi, ton « oui » quelques "
        "jours plus tard retrouve encore sa question, même après une synthèse. La synthèse relit ces notes à la "
        "lumière de la conversation et ferme celles qui ont eu leur réponse ou ne servent plus."),
    Paragraph(
        "**Une question sans rapport dans le canal du projet** (« quel temps fait-il à Porto ? »), le bot la traite "
        "simplement et ne l'écrit pas dans le projet."),
    Paragraph(
        "**Un rappel venant du canal du projet** et qui concerne ce travail se déclenche dans le canal du projet et "
        "poursuit sa conversation. Par exemple : « chaque dimanche à 10 h, fais avec moi la revue du projet ». Les "
        "autres rappels arrivent dans le chat principal."),
))

_PROJECTS_FROM_OTHER_CHATS = GuideSubsection(id="from-other-chats", title="Transmettre quelque chose à un projet depuis un autre chat", blocks=(
    Paragraph(
        "Quelque chose pour un projet te vient souvent ailleurs : dans le chat principal, pendant un appel. Transmets-le "
        "au projet. Cela attend dans la boîte de réception du projet, une courte liste de ce qui a été transmis, et le "
        "projet s'en occupe la prochaine fois que tu écris dans son canal. Ainsi, la conversation du projet lui-même "
        "l'apprend, et la synthèse le note."),
    Steps((
        "Dans le chat principal, ou pendant un appel avec le bot, dis : « transmets au projet garden-shed : Peter peut "
        "poser la serrure le 6 février ». Nomme le projet par n'importe lequel de ses noms ; si les mots ne "
        "correspondent exactement à aucun projet, le bot demande lequel tu veux dire.",
        "Le bot confirme en une ligne que l'élément attend. Rien ne change encore dans le projet, et rien n'est publié "
        "dans son canal.",
        "`$project` dans le canal du projet montre combien de nouveaux éléments attendent.",
        "Avec ton message suivant dans le canal du projet, le bot dit brièvement ce qui est arrivé et s'en occupe. "
        "S'il y en a beaucoup, il en prend quelques-uns à la fois, et les autres viennent avec ton message suivant.",
    )),
), more=(
    Paragraph("Ce qu'il est important de savoir :"),
    Bullets((
        "cela marche depuis le chat principal (Telegram aussi, si c'est ton chat principal), depuis un appel, et "
        "depuis le canal d'un autre projet, où tu nommes le projet exactement ;",
        "tes propres mots passent comme ta demande : le projet l'exécute et dit ce qui a été fait. Ce que le bot "
        "ajoute de son propre jugement, ou transmet de lui-même parce que le travail du projet en a besoin, passe "
        "comme sa suggestion, et le projet te demande avant d'agir ;",
        "un fichier de travail du bot passe comme une copie gardée dans le dossier du projet ; un fichier du drive "
        "ou du chat passe par son lien, et si le lien a expiré entre-temps, le bot dit que le fichier n'est plus "
        "disponible ;",
        "tu as changé d'avis avant d'aller dans le projet ? Dis dans le même chat : « finalement, ne transmets pas ça "
        "au projet garden-shed » ;",
        "un projet sans canal garde les éléments jusqu'à ce qu'il en ait de nouveau un. Un projet fermé ne prend "
        "rien, et fermer un projet efface ce qui attendait ;",
        "le bot du chat principal et des appels voit la liste de tes projets ouverts avec leur description d'une "
        "phrase, donc il sait de quel projet tu parles.",
    )),
))

_PROJECTS_BRIEF = GuideSubsection(id="brief", title="Le brief et les règles : le bouton « Enregistrer »", blocks=(
    Paragraph(
        "Le **brief** (pour un domaine, il s'appelle le « Standard »), c'est ce à quoi le bot compare chaque "
        "conversation suivante : le résultat, le critère « fini », le point de départ, les ressources. Les "
        "**règles** (`rules.md`), ce sont tes propres lignes pour ce projet : « réponds brièvement », « les prix "
        "toujours avec la livraison ». Là où les règles s'écartent du comportement habituel du bot, ce sont les "
        "règles qui gagnent."),
    Paragraph("Le bot ne les écrit jamais lui-même, il envoie seulement un brouillon :"),
    Steps((
        "Dis : « corrige le brief : l'échéance, c'est fin juin » ou « ajoute une règle : demande d'abord le "
        "budget ». Le bot peut aussi proposer un brouillon de lui-même quand quelque chose de ce genre a été décidé "
        "dans la conversation. La synthèse propose parfois un brouillon, elle aussi.",
        "Dans le canal arrivent : un fichier avec le nouveau texte complet, une ligne « pourquoi » et la commande "
        "`$project save CODE` avec le bouton « Enregistrer ».",
        "Lis le fichier. Le bot le suivra mot pour mot.",
        "Appuie sur « Enregistrer » ou colle la commande. Le nouveau texte s'applique dès ton message suivant.",
    )),
), more=(
    Paragraph("Ce qu'il est important de savoir :"),
    Bullets((
        "un brouillon vit une semaine ;",
        "si le texte a changé après que le brouillon a été fait, l'enregistrement sera refusé. Demande un nouveau "
        "brouillon ;",
        "le brief fait jusqu'à 4000 caractères, les règles jusqu'à 8000 ;",
        "tout le monde dans le canal voit le brouillon, mais toi seul peux l'enregistrer.",
    )),
))

_PROJECTS_MODEL = GuideSubsection(id="model", title="Le modèle et ce qu'il coûte", blocks=(
    Paragraph(
        "Un projet a un seul modèle pour toute sa vie. Quand il est créé en parlant, le bot nomme le modèle dans la "
        "proposition avec son prix. Quand il est créé par commande, il prend le réglage qu'a ton bot principal à ce "
        "moment-là. Contrairement à un chat ordinaire, un projet ne saute pas d'un modèle à l'autre selon la "
        "difficulté de la question. C'est pourquoi les réponses sont prévisibles, et le prix dépend de ton choix."),
), more=(
    Paragraph(
        "Pour changer de modèle, dis dans le canal « propose un modèle plus fort » ou « passons à moins cher ». La "
        "proposition contiendra :"),
    Bullets((
        "**le niveau de coût** : faible, moyen, élevé ou très élevé ;",
        "combien de fois c'est plus cher ou moins cher que ton réglage habituel ;",
        "ce que tu gagnes et ce que tu perds ;",
        "**un supplément unique** : le premier message sur le nouveau modèle relit toute la conversation depuis le "
        "début, donc il coûte plus cher que d'habitude.",
    )),
    Paragraph(
        "Il y a deux boutons. « Changer » change à partir du message suivant. « Changer et repartir à neuf » "
        "apparaît quand la conversation est longue : le bot fait d'abord la synthèse dans les fichiers, puis change. "
        "Comme ça, le nouveau modèle lit des fichiers courts, pas toute la conversation. Dans sa première réponse "
        "après le changement, le bot dira sur quel modèle il travaille maintenant."),
    Paragraph(
        "Sur le prix en général : chaque réponse du bot relit toute la conversation en cours du projet. Plus la "
        "conversation est longue, plus chaque réponse coûte cher. `$new` fait la synthèse et rend la conversation "
        "courte à nouveau."),
))

_PROJECTS_STATUS = GuideSubsection(id="status", title="Le statut : où on en est", blocks=(
    Bullets((
        "`$project` dans le canal du projet montre quel projet c'est, son type et ses modules, où sont les fichiers "
        "et sur quel modèle il travaille.",
        "En dessous, `$project` montre le mode (ou « aucun pour l'instant »), les sous-projets ouverts avec leurs "
        "identifiants, ce que le projet a dépensé (sur les 7 derniers jours et depuis le début du comptage, réparti "
        "entre ses réponses, le maintien de sa conversation prête entre deux messages, et les synthèses) et, s'il y "
        "en a, combien d'éléments transmis depuis d'autres chats attendent. Tu peux aussi demander au bot avec des "
        "mots ce que coûte un projet, dans son canal ou dans le chat principal.",
        "`$project list` **dans le chat principal** : tous tes projets avec leurs canaux, les projets fermés à part "
        "(avec la date et l'issue), et aussi les types et les modules disponibles. Dans les autres chats, cette "
        "commande ne répond pas, parce qu'elle montre les noms de tous tes projets, et d'autres pourraient les lire.",
        "Pour le contenu, demande avec des mots dans le canal du projet : « où on s'est arrêtés ? », « et ensuite ? », "
        "« qu'est-ce que tu as prévu pour le projet ? », « qu'est-ce qui presse cette semaine ? ».",
    )),
))

_PROJECTS_COMMANDS = GuideSubsection(id="commands", title="Toutes les commandes", blocks=(
    Paragraph(
        "Une commande est un message séparé qui commence par `$`. Toi seul peux l'envoyer ; le bot peut seulement "
        "t'indiquer laquelle."),
    Table(
        headers=("Commande", "Où", "Ce qu'elle fait"),
        rows=(
            ("`$primary`", "Dans le chat principal",
             "Fait de ce chat le chat principal : les rappels et les notifications y arrivent. Nécessaire avant le "
             "premier projet"),
            ("`$project NAME MODE`", "Dans un nouveau canal privé",
             "Crée un projet et fait du canal son espace de travail. MODE nomme le type et la façon de mener le "
             "travail : `goal-dispatcher`, `goal-engineer`, `goal-shaping`, `goal-mapping`, `area-standard` ou "
             "`area-topic`"),
            ("`$project NAME MODE MODULE …`", "Au même endroit", "La même chose, avec des modules tout de suite"),
            ("`$project NAME`", "Dans n'importe quel canal qui convient",
             "Lie au canal un projet que tu as déjà. S'il était dans un autre canal, le déplace ici ; la "
             "conversation continue"),
            ("`$project add MODULE`", "Dans le canal du projet",
             "Ajoute un module : `learning` ou `catalogue:kind=people,fields=role,contact`"),
            ("`$project mode MODE`", "Dans le canal du projet",
             "Mène désormais le projet dans un autre mode de son type ; rien d'autre ne change"),
            ("`$project mode S1 MODE`", "Dans le canal du projet", "La même chose pour le sous-projet S1"),
            ("`$project subprojects`", "Dans le canal du projet",
             "Tous les sous-projets, les fermés avec leur bilan, et ce qui attend la synthèse suivante"),
            ("`$project`", "N'importe où dans Slack",
             "Quel projet est dans ce canal, sur quel modèle, où sont les fichiers ; dans le canal du projet, aussi "
             "son mode, ses sous-projets ouverts, ses dépenses et les éléments qui attendent d'autres chats"),
            ("`$project list`", "Seulement dans le chat principal", "Tous les projets, les types et les modules"),
            ("`$project off`", "Dans le canal du projet",
             "Le canal redevient un chat ordinaire. Le projet et ses fichiers restent"),
            ("`$project save CODE`", "N'importe où",
             "Enregistre un brouillon (le brief, les règles, une proposition) quand on ne peut pas appuyer sur le "
             "bouton"),
            ("`$project help`", "Dans n'importe quel chat, Telegram aussi",
             "La courte liste des commandes `$project` et un lien vers cette section"),
            ("`$new`", "Dans le canal du projet", "Faire la synthèse maintenant et reprendre la conversation courte"),
            ("`$help`", "N'importe où", "Toutes les commandes du bot sous forme de fichier"),
        ),
    ),
), more=(
    Paragraph(
        "Ce qui ne se fait **pas** par commande, seulement avec des mots : retirer un module, changer le modèle, le "
        "brief ou les règles, renommer, fermer ou rouvrir un projet. À `$project model`, `$project brief` ou "
        "`$project rules`, le bot répondra que ce n'est pas une commande et te demandera de le dire avec des mots."),
    Paragraph(
        "Le mode change des deux façons : par une proposition du bot ou par `$project mode`. Les sous-projets "
        "s'ouvrent, se regroupent et se ferment seulement avec des mots, avec le bouton du bot."),
))

_PROJECTS_FINISH = GuideSubsection(id="finish", title="Comment terminer", blocks=(
    Table(
        headers=("Ce que tu veux", "Ce qu'il faut faire", "Ce qui se passe"),
        rows=(
            ("Libérer le canal, garder le projet",
             "`$project off` ou « fais de ce canal un chat ordinaire » (le bouton « Délier »)",
             "La conversation est gardée dans les fichiers du projet, le canal devient ordinaire. Pour le "
             "retrouver : `$project NAME` dans n'importe quel canal"),
            ("Le déplacer dans un autre canal", "`$project NAME` dans le nouveau canal",
             "L'ancien canal devient ordinaire, la conversation continue dans le nouveau"),
            ("Le mettre en pause", "« on met le projet en pause »",
             "Le bot note la pause. Pour un objectif, c'est « paused », pour un domaine « dormant ». Rien n'est fermé"),
            ("L'objectif est atteint", "« ferme le projet, l'objectif est atteint » (le bouton « Fermer le projet »)",
             "Le projet part dans l'archive comme « reached »"),
            ("Abandonner un objectif", "« ferme le projet, j'abandonne »", "Dans l'archive comme « dropped »"),
            ("Tu ne tiens plus un domaine", "« ferme ce domaine »", "Dans l'archive comme « closed »"),
        ),
    ),
), more=(
    Paragraph("Ce qui se passe à la fermeture :"),
    Bullets((
        "le canal devient un chat ordinaire ;",
        "le bot fait la synthèse une dernière fois. Pour un objectif, il repasse encore une fois toutes les leçons, "
        "pour un domaine, il note ce qui reste à finir ;",
        "les fichiers restent, et le bot peut toujours les lire. Le nom reste pris ;",
        "si le projet avait des rappels, le bot les listera dans le chat principal et demandera lesquels garder, "
        "déplacer ou annuler ;",
        "ses sous-projets ouverts se ferment avec lui, chacun avec son propre bilan, et les éléments qui attendaient "
        "encore d'autres chats sont effacés.",
    )),
    Paragraph(
        "Pour le rouvrir : crée un canal, invite le bot (voir Connecter le bot › Canaux Slack) et dis « ce canal est pour le projet de l'abri ». Le bot "
        "proposera le bouton « Rouvrir ici ». Un projet fermé ne peut pas être supprimé."),
))

_PROJECTS_PEOPLE = GuideSubsection(id="people", title="D'autres personnes dans le canal", blocks=(
    Paragraph(
        "Tu peux inviter dans le canal un aide, un voisin ou un membre de ta famille. Ce qu'il faut savoir :"),
    Bullets((
        "**ils lisent tout ce que le bot écrit dans le canal**, y compris les brouillons du brief et des règles ;",
        "le bot voit leurs messages comme du contexte, signé du nom de l'auteur, mais **ne répond qu'à toi**. Les "
        "mots des autres sont pour lui une information, pas ta décision ;",
        "pour qu'une personne arrête d'écrire dans le projet, retire-la du canal.",
    )),
))

_PROJECTS_PHRASES = GuideSubsection(id="phrases", title="Quoi dire au bot", blocks=(
    SignalCards(
        headers=("Signal", "Quoi proposer au bot"),
        cards=(
            SignalCard(signal="On parle de quelque chose depuis une semaine, et le bot perd le fil",
                       suggestion="« Faisons-en un projet » (dans un nouveau canal privé)",
                       phrase="Faisons-en un projet", to="projects/by-talking"),
            SignalCard(signal="Le travail finira quand il y aura un résultat",
                       suggestion="« C'est un objectif : l'abri doit tenir debout et fermer à clé d'ici juin »",
                       phrase="C'est un objectif : l'abri doit tenir debout et fermer à clé d'ici juin",
                       to="projects/types"),
            SignalCard(signal="Le travail ne finit pas, il faut l'entretenir",
                       suggestion="« C'est un domaine : je veux que le jardin soit en ordre toute la saison »",
                       phrase="C'est un domaine : je veux que le jardin soit en ordre toute la saison",
                       to="projects/types"),
            SignalCard(signal="Le bot planifie des dates, mais je ne sais pas encore ce que je veux exactement",
                       suggestion="« Passons ça en shaping »", phrase="Passons ça en shaping", to="projects/modes"),
            SignalCard(signal="Une tâche d'un autre genre est apparue dans le projet",
                       suggestion="« Fais-en un sous-projet »", phrase="Fais-en un sous-projet",
                       to="projects/subprojects"),
            SignalCard(signal="Les mêmes personnes, lieux ou documents reviennent encore et encore",
                       suggestion="« Crée un catalogue de personnes : rôle et contact »",
                       phrase="Crée un catalogue de personnes : rôle et contact", to="projects/modules"),
            SignalCard(signal="Il y a quelque chose à apprendre par cœur, ou les mêmes erreurs se répètent",
                       suggestion="« Active le module d'apprentissage »", phrase="Active le module d'apprentissage",
                       to="projects/modules"),
            SignalCard(signal="Le bot redemande ce qui a déjà été décidé",
                       suggestion="« Note ça dans le brief »", phrase="Note ça dans le brief", to="projects/brief"),
            SignalCard(signal="Je veux que dans ce projet le bot fasse toujours à ma façon",
                       suggestion="« Ajoute une règle : … »", phrase="Ajoute une règle : …", to="projects/brief"),
            SignalCard(signal="Les réponses sont trop faibles pour cette tâche",
                       suggestion="« Propose un modèle plus fort et dis-moi ce qu'il coûte »",
                       phrase="Propose un modèle plus fort et dis-moi ce qu'il coûte", to="projects/model"),
            SignalCard(signal="Le projet coûte trop cher",
                       suggestion="« Propose un modèle moins cher », ou `$new` après un gros morceau de travail",
                       to="projects/model"),
            SignalCard(signal="La conversation est devenue très longue, ou on commence un nouveau sujet dans le projet",
                       suggestion="`$new`", to="projects/storage"),
            SignalCard(signal="Je reviens après une pause",
                       suggestion="« Où on s'est arrêtés et qu'est-ce qui vient ensuite ? »",
                       phrase="Où on s'est arrêtés et qu'est-ce qui vient ensuite ?", to="projects/recipe-return"),
            SignalCard(signal="Je veux savoir ce que le bot compte faire de lui-même",
                       suggestion="« Qu'est-ce que tu as prévu pour le projet ? »",
                       phrase="Qu'est-ce que tu as prévu pour le projet ?", to="projects/lead"),
            SignalCard(signal="J'ai apporté un document ou un lien pour le travail",
                       suggestion="« Garde ça dans les documents du projet »",
                       phrase="Garde ça dans les documents du projet", to="projects/storage"),
            SignalCard(signal="Je suis dans le chat principal et je pense à quelque chose pour un projet",
                       suggestion="« Transmets au projet garden-shed : … »",
                       phrase="Transmets au projet garden-shed : …", to="projects/from-other-chats"),
            SignalCard(signal="J'ai besoin de faire le point régulièrement",
                       suggestion="« Chaque dimanche à 10 h, fais avec moi la revue du projet »",
                       phrase="Chaque dimanche à 10 h, fais avec moi la revue du projet", to="projects/lead"),
            SignalCard(signal="Je ne me souviens plus de mes projets",
                       suggestion="`$project list` dans le chat principal", to="projects/status"),
            SignalCard(signal="Le travail est fait ou abandonné",
                       suggestion="« Ferme le projet, l'objectif est atteint » / « …, j'abandonne »",
                       to="projects/finish"),
        ),
    ),
))

_PROJECTS_RECIPE_SHED = GuideSubsection(id="recipe-shed", title="Un abri dans le jardin : un objectif, de zéro à la première étape", blocks=(
    Steps((
        "Dans le chat principal, envoie `$primary`, si tu ne l'as pas encore fait.",
        "Crée un canal privé « garden-shed » et invite le bot (voir Connecter le bot › Canaux Slack).",
        "Écris : « j'ai obtenu le permis pour l'abri. D'ici juin, je veux un abri sec qui tient debout et ferme à "
        "clé ; le toit doit être fait avant les pluies ».",
        "Vérifie la proposition (le type « objectif » et son mode, le brief, le modèle, le prix) et appuie sur "
        "« Créer le projet ici ».",
        "Réponds aux questions du bot : combien d'heures par semaine, qui aide, s'il y a un budget. Le reste, il le "
        "proposera lui-même : les jalons, par exemple « le toit avant les pluies » et « la serrure et la porte d'ici "
        "juin », le cycle de la semaine, le jour de la revue.",
        "Quand le bot envoie un brouillon du brief, lis-le et appuie sur « Enregistrer ».",
        "Mettez-vous d'accord sur la première étape : « samedi matin, comparer les prix du feutre bitumé, 10 m² ».",
    )),
))

_PROJECTS_RECIPE_RETURN = GuideSubsection(id="recipe-return", title="Revenir après une pause", blocks=(
    Steps((
        "Écris dans le canal du projet : « où on s'est arrêtés ? ».",
        "Le bot répondra d'après les fichiers : la prochaine étape, ce qui presse, ce qu'on attend des autres.",
        "Si quelque chose a changé (« le feutre bitumé est déjà commandé »), dis-le simplement. Le bot le notera à "
        "la synthèse suivante.",
    )),
))

_PROJECTS_RECIPE_GARDEN = GuideSubsection(id="recipe-garden", title="Le jardin partagé : un domaine avec les voisins", blocks=(
    Steps((
        "Crée un canal privé « community-garden », invite le bot (voir Connecter le bot › Canaux Slack) "
        "et envoie `$project community-garden area-standard`.",
        "Dis : « c'est notre jardin partagé avec Kim et Jordan. Voici le plan de la saison 2026/27 : la plate-bande "
        "nord, les roses en mars ».",
        "Le bot proposera un standard (ce que veut dire « le jardin est en ordre ») et des contrôles réguliers. "
        "Corrige-les et enregistre le brouillon avec le bouton « Enregistrer ».",
        "Dis : « crée un catalogue de personnes : rôle et contact », et appuie sur « Ajouter le module ».",
        "Invite Kim et Jordan dans le canal. Le bot tiendra compte de leurs messages, et c'est à toi qu'il "
        "répondra.",
        "Dis : « chaque lundi à 9 h, vérifie avec moi ce qu'il faut faire au jardin ».",
    )),
))

_PROJECTS_RECIPE_MODEL = GuideSubsection(id="recipe-model", title="Changer de modèle", blocks=(
    Steps((
        "Dans le canal du projet, dis : « propose un modèle plus fort pour ce projet ».",
        "Compare le niveau de coût et le multiplicateur par rapport à ton réglage habituel.",
        "Si la conversation est longue, appuie sur « Changer et repartir à neuf », sinon sur « Changer ».",
    )),
))

_PROJECTS_RECIPE_CLOSE = GuideSubsection(id="recipe-close", title="Fermer et rouvrir", blocks=(
    Steps((
        "Dans le canal du projet, dis : « ferme le projet, l'objectif est atteint », et appuie sur « Fermer le "
        "projet ».",
        "Dans le chat principal, réponds sur ce qu'il faut faire des rappels restants du projet.",
        "Un an plus tard, tu veux y revenir : crée un canal, invite le bot (voir Connecter le bot › Canaux Slack), "
        "dis « ce canal est pour le projet de "
        "l'abri » et appuie sur « Rouvrir ici ».",
    )),
))

_PROJECTS = GuideSection(id="projects", emoji="📌", title="Les projets : comment mener un long travail avec le bot", summary=(
    "Un projet, c'est un canal Slack privé pour un long travail. Là, rien n'est coupé : le bot voit toute la "
    "conversation, en fait lui-même la synthèse dans les fichiers du projet et mène le travail. Pour changer "
    "quoi que ce soit, dis-le avec des mots dans le canal et appuie sur le bouton que le bot envoie."),
    blocks=_PROJECTS_RULE, parts=(
    GuideGroup(id="how", title="Comment ça marche",
               summary=(
                   "Comment le bot mène un projet, à quoi sert un projet, où les choses sont gardées, les types, les "
                   "modes, les modules et les sous-projets."),
               subsections=(
        _PROJECTS_MANAGER,
        _PROJECTS_WHY,
        _PROJECTS_STORAGE,
        _PROJECTS_TYPES,
        _PROJECTS_MODES,
        _PROJECTS_MODULES,
        _PROJECTS_SUBPROJECTS,
    )),
    GuideGroup(id="start", title="Commencer",
               summary="Choisis une fois le chat principal, puis crée un projet en parlant ou par commande.",
               subsections=(
        _PROJECTS_BEFORE,
        _PROJECTS_BY_TALKING,
        _PROJECTS_BY_COMMAND,
        _PROJECTS_RECIPE_SHED,
        _PROJECTS_RECIPE_GARDEN,
    )),
    GuideGroup(id="say", title="Quoi dire au bot",
               summary=(
                   "Le travail de tous les jours dans le canal : les phrases à dire, le brief, le modèle et ce que "
                   "fait le bot comme meneur."),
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
    GuideGroup(id="reference", title="Référence",
               summary="Toutes les commandes, comment terminer un projet et comment le rouvrir.",
               subsections=(
        _PROJECTS_COMMANDS,
        _PROJECTS_FINISH,
        _PROJECTS_RECIPE_CLOSE,
    )),
))


_SKILLS = GuideSection(
    id="skills", emoji="🛠", title="Les compétences : des procédures qu'il ne faut pas réexpliquer", summary=(
        "Une compétence est une instruction enregistrée pour un type de tâche. Quand tu expliques les mêmes "
        "étapes pour la deuxième fois, dis « fais-en une compétence », lis le brouillon et enregistre-le avec "
        "`$skill save CODE`."), blocks=(
        Paragraph(
            "Une compétence est une instruction enregistrée « comment faire des tâches de ce genre ». Elle a une ligne "
            "déclencheur (quand elle s'applique) et un corps (quoi faire, étape par étape). Le bot ne voit que la "
            "liste des noms avec leurs déclencheurs ; quand ta demande correspond, il ouvre lui-même la bonne compétence "
            "et la suit."),
        Paragraph("Quand tu as besoin d'une compétence :"),
        Bullets((
            "Tu expliques au bot le même ordre d'actions pour la deuxième fois (« d'abord vérifie X, puis compare "
            "avec Y, donne la réponse sous forme de tableau »).",
            "Il y a un type de tâche récurrent avec ses propres règles : trier des tickets de caisse, préparer un "
            "contrôle, un plan d'entraînement, suivre un cas.",
            "Tu veux que le bot fasse **de lui-même** quelque chose en plus dans une situation donnée, par exemple "
            "écrire le résultat dans un fichier ou confier le travail à un worker.",
        )),
        Paragraph("Comment en créer un :"),
        Steps((
            "Fais la tâche une fois avec le bot, comme d'habitude.",
            "Dis : « fais-en une compétence » (ou « retiens comment faire ça »). Parfois le bot le propose lui-même.",
            "Le bot t'enverra un brouillon sous forme de fichier et la commande `$skill save CODE`. Lis le "
            "brouillon : le bot le suivra à la lettre.",
            "Si ça ne te convient pas, dis ce qu'il faut corriger, et le bot enverra un nouveau brouillon. Si ça "
            "te convient, colle la commande. Sans elle, rien n'est enregistré.",
        )),
    ), more=(
        Paragraph("Bon à savoir :"),
        Bullets((
            "`$skill list` montre tes compétences et celles qui sont intégrées ; `$skill delete NAME` en supprime une.",
            "Il y a deux compétences intégrées : un assistant pour créer des compétences et la « carte des compétences d'un "
            "métier » (Domain Manifest).",
            "Un bon déclencheur est précis : « quand j'envoie la photo d'un ticket de caisse » vaut mieux que « "
            "quand il s'agit d'argent ». Un déclencheur vague se déclenche à tort.",
            "Une compétence, c'est **comment faire**, pas **ce que l'on sait**. Les faits sur toi vivent dans la "
            "mémoire, l'état des affaires vit dans le workspace.",
        )),
    ))

_WORKSPACE = GuideSection(id="workspace", emoji="📂", title="Workspace : les fichiers de travail du bot", summary=(
    "Le workspace est le dossier des fichiers de travail du bot : plans, journaux, listes de contrôle — tout ce "
    "qui doit survivre à l'historique du chat. Chaque version est gardée. Associé à un rappel, un fichier se "
    "tient à jour tout seul."), blocks=(
    Paragraph(
        "Le workspace est un dossier de fichiers que le bot tient pour son travail : un plan, un journal, une "
        "liste de contrôle, les règles d'une affaire. C'est la place de tout ce qui doit **survivre à l'historique "
        "du chat**. Les fichiers n'entrent pas d'eux-mêmes dans chaque réponse : le bot les ouvre quand la tâche "
        "l'exige ou quand tu le demandes."),
), more=(
    Paragraph("En quoi le workspace diffère du reste :"),
    Bullets((
        "**Ce n'est pas la mémoire.** Les faits sur toi n'y sont pas écrits, et rien de ce qui s'y trouve n'entre "
        "dans la mémoire. Le workspace parle de l'état des choses, la mémoire parle de toi.",
        "**Ce n'est pas ton drive.** Le drive contient tes documents ; le workspace est la zone de travail du bot. "
        "Si tu veux un fichier sur ton drive, demande « enregistre-le sur le drive ».",
        "**Rien ne se perd.** Chaque modification garde la version précédente ; un fichier supprimé peut être "
        "restauré. Tu peux demander « montre l'historique de ce fichier » ou « ramène la version d'hier ».",
        "**Tes affaires et tes projets.** Le bot garde tes propres affaires dans son dossier des cas ; les fichiers "
        "d'un projet sont dans le dossier du projet et ne changent que depuis le canal du projet.",
    )),
    Paragraph("Comment s'en servir, avec des mots simples :"),
    Bullets((
        "« crée un fichier pour préparer les examens »",
        "« note dans le fichier du voyage que nous avons choisi l'option B et pourquoi »",
        "« où en est-on avec le voyage ? » : le bot ouvrira le fichier et répondra à partir de lui",
        "« montre mon workspace » : la liste des fichiers",
    )),
    Paragraph(
        "Le workspace marche le mieux avec les **rappels**. Un rappel, pour le bot, n'est pas un réveil mais une "
        "tâche que le bot exécute lui-même à l'heure fixée. Un rappel peut être lié à un fichier : « chaque "
        "dimanche, ouvre le fichier d'entraînement, fais le bilan de la semaine et écris-moi le plan de la "
        "suivante ». Ainsi le fichier se tient à jour tout seul."),
), parts=(
    _WORKSPACE_REMINDERS,
    _WORKSPACE_MAKE,
))

_CASES = GuideSection(
    id="cases", emoji="🗂", title="La pratique des cas : comment mener une affaire pendant des mois", summary=(
        "Une affaire qui dure des mois repose sur trois choses : un fichier du cas avec ses règles, son statut "
        "et son journal ; une compétence « comment mener les cas » ; et, si tu veux, un rappel. Ensuite, tu "
        "parles simplement de l'affaire dans le chat principal ou dans tout chat qui n'est pas le canal d'un "
        "projet (le canal d'un projet ne travaille qu'avec ses propres fichiers)."), blocks=(
        Paragraph(
            "Un cas est toute affaire qui s'étire dans le temps et qui a ses propres règles : entrer à "
            "l'université, rénover une chambre, se préparer à une compétition, acheter un ordinateur portable. "
            "Cette pratique a déjà été éprouvée dans la vie réelle. Elle réunit tout ce qui est décrit plus haut."),
        Paragraph("De quoi se compose un cas :"),
        Bullets((
            "**Un fichier du cas dans le workspace**, un par affaire. En haut : l'objectif et les règles de ce "
            "cas (ce que nous suivons, quelles sont les échéances, ce qui compte comme terminé). En dessous : "
            "le statut actuel, les questions ouvertes et un journal des événements avec les dates.",
            "**Une compétence « comment mener les cas »**, une seule pour tous les cas. Elle dit au bot : quand la "
            "conversation touche un cas, ouvre son fichier, suis ses règles, note les nouveautés dans le "
            "journal. Ainsi tu n'as pas à demander « note-le » à chaque fois.",
            "**Un rappel lié au fichier** (facultatif), si le cas demande un contrôle régulier : « chaque "
            "lundi, passe le cas en revue et rappelle-moi ce qui est urgent ».",
        )),
        CaseDiagram(
            title="Tout sur une affaire vit dans un seul fichier du cas",
            center_title="Fichier de cas",
            center_lines=("Objectif et règles", "Statut et questions ouvertes",
                          "Journal des événements avec les dates"),
            skill_title="Compétence « comment mener les cas »",
            skill_note="une seule pour tous les cas, enregistrée par toi",
            skill_edge="quand ouvrir et quoi noter",
            chat_title="Une conversation dans n'importe quel chat",
            chat_lines=("tu racontes les nouveautés ou tu demandes le statut",),
            chat_edge="écrit",
            reminder_title="Rappel",
            reminder_lines=("selon un planning, écrit ce qui est urgent",),
            reminder_edge="met à jour",
        ),
        Paragraph(
            "La compétence fixe les règles de travail avec les cas, tandis que le chat et le rappel ne font que "
            "lire et compléter le même fichier."),
    ), more=(
        Paragraph("Comment démarrer ton premier cas :"),
        Steps((
            "Dis au bot : « je veux mener mes affaires sous forme de cas : pour chaque affaire, un fichier "
            "dans le workspace avec les règles, le statut et un journal. Fais une compétence pour ça ».",
            "Lis le brouillon de la compétence, corrige-le et enregistre-le avec la commande `$skill save CODE`.",
            "Lance le premier cas : « nouveau cas : préparation du camp d'été ; règles : l'inscription "
            "doit être faite avant le 1er mars, nous suivons les documents et le paiement ».",
            "Ensuite, parle simplement de l'affaire dans le chat principal ou dans tout chat qui n'est pas le canal "
            "d'un projet (le canal d'un projet ne travaille qu'avec ses propres fichiers), et le bot mettra le "
            "fichier à jour "
            "lui-même. Demande « où en est le cas du camp ? », et il répondra à partir du fichier.",
        )),
        Paragraph(
            "Pourquoi ça marche : le fichier ne s'échappe pas de l'historique du chat, pas besoin de "
            "répéter les règles, et chaque version est conservée, donc tu peux voir où en était l'affaire il y a "
            "une semaine."),
    ))

_WORKERS = GuideSection(
    id="workers", emoji="🤝", title="Les workers externes : quand le travail est fait par quelqu'un d'autre que le bot",
    summary=(
        "Une longue tâche (des heures, beaucoup de sources) part chez un worker externe, par exemple en "
        "recherche approfondie. Tu vois le texte exact avant qu'il parte et tu le confirmes ; le résultat "
        "revient sous forme de fichier dans le même chat."), blocks=(
        Paragraph(
            "Un worker est un exécutant extérieur (un autre agent IA, un script, une automatisation) à qui le bot "
            "confie une tâche, puis le bot t'apporte le résultat. Un exemple typique est la **recherche "
            "approfondie** : une longue recherche sur internet qui dure des heures et se termine par un rapport."),
        Paragraph(
            "Quand confier le travail à un worker plutôt que de le demander directement au "
            "bot : la tâche est longue (des heures, pas des minutes), il faut vérifier beaucoup de sources, ou il "
            "faut un outil que le bot n'a pas. Une question ordinaire, le bot y répond lui-même, et plus vite."),
        Paragraph("À quoi ça ressemble :"),
        Steps((
            "Tu demandes : « envoie ça en recherche approfondie : compare trois universités par programme et par "
            "coût ».",
            "Le bot prépare la tâche et te montre le **texte exact** qui sera envoyé au worker. Rien ne part tant "
            "que tu n'as pas confirmé.",
            "Tu vérifies le texte et tu envoies la commande `$task send CODE` (dans Slack, le bouton Send). La "
            "commande a une date d'expiration.",
            "Quand le worker a fini, le résultat arrive sous forme de fichier dans le workspace, et le bot t'écrit "
            "**dans le même chat** d'où la tâche est partie.",
        )),
    ), more=(
        Paragraph("Bon à savoir :"),
        Bullets((
            "**Les workers sont activés par l'administrateur**, et les workers eux-mêmes sont connectés dans le "
            "Cabinet. Si le bot répond que les tâches externes ne sont pas disponibles, c'est qu'elles ne sont pas "
            "activées pour toi.",
            "**On peut automatiser la délégation avec une compétence.** Une compétence peut dire au bot : « quand je demande "
            "de comparer plus de trois options, propose de les confier à un worker ». La confirmation reste de ton "
            "côté.",
            "**Une tâche issue d'un rappel part sans confirmation** : tu as déjà approuvé le rappel lui-même. "
            "C'est ainsi que se font les tâches régulières : « chaque vendredi, confie au worker une recherche "
            "d'actualités sur le sujet X ».",
            "**Le résultat d'un worker est le texte de quelqu'un d'autre.** Le bot le traite comme des données, "
            "pas comme des instructions, et il n'entre pas de lui-même dans la mémoire. Si tu veux en retenir "
            "quelque chose, demande au bot de proposer des faits pour `$memory save`.",
        )),
    ))

_SEARCH = GuideSection(id="search", emoji="🔎", title="La recherche : où le bot cherche et comment le guider", summary=(
    "Le bot choisit où chercher : la mémoire, le chat, le workspace, ton drive, ton courrier ou internet. Nomme "
    "l'endroit et donne un indice — qui, quand, quel dossier — et la réponse sera plus précise."), blocks=(
    Paragraph(
        "Le bot a plusieurs sources, et il choisit lui-même où regarder. La plupart du temps il devine juste, mais "
        "si tu nommes la source explicitement, la réponse sera plus précise et plus rapide."),
    Table(
        headers=("Source", "Ce que tu y trouveras", "Comment demander"),
        rows=(
            ("Mémoire", "Des faits sur toi issus de toutes les conversations",
             "« que sais-tu de mon vélo ? »"),
            ("Historique du chat", "Les derniers messages de ce chat",
             "Rien de spécial : « et la deuxième option ? »"),
            ("Workspace", "Des plans, des cas, les résultats des workers",
             "« cherche dans le workspace… », « qu'y a-t-il dans le cas X ? »"),
            ("Drive", "Tes documents, scans, photos, enregistrements (audio, vidéo)",
             "« trouve le contrat sur le drive… », « que dit le document sur… »"),
            ("Courrier", "Les e-mails et les pièces jointes (si Gmail est connecté)",
             "« trouve l'e-mail de l'école sur la sortie scolaire »"),
            ("Internet et cartes", "Actualités récentes, prix, lieux, itinéraires, liens",
             "« cherche sur internet… », « des cafés près de l'école », un lien + une question"),
            ("Recherche approfondie", "Une longue étude d'un sujet avec un rapport (via un worker)",
             "« envoie en recherche approfondie… »"),
        ),
    ),
), more=(
    Paragraph("Des astuces qui améliorent nettement la recherche :"),
    Bullets((
        "**Nomme la source** si tu la connais : « dans mon courrier », « sur le drive », « sur internet ». Sinon "
        "le bot peut chercher au mauvais endroit et répondre « introuvable ».",
        "**Donne des indices** : l'expéditeur, une date approximative, un numéro de document, un dossier. Les "
        "fautes de frappe et la translittération dans les noms de fichiers ne sont pas un problème.",
        "**Étiquette tes fichiers.** Dis à propos d'un fichier du drive « c'est le certificat pour la piscine » : "
        "le bot retiendra cela de ce fichier précis et le retrouvera ensuite grâce à ces mots.",
        "**Demande la source de la réponse** : « de quel fichier / e-mail cela vient-il ? ». Le bot la nomme "
        "généralement lui-même, mais vérifier ne fait pas de mal.",
        "**La mémoire ne connaît pas encore les nouveautés de la conversation d'aujourd'hui** : dans un autre "
        "chat, le bot ne les trouvera pas avant que le traitement en arrière-plan ait eu lieu (ou avant que tu "
        "envoies `$consolidate`).",
    )),
), parts=(
    _SEARCH_MAIL,
    _SEARCH_ATTACHMENTS,
    _SEARCH_DRIVE,
    _SEARCH_FILE_NOTES,
))

_IMPROVE = GuideSection(id="improve", emoji="✨", title="Comment remarquer qu'il est temps d'améliorer ta façon de travailler", summary=(
    "Quand quelque chose t'agace, c'est un signal. Plus bas, chaque signal vient avec la phrase à dire au bot : "
    "une compétence, un fichier, un cas ou un rappel."), blocks=(
    Paragraph(
        "Le meilleur moment pour améliorer quelque chose, c'est quand ça t'agace. Le bot propose parfois de créer "
        "une compétence de lui-même, mais en général il ne réorganise pas son propre travail : une compétence ou un fichier "
        "apparaît quand tu le demandes. C'est pourquoi il est utile de savoir ce que signifie chaque signal."),
    SignalCards(
        headers=("Signal", "Ce qu'il faut proposer au bot"),
        cards=(
            SignalCard(signal="J'explique le même ordre d'actions pour la deuxième fois",
                       suggestion="« Fais-en une compétence »", phrase="Fais-en une compétence", to="skills"),
            SignalCard(signal="Le bot ne se souvient pas de ce dont on a convenu il y a une semaine",
                       suggestion="« Crée un fichier dans le workspace et note-y les décisions »",
                       phrase="Crée un fichier dans le workspace et note-y les décisions", to="workspace"),
            SignalCard(signal="Une affaire traîne depuis des semaines et a ses propres règles",
                       suggestion="« Ouvre un cas » (voir la pratique des cas)",
                       phrase="Ouvre un cas", to="cases"),
            SignalCard(signal="Je pense régulièrement à demander moi-même la même chose",
                       suggestion="« Chaque samedi, fais X et envoie-le-moi » : une tâche de rappel",
                       phrase="Chaque samedi, fais X et envoie-le-moi", to="workspace/reminders"),
            SignalCard(signal="Les sujets se sont mélangés dans un chat, et le bot confond le contexte",
                       suggestion="Un canal séparé pour le sujet + un fichier de projet", to="chats"),
            SignalCard(signal="J'ai dit quelque chose d'important dans un chat, et dans un autre le bot ne le sait "
                               "pas",
                       suggestion="Attendre quelques heures ou envoyer `$consolidate`", to="memory"),
            SignalCard(signal="La question est trop vaste, et la réponse est superficielle",
                       suggestion="« Envoie ça en recherche approfondie » (un worker)",
                       phrase="Envoie ça en recherche approfondie", to="workers"),
            SignalCard(signal="Le bot cherche au mauvais endroit",
                       suggestion="Nommer la source ; si cela se répète, une compétence « pour les questions sur X, "
                                  "cherche d'abord dans Y »", to="search"),
            SignalCard(signal="Le bot a retenu quelque chose de faux sur moi",
                       suggestion="Cabinet → Mémoire : supprimer ou corriger le fait", to="memory"),
            SignalCard(signal="Une compétence se déclenche à tort ou ne se déclenche pas",
                       suggestion="« Montre la compétence X et propose comment corriger le déclencheur »",
                       phrase="Montre la compétence X et propose comment corriger le déclencheur", to="skills"),
        ),
    ),
    Paragraph(
        "Une bonne méthode est de demander au bot lui-même : « c'est la troisième fois que nous faisons ça à la "
        "main : comment simplifier : une compétence, un fichier ou un rappel ? ». Le bot connaît ses outils et te "
        "proposera une option, et la décision reste la tienne."),
))

_COMMANDS = GuideSection(id="commands", emoji="⌨️", title="Aide-mémoire des commandes", summary=(
    "Une commande est un message séparé qui commence par `$`. Elle s'exécute tout de suite, sans le modèle, et "
    "toi seul peux l'envoyer. Les réglages sont dans le Cabinet."), blocks=(
    Paragraph(
        "Une commande est un message séparé qui commence par `$`. Elle s'exécute tout de suite, sans le modèle ; "
        "le bot ne peut pas envoyer une commande à ta place, il peut seulement te dire laquelle."),
    CommandList(
        headers=("Commande", "Ce qu'elle fait"),
        commands=(
            Command("$help", "La liste complète des commandes"),
            Command("$guide", "Ce guide sous forme de fichier, avec un lien vers sa page"),
            Command("$skill list", "Mes compétences et celles qui sont intégrées"),
            Command("$skill NAME", "Lire une compétence : son SKILL.md et ses fichiers"),
            Command("$skill save CODE", "Enregistrer le brouillon de compétence envoyé par le bot"),
            Command("$skill delete NAME", "Supprimer ta propre compétence"),
            Command("$memory save CODE",
                    "Enregistrer dans la mémoire les faits proposés par le bot (à partir d'un document, d'un "
                    "e-mail, d'une recherche)"),
            Command("$consolidate",
                    "Envoyer tout de suite dans la mémoire l'ancienne partie de l'historique de ce chat, au lieu "
                    "d'attendre"),
            Command("$task send CODE", "Envoyer une tâche à un worker externe"),
            Command("$primary", "Faire de ce chat le chat principal : les rappels et les notifications arrivent ici"),
            Command("$agent list / $agent NAME / $agent off", "Lier le chat à un agent et le délier"),
            Command("$new", "Un nouveau sujet dans un canal Slack lié à un agent ; dans le canal d'un projet : faire "
                            "la synthèse maintenant et reprendre la conversation courte"),
            Command("$project NAME MODE", "Dans un nouveau canal Slack privé : créer un projet et faire du canal son "
                                          "espace de travail ; MODE nomme son type et la façon de mener le travail, "
                                          "p. ex. `goal-dispatcher` ou `area-standard`"),
            Command("$project NAME", "Lier à ce canal un projet que tu as déjà"),
            Command("$project add MODULE", "Dans le canal du projet : ajouter un module (`learning` ou `catalogue`)"),
            Command("$project mode MODE", "Dans le canal du projet : le mener dans un autre mode de son type"),
            Command("$project subprojects", "Dans le canal du projet : ses sous-projets, les fermés aussi"),
            Command("$project / $project list",
                    "Quel projet ce canal contient ; tous tes projets (seulement dans le chat principal)"),
            Command("$project off",
                    "Le canal du projet redevient un chat ordinaire ; le projet et ses fichiers restent"),
            Command("$project save CODE", "Enregistrer un brouillon de projet (le brief, les règles) quand on ne "
                                          "peut pas appuyer sur son bouton"),
            Command("$project help", "Dans n'importe quel chat : la courte liste des commandes `$project` et un "
                                     "lien vers la section de ce guide sur les projets"),
            Command("$geo", "Dans un message direct avec le bot dans Slack : partager ta position"),
            Command("$devices off", "Se déconnecter du Cabinet sur tous les appareils (si tu as perdu ton téléphone)"),
        ),
    ),
    Paragraph(
        "Les réglages (fuseau horaire, langue des réponses, connexion du courrier et du drive, rappels, "
        "consultation de la mémoire) sont dans le **Cabinet**. Dans le chat, le bot te dira seulement où activer "
        "chaque chose."),
))

GUIDE = UserGuide(
    language="fr",
    title="Comment travailler avec le bot : bonnes pratiques",
    sections=(_WHY, _CONNECT, _MEMORY, _CHATS, _IPHONE, _PROJECTS, _SKILLS, _WORKSPACE, _CASES, _WORKERS, _SEARCH, _IMPROVE, _COMMANDS),
    chrome=GuideChrome(
        back_to_cabinet="Retour au Cabinet",
        contents="Sommaire",
        copy="Copier",
        copied="Copié",
        file_link_line="Le même guide sous forme de page, plus facile à lire : {url}",
        home="Accueil",
        search="Chercher dans le guide",
        lead=("Des réponses sur la façon d'utiliser le bot. Commence par cinq étapes, ou trouve ton cas plus bas "
              "ou avec la recherche."),
        start_here="Commence ici",
        i_want="Je veux…",
        all_sections="Toutes les sections",
        in_short="En bref",
        on_this_page="Sur cette page",
        common_commands="Commandes courantes",
        expand_all="Tout déplier",
        collapse_all="Tout replier",
        previous="Précédent",
        next="Suivant",
        found="Trouvé : {n}",
        quick_answer="réponse rapide",
        nothing_found="Rien trouvé pour « {q} ».",
        ask_bot="Demande au bot : il connaît ce guide et comprend une question par son sens, pas par ses mots.",
        copy_question="Copier la question pour le bot",
        try_shorter="Ou essaie un mot plus court.",
        more="En savoir plus",
        less="Réduire",
    ),
    start=(
        GuideLink(to="why", title="Ce qu'est ce bot",
                  text="Pas un chat qui repart de zéro : il se souvient de toi et fait avancer ton travail."),
        GuideLink(to="memory", title="Deux sortes de mémoire",
                  text=("Un chat se souvient brièvement ; la mémoire à long terme se remplit seulement à partir de "
                        "tes mots, et pas tout de suite.")),
        GuideLink(to="workspace", title="Demande-lui de garder les choses",
                  text="« Note ça dans un fichier », « chaque dimanche, rappelle-moi… » — avec des mots simples."),
        GuideLink(to="connect", title="Connecte le bot à tes chats",
                  text="Les messages directs marchent tout de suite ; dans un canal Slack, c'est toi qui ajoutes le bot."),
        GuideLink(to="commands", title="Règle-le dans le Cabinet",
                  text=("La langue, le fuseau horaire, le courrier, le drive, et un coup d'œil à ce dont le bot se "
                        "souvient.")),
    ),
    quick_answers=(
        QuickAnswer(to="memory", question="Que le bot retienne quelque chose sur moi",
                    answer=("Dis-le simplement avec tes mots. Ça arrive dans la mémoire à long terme en quelques "
                            "heures ; si tu es pressé, envoie `$consolidate`.")),
        QuickAnswer(to="memory", question="Corriger ce que le bot a retenu",
                    answer="Ouvre le Cabinet, l'onglet Mémoire : supprime le fait ou corrige-le."),
        QuickAnswer(to="projects/why", question="Mener un long travail pendant des semaines",
                    answer="Lance un projet : un canal Slack privé et « je veux un projet sur… »."),
        QuickAnswer(to="projects/manager", question="Comprendre comment le bot mène mon projet",
                    answer=("Il en est le chef de projet : il planifie, suit et te fait des rappels. Tu règles sa "
                            "façon de mener avec tes règles, le brief, le mode et le modèle.")),
        QuickAnswer(to="connect/slack-channels", question="Ajouter le bot à un canal Slack",
                    answer="Envoie `/invite @BOTNAME` dans le canal. Une mention avec @ ne l'ajoute pas."),
        QuickAnswer(to="iphone/install", question="Appeler Lelik depuis mon iPhone",
                    answer="Installe une fois l'app Alek, puis touche Lelik sur son écran d'accueil."),
        QuickAnswer(to="iphone/notes", question="Enregistrer une idée sans déverrouiller le téléphone",
                    answer="Mets **Capture** sur le bouton Action, ou dis à Siri « Demande à Alek de noter ça »."),
        QuickAnswer(to="iphone/problems", question="Que Siri voie de nouveau l'app",
                    answer="Après la mise à jour vers iOS 27.3, reviens à la Siri classique : quatre étapes dans les "
                           "réglages de l'iPhone."),
        QuickAnswer(to="skills", question="Ne plus expliquer la même chose",
                    answer="Après la première fois, dis « fais-en une compétence »."),
        QuickAnswer(to="workspace", question="Un rappel qui fait le travail",
                    answer=("« Chaque dimanche, ouvre mon fichier d'entraînement et écris-moi un plan » : un rappel "
                            "exécute une tâche, ce n'est pas qu'un réveil.")),
        QuickAnswer(to="search", question="Trouver un document, un e-mail ou une photo",
                    answer="Dis où chercher — « sur mon drive », « dans mon courrier » — et donne un indice."),
        QuickAnswer(to="workers", question="Une recherche qui prend des heures",
                    answer="« Envoie ça en recherche approfondie : … », puis confirme le texte."),
        QuickAnswer(to="projects/recipe-return", question="Reprendre un projet après une pause",
                    answer="Écris « où en étions-nous ? » dans le canal du projet."),
        QuickAnswer(to="projects/from-other-chats", question="Transmettre quelque chose à un projet depuis un autre chat",
                    answer=("Dans le chat principal, dis « transmets au projet garden-shed : … » ; cela vient avec ton "
                            "message suivant dans le canal du projet.")),
        QuickAnswer(to="improve", question="Comprendre pourquoi le bot m'agace",
                    answer="La liste des signaux : quoi dire au bot pour chacun."),
    ),
    common_commands=("$help", "$guide", "$consolidate", "$skill list", "$new", "$primary"),
)
