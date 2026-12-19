# Course map: Spanish (Spain)

## What this file is and how you use it

This is the course of this project's language: what the learner learns in grammar, sounds and phrases, and in which
order, part by part. It was copied into the project from the Spanish course pack, written for adults who live in Spain
and learn the language for everyday life, and whose first language is Ukrainian or Russian: the order of the grammar
items rests on research into the mistakes such learners make. Words, listening, reading and writing have guidance
here, not items.

Where each part of the course stands is in the turn's learning state; learner_record, op course, shows the whole map when
the learner asks to see it. An item's full text (its levels, its check and its source) is on the item's line. The course follows the map: each
part is served in its own order, and the learner's mistakes never add an item or move one. A mistake decides three
things only: whether to correct it now (by the item's "correct from" level against the learner's stage, the level
the turn's learning state gives), whether the item is passed or needs another round (by the item's check), and whether a dated situation's phrases
go ahead of the queue. Where the learner stands in a part is its first item neither passed nor assumed; an item whose
"correct from" level is above the learner's stage never holds the queue; you choose among the first two or three open
items, by what the learner is ready for and what their life needs now.

Code reads only the parts (the `## ` headings that hold items), the item ids and their order, each item's "correct from"
level, so the turn's learning state can show what this stage corrects, and the state lines under an item. You record an item's
state with learner_record (op item_state): passed, another_round, too_early or assumed, with its reason and, when you
know it, the day of its next check; code writes the dated line under the item and keeps the earlier ones, so the item's
history shows every round it took. The learner's targets, at most three, are items of this map, kept in targets.md with
learner_record (kind target). The phrase stages are also the topics of topics.md, one queue of blocks in this map's
order, the first stage first.

Marks used below: ✓ confirmed by the sources, ◐ partly confirmed, ◆ a specialist's judgement; "map judgement" is an
order or level the sources do not give, to be checked against the source linked; "unchecked" is a phrase, a term or a
translation a person must check before the learner relies on it in a real situation, and it stays marked so on the
phrase sheet. Nothing here is copied from a closed list: the Cervantes curriculum (PCIC) is "all rights reserved", so
this map names items in its own words and links the lists.

## Stages and what is corrected

The learner's stage is the project's mode. An item is corrected only when its "correct from" level is at or below the
level the learner's stage corrects, and the stage's level is in the turn's learning state.

A mistake on an item whose "correct from" is above the stage is not corrected and not pointed out: the right form comes
back in your answer, or the learner's sentence is repeated correctly, without comment. It is still evidence: write it
into the journal with the item's id, so it is there when the stage reaches the item.

Channels: the chat writes; a live call with the voice tutor speaks and hears. A voice message in the chat never judges
grammar or pronunciation: chat transcription corrects endings on its own.

## Grammar

