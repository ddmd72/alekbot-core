"""The tutor's choice of a course on the call page (NATIVE_CALL_APP_RFC §5.8): one button, a choice
screen with a card per open course when there are two or more, where the first tap arms a card and the second one starts
its call, and the course's name during the call. The page's own block and button handler run under node (skipped without node)."""
import json

from tests.unit.web.call_page_harness import FAKE_DOM, HTML, block, needs_node, run_node

_TWO = [{"project": "palabras", "name": "Spanish", "language": "es", "level": "A2", "last": True},
        {"project": "toy", "name": "Toylang", "language": None, "level": None, "last": False}]


def _run(body: str, *, courses, mode="tutor", status=200):
    script = "\n".join([
        f"const window = {{ VOICE_MODE: {json.dumps(mode)} }};", FAKE_DOM,
        "const t = (key) => ({'mode.tutor': 'Tutor', 'course.level': 'Level {level}'})[key] || key;",
        f"let reply = {{ status: {status}, courses: {json.dumps(courses)} }}; const asked = [];",
        """async function authFetch(url) { asked.push(url); if (reply === "offline") throw new Error("offline");
             return { ok: reply.status === 200, status: reply.status, json: async () => ({ courses: reply.courses }) }; }""",
        "const label = document.createElement('div'); label.id = 'mode-label'; document.body.append(label);",
        "const btn = document.createElement('button'); document.body.append(btn);",
        "let inCall = false; const started = [];",
        "function hangupCall() { inCall = false; }",
        "function startCall() { inCall = true; const c = takeCourse(); started.push(c ? c.project : null); }",
        block("      function renderModeLabel() {", "\n      }\n"),
        block("      /* ── Tutor courses", "      function applyTranslations() {").removesuffix("      function applyTranslations() {"),
        block('      btn.addEventListener("click", () => {\n        if (inCall)', "\n      });\n"),
        "const cards = () => document.querySelectorAll('.course-card');",
        "const shown = () => !!courses.view && !courses.view.hidden;",
        "(async () => { renderModeLabel(); await loadCourses();", body, "})().then((o) => console.log(JSON.stringify(o)));"])
    return run_node(script)


@needs_node
def test_two_courses_open_the_choice_screen_and_only_the_second_tap_on_a_card_starts_its_call():
    out = _run("const before = label.textContent;" + _CLOCK + """
      const open = shown(), none = started.length, texts = cards().map((c) => c.children.map((x) => x.textContent));
      cards()[1].click(); const first = [started.length, shown(), label.textContent];
      after(400); cards()[1].click();
      return { before, open, none, texts, first, started, after: shown(), label: label.textContent };""", courses=_TWO)
    assert out == {"before": "Tutor", "open": True, "none": 0, "texts": [["ES", "SpanishLevel A2"], ["T", "Toylang"]],
                   "first": [0, True, "Tutor"], "started": ["toy"], "after": False, "label": "Toylang"}


@needs_node
def test_back_closes_the_choice_screen_and_starts_nothing():
    out = _run("""btn.click(); document.querySelector(".course-back").click();
      return { open: shown(), started, label: label.textContent };""", courses=_TWO)
    assert out == {"open": False, "started": [], "label": "Tutor"}


@needs_node
def test_one_course_starts_at_once_names_none_and_shows_its_name_during_the_call():
    out = _run("btn.click(); return { open: shown(), started, label: label.textContent };", courses=_TWO[:1])
    assert out == {"open": False, "started": [None], "label": "Spanish"}


@needs_node
def test_without_a_list_the_button_works_as_before():
    for courses, status in (([], 200), (None, 200), (None, 404), (None, 503)):
        out = _run("btn.click(); return { open: shown(), started, label: label.textContent };", courses=courses, status=status)
        assert out == {"open": False, "started": [None], "label": "Tutor"}, (courses, status)


@needs_node
def test_a_failed_reload_keeps_the_list_and_a_course_gone_from_it_closes_the_screen():
    out = _run("""btn.click(); reply = "offline"; await loadCourses(); const kept = [shown(), cards().length];
      reply = { status: 200, courses: courses.list.slice(0, 1) }; await loadCourses();
      return { kept, open: shown() };""", courses=_TWO)
    assert out == {"kept": [True, 2], "open": False}


@needs_node
def test_the_list_is_read_again_when_the_page_is_looked_at_but_not_during_a_call():
    out = _run("""const look = () => document.listeners.visibilitychange.forEach((fn) => fn());
      document.visibilityState = "hidden"; look(); const hidden = asked.length;
      document.visibilityState = "visible"; look(); const seen = asked.length;
      inCall = true; look(); return { hidden, seen, calling: asked.length };""", courses=_TWO)
    assert out == {"hidden": 1, "seen": 2, "calling": 2}


