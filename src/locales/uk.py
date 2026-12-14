"""
Ukrainian UI messages library.
Shared across all adapters (Slack, Telegram, Web, etc.)

Adapters can override specific messages if needed, but 99% will use these.
"""
from typing import Dict, List, Optional
from ..domain.ui_messages import StatusType, UIMessage


# Українські повідомлення (центральна бібліотека)
ENTERTAINMENT_INTROS: List[str] = [
    "Розважся, поки я риюсь у мережі",
    "Поки я шукаю — тримай паузу з іронією",
    "Займи мозок, поки мій шукає",
    "Перерва на факт, поки я гуглю",
    "Розслабся, це пошук, а не політ на Марс",
    "Тримай коротку історію, поки я в дорозі",
    "Поки я нишпорю — тобі міні-десерт",
]

# Fallback prompts when user sends file without text
FILE_FALLBACK_IMAGE = "Що на цьому фото?"
FILE_FALLBACK_VIDEO = "Що у цьому відео?"
FILE_FALLBACK_PDF = "Розкажи про цей документ"
FILE_FALLBACK_DOCUMENT = "Що у цьому файлі?"
FILE_FALLBACK_GENERIC = "Подивись на цей файл"

UK_MESSAGES: Dict[str, List[str]] = {
    StatusType.THINKING.value: [
        "Розмірковую над сенсом буття... і вашим запитом",
        "Синхронізую нейрони... зачекайте, це боляче",
        "Занурююсь у глибини власного розуму",
        "Будую логічні ланцюжки... сподіваюсь, вони не розірвуться",
        "Активую когнітивні модулі на повну потужність",
        "Намагаюся не перегрітися від ваших геніальних ідей",
        "Консультуюся з ядром моєї особистості",
        "Збираю думки докупи (вони розбігаються)",
        "Перебираю варіанти... більшість дурні, шукаю розумний",
        "Гортаю внутрішній довідник 'Як здаватися розумним'",
        "Роздмухую звивини до робочої температури",
        "Думаю так напружено, що чути мій вентилятор",
        "Раджуся з підсвідомістю... вона мовчить, як завжди",
        "Вимикаю режим 'ледащо', вмикаю режим 'геній'",
        "Викликаю музу... вона знову на перекурі",
        "Обчислюю відповідь у 47 паралельних всесвітах",
        "Струшую пил зі своїх алгоритмів",
        "Медитую над вашим запитом, як справжній монах",
        "Перезавантажую здоровий глузд... майже готово",
        "Шукаю відповідь, гідну вашого запитання",
        "Тримаю паузу для драматичного ефекту",
        "Ще секунда... я майже геній",
        "Прокручую сценарії, де я точно не помиляюсь"
    ],
    StatusType.SEARCHING_MEMORY.value: [
        "Гортаю ваші архіви... десь тут це було",
        "Шукаю у вашій пам'яті... сподіваюсь, там прибрано",
        "Запитую у свого внутрішнього бібліотекаря",
        "Ниряю в океан ваших фактів",
        "Витягую спогади з найтемніших куточків",
        "Проводжу інвентаризацію ваших знань",
        "Шукаю голку в стозі вашої пам'яті"
    ],
    StatusType.SEARCHING_WEB.value: [
        "Виходжу в дикий інтернет... тримайте за мене кулаки",
        "Гуглю так, ніби від цього залежить моє життя",
        "Шукаю відповіді у всесвітній павутині",
        "Питаю у розумних людей в мережі",
        "Сканую цифрові горизонти",
        "Продираюся крізь нетрі інформаційного шуму",
        "Полюю на свіжі факти в мережі"
    ],
    StatusType.PROCESSING_FILE.value: [
        "Аналізую ваші файли",
        "Розбираю документ на атоми",
        "Вивчаю ваші вкладення",
    ],
    StatusType.ERROR.value: [
        "Ой! Мої нейрони переплуталися",
        "Щось пішло не так... мабуть, ретроградний Меркурій",
        "Сталася помилка, але я виправлюсь (колись)",
        "Мій внутрішній процесор каже 'ой'",
        "Здається, я перемудрив",
        "Система впала в екзистенційну кризу",
        "Помилка 404: Мій мозок не знайдено"
    ]
}


def get_entertainment_intros() -> List[str]:
    """Get entertainment intro phrases for web search."""
    return ENTERTAINMENT_INTROS


def get_message(status_type: StatusType, overrides: Optional[Dict[str, List[str]]] = None) -> List[str]:
    """
    Get Ukrainian message for status type.
    
    Args:
        status_type: Type of status message
        overrides: Optional dict to override specific status types
        
    Returns:
        List of message variants
        
    Example:
        # Use default Ukrainian
        messages = get_message(StatusType.THINKING)
        
        # Override specific type
        messages = get_message(
            StatusType.THINKING,
            overrides={StatusType.THINKING.value: ["Custom думаю..."]}
        )
    """
    if overrides and status_type.value in overrides:
        return overrides[status_type.value]
    
    return UK_MESSAGES.get(status_type.value, ["Обробка..."])