The skeleton is the Cervantes curriculum's grammar inventories by level
([A1-A2](https://cvc.cervantes.es/ensenanza/biblioteca_Ele/plan_curricular/niveles/02_gramatica_inventario_a1-a2.htm),
[B1-B2](https://cvc.cervantes.es/ensenanza/biblioteca_Ele/plan_curricular/niveles/02_gramatica_inventario_b1-b2.htm);
the B1/B2 border is partly inferred). Over it lie tiers of the mistakes typical of Ukrainian- and Russian-speaking
learners, with the level a form appears at and the level it is corrected from. Within a level: tier 1 items first, then
tier 2; tier 3 never before its level. Articles, "to be", ser/estar, the two past tenses and prepositions come first.
The order within a tier is a map judgement. The "correct from" levels are a judgement keyed to the Cervantes curriculum
and to VanPatten (the tiers as a whole: medium firmness).

Two readiness checks (✓): the ser/estar ladder (no "to be" at all, then ser everywhere, then estar + -ndo, then estar
for place, then estar with adjectives of state; learners do not climb it in two years of university study alone); and
the subjunctive only once subordinate clauses are in place.

How a form is taught and judged. The first meeting is in the chat: from a task (10-15 minutes), an explanation of at
most five sentences (it may be in the learner's language), then 6-10 items whose meaning shows only through the form,
then 8-12 meaningful practice items; a learner who does not use the chat may meet it with the voice tutor. It is
practised in the chat (written) and in calls (aloud), with two more short sessions about three to four days apart. It
is judged only in a call: two to four weeks later, an unannounced task where the form is required in at least four
places; each place is there / missing / wrong form / unclear (unclear never counts as there); with too few places, a
repetition of 8-10 sentences fills in, and never decides alone. Until speech recognition of this language has been
probed in a call, a grammar state is advisory: write "before the probe" in its reason.

- Appeared: at least four judged places, on at least two different words, produced: two minimal pairs or a passed slot
  swap ("now about your brother / about tomorrow"), targeted, not scattered; a high rate is not needed. Stable: about 5
  of 6 in unprepared speech on two checks at least four weeks apart.
- The state: appeared is passed, next check in 4-6 weeks; stable goes into the reason, next check in 6-8 weeks; right in
  writing and wrong in speech is another_round; not appeared after two rounds: check the earlier rungs of its ladder
  (missing: too_early, and teach them; there: another_round with another kind of practice). Code counts the rounds from
  the item's history, so that a stuck item does not wait for someone to notice it: when two rounds of a form, or four of
  a sound, end another_round in a row, code brings the item back to you as a fact. A state written within two weeks of
  a round belongs to that round, not to a new one; an item with fewer rounds is not brought back.
- "check" below is a sample task that gives at least four required places, and its slot swap.

### A1 (stages learning-words and learning-sentences)

Order within A1 (map judgement, by "tier 1 first" and the ser/estar ladder); G08 from the moment the first subordinate
clauses appear. A form the learner's situation needs comes at any moment: the stage guides and never forbids.

- G01 · the copula "to be" does not drop out in the present (the learner's first language has none there) · appears A1 · correct from A1 · check: tell about yourself and your family, who works as what, who is where now; swap: now about a neighbour · source: tier 1 (Torrellas 2025; VanPatten stage 1)
- G09a · present tense of regular verbs in -ar, -er, -ir (the person is heard in the ending) · appears A1 · correct from A1 · check: what you do every day, at least four verbs; swap: what does your neighbour do, what do we do · source: Cervantes A1 skeleton outside the research tiers; name and levels are a map judgement, to be checked against the PCIC A1 list
- G02 · the article in frequent frames ("tengo un…", "voy al…"), indefinite versus definite · appears A1 · correct from A1, in frequent frames · check: what you have at home, where you go during the week, at least four frames on at least two nouns; swap: and your sister? · source: tier 1 (ASELE XIII ✓); the mistake lasts up to C1
- G09b · frequent irregular verbs in the present (tener, ir, hacer, poder, querer…) · appears A1 · correct from A1 · check: what you have, where you go, what you can do; at least four places · source: Cervantes A1 skeleton; map judgement, to be checked against PCIC
- G09c · questions with a question word (qué, dónde, cuándo, cuánto…) · appears A1 · correct from A1 · check: role play, the learner asks at a counter at least four times · source: Cervantes A1 skeleton; map judgement, to be checked against PCIC
- G09d · negation with "no" before the verb · appears A1 · correct from A1 · check: what you do not have, what you do not do; at least four places · source: Cervantes A1 skeleton; map judgement, to be checked against PCIC
- G03 · usted with a third-person verb (the polite "you" carried over) · appears A1 · correct from A1 in set phrases, A2 everywhere · check: role play at an office counter, at least four questions to the clerk; swap: now to a doctor · source: tier 2 (Torrellas)
- G04 · estar + -ndo (not ser with -ndo), rung 3 of the ladder · appears A1 · correct from A2 · check: what the people around you are doing now; swap: and what is the neighbour doing? · source: tier 1 (VanPatten stages 2-4; ◆)
- G05 · estar for location (not "es aquí"), rung 4 of the ladder · appears A1 · correct from A2 · check: where things are in your neighbourhood, at least four places · source: tier 1 (VanPatten)
- G06 · the gender of nouns whose ending misleads or whose gender differs in the first language (el problema, la llave) · appears A1 · correct from A2 · check: a task with at least four such words from the learner's words.md; el/la pairs · source: tier 2 (ASELE XIII; Gómez Carrero & Ogneva 2024)
- G09e · adjective agreement with the noun in gender and number · appears A1 · correct from A2 · check: describe your flat, things, people; at least four pairs · source: Cervantes A1 skeleton; the correction level follows G06 by analogy, map judgement
- G09f · the near future ir a + infinitive · appears A1 · correct from A2 · check: what you will do tomorrow, at the weekend; at least four places · source: Cervantes A1 skeleton; map judgement, to be checked against PCIC
- G07 · estar with adjectives of state ("estoy cansado", not "soy"), rung 5 of the ladder · appears A1 · correct from B1; at A2 only the right form in your answer · check: how are you today, how was your week; swap: and the children? · source: tier 1 (VanPatten 2010, stage 5 ✓)
- G08 · A1-A2 linking words: porque, cuando, si + present, para + infinitive · appears A1-A2 · never corrected: the appearance of the clause counts even with a mistake · check: why do you…, when do you…, what will you do if… · source: linking items and the five signs of connected speech, sign 1 ("credit the clause; do not wait for accuracy")

### A2 (stages learning-sentences and learning-grammar)

Order within A2 (map judgement): G10, G11, G12, G14, G15, G16; G13 all along, with each new verb; G17 and G19 are
markers, counted when they appear; G18 is introduced at A2 and corrected from B1.

- G10 · the two past tenses (indefinido and imperfecto) with an explicit time word ("ayer", "la semana pasada") · appears A2 · correct from A2, once both forms are taught · check: what you did yesterday, on Saturday, and what you usually did before; at least four places of each form; swap: and your brother? · source: tier 1 (PCIC A1-A2; Doroshenko 2025: with "ayer", 16 of 18 chose right)
- G11 · perfecto versus indefinido; "haber" does not drop out · appears A2 · correct from A2 · check: what you did today, this week, against yesterday; at least four "he/ha + participle" · source: tier 2 (Mañas; Doroshenko)
- G12 · the personal "a" before a person as object ("quiero a mi madre") · appears A2 · correct from A2 · check: whom you see, wait for, call during the week; at least four places · source: tier 1 (Hernandez Gonzalez & Kibisova 2017; ◆)
- G14 · su/sus agrees with the thing, not with the owner · appears A2 · correct from A2 · check: whose is this, the neighbour's things, the children's papers; at least four places · source: tier 2 (ASELE XIII)
- G15 · a negative word before the verb without an extra "no" ("Nadie no…" is a mistake) · appears A2 · correct from A2 · check: what you never do, who did not come; at least four places · source: tier 2 (Torrellas)
- G16 · a pronoun pointing back to what was named: lo/la/le ("lo compré") · appears A1-A2 · correct from A2 (not given by the sources; map judgement) · check: what you did with the purchase, with the letter; at least four places · source: linking items A1-A2 and the five signs, sign 3
- G13 · a verb with its required preposition ("enamorarse de") · appears A2 · correct from: each verb as it is introduced · not a form cycle: the preposition is part of the word in words.md and is checked as the word is · source: tier 1 (Hernandez Gonzalez & Kibisova; the count of 631 mistakes in 90 B1 tests is unchecked)
- G17 · the linking words "por eso / entonces" · appears A1-A2 · never corrected: the appearance counts · check: a story of what happened and what came of it · source: linking items A1-A2
- G19 · a clause with "que" ("la profesora que tengo") · appears: the sources give no level (a gap) · never corrected: the appearance counts · check: describe people and things that… · source: the five signs, sign 2
- G18 · the article where Spanish puts it and the first language a possessive, and the reverse ("me duele la cabeza") · appears A2 · correct from B1 · check: what hurts, what you lost; at least four places · source: tier 1 (ASELE XIII; ◆)

### B1 (stages learning-grammar and learning-independent)

- G20 · imperfecto instead of indefinido for a bounded stretch without a time word ("trabajaba tres años") · appears B1 · correct from B1; lasts to B2 and beyond · check: how many years you lived and worked where; at least four places · source: tier 1 (Mañas Navarrete ✓: 86 of 143 past-tense mistakes; Mañas et al. 2021)
- G21 · cuando + subjunctive about the future (not "cuando llegará") · appears A2 · correct from B1, once cuando + subjunctive is taught · check: what you will do when…, at least four times · source: tier 2 (Torrellas; PCIC)
- G22 · antes de que / para que + subjunctive · appears B1 · correct from: the PCIC level · check: why you do it, what has to be done before… · source: linking items B1
- G23 · double pronouns "se lo" and pronoun doubling · appears A2 · correct from B1 ◆ (no data either way) · check: to whom you gave the papers, whether you gave them to him · source: tier 3
- G24 · linking words beyond "y / pero / porque" ("además", "sin embargo") · appears: not given · never corrected: the appearance counts · check: an opinion, for and against · source: the five signs, sign 4

### B1-B2 (stage learning-independent): tier 3, never forced earlier

- G25 · the subjunctive in subordinate clauses (aunque, como si, para que) · appears B1 · correct from B1-B2, by each form's PCIC level; only once subordinate clauses are in place · check: what you will do although…; speaks as if… · source: tier 3 (Torrellas)
- G26 · pluscuamperfecto and the shift of tenses in reported speech · appears B1 · correct from B1-B2 · check: retell what you were told at an office · source: tier 3 (Doroshenko: 5 of 18; Mañas)
- G27 · relative clauses with the subjunctive; aunque + subjunctive · appears B2 · correct from: the PCIC level · check: I am looking for a flat that… · source: linking items B2

### Markers for a change of stage

- learning-sentences to learning-grammar: G04-G05 passed on the ser/estar ladder, and past endings appear (G10); a map
  judgement joining the ladder to the stages.
- learning-grammar to learning-independent: the five signs of connected speech (✓ as a list, with no threshold):
  clauses with porque / cuando / si (G08); "que" (G19); a pronoun pointing back (G16); linking words beyond three (G24);
  the subjunctive in subordinate clauses (G25). How many signs a change needs is not given (a gap): until it is, low
  confidence.
- Level descriptions: the Spanish edition of the CEFR Companion Volume; at A2 a learner links groups of words with
  simple connectors, at B1 with a noticeable influence of the first language. Not copied word for word.

Where the first language helps (less weight): "me gusta" constructions (claimed for Ukrainian without data), the
subjunctive after verbs of wishing and ordering, the link between verb aspect and the past at A2, grammatical gender.
No data on object pronouns, extra subject pronouns or word order.

## Sounds

Everything about the learner's own speech needs a tutor who hears the sound: the voice tutor in a call does; the chat
does not (the bot neither sends nor hears audio there). So the learner's pronunciation is worked on only in calls; in
the chat, hearing work goes by links and by "which word did you hear?". No ranking of what blocks understanding exists
for a Ukrainian or Russian accent in Spanish: the vowels rest on three sources, stress on one study of four speakers,
everything below them is judgement.

The check of a sound: the entry check is reading aloud the first items (full final vowels, stress in cognates such as
policía, kilómetro, autobús); a sound is passed when complaints from real life stopped and the voice tutor recognises
the words in unprepared speech on two contacts. Order: S01, S02a, S02b, S02c, S02d (stress: weak evidence); a clean
reading aloud goes straight on to S03. H01 and H02 are for recognising, from A1, and never corrected in the learner's
own speech. S03-S08 are the second priority: from A2, or earlier when a call showed a real misunderstanding (a real
misunderstanding caused by r moves S03 to the first priority for that learner).

- S01 · full unstressed vowels, above all the final -o, -a, -e (they carry person, gender and tense: hablo/habla, bueno/buena) · correct from A1 · call · check: reading aloud and unprepared speech, endings heard on two contacts · source: ✓ (ASELE XIII; Carabela 52; Dmítrieva 2017); Ukrainian speakers reduce less: check first, then train (Bratel & Popova 2025)
- S02a · stress in cognates stressed otherwise than in the first language: policía, kilómetro, autobús, fútbol, yogur, ecología, alergia · correct from A1 · call, plus links to the pronunciation in the chat · check: reading the list aloud, and these words in speech · source: Dmítrieva; widening to "teléfono" and the like ◆
- S02b · the written accent read as the mark of stress · correct from A1 · call · check: reading aloud · source: Dmítrieva
- S02c · two vowels in separate syllables versus one (día, policía, país) · correct from A1 · call · check: reading aloud and speech · source: Dmítrieva
- S02d · verb pairs where stress decides everything (hablo/habló, esté/este) · correct from A1 · call · check: minimal pairs in speech · source: Dmítrieva, ◆
- H01 · weak or dropped d between vowels (cansado heard as "cansao", todo, nada); softened b, d, g · recognise from A1 · chat (YouGlish links filtered to Spain, one word each) and call · check: "which word did you hear?" on 5-10 words; the listening diagnosis · source: priority ◆ (a hard d does not change the word; the cost is not recognising it)
- H02 · connected speech and the features of a region · recognise from A1 · chat (links) and call · check: the listening diagnosis (function words, word boundaries) · source: regional notes below
- S03 · single and rolled r (pero/perro, caro/carro); Ukrainian speakers roll every r, Russian speakers make one in-between sound · from A2 · call · source: Carabela 52 ("many problems"); Dmítrieva (widespread, not serious)
- S04 · question intonation (no first rise, or a fall at the end) · from A2 · call · source: Garmatina 2022 (not tested on listeners)
- S05 · statement intonation that sounds harsh · from A2 · call · source: ◆
- S06 · softened b, d, g in the learner's own speech · from A2 · call
- S07 · silent h read as j (a mistake from spelling) · from A2 · call · source: Murashkina 2018
- S08 · weak diphthongs · from A2 · call · source: Bratel

Never corrected (accent or a norm): seseo (z and soft c as s, the norm of Andalusia and the Canaries: never corrected in
the learner's speech); a labiodental v; a final d as t; a strongly guttural j; softened consonants before e/i; ñ as n +
y; the Ukrainian breathy h.

Regional notes, for listening only: in Andalusia and the Canaries a weakened s, seseo, a dropped d and the Canarian
breathy h are trained for recognition; Spain also has co-official regional languages, which a
learner may meet on signs and in public services; this map teaches Castilian Spanish. Listening sources: YouGlish (filtered to Spain; a link
per word), the UPF intonation atlas from B1, Easy Spanish street interviews for connected speech, the PRESEEA corpus
from C1. No "many voices" trainer exists for Spanish.

## Words

No items: you choose the words, with these shares as a guide, never counted by code.

| Stage | the nearest affairs | frequent core | from life |
|---|---|---|---|
| learning-words | 50 % | 40 % | 10 % |
| learning-sentences, learning-grammar | 30 % | 40 % | 30 % |
| learning-independent | 30 % | 40 % | 30 % |
| learning-independent with spoken interaction at B2 or above (your judgement: no level is set) | 30 % | 10 % | 60 % |

How many new words a day follows from the minutes a day the learner gives to words: 10 minutes, about 3; 20, 4-5; 40,
7-10; 60 or more, as 40; under 10 minutes sets no norm. Order: a word of a dated affair, then frequent and useful, then
easy to remember. Each word is "say" or "recognise"; a "say" word is asked from its meaning to the word from the
first time.

Frequent words of the learner's level are yours to choose: colloquial, of Spain (not Latin American), first those the
themes below and the nearest affairs need. No free list of spoken Spanish lemmas for Spain exists; these stay links for
a check when a choice is in doubt, and no copy of them is in the project:
- film dialogue of ACTIV-ES, the Spain column ([GitHub](https://github.com/francojc/activ-es); GPL-2.0; trust roughly
  the first 1,500-2,000 word forms, ◆);
- the CORPES XXI frequency data ([RAE](https://www.rae.es/banco-de-datos/corpes-xxi); columns and licence unknown);
- ELELex word levels ([download](https://cental.uclouvain.be/cefrlex/elelex/download/); CC BY-NC-SA 4.0).

Themes: the "Nociones específicas" of the Cervantes curriculum, 20 sections
([A1-A2](https://cvc.cervantes.es/ensenanza/biblioteca_Ele/plan_curricular/niveles/09_nociones_especificas_inventario_a1-a2.htm);
✓; a link only, never copied). For a life in Spain: housing (Vivienda), services (Servicios), health (Salud e higiene),
work (Trabajo), shopping (Compras). Words within a level are not ranked: the more frequent first.

Official words a frequency list misses (mostly to recognise, not to say): padrón, volante (de empadronamiento), cita
previa, fianza, tarjeta sanitaria, TIE, resguardo, toma de huellas, tasa 790 012, hoja de empadronamiento, centro de
salud, médico de familia, cuenta de pago básica, inscripción como demandante, DARDE, renovar la demanda, nómina, número
de afiliación, Cl@ve, videollamada, carta de invitación, comunidad de vecinos, gastos de comunidad. The immigration
office terms (cita previa de extranjería, toma de huellas, resguardo, TIE, tasa 790 012) are unchecked. These are words
only: what a document requires, what it costs and its deadlines are not here; they change and differ by region, so
they are looked up fresh when the learner's situation comes.

## Phrases

There is no checked, ranked list of phrases for newcomers to Spain; the order of the areas is a specialist's judgement
(weak), the official terms come from first-hand sources. The four stages are one queue: they are the topics of
topics.md, their blocks in this order, the first stage first; there is no other queue of phrases. A lesson is three new
phrases of one block. A topic the learner already started keeps its place among the stages, or goes ahead of the queue
as a real situation only when it has a date: an event within about two weeks, or one the learner marked. An unchecked
phrase is marked so on the lesson's sheet too, so the learner knows to check it before a real visit.

Stage 1, repairing a conversation (from the first session, ◆: understanding others is the bottleneck). Checklist for
completeness, not a source of phrases: the "Social interaction" and "Coping with conversations" sections of the Council
of Europe's list of everyday expressions (Tool 33,
[Spanish edition](https://rm.coe.int/herramienta-33-lista-de-expresiones-para-la-comunicacion-cotidiana/1680a966ab);
not yet read, licence not found).

- F01 · ¿Puede repetirlo más despacio? · unchecked · source: standard among teachers (◆)
- F02 · ¿Me lo puede escribir? · unchecked · source: standard among teachers (◆)
- F03 · ¿Cómo se escribe? · unchecked · source: standard among teachers (◆)
- F04 · No he entendido la última parte · unchecked · source: standard among teachers (◆)

Stage 2, getting by, in the order the Cervantes manual "Español como nueva lengua" (2005, ✓) starts with; its phrases
where it has them, otherwise teachers' standard phrases (◆), unchecked.

- F10 · introducing yourself, spelling your name and your foreigner number · unchecked · source: the 2005 manual
- F11 · the shop and the supermarket · unchecked · source: the 2005 manual
- F12 · transport · unchecked · source: the 2005 manual
- F13 · the pharmacy, the emergency department (urgencias) and 112: "Me duele…", "Estoy mareado/a", "Necesito una ambulancia" · the phrases unchecked; "las urgencias, el 112" in the manual ✓ · source: the 2005 manual (an emergency does not wait for a health card)

After these, the manual's other areas in its order: getting to know the town, looking for housing, looking for work,
starting work, dealing with paperwork (nine areas of about three hours each; the manual gives functions and kinds of
phrases, not a ranked list, and was written before online appointments, Cl@ve and today's TIE).

Stage 3, the paperwork chain, in the order the documents depend on each other. Words and the order of the steps only:
what a document requires, its deadlines, its fees and who issues it are not in this map; they are looked up fresh when
the learner has the situation of that step. Where the learner enters the chain: at the first
step they still have to take themselves; steps already done are skipped, and a step whose deadline falls this month
goes ahead (◆). The start questions decide
this, not mistakes. Learner's phrases (◆, standard among teachers, unchecked): "Quería pedir cita para…", "¿Qué
documentos tengo que traer?", "Vengo a empadronarme", "Quiero abrir una cuenta de pago básica".

- F20 · papers and identity: cita previa de extranjería, toma de huellas, resguardo, TIE, tasa 790 012 · unchecked (search snippets only)
- F21 · housing: contrato de alquiler, fianza · words from a first-hand source
- F22 · registering at the town hall: empadronarse, hoja de empadronamiento, volante de empadronamiento, factura · words from a first-hand source
- F23 · health: tarjeta sanitaria, centro de salud, cita previa con el médico de familia · words from a first-hand source
- F24 · the bank: cuenta de pago básica · words from a first-hand source
- F25 · work and the employment service: inscripción como demandante, DARDE, renovar la demanda, nómina, número de afiliación · words from a first-hand source
- F26 · the children's school · no official wording found (a gap)
- F27 · Cl@ve: videollamada, carta de invitación · words from a first-hand source

Stage 4, neighbours and the community: comunidad de vecinos, gastos de comunidad. The sources give no phrases (a gap).

Translations: checked equivalents in the learner's own language are scarce and cover few areas. Every translation
is unchecked until a person checked it. Resources are offered in the language the learner chose for explanations,
never in another language without asking.

## Listening, reading and writing

No items: a ladder of materials, and the routine around it.

| Level | Material | Caveat |
|---|---|---|
| A0-A1 | the sitcom Extr@ (Spanish subtitles, A1-A2; check it is still available); Easy Spanish "Super Easy"; an emergency Spanish audio course (25 chapters of about 5 minutes); Dreaming Spanish Superbeginner, teachers from Spain (subtitles not confirmed) | little free Spanish material with a text |
| A2 | Planeta Fácil (easy-language news with a podcast; ✓; about A2-B1); graded readers with audio (paid) | audio transcripts not checked |
| B1 | Easy Spanish (street interviews in Spain; transcripts paid); Hoy Hablamos (transcripts premium); Español con Juan | the hosts' accents not checked |
| B2-C1 | RTVE Play with Spanish subtitles: series to read along when the subtitles are word for word (check); news subtitles are partial, the gist only | not re-checked |

Listening work: a diagnosis every four to six weeks (a clip of 2-4 minutes, 10-12 stops, the last 4-5 words),
transcribing stretches, a cycle of strategies; every day a series or a theme with subtitles in Spanish, as background,
outside the time budget. The bot sends links only. Listening and reading outside the project (a series, a podcast, a
book) come into the project as one journal row the learner confirms ("yesterday 30 minutes of a series with Spanish
subtitles, right?"): the bot cannot see them.

Reading: the same ladder (Planeta Fácil from A2, graded readers, RTVE subtitles from B2); everyday texts of the
learner's dated affairs. Writing: the forms and letters of the paperwork chain as tasks, a trial copy filled in with the
learner's own details and checked by the bot; correction by the level of the writing (at most three kinds of mistake,
the full corrected text from A2), filtered by "correct from". No reading-and-writing programme of its own (a gap).

## Where the learner starts

After the start assessment, you name a starting point in each part (grammar, sounds, words, the phrase stage, the rung
of the listening ladder), with its reason, as a judgement the learner confirms. The items before the point get the state
assumed, until a check shows otherwise. The assessment gives a starting point only: it sets no level of grammatical
accuracy from a transcript.

## Known gaps

1. The Cervantes skeleton items G09a-f and the order within each level are not from the research; check them against
   the PCIC lists.
2. Every "correct from" level is a judgement; G16 and G19 have none from the sources, G09a-f a map judgement.
3. How many signs of connected speech a change to learning-independent needs is not set.
4. Frequent words are chosen by you; when a choice is in doubt, check it against the links under Words.
5. Phrases: stage 4 is empty, the school step has no wording, every phrase and translation is unchecked.
6. Sounds below the vowels rest on weak evidence; no data on how understandable a Ukrainian or Russian accent is in
   Spanish.
7. Reading and writing: a ladder of materials only.
8. Speech recognition of learners' Spanish is not probed yet: until it is, grammar states are advisory.