@needs_node
def test_the_interpreter_page_reads_no_courses():
    out = _run("btn.click(); return { asked, started, label: label.textContent };", courses=_TWO, mode="interpreter")
    assert out["asked"] == [] and out["started"] == [None] and out["label"] == "mode.interpreter"


def test_the_start_sends_the_tapped_course_and_a_refused_one_says_so_and_starts_no_other():
    start = block("      async function startCall() {", "\n      }\n")
    assert "...(course ? { project: course.project } : {})" in start
    assert start.index("const course = takeCourse();") < start.index("await ")
    assert 'course_unavailable: "state.course_unavailable"' in start
    assert 'if (conflict.error === "course_unavailable") loadCourses();' in start
    assert HTML.count("startCall();") == 2                   # the button and a tapped card


@needs_node
def test_the_page_behind_is_inert_while_the_choice_screen_is_open_and_only_then():
    out = _run("""const page = [label, btn], inert = () => page.map((el) => !!el.inert); const seen = [inert()];
""" + _CLOCK + """seen.push(inert(), !!courses.view.inert);
      document.querySelector(".course-back").click(); seen.push(inert());
      btn.click(); cards()[0].click(); seen.push(inert(), started.length);
      after(400); cards()[0].click(); seen.push(inert(), started.length); return { seen };""", courses=_TWO)
    assert out["seen"] == [[False, False], [True, True], False, [False, False], [True, True], 0, [False, False], 1]


@needs_node
def test_escape_is_back_and_nothing_else_is():
    out = _run("""const key = (k) => document.listeners.keydown.forEach((fn) => fn({ key: k })); key("Escape");
      btn.click(); key("a"); const other = shown(); key("Escape");
      return { other, open: shown(), started, focus: document.activeElement === btn };""", courses=_TWO)
    assert out == {"other": True, "open": False, "started": [], "focus": True}


@needs_node
def test_the_focus_survives_a_refresh_of_the_list():
    out = _run("""btn.click(); const card = cards()[1]; card.focus(); await loadCourses();
      const same = document.activeElement === card && cards()[1] === card;
      const on = () => document.activeElement.getAttribute("data-project") || document.activeElement.className;
      const drawn = () => courses.view.children.includes(document.activeElement);
      const more = { project: "parole", name: "Italian", language: "it", level: null, last: false };
      reply = { status: 200, courses: [more, ...courses.list] }; await loadCourses(); const moved = [on(), drawn()];
      reply = { status: 200, courses: courses.list.slice(0, 2) }; await loadCourses();
      return { same, moved, gone: [on(), drawn()] };""", courses=_TWO)
    assert out == {"same": True, "moved": ["toy", True], "gone": ["course-back", True]}


# ------------------------------------------------------------------------------------- the arm: the second tap calls

# The page's clock and its one timer in the test's hands: `after(ms)` moves the clock and fires what is due.
_CLOCK = """let now = 0; performance.now = () => now; let timers = [];
      globalThis.setTimeout = (fn, ms) => { const timer = { fn, at: now + ms }; timers.push(timer); return timer; };
      globalThis.clearTimeout = (timer) => { timers = timers.filter((x) => x !== timer); };
      const after = (ms) => { now += ms; const due = timers.filter((x) => x.at <= now);
        timers = timers.filter((x) => x.at > now); due.forEach((x) => x.fn()); };
      const armed = () => cards().filter((c) => c.classList.contains("armed")).map((c) => c.getAttribute("data-project"));
      const live = () => document.querySelector(".course-live").textContent;
      btn.click();
"""


@needs_node
def test_the_first_tap_arms_a_card_and_the_second_calls_its_course():
    out = _run(_CLOCK + """const before = [armed(), live()]; cards()[0].click();
      const first = [armed(), started.length, shown(), cards().map((c) => c.querySelector(".course-level").textContent), live()];
      after(400); cards()[0].click();
      return { before, first, started, open: shown(), left: [armed(), live(), timers.length] };""", courses=_TWO)
    assert out == {"before": [[], ""],
                   "first": [["palabras"], 0, True, ["course.tap_again", ""], "Spanish. course.tap_again"],
                   "started": ["palabras"], "open": False, "left": [[], "", 0]}


