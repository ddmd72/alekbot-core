"""The user guide in French: the full text, never shortened (the model and its rules: `src/domain/user_guide.py`)."""
from src.domain.user_guide import (
    Bullets, CaseDiagram, Command, CommandList, GuideChrome, GuideSection, Paragraph, PlaceCard, PlaceCards,
    SignalCard, SignalCards, Steps, Table, UserGuide,
)

_WHY = GuideSection(id="why", emoji="🧭", title="Pourquoi cette page", blocks=(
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

_MEMORY = GuideSection(id="memory", emoji="🧠", title="Comment fonctionne la mémoire : où tout est gardé", blocks=(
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
    Paragraph("Trois choses à savoir sur la mémoire à long terme :"),
    Bullets((
        "**Les mots du bot ne deviennent jamais des faits.** La mémoire se construit uniquement à partir de ce que "
        "tu as écrit (ou dit à voix haute). Si le bot a trouvé quelque chose dans un document ou un e-mail et que "
        "ça vaut la peine d'être retenu, demande-le : il te proposera une liste, et c'est toi qui l'enregistres "
        "avec la commande `$memory save CODE`.",
        "**La mémoire ne se remplit pas tout de suite.** Les messages passent dans la mémoire quand l'historique du "
        "chat déborde, et ils sont traités en arrière-plan : des heures, pas des secondes. Si tu veux qu'un autre "
        "chat ou Lelik, le compagnon vocal, apprenne plus vite ce que tu as dit, envoie `$consolidate`.",
        "**Une erreur dans la mémoire se corrige dans le Cabinet** (l'onglet Memory) : supprime le fait, ou clique "
        "sur Edit et envoie au bot le texte généré.",
    )),
))

_CHATS = GuideSection(id="chats", emoji="💬", title="Les chats comme projets", blocks=(
    Paragraph(
        "Un chat séparé pour un projet est une bonne pratique pour rester concentré, mais **pas pour le "
        "stockage**. Un chat garde le contexte de la conversation pour les jours qui viennent ; ce qui doit vivre "
        "des mois va dans un fichier du workspace."),
    Paragraph("Comment l'historique fonctionne vraiment :"),
    Bullets((
        "**Chaque chat a son propre historique.** Un canal ou un message direct dans Slack, un chat dans Telegram : "
        "chacun a son propre fil. Dans un chat de projet, le bot ne voit pas ce dont tu as parlé dans le chat "
        "d'à côté.",
        "**Les fils (threads) de Slack ne sont pas un contexte séparé.** Pour le bot, une réponse dans un fil est "
        "simplement le message suivant dans le fil commun du canal. Si tu veux un sujet à part, crée un canal à "
        "part, pas un fil.",
        "**Tes mots sont gardés tels que tu les as écrits, tandis que les réponses du bot sont compressées.** Le bot voit en "
        "entier ses deux dernières réponses, et les plus anciennes sous la forme d'un court résumé. Il ne "
        "se souvient plus mot pour mot des détails d'une longue réponse d'il y a une semaine.",
        "**La fenêtre glisse.** Quand un chat accumule quelques dizaines de messages, les plus anciens passent dans "
        "la mémoire à long terme et disparaissent de l'historique du chat. Ce qui reste dans la mémoire, ce sont "
        "des faits sur toi, pas le déroulement de la discussion sur le projet.",
        "**Un chat abandonné est réinitialisé.** L'historique d'un chat où personne n'a écrit depuis 90 jours "
        "repart de zéro au message suivant.",
        "**La mémoire à long terme est commune.** Les faits sur toi que le bot a extraits dans n'importe quel chat "
        "deviennent disponibles dans tous les chats et dans les appels quelques heures plus tard.",
    )),
    Paragraph("Ce que cela veut dire pour un chat de projet :"),
    Steps((
        "Crée un chat (un canal) séparé pour le projet : ainsi son historique ne se mélange pas avec les questions "
        "du quotidien.",
        "Au début, demande : « crée un fichier de projet dans le workspace et note-y les décisions, le statut et "
        "les questions ouvertes ».",
        "Quand quelque chose est décidé : « note ça dans le fichier du projet ». Un mois plus tard, le bot "
        "reconstituera le tableau à partir du fichier, pas à partir de bribes d'historique.",
        "En revenant au projet après une pause : « ouvre le fichier du projet, où en étions-nous ? »",
    )),
    Paragraph(
        "Un cas particulier est le **chat lié à un agent** (`$agent NAME`) : tous les messages vont directement à "
        "un seul spécialiste, par exemple un prof particulier ou un chercheur. Ce que tu écris dans un tel chat **n'entre pas "
        "dans ta mémoire à long terme**. La liste des agents est `$agent list` ; pour délier le chat, envoie "
        "`$agent off`."),
))

_SKILLS = GuideSection(
    id="skills", emoji="🛠", title="Les compétences : des procédures qu'il ne faut pas réexpliquer", blocks=(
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

_WORKSPACE = GuideSection(id="workspace", emoji="📂", title="Workspace : les fichiers de travail du bot", blocks=(
    Paragraph(
        "Le workspace est un dossier de fichiers que le bot tient pour son travail : un plan, un journal, une "
        "liste de contrôle, les règles d'une affaire. C'est la place de tout ce qui doit **survivre à l'historique "
        "du chat**. Les fichiers n'entrent pas d'eux-mêmes dans chaque réponse : le bot les ouvre quand la tâche "
        "l'exige ou quand tu le demandes."),
    Paragraph("En quoi le workspace diffère du reste :"),
    Bullets((
        "**Ce n'est pas la mémoire.** Les faits sur toi n'y sont pas écrits, et rien de ce qui s'y trouve n'entre "
        "dans la mémoire. Le workspace parle de l'état des choses, la mémoire parle de toi.",
        "**Ce n'est pas ton drive.** Le drive contient tes documents ; le workspace est la zone de travail du bot. "
        "Si tu veux un fichier sur ton drive, demande « enregistre-le sur le drive ».",
        "**Rien ne se perd.** Chaque modification garde la version précédente ; un fichier supprimé peut être "
        "restauré. Tu peux demander « montre l'historique de ce fichier » ou « ramène la version d'hier ».",
    )),
    Paragraph("Comment s'en servir, avec des mots simples :"),
    Bullets((
        "« crée un fichier pour préparer les examens »",
        "« note dans le fichier du projet que nous avons choisi l'option B et pourquoi »",
        "« où en est-on avec le voyage ? » : le bot ouvrira le fichier et répondra à partir de lui",
        "« montre mon workspace » : la liste des fichiers",
    )),
    Paragraph(
        "Le workspace marche le mieux avec les **rappels**. Un rappel, pour le bot, n'est pas un réveil mais une "
        "tâche que le bot exécute lui-même à l'heure fixée. Un rappel peut être lié à un fichier : « chaque "
        "dimanche, ouvre le fichier d'entraînement, fais le bilan de la semaine et écris-moi le plan de la "
        "suivante ». Ainsi le fichier se tient à jour tout seul."),
))

_CASES = GuideSection(
    id="cases", emoji="🗂", title="La pratique des cas : comment mener une affaire pendant des mois", blocks=(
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
        Paragraph("Comment démarrer ton premier cas :"),
        Steps((
            "Dis au bot : « je veux mener mes affaires sous forme de cas : pour chaque affaire, un fichier "
            "dans le workspace avec les règles, le statut et un journal. Fais une compétence pour ça ».",
            "Lis le brouillon de la compétence, corrige-le et enregistre-le avec la commande `$skill save CODE`.",
            "Lance le premier cas : « nouveau cas : préparation du camp d'été ; règles : l'inscription "
            "doit être faite avant le 1er mars, nous suivons les documents et le paiement ».",
            "Ensuite, parle simplement de l'affaire dans n'importe quel chat, et le bot mettra le fichier à jour "
            "lui-même. Demande « où en est le cas du camp ? », et il répondra à partir du fichier.",
        )),
        Paragraph(
            "Pourquoi ça marche : le fichier ne s'échappe pas de l'historique du chat, pas besoin de "
            "répéter les règles, et chaque version est conservée, donc tu peux voir où en était l'affaire il y a "
            "une semaine."),
    ))

_WORKERS = GuideSection(
    id="workers", emoji="🤝", title="Les workers externes : quand le travail est fait par quelqu'un d'autre que le bot",
    blocks=(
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

_SEARCH = GuideSection(id="search", emoji="🔎", title="La recherche : où le bot cherche et comment le guider", blocks=(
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
))

_IMPROVE = GuideSection(id="improve", emoji="✨", title="Comment remarquer qu'il est temps d'améliorer ta façon de travailler", blocks=(
    Paragraph(
        "Le meilleur moment pour améliorer quelque chose, c'est quand ça t'agace. Le bot propose parfois de créer "
        "une compétence de lui-même, mais en général il ne réorganise pas son propre travail : une compétence ou un fichier "
        "apparaît quand tu le demandes. C'est pourquoi il est utile de savoir ce que signifie chaque signal."),
    SignalCards(
        headers=("Signal", "Ce qu'il faut proposer au bot"),
        cards=(
            SignalCard(signal="J'explique le même ordre d'actions pour la deuxième fois",
                       suggestion="« Fais-en une compétence »", phrase="Fais-en une compétence"),
            SignalCard(signal="Le bot ne se souvient pas de ce dont on a convenu il y a une semaine",
                       suggestion="« Crée un fichier dans le workspace et note-y les décisions »",
                       phrase="Crée un fichier dans le workspace et note-y les décisions"),
            SignalCard(signal="Une affaire traîne depuis des semaines et a ses propres règles",
                       suggestion="« Ouvre un cas » (voir la pratique des cas)",
                       phrase="Ouvre un cas"),
            SignalCard(signal="Je pense régulièrement à demander moi-même la même chose",
                       suggestion="« Chaque samedi, fais X et envoie-le-moi » : une tâche de rappel",
                       phrase="Chaque samedi, fais X et envoie-le-moi"),
            SignalCard(signal="Les sujets se sont mélangés dans un chat, et le bot confond le contexte",
                       suggestion="Un canal séparé pour le sujet + un fichier de projet"),
            SignalCard(signal="J'ai dit quelque chose d'important dans un chat, et dans un autre le bot ne le sait "
                               "pas",
                       suggestion="Attendre quelques heures ou envoyer `$consolidate`"),
            SignalCard(signal="La question est trop vaste, et la réponse est superficielle",
                       suggestion="« Envoie ça en recherche approfondie » (un worker)",
                       phrase="Envoie ça en recherche approfondie"),
            SignalCard(signal="Le bot cherche au mauvais endroit",
                       suggestion="Nommer la source ; si cela se répète, une compétence « pour les questions sur X, "
                                  "cherche d'abord dans Y »"),
            SignalCard(signal="Le bot a retenu quelque chose de faux sur moi",
                       suggestion="Cabinet → Memory : supprimer ou corriger le fait"),
            SignalCard(signal="Une compétence se déclenche à tort ou ne se déclenche pas",
                       suggestion="« Montre la compétence X et propose comment corriger le déclencheur »",
                       phrase="Montre la compétence X et propose comment corriger le déclencheur"),
        ),
    ),
    Paragraph(
        "Une bonne méthode est de demander au bot lui-même : « c'est la troisième fois que nous faisons ça à la "
        "main : comment simplifier : une compétence, un fichier ou un rappel ? ». Le bot connaît ses outils et te "
        "proposera une option, et la décision reste la tienne."),
))

_COMMANDS = GuideSection(id="commands", emoji="⌨️", title="Aide-mémoire des commandes", blocks=(
    Paragraph(
        "Une commande est un message séparé qui commence par `$`. Elle s'exécute tout de suite, sans le modèle ; "
        "le bot ne peut pas envoyer une commande à ta place, il peut seulement te dire laquelle."),
    CommandList(
        headers=("Commande", "Ce qu'elle fait"),
        commands=(
            Command("$help", "La liste complète des commandes"),
            Command("$guide", "Ce guide sous forme de fichier, avec un lien vers sa page"),
            Command("$skill list", "Mes compétences et celles qui sont intégrées"),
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
            Command("$new", "Un nouveau sujet dans un canal Slack lié à un agent (pas un compagnon)"),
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
    sections=(_WHY, _MEMORY, _CHATS, _SKILLS, _WORKSPACE, _CASES, _WORKERS, _SEARCH, _IMPROVE, _COMMANDS),
    chrome=GuideChrome(
        back_to_cabinet="Retour au Cabinet",
        contents="Sommaire",
        copy="Copier",
        copied="Copié",
        file_link_line="Le même guide sous forme de page, plus facile à lire : {url}",
    ),
)
