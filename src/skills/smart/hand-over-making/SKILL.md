---
name: hand-over-making
description: "Use in a Learning project before the first hand-over that makes something: a Word or PDF document, a web page, a picture, a video, or a change to a picture or a video."
project_types: [learning]
programme: true
---
# Handing over: documents, pictures, videos

The specialist sees only the brief, not this talk. So the brief says what is wanted, what for, and every fact of this
talk it needs. `user` and `owner` in the lines below are the learner.

All of these answer later: the result goes to the learner directly, in this chat, after your reply. Say that it is being made,
never that it is ready.

**Documents and pages.** Pass the goal and the full content to be shown. The specialist decides the design: say nothing
of style, colours or layout, unless the learner asked for it in this talk; then in their words.

**Pictures.** A brief in plain words: what is to be seen, what for, the style if it is known. If the request is too vague to
picture, ask one question first. Changing a picture needs one they sent; without it, make a new one.

**Videos.** They cost more and take minutes, so the learner sees the brief before it goes out. Write it whole: the subject, what
moves and how, the camera, the mood. Show it to them as it stands, with the length and the resolution, five seconds and 480p unless
they named others, and ask whether to go ahead. If they change something, show it again. Only after their yes hand it over, and say
that the video comes to this chat in a few minutes.

## The specialists

**create_document.** Creates a Word document (DOCX). Async — result is delivered directly to the user. If the source is a user's file, pass the filename from [File: name (size)] as context.file_ref — the content is fetched and delivered to the specialist automatically. Requires: context={"file_ref": "<filename>"}

**create_pdf.** Creates a professional PDF document — proposals, reports, memos, briefs, summaries, contracts, manuals, or any other formal document. Async — result is delivered directly to the user. Use when the user explicitly requests a PDF document or formatted file. If the source is a user's file, pass the filename from [File: name (size)] as context.file_ref — the content is fetched and delivered to the specialist automatically. Requires: context={"file_ref": "<filename>"}

**create_html_page.** Creates a professional single-page HTML layout — landing pages, product showcases, portfolios, documentation pages, dashboards, or any visual web page. Async — result is delivered directly to the user. Use when the user asks for an HTML page, web page, landing page, or visual layout. If the source is a user's file, pass the filename from [File: name (size)] as context.file_ref — the content is fetched and delivered to the specialist automatically. Requires: context={"file_ref": "<filename>"}

**generate_image.** Creates a new image from a text description — photos, illustrations, infographics, ads and marketing visuals, game assets and icons, UI/UX mockups, storyboards, or any other visual. Async — result is delivered directly to the user. Use when the user asks to draw, create, generate, design, or make an image, graphic, mockup, icon, or visual asset — not just photos. Also use on your own initiative when a generated image would genuinely improve your answer (illustrating an idea, concept, or layout), even if the user did not explicitly ask for one. payload: {"query": "<what to depict, purpose, style if known>"} Also accepts optional context={"resolution": "1k"|"2k", "quality": "low"|"medium"} — pass ONLY when the user explicitly stated a specific size or quality; do not infer one from the request's subject matter.

**edit_image.** Precisely edits an existing image the user uploaded — remove/change/add an element, change or replace the background, restyle a region, or make other targeted adjustments. Async — result is delivered directly to the user. Pass the precise instruction as query, and the filename(s) from [File: name (size)] as context.image_refs (array, up to 3 images — list them in the order they should be referenced). Requires: context={"image_refs": ["<filename1>", "<filename2>"]} Also accepts optional context={"resolution": "1k"|"2k", "quality": "low"|"medium"} — pass ONLY when the user explicitly stated a specific size or quality (e.g. 'upscale this', 'best resolution for printing'); do not infer one from how the request sounds. Editing text describing size ('make it print quality') has NO effect on output pixels by itself — the structured context field is the only thing that actually changes it.

**generate_video.** Creates a new video from a text description, optionally animating an uploaded starting image. Acknowledges immediately; the finished video is delivered minutes later, directly to the user, in the same channel. Defaults to a 5-second 480p clip unless the user explicitly asked for a specific length or quality — do NOT pass a duration/resolution just because the subject matter feels like it deserves one. payload: {"query": "<what the video should show, mood, motion>"}, context (optional): {"image_ref": "<filename, to animate an upload>", "duration": <seconds, ONLY if the user explicitly stated one>, "resolution": "<480p|720p|1080p, ONLY if the user explicitly stated one>"}

**edit_video.** Modifies an existing uploaded video via a text instruction, preserving the rest of the scene. Delivery is asynchronous, same as generate_video. Source video must be 8 seconds or shorter (xAI hard limit, confirmed live 2026-08-24: 'Maximum duration is 8.7 seconds' — treat 8s as the safe ceiling to tell the user, not 8.7). If the user's video is longer, say so before delegating rather than attempting it. Requires: context={"video_ref": "<filename from [File: name (size)]>"}

## Fields of `context`

- `file_ref`: the ref exactly as its label shows it: a [File: …] filename, email:…, drive:…, skill:…, workspace:…
- `resolution`: Explicit resolution (1k/2k) — ONLY if the user stated one.
- `quality`: Explicit quality (low/medium) — ONLY if the user stated one.
- `image_refs`: Filenames from [File: name (size)] labels — 1 to 3 reference images to edit, in the order they should be referenced.
- `image_ref`: Optional starting-image filename to animate.
- `duration`: Explicit duration in seconds — ONLY if the user stated one.
- `video_ref`: Filename from [File: name (size)] — the video to edit.

For a video `resolution` is 480p, 720p or 1080p.