@needs_node
def test_a_double_tap_neither_calls_nor_disarms_and_a_late_tap_only_arms_again():
    out = _run(_CLOCK + """const card = cards()[0]; card.click(); after(399); card.click(); const early = [started.length, armed()];
      after(2601); const over = armed(); card.click(); const late = [started.length, armed()];
      after(2999); card.click(); return { early, over, late, started };""", courses=_TWO)
    assert out == {"early": [0, ["palabras"]], "over": [], "late": [0, ["palabras"]], "started": ["palabras"]}


@needs_node
def test_a_tap_after_the_three_seconds_arms_anew_even_when_the_timer_runs_late():
    out = _run(_CLOCK + """cards()[0].click(); now += 3001; cards()[0].click();
      return { started: started.length, armed: armed(), timers: timers.length };""", courses=_TWO)
    assert out == {"started": 0, "armed": ["palabras"], "timers": 1}


@needs_node
def test_a_tap_on_another_card_moves_the_arm_with_its_own_time():
    out = _run(_CLOCK + """cards()[0].click(); after(1000); cards()[1].click(); const moved = [armed(), started.length, live()];
      after(100); cards()[1].click(); const early = started.length; after(2500); const held = armed();
      cards()[1].click(); return { moved, early, held, started };""", courses=_TWO)
    assert out == {"moved": [["toy"], 0, "Toylang. course.tap_again"], "early": 0, "held": ["toy"], "started": ["toy"]}


@needs_node
def test_a_tap_beside_the_cards_back_and_leaving_the_page_drop_the_arm():
    out = _run(_CLOCK + """const arm = () => { if (!shown()) btn.click(); cards()[0].click(); return armed().length; };
      const inside = { closest: () => cards()[0] }, beside = { closest: () => null }, left = [];
      arm(); courses.view.fire("click", { target: inside }); const kept = armed();
      courses.view.fire("click", { target: beside }); left.push(armed());
      const again = arm(); document.querySelector(".course-back").click(); btn.click(); left.push(armed());
      arm(); document.visibilityState = "hidden"; document.listeners.visibilitychange.forEach((fn) => fn()); left.push(armed());
      return { kept, again, left, started, timers: timers.length };""", courses=_TWO)
    assert out == {"kept": ["palabras"], "again": 1, "left": [[], [], []], "started": [], "timers": 0}


@needs_node
def test_a_refresh_keeps_the_arm_and_its_time_unless_the_armed_course_is_gone():
    out = _run(_CLOCK + """const more = { project: "parole", name: "Italian", language: "it", level: null, last: false };
      const region = document.querySelector(".course-live"); cards()[1].click(); after(1000);
      reply = { status: 200, courses: [more, ...courses.list] }; await loadCourses();
      const kept = [armed(), live(), document.querySelector(".course-live") === region];
      reply = { status: 200, courses: courses.list.slice(0, 2) }; await loadCourses(); const gone = [armed(), live()];
      return { kept, gone, started, timers: timers.length };""", courses=_TWO)
    assert out == {"kept": [["toy"], "Toylang. course.tap_again", True], "gone": [[], ""], "started": [], "timers": 0}


@needs_node
def test_a_list_that_shrinks_under_an_armed_card_closes_the_screen():
    """The old cards are still drawn when the arm drops: a card whose course is gone must not stop the closing."""
    out = _run(_CLOCK + """const all = courses.list; const left = [];
      for (const now of [all.slice(0, 1), all.slice(1), []]) {
        reply = { status: 200, courses: all }; await loadCourses(); if (!shown()) openCourseView();
        cards()[0].click(); reply = { status: 200, courses: now }; await loadCourses();
        left.push([shown(), armed(), live(), timers.length]);
      }
      return { left, started };""", courses=_TWO)
    assert out == {"left": [[False, [], "", 0]] * 3, "started": []}


@needs_node
def test_a_held_enter_is_one_press():
    out = _run(_CLOCK + """const pressed = (repeat) => { let stopped = false;
        cards()[0].fire("keydown", { key: "Enter", repeat, preventDefault: () => { stopped = true; } }); return stopped; };
      return { first: pressed(false), held: pressed(true) };""", courses=_TWO)
    assert out == {"first": False, "held": True}


@needs_node
def test_back_is_an_arrow_with_a_name_and_the_arm_is_spoken():
    out = _run(_CLOCK + """const back = document.querySelector(".course-back");
      return { back: [back.textContent, back.getAttribute("aria-label")],
               live: document.querySelector(".course-live").getAttribute("aria-live") };""", courses=_TWO)
    assert out == {"back": ["←", "save.back"], "live": "assertive"}