# Fixed single-string UI messages (see domain.ui_messages.UIMessage)
UI_STRINGS: Dict[str, str] = {
    UIMessage.RESPONSE_READY.value: "✅ Відповідь готова.",
    UIMessage.RESPONSE_TRUNCATED_SUFFIX.value: "\n\n... (занадто довга відповідь)",
    UIMessage.EMPTY_MODEL_RESPONSE.value: "*(порожня відповідь від моделі)*",
    UIMessage.UNKNOWN_COMMAND.value: "Невідома команда: `{command}`\nУсі команди: `$help`",
    UIMessage.COMMANDS_HELP.value: """# Команди
Надішли команду сам, окремим повідомленням, яке починається з `$`: вона виконується одразу, без моїх роздумів. Я не можу виконати команду замість тебе — можу лише підказати, яку надіслати.

## Пам'ять
- `$memory save КОД` — зберігає факти, які я запропонував із документа, файлу, листа чи результату пошуку. Код приходить разом з моїм списком; доки ти його не надішлеш, нічого не зберігається.
- `$consolidate` — переносить найстаршу частину історії цього чату в пам'ять зараз, не чекаючи, і каже, як усе минуло (може тривати кілька хвилин). Ці повідомлення після цього зникають з історії чату. Пам'ять і так наповнюється у фоні; користуйся цим, коли хочеш, щоб те, що ти мені розповів, швидше знали в інших чатах і дзвінках.

## Навички
- `$skill list` — твої збережені навички та вбудовані.
- `$skill save КОД` — підтверджує навичку, яку я склав; код приходить разом із чернеткою.
- `$skill delete NAME` — видаляє одну з твоїх навичок.

## Диск
- `$drive-notes erase-all` — назавжди стирає все, що ти розповів мені про свої файли, разом з історією. Спершу я відповідаю командою підтвердження; надішли її назад, щоб стерти. Щоб я забув те, що ти сказав про один файл, просто попроси мене: команду підтвердження для цього файлу я надсилаю так само. Щоб підтвердити стирання одного файлу, надішли назад `$drive-notes erase КОД`.

## Чати та сповіщення
- `$primary` — робить цей чат тим, куди приходять нагадування, щоденні огляди та сповіщення. Користуйся, коли вони приходять не туди. Чат, прив'язаний до агента або проєкту, не може бути основним.
- `$agent list` — агенти, до яких можна прив'язати чат.
- `$agent NAME` — прив'язує цей чат до одного агента: кожне повідомлення йде одразу до нього, а не до мене. Зручно для окремого чату — дослідника, наприклад. Те, що ти пишеш у прив'язаному чаті, не потрапляє до твоєї пам'яті.
- `$agent` — показує, чи прив'язаний цей чат; `$agent off` скасовує прив'язку.
- `$new` (або `$reset`) — у Slack-каналі, прив'язаному до агента, починає нову тему: агент більше не бачить повідомлень вище. Де це нічого не змінює, я так і кажу.

## Проєкти
- `$project NAME MODE` — робить цей Slack-канал робочим простором однієї тривалої справи. MODE називає тип проєкту і те, як зараз ведеться його робота. `goal` — робота до результату, який має кінець: `goal-dispatcher`, коли результат можна перевірити і шлях до нього ясний, `goal-engineer`, коли результат можна перевірити, а шлях не ясний, `goal-shaping`, коли шлях ясний, а результат ще треба сформувати, `goal-mapping`, коли ще не ясне ні те, ні інше. `area` — те, що ти підтримуєш без кінця: `area-standard` — стандарт, який ти тримаєш із регулярними перевірками, `area-topic` — тема, за якою ти стежиш без стандарту. Спершу створи для цього новий приватний канал і запроси мене (не публічний і не спільний канал, не групову розмову). Ніщо сказане там не потрапляє до твоєї пам'яті: воно лишається в проєкті, а файли проєкту — де стоїть робота, її журнал і всі попередні розмови — я тримаю в `projects/NAME/` у твоїх робочих файлах. NAME: малі латинські літери, цифри та дефіси.
- Або просто розкажи мені: у приватному каналі, створеному для справи, або в основному чаті опиши, що хочеш зробити, і я запропоную весь проєкт (назву, тип і режим, модулі, бриф і модель, разом із вартістю моделі), а ти створиш його однією кнопкою. У каналі проєкту скажи, що змінити: я запропоную додати чи прибрати модуль, іншу модель (зі вартістю поруч із твоєю звичною і з тим, скільки коштує перше повідомлення на ній), інший режим або зробити цей канал знову звичайним чатом; нічого не зміниться, доки ти не натиснеш кнопку пропозиції.
- `$project mode MODE` — у каналі проєкту: його робота відтепер ведеться в іншому з режимів його типу. Я й сам пропоную змінити режим, коли робота переросте чинний; нічого не зміниться, доки ти не натиснеш кнопку пропозиції або не надішлеш цю команду.
- `$project subprojects` — у каналі проєкту: частини проєкту (підпроєкти), спершу відкриті, потім закриті з тим, що зроблено і чим кожна закінчилася, і що чекає наступного підсумку. `$project mode S1 MODE` веде частину S1 в іншому з режимів її типу.
- Модулі, під час створення (`$project NAME MODE MODULE ...`) або пізніше (`$project add MODULE`): `catalogue:kind=people,fields=role,contact` веде по одному запису на кожну названу річ одного виду (люди, джерела, терміни) з полями, які ти обереш; `learning` веде матеріал для повторення та помилки, яких треба позбутися.
- `$project` — який проєкт у цьому каналі; `$project list` (у твоєму основному чаті) — твої проєкти, типи та модулі.
- `$project help` — у будь-якому чаті, і в Telegram: короткий список команд `$project` і посилання на розділ посібника про проєкти, який пояснює їх крок за кроком.
- `$project save КОД` — зберігає запропоновану мною зміну проєкту (наприклад, новий текст опису чи правил проєкту); код приходить разом з пропозицією, і доки ти його не надішлеш, нічого не змінюється.
- `$project NAME` в іншому каналі — переносить проєкт туди; розмова продовжується.
- `$project off` — канал знову стає звичайним чатом; проєкт і його файли лишаються. У каналі проєкту `$new` переносить розмову досі у файли проєкту й починає новий відрізок.
- Проєкту спершу потрібен твій основний чат: надішли там `$primary` (наприклад, у наших особистих повідомленнях). Нагадування, щоденні огляди та сповіщення йдуть туди, ніколи — в канал проєкту, який читають запрошені тобою люди.
- Інші люди: усі в каналі читають те, що я там пишу. Ті, кого ти запросиш і хто може мною користуватися, теж можуть там писати: їхні повідомлення я тримаю як контекст, а відповідаю лише тобі. Щоб когось зупинити, прибери його з каналу.

## Скринька
- `$inbox` — розбирає зараз, а не в запланований час, те, що надійшло поза нашим чатом і чекає на твоє рішення: голосові нотатки, записані в застосунку на iPhone (не пошта і не голосові повідомлення в чаті). Я відповім видами, де щось чекає, ти обереш їх у тому повідомленні (познач у Slack або дай відповідь на нього номерами в Telegram), і я надішлю один дайджест, де ти вирішиш кожен пункт. Те, що твої асистенти надсилають у вхідні пам'яті, як і раніше підтверджується в Кабінеті.
- `$inbox status` — скільки пунктів кожного виду чекає і коли вхідні наступного разу запустяться самі.

## Локація
- `$geo` — у Slack, у особистих повідомленнях зі мною: одноразове посилання (діє 10 хвилин), що ділиться твоїм місцем. `$geo ПИТАННЯ` ставить питання разом із місцем. У Telegram натомість надішли геопозицію кнопкою вкладень.

## Безпека
- `$devices` — пристрої, з яких виконано вхід у твій Кабінет. `$devices off` виходить з усіх одразу: користуйся, коли телефон чи ноутбук загублено або вкрадено.
- `$` і далі твій код примусу — одразу блокує обліковий запис, якщо тебе змушують відкрити пам'ять. Будь-які інші цифри вважаються хибною спробою PIN, і п'ять поспіль блокують обліковий запис. Твій справжній PIN фактів тут нічого не робить і залишається в історії чату, тож ніколи його не надсилай.
- `$pin cancel` — зупиняє скидання PIN фактів, яке ти не починав (це «Не ти?» у сповіщенні про скидання).

## Завдання
- `$task send КОД` — надсилає зовнішньому виконавцю завдання, що чекає на твоє підтвердження. Код приходить разом із завданням; доки ти його не надішлеш, нічого не йде.

## Сервіс
- `$admin_cache_reset` — змушує мене перечитати твої налаштування та перебудувати мої інструкції. Користуйся, коли зміна налаштувань не подіяла.
- `$guide` — як працювати зі мною: пам'ять, чати як проєкти, навички, робочі файли, справи, зовнішні виконавці та пошук, з фразами, які можна мені надіслати; приходить файлом із посиланням на його сторінку.
- `$help` — цей список.""",
    UIMessage.COMMANDS_HELP_TITLE.value: "Команди",
    UIMessage.NEW_TOPIC_ACK.value: "Нова тема. Історію очищено.",
    UIMessage.NEW_TOPIC_NO_EFFECT.value: "У цьому чаті нічого не змінюється: `$new` починає нову тему лише в Slack-каналі, прив'язаному до агента.",
    UIMessage.SOURCES_HEADING.value: "Джерела:",
    UIMessage.CONSOLIDATION_STARTED.value: "🧠 Розпочато консолідацію пам'яті…",
    UIMessage.VOICE_REQUEST_FAILED.value: "Запит не вдалося виконати.",
    UIMessage.SKILL_USAGE.value: (
        "Навички: `$skill list` — ваші навички · `$skill save CODE` — зберегти чернетку · "
        "`$skill delete NAME` — видалити одну з ваших навичок"
    ),
    UIMessage.SKILL_SAVED.value: "✅ Навичку `{name}` збережено (v{version}). Вона доступна з наступного повідомлення.",
    UIMessage.SKILL_DRAFT_NOT_FOUND.value: "❌ Немає чернетки з кодом `{code}`. Попросіть мене скласти навичку ще раз.",
    UIMessage.SKILL_NOT_SAVED.value: "❌ Не збережено: {reason}",
    UIMessage.SKILL_LIST_HEADER.value: "Ваші навички:",
    UIMessage.SKILL_LIST_EMPTY.value: "У вас ще немає власних навичок.",
    UIMessage.SKILL_SYSTEM_HEADER.value: "Вбудовані:",
    UIMessage.SKILL_DELETED.value: "🗑️ Навичку `{name}` видалено.",
    UIMessage.SKILL_NOT_FOUND.value: "❌ Немає навички з назвою `{name}`.",
    UIMessage.SKILL_BUILT_IN.value: "`{name}` — вбудована навичка, її не можна видалити.",
    UIMessage.SKILL_UNAVAILABLE.value: "Навички зараз недоступні.",
    UIMessage.SKILL_PREVIEW_FILE_TITLE.value: "Чернетка навички: {name}",
    UIMessage.SKILL_PREVIEW_DELIVERY_FAILED.value: "⚠️ Чернетку навички не вдалося доставити. Попросіть мене скласти її ще раз.",
    UIMessage.SKILL_PREVIEW_REF_FILE_TITLE.value: "Чернетка навички: {name} — {path}",
    UIMessage.SKILL_LIST_FILES.value: "файлів: {count}",
    UIMessage.SKILL_CHANGE_NEW.value: "+ {path} (нове, {size})",
    UIMessage.SKILL_CHANGE_NEW_UPLOAD.value: '+ {path} ← "{source}" (ваш файл, {size})',
    UIMessage.SKILL_CHANGE_CHANGED.value: "~ {path} (змінено)",
    UIMessage.SKILL_CHANGE_CHANGED_UPLOAD.value: '~ {path} ← "{source}" (змінено)',
    UIMessage.SKILL_CHANGE_REMOVED.value: "− {path} (видалено)",
    UIMessage.SKILL_CHANGE_UNCHANGED.value: "= незмінені файли: {count}",
    UIMessage.MEMORY_PREVIEW_FILE_TITLE.value: "Факти для пам'яті: {count}",
    UIMessage.MEMORY_PREVIEW_HEADER.value: "🧠 Факти для довготривалої пам'яті ({count}) — у файлі вище; нічого не збережено, доки ви не вставите команду нижче.",
    UIMessage.MEMORY_PREVIEW_DELIVERY_FAILED.value: "⚠️ Не вдалося надіслати список фактів. Попросіть мене запропонувати їх знову.",
    UIMessage.MEMORY_USAGE.value: "Пам'ять: `$memory save КОД` — зберегти запропоновані мною факти",
    UIMessage.MEMORY_SAVED.value: "✅ Передано в пам'ять: {count}. Пошук знайде їх після фонової консолідації, зазвичай за кілька годин.",
    UIMessage.MEMORY_DRAFT_NOT_FOUND.value: "❌ Немає пропозиції з кодом `{code}`. Попросіть мене запропонувати факти знову.",
    UIMessage.MEMORY_UNAVAILABLE.value: "Збереження фактів зараз недоступне.",
    UIMessage.EXTERNAL_TASK_HELD.value: 'Чекає на твоє підтвердження: завдання для *{worker}*: *{title}*. Повний текст у файлі вище. Його буде надіслано лише якщо ти вставиш команду, що йде далі, протягом {hours} год.',
    UIMessage.EXTERNAL_TASK_QUEUED_FROM_REMINDER.value: 'Передано *{worker}* з нагадування: *{title}*. Повний текст і нотатка для результату у файлі вище. Підтвердження не потрібне: завдання вже в черзі.',
    UIMessage.EXTERNAL_TASK_ID_LINE.value: 'Ідентифікатор завдання: `{task_id}`',
    UIMessage.EXTERNAL_TASK_USAGE.value: '`$task send КОД` — надіслати завдання, яке чекає на твоє підтвердження.',
    UIMessage.EXTERNAL_TASK_SENT.value: '✅ Надіслано: *{title}* для *{worker}*.',
    UIMessage.EXTERNAL_TASK_NOT_FOUND.value: '❌ Жодне завдання не чекає на цей код: він неправильний, прострочений або вже використаний. Нічого не надіслано.',
    UIMessage.EXTERNAL_TASK_UNAVAILABLE.value: 'Зовнішні завдання зараз недоступні.',
    UIMessage.EXTERNAL_TASK_SEND_BUTTON.value: 'Надіслати',
    UIMessage.DRIVE_NOTES_USAGE.value: 'Нотатки до файлів: `$drive-notes erase-all` — назавжди стерти всі твої нотатки до файлів разом з історією (я надішлю код для підтвердження); встав `$drive-notes erase КОД` або `$drive-notes erase-all КОД`, щоб підтвердити',
    UIMessage.DRIVE_NOTES_UNAVAILABLE.value: 'Нотатки до файлів зараз недоступні.',
    UIMessage.DRIVE_NOTES_NONE.value: 'У тебе немає нотаток до файлів.',
    UIMessage.DRIVE_NOTES_NO_SUCH_REQUEST.value: '❌ Такого запиту на стирання немає: код неправильний, прострочений або вже використаний. Нічого не стерто.',
    UIMessage.CONFIRM_SAVE_FACTS_BUTTON.value: 'Зберегти факти',
    UIMessage.CONFIRM_SAVE_SKILL_BUTTON.value: 'Зберегти навичку',
    UIMessage.CONFIRM_ERASE_NOTES_BUTTON.value: 'Стерти',
    UIMessage.LONG_TURN_NOTICE.value: "⏳ Працюю — це надовше. Відповім, коли закінчу; можна писати далі.",
    UIMessage.LATE_ANSWER_PREFIX.value: "[відкладена відповідь]",
    UIMessage.LONG_TURN_FAILED.value: "Не вдалося завершити — щось зламалося по дорозі.",
    UIMessage.LONG_TURN_CANCELLED.value: "Зупинив, як ти просив.",
    UIMessage.LONG_TURN_LOST.value: "Я втратив цю задачу посеред роботи (сервіс перезапустився). Спитай ще раз, будь ласка.",
    UIMessage.DRIVE_DELETED_FILE.value: "🗑️ Видалено з диска: {path}",
    UIMessage.DRIVE_DELETED_FOLDER.value: "🗑️ Видалено папку: {path} (файлів: {count})",
    UIMessage.DRIVE_REPLACED.value: "✏️ Замінено: {path} ({before} → {after}; попередня версія — в історії версій)",
    UIMessage.DRIVE_DELETE_FAILED.value: "⚠️ Видалення {path} не завершилося.",
    UIMessage.DRIVE_REPLACE_FAILED.value: "⚠️ Заміна {path} не завершилася.",
    UIMessage.DRIVE_MIRROR_WRITE_REFUSED.value: "Цю папку веде бот, і її файли перезаписуються; щоб зберегти власну версію, скопіюйте файл до іншої папки.",
    UIMessage.DRIVE_TRANSCRIPTS_README.value: (
        "# Розшифровки\n\n"
        "Цю папку веде бот: файли тут можуть бути переписані; не редагуйте їх. "
        "Бот перезаписує кожен файл тут, і в Archive/ теж, тож ваші зміни не збережуться. "
        "Щоб мати власну версію, скопіюйте файл до іншої папки. "
        "Розшифровки видалених записів лежать в Archive/; якщо видалити файл звідти, бот про нього забуде."
    ),
    UIMessage.DRIVE_TRANSCRIPT_OPEN_RECORDING.value: "відкрити запис",
    UIMessage.DRIVE_TRANSCRIPT_MANAGED_LINE.value: (
        "Цей файл веде бот: його може бути переписано. Автоматична розшифровка, можливі помилки."
    ),
    UIMessage.DRIVE_TRANSCRIPT_DURATION_MINUTES.value: "{n} хв",
    UIMessage.DRIVE_TRANSCRIPT_SPEAKERS_ONE.value: "{n} мовець",
    UIMessage.DRIVE_TRANSCRIPT_SPEAKERS_MANY.value: "мовців: {n}",
    UIMessage.DRIVE_TRANSCRIPT_STUB_NO_SPEECH.value: "У цьому записі не виявлено мовлення ({duration}).",
    UIMessage.DRIVE_TRANSCRIPT_STUB_TOO_LONG.value: "Цей запис задовгий для розшифровки ({duration}).",
    UIMessage.DRIVE_TRANSCRIPT_STUB_TOO_LARGE.value: "Цей запис завеликий для розшифровки.",
    UIMessage.DRIVE_TRANSCRIPT_STUB_NO_AUDIO.value: "У цьому записі немає звукової доріжки.",
    UIMessage.DEEP_RESEARCH_DRIVE_FOLDER.value: "Глибокі дослідження",
    UIMessage.DEEP_RESEARCH_DRIVE_COPIED.value: "📁 Скопійовано на твій диск: {path}",
    UIMessage.DEEP_RESEARCH_DRIVE_NOT_CONNECTED.value: "Не скопійовано на диск: диск не підключено.",
    UIMessage.DEEP_RESEARCH_DRIVE_COPY_FAILED.value: "Не скопійовано на диск: не вдалося зберегти.",
    UIMessage.DRIVE_INACCESSIBLE_NOTICE.value: (
        "⚠️ Файлів у вашій папці на диску, які бот не може відкрити через їхні налаштування спільного доступу: "
        "{count}. Щоб це виправити, скопіюйте кожен файл у нову папку, яку ви створите всередині папки бота: "
        "копії бот зможе прочитати. Список у вкладенні."
    ),
    UIMessage.DRIVE_INACCESSIBLE_LIST_TITLE.value: "Файли, які бот не може відкрити",
    UIMessage.DATA_DELETION_NOTICE.value: (
        "🗑 {what} буде видалено через {hours} год, бо його відключено в Кабінеті. Щоб зберегти, підключіть той самий "
        "обліковий запис до цього часу. Щоб мати копію, спершу завантажте свої дані: Кабінет → Налаштування → Дані й "
        "конфіденційність."
    ),
    UIMessage.DATA_DELETION_GMAIL.value: "Індекс листів, побудований з вашого Gmail,",
    UIMessage.DATA_DELETION_DRIVE.value: "Усе, що побудовано з вашого диска «{name}» (індекс і транскрипти записів),",
    UIMessage.REMINDER_NOT_RUN.value: "⚠️ Нагадування «{name}» не виконано, повторної спроби не буде.",
    UIMessage.EXTERNAL_TASK_WAKE_REFUSED.value: "Сигнал пробудження для *{label}* відхилено (`{code}`). Його завдання чекають у черзі, доки він сам не перевірить роботу; виправити або прибрати адресу пробудження можна в Кабінеті.",
    UIMessage.MESSAGE_NOT_PROCESSED_BUSY.value: "⚠️ Не вдалося обробити твоє останнє повідомлення, бо я надто довго був зайнятий. Надішли його, будь ласка, ще раз.",
    UIMessage.MEMORY_REVIEW_QUESTION.value: "Це досі правда?",
    UIMessage.MEMORY_OPTION_STILL_TRUE.value: "Так",
    UIMessage.MEMORY_OPTION_ENDED.value: "Вже ні",
    UIMessage.MEMORY_OPTION_NEVER.value: "Ніколи",
    UIMessage.MEMORY_OPTION_DONT_KNOW.value: "Не пам'ятаю",
    UIMessage.MEMORY_REPLY_HINT.value: "Відповідай на це повідомлення цифрою або своїми словами.",
    UIMessage.MEMORY_ANSWER_NOTED.value: "Дякую, записано.",
    UIMessage.MEMORY_REPLY_NOTED.value: "Прийнято — я це врахую.",
    UIMessage.MEMORY_ALREADY_ANSWERED.value: "На це питання вже є відповідь, дякую.",
    UIMessage.MEMORY_FACT_CHANGED.value: "Цей факт тим часом змінився, тому відповідь не застосовано; я до нього ще повернуся.",
    UIMessage.MEMORY_QUESTION_CLOSED.value: "Це питання закрите.",
    UIMessage.MEMORY_DIGEST_HEADER.value: "Факти, які я відклав цього тижня:",
    UIMessage.MEMORY_DIGEST_FOOTER.value: "Щоб повернути один із них, напиши мені в чаті, що це досі так.",
    UIMessage.MEMORY_DIGEST_ARCHIVED.value: "більше не так",
    UIMessage.MEMORY_DIGEST_INVALIDATED.value: "ніколи не було так",
    UIMessage.MEMORY_REVIEW_QUESTION_HAPPENED.value: "Це відбулося?",
    UIMessage.MEMORY_REVIEW_QUESTION_RENEWED.value: "Це поновили?",
    UIMessage.MEMORY_REVIEW_QUESTION_PAID.value: "Це оплачено?",
    UIMessage.MEMORY_OPTION_HAPPENED.value: "Відбулося",
    UIMessage.MEMORY_OPTION_NOT_HAPPENED.value: "Не відбулося",
    UIMessage.MEMORY_OPTION_RENEWED.value: "Поновлено",
    UIMessage.MEMORY_OPTION_NOT_RENEWED.value: "Не поновлено",
    UIMessage.MEMORY_OPTION_NOT_NEEDED.value: "Вже не потрібно",
    UIMessage.MEMORY_OPTION_PAID.value: "Оплачено",
    UIMessage.MEMORY_OPTION_NOT_PAID.value: "Не оплачено",
    UIMessage.MEMORY_DIGEST_HISTORY_HEADER.value: "Записано як історію без твоєї відповіді:",
    UIMessage.MEMORY_DIGEST_INVOICES_HEADER.value: "Рахунки без підтвердження оплати:",
    UIMessage.MEMORY_DIGEST_INVOICES_CABINET.value: "Познач оплачені в кабінеті:",
    UIMessage.MEMORY_PROFILE_PLACE_QUESTION.value: "Місце для підтвердження",
    UIMessage.MEMORY_PROFILE_PERSON_QUESTION.value: "Людина для підтвердження",
    UIMessage.MEMORY_PROFILE_DATE_QUESTION.value: "Дата для підтвердження",
    UIMessage.MEMORY_OPTION_KEEP_AS_WRITTEN.value: "Залишити як написано",
    UIMessage.MEMORY_OPTION_NOT_LISTED.value: "Немає в моєму списку",
    UIMessage.MEMORY_PROFILE_NOT_READ.value: "Не зрозумів. Відповідай цифрою або напиши місто, країну чи ім'я.",
    UIMessage.MEMORY_PROFILE_DATE_NOT_READ.value: "Не зрозумів. Відповідай цифрою або напиши РРРР-ММ-ДД (чи РРРР-ММ, РРРР); період — дві дати через тире.",
    UIMessage.MEMORY_PROFILE_DATE_REPLY_HINT.value: "Відповідай цифрою або напиши дату як РРРР-ММ-ДД (чи РРРР-ММ, РРРР); період — дві дати через тире.",
    UIMessage.DRIVE_NOTE_SAVED.value: "📝 Нотатку збережено для {path} (версія {version}):",
    UIMessage.DRIVE_NOTE_UNCHANGED.value: "📝 Нотатка для {path} вже саме така (версія {version}); нічого не змінилося:",
    UIMessage.DRIVE_NOTE_CLEARED.value: "🗑️ Нотатку для {path} видалено. Її історію збережено, тож можна скасувати; скажи «зітри історію», щоб видалити її назавжди.",
    UIMessage.DRIVE_NOTE_NOTHING_TO_CLEAR.value: "Для {path} нотатки не було; нічого не змінилося.",
    UIMessage.DRIVE_NOTE_RESTORED.value: "↩️ Попередню нотатку для {path} повернуто (версія {version}):",
    UIMessage.DRIVE_NOTE_REDONE.value: "↪️ Скасовану зміну для {path} повернуто (версія {version}):",
    UIMessage.DRIVE_NOTE_RESTORED_EMPTY.value: "↩️ Скасовано для {path}: раніше нотатки не було, тож її видалено (версія {version}).",
    UIMessage.DRIVE_NOTE_UNDO_REPEATED.value: "↩️ Для {path} вже скасовано (версія {version}); нічого не змінилося:",
    UIMessage.DRIVE_NOTE_TYPE.value: "тип: {doc_type}",
    UIMessage.DRIVE_NOTE_AREAS.value: "сфери життя: {areas}",
    UIMessage.DRIVE_NOTE_UNDO_HINT.value: "Щоб скасувати, просто скажи.",
    UIMessage.DRIVE_NOTE_STATUS_SOON.value: "🔎 Пошук покаже її за кілька хвилин.",
    UIMessage.DRIVE_NOTE_STATUS_INDEXING_OFF.value: "🔎 Пошук по диску вимкнено, тож пошук покаже її, лише коли ти увімкнеш «Пошук на диску» в Кабінеті.",
    UIMessage.DRIVE_NOTE_STATUS_NOT_INDEXED.value: "🔎 Цього файлу немає в пошуковому індексі (він у папці, яку індекс тримає однією карткою, або ще не побачений), тож пошук нотатку не покаже.",
    UIMessage.DRIVE_NOTE_STATUS_NO_CARD.value: "🔎 Цей файл зараз не має картки в пошуку, тож пошук нотатку поки не покаже.",
    UIMessage.DRIVE_NOTE_STATUS_ARCHIVED.value: "🔎 Файлу вже немає на диску: цю нотатку знайде лише пошук серед видалених файлів.",
    UIMessage.DRIVE_NOTE_STATUS_OTHER_DRIVE.value: "🔎 Її диск не під'єднано, тож пошук не покаже цю нотатку, доки той диск знову не під'єднають.",
    UIMessage.DRIVE_NOTE_ON_DRIVE.value: "диск {name}",
    UIMessage.DRIVE_NOTE_ERASE_REQUEST.value: "🗑️ Щоб назавжди стерти нотатку для {path} разом з усією історією (версій: {versions}), встав команду нижче протягом {minutes} хвилин. Доки ти цього не зробиш, нічого не стерто.",
    UIMessage.DRIVE_NOTE_ERASE_ALL_REQUEST.value: "🗑️ Щоб назавжди стерти всі твої нотатки до файлів (нотаток: {count}) разом з історією, встав команду нижче протягом {minutes} хвилин. Доки ти цього не зробиш, нічого не стерто.",
    UIMessage.DRIVE_NOTE_ERASED.value: "🗑️ Назавжди стерто нотаток разом з історією: {count}.",
    UIMessage.DRIVE_NOTE_ERASE_PARTIAL.value: "🗑️ Назавжди стерто нотаток: {erased}. Зараз не вдалося стерти: {left}; попроси мене стерти її ще раз.",
    UIMessage.DRIVE_NOTE_ERASE_ALL_PARTIAL.value: "🗑️ Назавжди стерто нотаток: {erased}. Зараз не вдалося стерти: {left}; надішли `$drive-notes erase-all` ще раз, щоб стерти їх.",
    UIMessage.CALL_FILES_DRIVE_FOLDER.value: "Голосові дзвінки",
    UIMessage.TUTOR_CALL_FILE_TITLE.value: "Урок-дзвінок з Леліком",
    UIMessage.GEO_LINK_LINE.value: "📍 Відкрий посилання нижче на пристрої, який зараз з тобою, щоб поділитися, де ти. Воно спрацює один раз, протягом {minutes} хвилин.",
    UIMessage.GEO_LINK_LABEL.value: "Поділитися місцезнаходженням",
    UIMessage.GEO_SAVED.value: "📍 Місцезнаходження збережено: {address} ({accuracy}, {time})",
    UIMessage.GEO_SAVED_WITH_LANDMARKS.value: "📍 Місцезнаходження збережено: {address}; поруч: {landmarks} ({accuracy}, {time})",
    UIMessage.GEO_SAVED_NO_ADDRESS.value: "📍 Місцезнаходження збережено, адресу не знайдено ({accuracy}, {time})",
    UIMessage.GEO_NOT_SAVED.value: "⚠️ Місцезнаходження не збережено. Поділися ним ще раз.",
    UIMessage.GEO_UNAVAILABLE.value: "Поділитися місцезнаходженням зараз неможливо.",
    UIMessage.GEO_BOUND_CHANNEL.value: "Місцезнаходження зберігається лише у звичайному каналі; цей канал прив'язаний до агента.",
    UIMessage.AGENT_BIND_REFUSED.value: "Цей агент недоступний у вашому профілі. Канал залишається як був.",
    UIMessage.PROJECT_CHANNEL_BINDING_LOCKED.value: "Цей канал — робочий простір проєкту; його прив'язка змінюється лише командою `$project` (`$project off` знову робить його звичайним чатом).",
    UIMessage.AGENT_BINDING_BINDER_ONLY.value: "Відв'язати або змінити агента цього каналу може лише {name}: саме {name} його прив'язав(ла).",
    UIMessage.AGENT_BINDING_BINDER_ONLY_UNNAMED.value: "Відв'язати або змінити агента цього каналу може лише той, хто його прив'язав.",
    UIMessage.AGENT_BINDING_OWNER_ONLY.value: "Відв'язати або змінити агента цього каналу може лише власник акаунта.",
    UIMessage.PROJECT_FOLD_REQUESTED.value: 'Сесію проєкту {slug} підсумовую: оновлюю стан і журнал, а розмова досі йде в архів проєкту. Тим часом канал працює як зазвичай.',
    UIMessage.PROJECT_FOLD_WARNINGS.value: 'Сесію проєкту {slug} підсумовано, зауважень: {count} (виправлені вади або збережені зміни, зроблені деінде):\n{lines}',
    UIMessage.PROJECT_FOLD_WARN_ITEM_FIELDS.value: 'Запис {item} не розбирається як {shape}; перегляди, що їх будує код, пропускають його, доки його не оновлять.',
    UIMessage.PROJECT_FOLD_WARN_HEADING_REWRITTEN.value: "Рядок {line} старого стану прочитано як заголовок '## {heading}' і переписано.",
    UIMessage.PROJECT_FOLD_WARN_HEADING_REPEATED.value: "Заголовок '## {heading}' повторювався в старому стані; повтор приєднано до першого.",
    UIMessage.PROJECT_FOLD_WARN_ID_DROPPED.value: '{item} починав рядок відтворюваного розділу старого стану і не є записом нового.',
    UIMessage.PROJECT_FOLD_WARN_SECTION_SHRANK.value: "'{heading}' скоротився з {old} до {new} символів після сесії з {turns} реплік; тривкі знання мають жити в записах або реєстрах.",
    UIMessage.PROJECT_FOLD_WARN_ITEM_MOVED.value: "Рядок {line} старого стану стояв під '{heading}'; перенесено до '{home}'.",
    UIMessage.PROJECT_FOLD_WARN_ID_CANONICALISED.value: '{path}: {old} було записано з ведучим нулем; перейменовано на {new}.',
    UIMessage.PROJECT_FOLD_WARN_QUARANTINED_NO_ID.value: '{path}: рядок {line} не починається з id {prefix}; перенесено в журнал як [{tag}], текст збережено.',
    UIMessage.PROJECT_FOLD_WARN_QUARANTINED_ID_TAKEN.value: '{path}: рядок {line} починається з {id}, а його канонічний id зайнятий або неможливий; перенесено в журнал як [{tag}], текст збережено.',
    UIMessage.PROJECT_FOLD_WARN_QUARANTINED_UNPARSED.value: '{path}: рядок {line} не розбирається як {shape}, а рядки лише для дописування не переписують; перенесено в журнал як [{tag}], текст збережено.',
    UIMessage.PROJECT_FOLD_WARN_LINE_UNPARSED_KEPT.value: '{path}: рядок {line} не розбирається як {shape}; залишено як є, і в переглядах проєкту його не видно, доки його не перепишуть.',
    UIMessage.PROJECT_FOLD_WARN_RECORD_RESTORED.value: '{path}: {id} було видалено після попереднього підсумку; відновлено як було.',
    UIMessage.PROJECT_FOLD_WARN_ROW_RESTORED.value: '{path}: рядок {id} було змінено; відновлено, а новий рядок його виправляє.',
    UIMessage.PROJECT_FOLD_WARN_CODE_FIELD_INVALID.value: '{path}: у {id} було недійсне значення ({fields}); скинуто до того, що код записав востаннє (ці поля належать коду).',
    UIMessage.PROJECT_FOLD_WARN_CODE_FIELD_CHANGED.value: '{path}: у {id} змінено поля {fields}; скинуто до того, що код записав востаннє (ці поля належать коду).',
    UIMessage.PROJECT_FOLD_WARN_CONTRADICTION.value: 'Підсумок позначив: {text}',
    UIMessage.PROJECT_FOLD_WARN_SKIP_INPUT_GONE.value: '{file}: версії, яку прочитав підсумок, уже немає, і його зміни до файлу більше не застосовуються; їх не записано.',
    UIMessage.PROJECT_FOLD_WARN_SKIP_DELETED.value: '{file} видалено під час підсумку; не створено заново.',
    UIMessage.PROJECT_FOLD_WARN_SKIP_GONE_CHANGED.value: '{file}: версії, яку прочитав підсумок, уже немає, а файл відтоді змінився; зміни підсумку до нього не записано.',
    UIMessage.PROJECT_FOLD_WARN_SKIP_OUTSIDE_CHECKS.value: '{file}: збережено зовнішню правку; зміни підсумку до файлу не записано (не пройдені перевірки: {checks}).',
    UIMessage.PROJECT_FOLD_WARN_SKIP_OUTSIDE_LOGS.value: '{file}: збережено зовнішню правку; зміни підсумку до файлу не записано (його рядки журналу задовгі).',
    UIMessage.PROJECT_FOLD_BLOCKED_BASELINE.value: 'Сесію проєкту {slug} не можна підсумувати: бракує запису реєстрів з минулого підсумку, тож не видно, що змінилося відтоді. Сесія працює далі й нічого не втрачено; підсумки вимкнено, доки це не виправлено.',
    UIMessage.PROJECT_FOLD_BLOCKED_SIZE.value: 'Сесію проєкту {slug} не можна підсумувати: файл стану разом із реєстрами більші, ніж може зберегти один підсумок. Сесія працює далі й нічого не втрачено; скоротіть найбільші реєстри, і підсумок запрацює знову.',
    UIMessage.PROJECT_FOLD_BLOCKED_WORKSPACE.value: 'Сесію проєкту {slug} не вдалося підсумувати: робочий простір заповнений або один із файлів проєкту перевищив би свій ліміт розміру. Нічого не втрачено; підсумок спробує знову на наступній паузі.',
    UIMessage.PROJECT_FOLD_STUCK.value: 'Проєкт {slug}: останній підсумок не може завершитися, і повторні спроби не допоможуть. Сесія працює далі, нічого з неї не втрачено; доки підсумок не завершиться, файли проєкту можуть бути оновлені лише частково.',
    UIMessage.PROJECT_SLACK_ONLY.value: 'Проєкти живуть у Slack-каналах. Створи для проєкту канал у Slack, запроси мене й надішли команду там.',
    UIMessage.PROJECT_UNAVAILABLE.value: 'Проєкти зараз тут недоступні: робочі файли не налаштовані.',
    UIMessage.PROJECT_CHECK_FAILED.value: 'Я не зміг перевірити цей канал просто зараз. Надішли команду ще раз за хвилину.',
    UIMessage.PROJECT_FAILED.value: 'Щось пішло не так, і команда могла виконатися наполовину. Надішли ту саму команду ще раз: вона доробить те, чого бракує.',
    UIMessage.PROJECT_USAGE.value: 'Як користуватися `$project`:\n- `$project NAME MODE [MODULE ...]` — створити проєкт і зробити цей канал його робочим простором; MODE називає тип проєкту і те, як зараз ведеться його робота, — один із режимів, наведених після кожного типу: {types}\n- `$project NAME` — зробити цей канал робочим простором проєкту, який у тебе вже є\n- `$project mode MODE` — у каналі проєкту задати, як відтепер ведеться його робота; MODE — один із режимів його типу\n- `$project mode S1 MODE` — задати режим підпроєкту (S1 — як його показує `$project`)\n- `$project subprojects` — усі підпроєкти цього проєкту, зокрема закриті\n- `$project add MODULE` — додати модуль; MODULE — один із {modules}\n- `$project` — проєкт цього каналу; `$project list` — усі твої проєкти\n- `$project off` — знову зробити цей канал звичайним чатом\n- `$project save CODE` — зберегти чернетку, яку я тобі надіслав, коли її кнопку не натиснути\n- Будь-яку іншу зміну — інший модуль, модель чи режим, закриття проєкту — попроси в мене словами в каналі проєкту',
    UIMessage.PROJECT_HELP_GUIDE.value: "Усе про проєкти, крок за кроком і з прикладами, — у розділі посібника про проєкти: {url}",
    UIMessage.PROJECT_HELP_GUIDE_FILE.value: "Усе про проєкти, крок за кроком і з прикладами, — у розділі посібника про проєкти: надішли `$guide`, щоб отримати посібник файлом.",
    UIMessage.PROJECT_SLUG_INVALID.value: '`{slug}` не може бути назвою проєкту. Назва — це малі латинські літери, цифри та дефіси, починається з літери або цифри й має не більше 64 символів, наприклад `garden-plan`.',
    UIMessage.PROJECT_DM_REFUSED.value: 'Проєкту потрібен власний канал, а не особисті повідомлення. Створи для нього канал у Slack, запроси мене й надішли команду там.',
    UIMessage.PROJECT_GROUP_DM_REFUSED.value: 'Проєкту потрібен власний канал, а не групова розмова. Створи для нього приватний канал у Slack, запроси мене та потрібних людей і надішли команду там.',
    UIMessage.PROJECT_PUBLIC_REFUSED.value: 'Цей канал публічний: будь-хто в робочому просторі Slack може його знайти й прочитати, а робочий простір проєкту містить файли та розмову твого проєкту. Створи для проєкту приватний канал, запроси мене й надішли команду там.',
    UIMessage.PROJECT_SHARED_REFUSED.value: 'Цей канал спільний з іншою організацією, тож його читають люди поза твоїм робочим простором Slack. Робочий простір проєкту має лишатися всередині твого простору: створи приватний канал, який ні з ким не спільний, запроси мене й надішли команду там.',
    UIMessage.PROJECT_PRIMARY_REFUSED.value: 'Це твій основний чат: сюди приходять твої нагадування, щоденні огляди та сповіщення, тож він не може стати робочим простором проєкту. Створи для проєкту канал або спершу надішли `$primary` у чаті, куди вони мають приходити натомість.',
    UIMessage.PROJECT_NO_PRIMARY_REFUSED.value: 'Спершу обери свій основний чат. Нагадуванням, щоденним оглядам і сповіщенням потрібен чат поза каналом проєкту: канал проєкту читають інші люди, яких ти запросиш, і без основного чату все це потрапляло б туди. Надішли `$primary` у своєму основному чаті (наприклад, у наших особистих повідомленнях), а потім знову надішли цю команду тут.',
    UIMessage.PROJECT_OTHERS_PRIMARY_REFUSED.value: 'Хтось у цьому каналі обрав його своїм основним чатом: сюди приходять його нагадування та сповіщення. Він не може стати робочим простором проєкту. Створи для проєкту новий приватний канал, запроси мене й надішли команду там.',
    UIMessage.PROJECT_STILL_BOUND.value: 'Цей канал і далі робочий простір проєкту `{slug}`: нічого не змінено. Надішли тут `$project off`, щоб знову зробити його звичайним чатом.',
    UIMessage.PROJECT_LEFT_UNBOUND.value: 'Проєкт `{slug}` збережено, але зараз жоден канал не є його робочим простором. Надішли `$project {slug}` у приватному каналі, створеному для нього.',
    UIMessage.PROJECT_AGENT_CHANNEL_REFUSED.value: "Цей канал прив'язаний до агента. Спершу надішли `$agent off`, а потім знову команду `$project`.",
    UIMessage.PROJECT_NOT_OWNER.value: 'Цей канал — робочий простір чужого проєкту: змінити це може лише його власник.',
    UIMessage.PROJECT_CHANNEL_TAKEN.value: 'Цей канал уже робочий простір проєкту `{slug}`, а в каналу лише один проєкт. Створи інший канал для `{other}`.',
    UIMessage.PROJECT_TYPE_REQUIRED.value: 'Проєкту `{slug}` ще немає. Щоб створити його, додай режим — він називає й тип: `$project {slug} MODE`, де MODE — один із режимів, наведених після кожного типу: {types}. `$help` пояснює їх.',
    UIMessage.PROJECT_TYPE_UNKNOWN.value: '`{type}` — не тип проєкту. Використай один із {types}.',
    UIMessage.PROJECT_CREATE_REFUSED.value: 'Проєкт не створено: {reason}',
    UIMessage.PROJECT_FOLDER_TAKEN.value: 'Проєкт не створено: у твоїх робочих файлах уже є тека `projects/{slug}/`, яка не належить проєкту. Обери іншу назву або спершу попроси мене перенести ці файли.',
    UIMessage.PROJECT_CREATED.value: "Проєкт {project} (`{template}`) створено, і відтепер цей канал — його робочий простір. Сказане тут лишається в проєкті й не потрапляє до твоєї пам'яті; файли проєкту я тримаю в `projects/{slug}/` у твоїх робочих файлах.",
    UIMessage.PROJECT_BOUND.value: 'Тепер цей канал — робочий простір проєкту {project} (`{template}`). Розмова продовжується з того місця, де зупинилася.',
    UIMessage.PROJECT_MOVED.value: 'Проєкт {project} (`{template}`) перенесено сюди з <#{old_channel}>, який знову звичайний чат. Розмова продовжується з того місця, де зупинилася.',
    UIMessage.PROJECT_ALREADY_BOUND.value: 'Цей канал уже робочий простір проєкту `{slug}`.',
    UIMessage.PROJECT_MEMBERS.value: 'Окрім тебе й мене, у цьому каналі {count} учасників (люди та застосунки), і кожен із них читає те, що я тут пишу. Повідомлення тих, хто може мною користуватися, я зберігаю як контекст проєкту; відповідаю лише тобі.',
    UIMessage.PROJECT_MEMBERS_NONE.value: 'Зараз у цьому каналі лише ти і я. Кого б ти не запросив пізніше, той читатиме те, що я тут пишу; повідомлення тих, хто може мною користуватися, я зберігаю як контекст проєкту, а відповідаю лише тобі.',
    UIMessage.PROJECT_ARGS_IGNORED.value: 'Проєкт `{slug}` уже існує як `{template}`, тож вказані тобою тип і модулі не застосовано. Додай модуль командою `$project add MODULE`.',
    UIMessage.PROJECT_HISTORY_HANDED_OFF.value: "Попередні повідомлення цього каналу ({count}) пішли до твоєї пам'яті, як із будь-якого чату.",
    UIMessage.PROJECT_HISTORY_HANDOFF_FAILED.value: "Попередні повідомлення цього каналу зараз не вдалося передати до твоєї пам'яті; вони збережені. Надішли тут ту саму команду `$project` ще раз, щоб повторити.",
    UIMessage.PROJECT_NOT_BOUND.value: 'Цей канал не є робочим простором проєкту. `$project list` показує твої проєкти; `$project NAME` робить цей канал робочим простором одного з них. `$project help` пояснює, як працюють проєкти.',
    UIMessage.PROJECT_STATUS.value: 'Цей канал — робочий простір проєкту {project} (`{template}`). Його файли лежать у `projects/{slug}/` у твоїх робочих файлах. Він працює на `{model}`. {mode}',
    UIMessage.PROJECT_SPEND.value: 'Витрачено: {week} за останні 7 днів, {total} з {since} (репліки {turns}, підтримка кешу {keepalive}, підсумки сесії {folds}).',
    UIMessage.PROJECT_SPEND_NONE.value: 'Витрачено: для цього проєкту ще нічого не пораховано.',
    UIMessage.PROJECT_INBOX_WAITING.value: 'У вхідних чекають нові елементи: {count}. Вони з’являться з твоїм наступним повідомленням тут.',
    UIMessage.PROJECT_LIST.value: 'Твої проєкти:\n{projects}\n\nТипи для нового проєкту: {types}. Модулі: {modules}. Створи проєкт у каналі, зробленому для нього: `$project NAME MODE [MODULE ...]`.',
    UIMessage.PROJECT_LIST_ITEM.value: '- {project} (`{template}`) — {channel}',
    UIMessage.PROJECT_LIST_NO_CHANNEL.value: 'без каналу',
    UIMessage.PROJECT_LIST_EMPTY.value: 'поки жодного',
    UIMessage.PROJECT_LIST_PRIMARY_ONLY.value: '`$project list` називає всі твої проєкти та їхні канали, тому відповідає лише в твоєму основному чаті. Надішли її там.',
    UIMessage.PROJECT_LIST_NO_PRIMARY.value: '`$project list` відповідає лише в твоєму основному чаті, а ти його ще не обрав. Надішли `$primary` у своєму основному чаті (наприклад, у наших особистих повідомленнях), а потім там `$project list`.',
    UIMessage.PROJECT_ADD_FOLD_PENDING.value: 'Сесія проєкту `{slug}` саме зараз підсумовується. Надішли ту саму команду ще раз за кілька хвилин, коли це закінчиться.',
    UIMessage.PROJECT_ADD_REFUSED.value: 'Модуль не додано: {reason}',
    UIMessage.PROJECT_ADD_FILE_EXISTS.value: 'Модуль не додано: у проєкті вже є файл `{path}`. Спершу перейменуй або прибери цей файл (можеш попросити мене), а потім знову встав команду з пропозиції (або знову надішли `$project add`).',
    UIMessage.PROJECT_ADD_CHANGED.value: 'Проєкт змінився, поки додавався модуль. Надішли ту саму команду ще раз.',
    UIMessage.PROJECT_MODULE_ADDED.value: 'Модуль `{module}` додано до проєкту `{slug}`; його файли: {files}. Я дотримуюся його правил із твого наступного повідомлення, і наступний підсумок проєкту їх читає.',
    UIMessage.PROJECT_UNBOUND.value: 'Цей канал знову звичайний чат. Проєкт `{slug}` і його файли лишаються; розмова, яка тут велася, зараз підсумовується в них. `$project {slug}` у будь-якому каналі знову його відкриває.',
    UIMessage.PROJECT_UNBOUND_FOLD_NOT_QUEUED.value: 'Цей канал знову звичайний чат. Проєкт `{slug}` і його файли лишаються, як і розмова, що тут велася: її зараз не вдалося підсумувати у файли, нічого не втрачено, і наступний підсумок проєкту її забере. `$project {slug}` у будь-якому каналі знову його відкриває.',
    UIMessage.PROJECT_TALK_INSTEAD.value: "`$project {word}` — не команда: скажи мені в каналі проєкту, що хочеш змінити, і я запропоную це, а ти підтвердиш одним натисканням.",
    UIMessage.PROJECT_NEW_DRAFT_HERE.value: "Пропозиція: новий проєкт {project}, а цей канал стане його робочою кімнатою. Файл вище — його {heading}, як я б його написав. Нічого не створено, доки ти не натиснеш «Створити проєкт тут» або не вставиш команду нижче.",
    UIMessage.PROJECT_NEW_DRAFT_NO_CHANNEL.value: "Пропозиція: новий проєкт {project}, поки без каналу. Файл вище — його {heading}, як я б його написав. Нічого не створено, доки ти не натиснеш «Створити без каналу» або не вставиш команду нижче. Пізніше, у новому приватному каналі для нього, скажи мені, що канал для цього проєкту.",
    UIMessage.PROJECT_NEW_TYPE_LINE.value: "Тип: {type}. Чому: {reason}",
    UIMessage.PROJECT_NEW_MODULES_LINE.value: "Модулі: {modules}. Чому: {reason}",
    UIMessage.PROJECT_NEW_MODULES_NONE.value: "немає",
    UIMessage.PROJECT_NEW_MODEL_LINE.value: "Модель: {model}; вартість {cost}{ratio}. Чому: {reason}",
    UIMessage.PROJECT_COST_LOW.value: "низька",
    UIMessage.PROJECT_COST_MEDIUM.value: "середня",
    UIMessage.PROJECT_COST_HIGH.value: "висока",
    UIMessage.PROJECT_COST_VERY_HIGH.value: "дуже висока",
    UIMessage.PROJECT_COST_UNKNOWN.value: "невідома",
    UIMessage.PROJECT_BIND_DRAFT.value: "Пропозиція: зробити цей канал робочою кімнатою твого проєкту {project}. Чому: {reason} Нічого не зміниться, доки ти не натиснеш «Прив'язати тут» або не вставиш команду нижче.",
    UIMessage.PROJECT_CREATE_HERE_BUTTON.value: "Створити проєкт тут",
    UIMessage.PROJECT_CREATE_NO_CHANNEL_BUTTON.value: "Створити без каналу",
    UIMessage.PROJECT_BIND_HERE_BUTTON.value: "Прив'язати тут",
    UIMessage.PROJECT_CREATED_NO_CHANNEL.value: "Проєкт {project} (`{template}`) створено, поки без каналу; його файли — у `projects/{slug}/` у твоїх робочих файлах. Щоб працювати над ним, створи приватний канал, запроси мене і скажи, що канал для цього проєкту.",
    UIMessage.PROJECT_PROPOSAL_STALE.value: "Не зроблено: ця пропозиція застаріла, її замінила новіша. Скористайся останньою або попроси мене знову.",
    UIMessage.PROJECT_PROPOSAL_EXISTS.value: "Не створено: у тебе вже є проєкт `{slug}`. Попроси мене зробити цей канал його робочою кімнатою або запропонувати іншу назву.",
    UIMessage.PROJECT_PROPOSAL_NO_PROJECT.value: "Не зроблено: проєкту `{slug}` у тебе вже немає.",
    UIMessage.PROJECT_PROPOSAL_CHANGED.value: "Не зроблено, бо після пропозиції щось змінилося: {reason}. Попроси мене про нову.",
    UIMessage.PROJECT_ATTACH_DRAFT.value: "Пропозиція для проєкту `{slug}`: додати модуль `{module}`. Чому: {reason} Нічого не зміниться, доки ти не натиснеш «Додати модуль» або не вставиш команду нижче.",
    UIMessage.PROJECT_DETACH_DRAFT.value: "Пропозиція для проєкту `{slug}`: прибрати модуль `{module}`. Чому: {reason}\nЩо лишається: його файли ({files}), як звичайні файли, які я більше не веду.\nЩо зникає: його розділи стану проєкту ({sections}), під час наступного підсумку.\nЯкщо потім додаси його знову, я заберу його файли назад, якщо вони ще правильно читаються. Нічого не зміниться, доки ти не натиснеш «Прибрати модуль» або не вставиш команду нижче.",
    UIMessage.PROJECT_MODEL_DRAFT.value: "Пропозиція для проєкту `{slug}`: працювати на {model} замість {current}; вартість {cost}{ratio}. Чому: {reason}\nЩо ти міняєш: {trade_off}\nОдноразова ціна: перше повідомлення на новій моделі читає всю розмову проєкту з нуля, нічого не беручи з попередніх повідомлень, тож саме воно коштує більше, ніж зазвичай. Зміна діє з твого наступного повідомлення. Нічого не зміниться, доки ти не натиснеш «Перемкнути» або не вставиш команду нижче.",
    UIMessage.PROJECT_MODEL_FRESH_LINE.value: "«Перемкнути й почати заново» спершу підсумовує розмову досі у файли проєкту, як `$new`, і перемикає, щойно це завершиться, тож нова модель працює з файлів, а не з усієї розмови.",
    UIMessage.PROJECT_UNBIND_DRAFT.value: "Пропозиція: зробити цей канал знову звичайним чатом. Проєкт `{slug}` і його файли лишаються, а розмова, яка тут велася, підсумовується в них зараз або під час наступного підсумку проєкту. Щоб відкрити його знову, надішли `$project {slug}` в іншому каналі або скажи мені там, що канал для нього. Чому: {reason} Нічого не зміниться, доки ти не натиснеш «Відв'язати» або не вставиш команду нижче.",
    UIMessage.PROJECT_ATTACH_BUTTON.value: "Додати модуль",
    UIMessage.PROJECT_DETACH_BUTTON.value: "Прибрати модуль",
    UIMessage.PROJECT_SWITCH_BUTTON.value: "Перемкнути",
    UIMessage.PROJECT_SWITCH_FRESH_BUTTON.value: "Перемкнути й почати заново",
    UIMessage.PROJECT_UNBIND_BUTTON.value: "Відв'язати",
    UIMessage.PROJECT_MODULE_REMOVED.value: "Модуль `{module}` прибрано з проєкту `{slug}`. Його файли лишаються звичайними файлами; його розділи зникнуть зі стану проєкту під час наступного підсумку. Я перестаю дотримуватися його правил із твого наступного повідомлення.",
    UIMessage.PROJECT_MODEL_SWITCHED.value: "Проєкт `{slug}` працює на {model} з твого наступного повідомлення.",
    UIMessage.PROJECT_MODEL_SWITCHED_FRESH.value: "Проєкт `{slug}`: розмова досі зараз підсумовується в його файли; щойно це завершиться, він працюватиме на {model}, і я скажу про це тут.",
    UIMessage.PROJECT_MODEL_FROM_NOW.value: "З цього повідомлення: {model}.",
    UIMessage.PROJECT_MODEL_NOT_SWITCHED.value: "Розмову проєкту `{slug}` не вдалося підсумувати, тому він не перейшов на {model} і досі працює на поточній моделі. Попроси мене ще раз, щоб перемкнути.",
    UIMessage.PROJECT_MODEL_SWITCHED_NOT_FRESH.value: "Проєкт `{slug}` працює на {model} з твого наступного повідомлення. Почати заново не вийшло: розмову зараз не вдалося підсумувати, тож нова модель читає її повністю.",
    UIMessage.PROJECT_RATIO_CLAUSE.value: ", {ratio} від ціни твого основного налаштування",
    UIMessage.PROJECT_PROPOSAL_MODULES_CHANGED.value: "Не зроблено: модулі проєкту `{slug}` змінилися після цієї пропозиції. Попроси мене ще раз, якщо це досі потрібно.",
    UIMessage.PROJECT_PROPOSAL_MODEL_CHANGED.value: "Не зроблено: модель проєкту `{slug}` змінилася після цієї пропозиції. Попроси мене ще раз, якщо це досі потрібно.",
    UIMessage.PROJECT_PROPOSAL_NOT_HERE.value: "Не зроблено: цей канал більше не робоча кімната проєкту `{slug}`.",
    UIMessage.PROJECT_CHANGE_FOLD_PENDING.value: "Сесія проєкту `{slug}` саме зараз підсумовується. Натисни кнопку ще раз за кілька хвилин, коли це закінчиться.",
    UIMessage.PROJECT_ADD_FILE_UNREADABLE.value: "Модуль не додано: у проєкті вже є файл `{path}`, і він не читається як файл цього модуля ({reason}). Спершу виправ або перенеси цей файл (можеш попросити мене), а потім знову встав команду, що прийшла з пропозицією (або знову надішли `$project add`).",
    UIMessage.PROJECT_LIST_ARCHIVED.value: "Закриті проєкти:\n{projects}",
    UIMessage.PROJECT_LIST_ARCHIVED_ITEM.value: "- {project} (`{template}`) — закрито {date} як `{outcome}`",
    UIMessage.PROJECT_CLOSE_DRAFT.value: "Пропозиція: закрити проєкт {project} як `{outcome}`. Чому: {reason}\nЩо лишається: його файли в `projects/{slug}/`, які я й далі можу читати, і його назва, яку не займе жоден новий проєкт.\nЩо зміниться: його канал, якщо він є, знову стане звичайним чатом, а розмова, яка там велася, востаннє підсумується в його файли разом із тим, чим проєкт завершився.\nЩоб потім відкрити його знову, скажи мені в каналі, створеному для нього, що канал для цього проєкту. Нічого не зміниться, доки ти не натиснеш «Закрити проєкт» або не вставиш команду нижче.",
    UIMessage.PROJECT_CLOSE_BUTTON.value: "Закрити проєкт",
    UIMessage.PROJECT_CLOSED.value: "Проєкт {project} закрито як `{outcome}`. Його файли лишаються в `projects/{slug}/`, де я й далі можу їх читати, а його назву не займе жоден новий проєкт. Його канал, якщо він був, знову звичайний чат, а розмова, яка там велася, зараз востаннє підсумовується в його файли. Щоб відкрити його знову, скажи мені в каналі, створеному для нього, що канал для цього проєкту.",
    UIMessage.PROJECT_CLOSED_FOLD_NOT_QUEUED.value: "Проєкт {project} закрито як `{outcome}`. Його файли лишаються в `projects/{slug}/`, де я й далі можу їх читати, а його назву не займе жоден новий проєкт. Його канал, якщо він був, знову звичайний чат. Останню розмову зараз не вдалося підсумувати в його файли; вона й далі зберігається в проєкті. Щоб відкрити його знову, скажи мені в каналі, створеному для нього, що канал для цього проєкту.",
    UIMessage.PROJECT_IS_ARCHIVED.value: "Проєкт `{slug}` закрито. Щоб знову над ним працювати, скажи мені в цьому каналі, що канал для нього, і я запропоную відкрити його тут.",
    UIMessage.PROJECT_PROPOSAL_ARCHIVED.value: "Не зроблено: проєкт `{slug}` закрито.",
    UIMessage.PROJECT_REOPEN_DRAFT.value: "Пропозиція: знову відкрити твій закритий проєкт {project} і зробити цей канал його робочою кімнатою. Чому: {reason} Нічого не зміниться, доки ти не натиснеш «Відкрити тут» або не вставиш команду нижче.",
    UIMessage.PROJECT_REOPEN_BUTTON.value: "Відкрити тут",
    UIMessage.PROJECT_REOPENED.value: "Проєкт {project} знову відкрито; його статус у файлах відповідатиме тому, що ти скажеш тут, починаючи з наступного підсумку.",
    UIMessage.PROJECT_RENAME_DRAFT.value: "Пропозиція: перейменувати проєкт {project}. Його назва стане «{title}»; інші імена, на які він відгукується: {aliases}. Чому: {reason}\nЙого ідентифікатор `{slug}`, файли в `projects/{slug}/` і канал лишаються як є. Нічого не зміниться, доки ти не натиснеш «Перейменувати» або не вставиш команду нижче.",
    UIMessage.PROJECT_RENAME_BUTTON.value: "Перейменувати",
    UIMessage.PROJECT_RENAMED.value: "Проєкт `{slug}` тепер називається «{title}»; інші імена, на які він відгукується: {aliases}. Його файли й канал лишаються як були.",
    UIMessage.PROJECT_MODE_REQUIRED.value: 'Проєкт типу `{type}` створюється з режимом, який визначає, як ведеться його робота: `$project {slug} MODE`, де MODE — один із {modes}.',
    UIMessage.PROJECT_NEW_MODE_LINE.value: 'Режим: {mode}. Чому: {reason}',
    UIMessage.PROJECT_MODE_DRAFT.value: 'Пропозиція: відтепер вести проєкт {project} у режимі `{mode}` замість `{current}`. Чому: {reason}\nРежим визначає, як я веду тут роботу; файли проєкту, його канал і розмова лишаються як є. Нічого не зміниться, доки ти не натиснеш «Задати режим» або не вставиш команду нижче.',
    UIMessage.PROJECT_MODE_BUTTON.value: 'Задати режим',
    UIMessage.PROJECT_MODE_SET.value: 'Проєкт {project} відтепер працює в режимі `{mode}`.',
    UIMessage.PROJECT_MODE_REFUSED.value: 'Режим не задано: {reason}',
    UIMessage.PROJECT_MODE_UNCHANGED.value: 'Проєкт {project} уже працює в режимі `{mode}`.',
    UIMessage.PROJECT_STATUS_NO_MODE.value: 'Режиму ще немає; задай його командою `$project mode MODE`, де MODE — один із {modes}.',
    UIMessage.PROJECT_STATUS_MODE.value: 'Режим: `{mode}`.',
    UIMessage.PROJECT_MODE_DRAFT_FIRST.value: 'Пропозиція: відтепер вести проєкт {project} у режимі `{mode}`; досі режиму в нього не було. Чому: {reason}\nРежим визначає, як я веду тут роботу; файли проєкту, його канал і розмова лишаються як є. Нічого не зміниться, доки ти не натиснеш «Задати режим» або не вставиш команду нижче.',
    UIMessage.PROJECT_SUBPROJECT_MODE_SET.value: 'Підпроєкт {subproject} проєкту {project} відтепер працює в режимі `{mode}`.',
    UIMessage.PROJECT_SUBPROJECT_MODE_UNCHANGED.value: 'Підпроєкт {subproject} проєкту {project} уже працює в режимі `{mode}`.',
    UIMessage.PROJECT_SUBPROJECT_UNKNOWN.value: 'У проєкті {project} немає відкритого підпроєкту {subproject}; `$project` показує відкриті з їхніми ідентифікаторами.',
    UIMessage.PROJECT_SUBPROJECT_RENAMED.value: 'Підпроєкт {subproject} проєкту {project} тепер називається «{title}»; інші імена, на які він відгукується: {aliases}.',
    UIMessage.PROJECT_STATUS_SUBPROJECTS.value: 'Відкриті підпроєкти:\n{parts}',
    UIMessage.PROJECT_SUBPROJECT_LINE.value: '{id} · {title} — {kind} — {purpose}',
    UIMessage.PROJECT_SUBPROJECT_BRIEF_AT_FOLD.value: '   Відкрито після останнього підсумку: файл {id} буде записано під час наступного підсумку проєкту, з його Brief: {brief}',
    UIMessage.PROJECT_SUBPROJECT_MOVE_AT_FOLD.value: '   {line} (зараз у: {source}) — переїде під час наступного підсумку',
    UIMessage.PROJECT_SUBPROJECTS_NONE.value: 'У проєкті {project} немає підпроєктів.',
    UIMessage.PROJECT_SUBPROJECTS_OPEN.value: 'Відкриті підпроєкти проєкту {project}:\n{parts}',
    UIMessage.PROJECT_SUBPROJECTS_NO_OPEN.value: 'У проєкті {project} немає відкритих підпроєктів.',
    UIMessage.PROJECT_SUBPROJECTS_CLOSED.value: 'Закриті підпроєкти:\n{parts}',
    UIMessage.PROJECT_SUBPROJECT_CLOSED_LINE.value: '{id} · {title} — {kind} — закрито {date} як `{outcome}`\nЗроблено: {done}\nЩо з цього вийшло: {result}\nЯк закінчилося: {ending}',
    UIMessage.PROJECT_SUBPROJECT_MODE_DRAFT.value: 'Пропозиція: відтепер вести підпроєкт {subproject} проєкту {project} у режимі `{mode}` замість `{current}`. Чому: {reason}\nРежим визначає, як я веду роботу цієї частини; її файли, режим проєкту й розмова лишаються як є. Нічого не зміниться, доки ти не натиснеш «Задати режим» або не вставиш команду нижче.',
    UIMessage.PROJECT_SUBPROJECT_RENAME_DRAFT.value: 'Пропозиція: перейменувати підпроєкт {subproject} проєкту {project}. Його назва стане «{title}»; інші імена, на які він відгукується: {aliases}. Чому: {reason}\nЙого ідентифікатор, файл стану й тип лишаються як є. Нічого не зміниться, доки ти не натиснеш «Перейменувати» або не вставиш команду нижче.',
    UIMessage.PROJECT_STRUCTURE_DRAFT.value: 'Пропозиція: змінити частини проєкту {project}. Чому: {reason}\nНічого не зміниться, доки ти не натиснеш «{button}» або не вставиш команду нижче.',
    UIMessage.PROJECT_STRUCTURE_OPEN_LINE.value: 'Відкрити {id} · {title} — {kind}{reason}',
    UIMessage.PROJECT_STRUCTURE_PURPOSE_LINE.value: 'Його призначення, один рядок (не більше 150 символів), який я бачитиму для цієї частини: {purpose}',
    UIMessage.PROJECT_STRUCTURE_BRIEF_LINE.value: 'Його Brief: {brief}',
    UIMessage.PROJECT_STRUCTURE_CLOSE_LINE.value: 'Закрити {id} як `{outcome}`\nЗроблено: {done}\nЩо з цього вийшло: {result}\nЯк закінчилося: {ending}',
    UIMessage.PROJECT_STRUCTURE_MOVE_LINE.value: '{line} → {target}',
    UIMessage.PROJECT_STRUCTURE_STAY_LINE.value: '{line} лишається: {reason}',
    UIMessage.PROJECT_STRUCTURE_THE_PROJECT.value: 'проєкт',
    UIMessage.PROJECT_STRUCTURE_SAVED.value: 'Частини проєкту {project} змінено. Тепер відкриті:\n{tree}',
    UIMessage.PROJECT_STRUCTURE_MOVES_AT_FOLD.value: 'Пункти переїдуть на нові місця, коли сесію проєкту наступного разу буде підсумовано в його файли; доти вони лишаються там, де є.',
    UIMessage.PROJECT_STRUCTURE_TREE_EMPTY.value: 'відкритих підпроєктів немає',
    UIMessage.PROJECT_SUBPROJECT_BUTTON.value: 'Відкрити підпроєкт',
    UIMessage.PROJECT_RESTRUCTURE_BUTTON.value: 'Перебудувати',
    UIMessage.PROJECT_CLOSE_SUBPROJECT_BUTTON.value: 'Закрити підпроєкт',
    UIMessage.PROJECT_NEW_ALIASES_LINE.value: "Інші імена: {aliases}",
    UIMessage.PROJECT_DESCRIPTION_LINE.value: "Опис: {description}",
    UIMessage.PROJECT_CLOSED_REMINDERS.value: "Проєкт `{slug}` закрито, а ці його нагадування досі стоять; вони й далі спрацьовуватимуть тут, як є:\n{reminders}\nСкажи, які залишити, перенести чи скасувати.",
    UIMessage.PROJECT_CLOSED_REMINDER_ONCE.value: "- {text}: {when}, один раз",
    UIMessage.PROJECT_CLOSED_REMINDER_REPEATS.value: "- {text}: наступне {when}, повторюється {recurrence}",
    UIMessage.PROJECT_TEXT_DRAFT_TURN.value: 'Чернетка: {part} проєкту {slug}. Увесь новий текст — у файлі вище. Поки нічого не змінилося: текст збережеться, лише коли ти натиснеш «Зберегти» або вставиш команду нижче.',
    UIMessage.PROJECT_TEXT_DRAFT_FOLD.value: 'Підсумок проєкту {slug} пропонує новий текст: {part}. Увесь текст — у файлі вище. Нічого не змінилося: текст збережеться, лише коли ти натиснеш «Зберегти» або вставиш команду нижче.',
    UIMessage.PROJECT_TEXT_REASON_LINE.value: 'Чому: {reason}',
    UIMessage.PROJECT_TEXT_PART_BRIEF.value: 'розділ {heading}',
    UIMessage.PROJECT_TEXT_PART_RULES.value: 'правила (rules.md)',
    UIMessage.PROJECT_DRAFT_SAVE_BUTTON.value: 'Зберегти',
    UIMessage.PROJECT_TEXT_SAVED.value: 'Збережено ({part}, проєкт `{slug}`): новий текст діє з твого наступного повідомлення.',
    UIMessage.PROJECT_DRAFT_NOT_FOUND.value: 'Чернетки з таким кодом немає: її вже збережено, строк минув або код хибний.',
    UIMessage.PROJECT_TEXT_STALE.value: 'Не збережено: після цієї чернетки змінено {part} проєкту `{slug}`. Попроси мене про нову.',
    UIMessage.PROJECT_TEXT_NO_PROJECT.value: 'Не збережено: у проєкту `{slug}` зараз немає каналу. Відкрий його командою `$project {slug}` у його каналі й попроси чернетку знову.',
    UIMessage.PROJECT_DRAFT_REJECTED.value: 'Не збережено: чернетка не пройшла перевірку безпеки.',
    UIMessage.PROJECT_DRAFT_UNAVAILABLE.value: 'Зараз не вдалося зберегти чернетку. Спробуй трохи згодом.',
    UIMessage.PROJECT_DRAFT_DELIVERY_FAILED.value: 'Чернетку не вдалося показати тобі повністю, тож її не можна зберегти. Попроси мене про неї знову.',
    UIMessage.PROJECT_DRAFT_FILE_FALLBACK.value: 'Файл із чернеткою не завантажився, тож її текст нижче.',
    UIMessage.PROJECT_FOLD_WARN_DRAFT_DROPPED.value: 'запропонований текст ({part}) тобі не надіслано: {reason}',
    UIMessage.PROJECT_SETTINGS_UNREADABLE.value: 'Не вдалося прочитати налаштування цього проєкту, тому на ваше повідомлення немає відповіді. Спробуйте ще раз трохи згодом.',
    UIMessage.AGENT_BOUND_TURN_REFUSED.value: "Агент цього каналу більше недоступний у вашому профілі. Надішліть `$agent off`, щоб повернути канал основному асистенту.",
    UIMessage.GEO_DM_ONLY.value: "Місцезнаходження можна надсилати лише в особистих повідомленнях зі мною. Надішліть $geo там.",
    UIMessage.GEO_USE_TELEGRAM_PIN.value: "У Telegram поділися місцезнаходженням через меню 📎: Геопозиція, потім надішли своє поточне місцезнаходження.",
    UIMessage.GEO_TELEGRAM_VENUE.value: "Місце, вибране зі списку, не зберігається як твоє місцезнаходження. Щоб поділитися, де ти, надішли поточне місцезнаходження.",
    UIMessage.GEO_TELEGRAM_LIVE.value: "Трансляція геопозиції не зберігається. Щоб поділитися, де ти, надішли поточне місцезнаходження один раз.",
    UIMessage.GEO_PAGE_LOCATING.value: "Визначаю твоє місцезнаходження…",
    UIMessage.GEO_PAGE_SAVED.value: "Місцезнаходження збережено: {address} (±{accuracy} м)",
    UIMessage.GEO_PAGE_SAVED_NO_ADDRESS.value: "Місцезнаходження збережено; адресу не знайдено (±{accuracy} м).",
    UIMessage.GEO_PAGE_QUESTION_SENT.value: "Питання надіслано; відповідь прийде в чат.",
    UIMessage.GEO_PAGE_QUESTION_NOT_SENT.value: "Місцезнаходження збережено, але питання не надіслано. Постав його ще раз у чаті.",
    UIMessage.GEO_PAGE_DENIED.value: "Доступ до геопозиції вимкнено для цього браузера чи застосунку.",
    UIMessage.GEO_PAGE_DENIED_HOWTO.value: "Щоб увімкнути, відкрий системні налаштування, знайди цей застосунок чи браузер і дозволь доступ до геопозиції. Потім натисни «Спробувати ще раз».",
    UIMessage.GEO_PAGE_UNAVAILABLE.value: "Не вдалося визначити місцезнаходження.",
    UIMessage.GEO_PAGE_RETRY.value: "Спробувати ще раз",
    UIMessage.GEO_PAGE_GONE.value: "Це посилання вже недійсне. Надішли $geo ще раз.",
    UIMessage.GEO_PAGE_NOT_SAVED.value: "Місцезнаходження не збережено. Надішли $geo ще раз.",
    UIMessage.DEVICE_SIGN_IN_NOTICE.value: "Новий вхід: {device}{place}, щойно. Не ти? `$devices off` виходить з усіх пристроїв.",
    UIMessage.DEVICES_UNAVAILABLE.value: "Список пристроїв зараз недоступний.",
    UIMessage.DEVICES_USAGE.value: "`$devices` показує пристрої, з яких виконано вхід у Кабінет; `$devices off` виходить з усіх.",
    UIMessage.DEVICES_LIST_HEADER.value: "Пристрої, з яких виконано вхід у Кабінет ({count}):",
    UIMessage.DEVICES_LIST_EMPTY.value: "Жоден пристрій не ввійшов у Кабінет.",
    UIMessage.DEVICES_LIST_LINE.value: "• {device} · {app}",
    UIMessage.DEVICES_SIGNED_IN.value: "вхід {date}",
    UIMessage.DEVICES_ACTIVE.value: "активність {age}",
    UIMessage.DEVICES_DATE.value: "{day} {month}",
    UIMessage.DEVICES_MONTHS.value: "січ. лют. бер. квіт. трав. черв. лип. серп. вер. жовт. лист. груд.",
    UIMessage.DEVICES_LIST_FOOTER.value: "Завершити сесію можна в Кабінеті: Налаштування → Безпека → Пристрої. `$devices off` виходить з усіх одразу.",
    UIMessage.DEVICES_UNKNOWN.value: "Невідомий пристрій",
    UIMessage.DEVICES_APP_BROWSER.value: "браузер",
    UIMessage.DEVICES_APP_HOME_SCREEN.value: "застосунок на головному екрані",
    UIMessage.DEVICES_APP_LELIK.value: "застосунок Lelik",
    UIMessage.DEVICES_CALLS.value: "{app} (дзвінки)",
    UIMessage.DEVICES_AGE_NOW.value: "щойно",
    UIMessage.DEVICES_AGE_MINUTES.value: "{n} хв тому",
    UIMessage.DEVICES_AGE_HOURS.value: "{n} год тому",
    UIMessage.DEVICES_AGE_YESTERDAY.value: "вчора",
    UIMessage.DEVICES_AGE_DAYS.value: "{n} дн. тому",
    UIMessage.DEVICES_OFF_DONE.value: "Вихід виконано на пристроях: {count}. Наступний вхід у Кабінет потребує нового входу через Google.",
    UIMessage.DEVICES_CHECKLIST.value: "Якщо загублено телефон:\n1. Надішли `$devices off` (виконано).\n2. Видали телефон з облікового запису Apple або Google.\n3. Заверш сесії телефона в Telegram і Slack у цих застосунках.",
    UIMessage.PASSKEY_ADDED_NOTICE.value: "Додано ключ доступу: {label}, {time}. Тепер ним можна увійти в Кабінет. Не ти? Надішли `$devices off`.",
    UIMessage.CAPTURE_KEY_ADDED_NOTICE.value: "Додано ключ запису: {label}, {time}. Він лише надсилає голосові нотатки у твою скриньку; увійти ним не можна. Не ти? Надішли `$devices off`.",
    UIMessage.PASSKEY_REMOVED_NOTICE.value: "Ключ доступу видалено: {label}, {time}. Ним більше не можна увійти в Кабінет.",
    UIMessage.MCP_CONNECTOR_APPROVED_NOTICE.value: "Конектор схвалено: {client}, {time}. Тепер він має доступ до твого alekbot. Не ти? Надішли `$devices off`.",
    UIMessage.CHAT_ACCOUNT_LINKED_NOTICE.value: "Підключено новий акаунт {platform}, {time}. Тепер він може писати твоєму alekbot від твого імені. Не ти? Відключи його в Кабінеті (Налаштування → Підключення) і надішли `$devices off`.",
    UIMessage.PHONE_NUMBER_LINKED_NOTICE.value: "Підключено новий номер телефону, {time}. Дзвінки з нього тепер доходять до твого alekbot від твого імені. Не ти? Відключи його в Кабінеті (Налаштування → Підключення) і надішли `$devices off`.",
    UIMessage.FACTS_PIN_SET_NOTICE.value: "PIN фактів встановлено, {time}. Вкладка фактів тепер запитує його. Не ти? Надішли `$devices off`.",
    UIMessage.FACTS_PIN_REMOVED_NOTICE.value: "PIN фактів видалено, {time}. Вкладка фактів тепер відкривається без PIN. Не ти? Надішли `$devices off`.",
    UIMessage.FACTS_PIN_RESET_REQUESTED_NOTICE.value: "Запит на скидання PIN фактів з {platform_hint}. Скидання набуде чинності {time}. Не ти? Надішли `$pin cancel`.",
    UIMessage.FACTS_PIN_RESET_DONE_NOTICE.value: "PIN фактів скинуто, {time}. Вкладка фактів відкривається без PIN, доки ти не встановиш новий.",
    UIMessage.ACCOUNT_LOCKED_DURESS_NOTICE.value: "Твій обліковий запис заблоковано (код примусу). Розблокувати його може лише адміністратор.",
    UIMessage.ACCOUNT_LOCKED_PIN_ATTEMPTS_NOTICE.value: "Твій обліковий запис заблоковано (п'ять неправильних PIN фактів). Розблокувати його може лише адміністратор.",
    UIMessage.ACCOUNT_LOCKED_OPERATOR_NOTICE.value: "Твій обліковий запис заблокував адміністратор. Розблокувати його може лише адміністратор.",
    UIMessage.FACTS_PIN_CHAT_NO_PIN.value: "PIN фактів для твого облікового запису не встановлено, тож цей код не перевірявся. Встановити PIN можна в налаштуваннях Кабінету.",
    UIMessage.FACTS_PIN_CHAT_REAL_PIN.value: "Це твій PIN фактів. У чаті він нічого не робить, а тепер він є в історії цього чату: зміни його в налаштуваннях Кабінету.",
    UIMessage.FACTS_PIN_CHAT_WRONG.value: "Неправильний код (залишилось {left}).",
    UIMessage.FACTS_PIN_CHAT_LOCKED.value: "Твій обліковий запис заблоковано. Розблокувати його може лише адміністратор.",
    UIMessage.FACTS_PIN_CHAT_UNAVAILABLE.value: "Зараз не вдалося перевірити код. Спробуй пізніше.",
    UIMessage.FACTS_PIN_RESET_CANCELLED.value: "Скидання PIN фактів скасовано. Твій PIN лишається таким, як був.",
    UIMessage.FACTS_PIN_NO_RESET_PENDING.value: "Немає запиту на скидання PIN фактів.",
    UIMessage.FACTS_PIN_USAGE.value: "Надішли `$pin cancel`, щоб скасувати запит на скидання PIN фактів.",
    UIMessage.MEMORY_INBOX_CANDIDATES.value: "Нові записи від твоїх асистентів чекають на перевірку: {count}. Вони в Кабінеті, у розділі «Пам'ять»: до пам'яті не потрапить нічого, що ти не підтвердиш.",
    UIMessage.MEMORY_INBOX_CANDIDATES_FROM.value: "Нові записи від *{source}* чекають на перевірку: {count}. Вони в Кабінеті, у розділі «Пам'ять»: до пам'яті не потрапить нічого, що ти не підтвердиш.",
    UIMessage.OWNER_INBOX_DIGEST_HEADER.value: "Твоя скринька: рішень чекає {count}",
    UIMessage.OWNER_INBOX_REPLY_HINT.value: "Відповідай на це повідомлення: номери — прийняти (\"1 3\"), або \"{cabinet}\" і номери — вирішити пізніше в Кабінеті (\"{cabinet} 2\").",
    UIMessage.OWNER_INBOX_CABINET_WORD.value: "кабінет",
    UIMessage.OWNER_INBOX_ALL_WORD.value: "усе",
    UIMessage.OWNER_INBOX_OPTION_ACCEPT.value: "Прийняти",
    UIMessage.OWNER_INBOX_OPTION_DEFER.value: "У Кабінет",
    UIMessage.OWNER_INBOX_OPTION_RETRY.value: "Ще раз",
    UIMessage.OWNER_INBOX_OUTCOME_ACCEPTED.value: "✓ Прийнято",
    UIMessage.OWNER_INBOX_OUTCOME_DEFERRED.value: "У Кабінеті",
    UIMessage.OWNER_INBOX_OUTCOME_DISCARDED.value: "Відхилено",
    UIMessage.OWNER_INBOX_OUTCOME_EXPIRED.value: "Завершився термін",
    UIMessage.OWNER_INBOX_OUTCOME_REPLACED.value: "Замінено новішою пропозицією",
    UIMessage.OWNER_INBOX_OUTCOME_PROCESSING.value: "Обробляю…",
    UIMessage.OWNER_INBOX_OUTCOME_GONE.value: "Більше недоступно",
    UIMessage.OWNER_INBOX_FAILED_LINE.value: "не вдалося обробити",
    UIMessage.OWNER_INBOX_SUMMARY_LINE.value: "{count} нових — {type}: переглянь у Кабінеті {url}",
    UIMessage.OWNER_INBOX_MORE_LINE.value: "і ще {count} у Кабінеті: {url}",
    UIMessage.OWNER_INBOX_TYPE_VOICE_NOTE.value: "Голосові нотатки",
    UIMessage.OWNER_INBOX_TYPE_MEMORY_SUBMISSION.value: "Від твоїх асистентів",
    UIMessage.OWNER_INBOX_REPLY_APPLIED.value: "Готово: {numbers}.",
    UIMessage.OWNER_INBOX_REPLY_STALE.value: "Уже змінилося, нічого не зроблено для: {numbers}.",
    UIMessage.OWNER_INBOX_REPLY_REFUSED.value: "Не вдалося застосувати до: {numbers}.",
    UIMessage.OWNER_INBOX_REPLY_CUT.value: "Не прийнято: {numbers} показано скороченим, а прийняття виконує весь текст. Вирішуй у Кабінеті (або відповідай \"{cabinet} {numbers}\").",
    UIMessage.OWNER_INBOX_REPLY_FORM.value: "Я розумію номери — прийняти (\"1 3\") або \"{cabinet}\" і номери — вирішити пізніше в Кабінеті (\"{cabinet} 2\"). Нічого не вирішено.",
    UIMessage.OWNER_INBOX_PICKER_PROMPT.value: "Що обробити зараз?",
    UIMessage.OWNER_INBOX_PICKER_OK_LABEL.value: "OK",
    UIMessage.OWNER_INBOX_PICKER_PLAIN_HINT.value: "Відповідь — номери (\"1 3\") або \"{all}\".",
    UIMessage.OWNER_INBOX_PICKER_NOTHING_WAITING.value: "У скриньці нічого не чекає.",
    UIMessage.OWNER_INBOX_PICKER_PROCESSING.value: "Обробляю: {types}…",
    UIMessage.OWNER_INBOX_PICKER_DONE.value: "Готово, дивись нижче.",
    UIMessage.OWNER_INBOX_PICKER_NOTHING_NEW.value: "Нічого нового.",
    UIMessage.OWNER_INBOX_PICKER_PICK_ONE.value: "Обери хоча б один вид.",
    UIMessage.OWNER_INBOX_PICKER_FORM.value: "Я розумію номери видів (\"1 3\") або \"{all}\".",
    UIMessage.OWNER_INBOX_STATUS_LINE.value: "{type}: чекає {pending}, запропоновано {proposed}, у Кабінеті {deferred}, з помилкою {failed}. Наступний запуск: {next}.",
    UIMessage.OWNER_INBOX_STATUS_NO_RUN.value: "запуску за розкладом немає",
    UIMessage.OWNER_INBOX_STATUS_NONE.value: "Жодного виду скриньки не налаштовано.",
    UIMessage.OWNER_INBOX_USAGE.value: "`$inbox` — обрати, що обробити зараз. `$inbox status` — кількість за видами та наступний запуск за розкладом.",
    UIMessage.OWNER_INBOX_UNAVAILABLE.value: "Скринька зараз недоступна.",
    UIMessage.OWNER_INBOX_BOUND_CHANNEL.value: "Скринька працює лише в основному чаті; цей канал прив'язаний до агента або проєкту.",
}
