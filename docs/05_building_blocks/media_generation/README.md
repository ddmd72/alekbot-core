<!-- human-doc
about:
  src/agents/image_generation_agent.py
  src/agents/video_generation_agent.py
  src/ports/image_generation_port.py
  src/ports/video_generation_port.py
  src/ports/video_duration_port.py
  src/adapters/grok_image_adapter.py
  src/adapters/grok_video_adapter.py
  src/services/video_generation_delivery.py
  src/services/video_generation_polling_task.py
  src/composition/sandbox_media_setup.py
-->
# Media generation

## What it is for

This block lets the chat make and change pictures and short videos on request, through xAI's image and video models.
Four requests reach it: make an image, edit an image, make a video, edit a video.

Two specialist agents own them, one for images and one for video. Each sits behind its own port with a single adapter,
so a second provider would be a new adapter and a registry entry, not a rewrite.

Each agent makes **one text-model call first**, to turn the orchestrator's plain brief into a prompt the render model
answers well. The call exists because render models respond to prompting techniques that conversational phrasing does not
produce. That technique lives in the specialist's prompt data, not in code.

The two media differ in shape, and that is the main thing to understand:
- An **image** renders inside one background task and arrives as a link.
- A **video** takes minutes. The agent only submits the render and acknowledges; a chain of small polling tasks waits for
  the render and delivers it later, in the same channel.

What it is not: it keeps nothing of its own, since a generated file is kept only through file storage; it never picks
the owner's channel, because the request's origin channel is carried through; and it is not a general media pipeline.
There is one image per request, and no video extension.

## How it fits

- [Smart](../smart_orchestrator/README.md) delegates to the agents. Image requests run as background tasks, while video
  requests are acknowledged at once and finish later. See [background work](../background_work/README.md).
- The result is stored and linked through [file storage](../file_storage/README.md) and announced by
  [delivery and notifications](../delivery_and_notifications/README.md).
- Editing takes the owner's own files by [file reference](../file_conversion/README.md). A video the owner supplies is
  never decoded in the main service: it is measured in the [untrusted-content sandbox](../untrusted_content_sandbox/README.md),
  because decoding a stranger's video is exactly the risky operation the sandbox exists for.
- The cost is recorded on the account as an external, non-token spend, so it appears next to model costs in
  [billing and quota](../billing_and_quota/README.md).
- The render adapters are independent of the xAI chat adapter in [model providers](../model_providers/README.md): a
  different API surface, a client of its own.
- Without an xAI key configured, both agents are simply absent.

## How it works

**Image.**
1. Smart delegates; a background task runs the agent.
2. For an edit, the inputs are validated before the paid crafting call: the references must be present and not too
   many. With several references, the crafting call is told how to address them by position.
3. The crafting call writes the render prompt. An empty answer fails the request.
4. The adapter renders the picture, or edits it from the owner's referenced images, resolved all-or-nothing.
5. The cost is recorded and one linked item is returned. The link is sent without a native upload, because the channel
   already shows the picture inline and an upload would show it twice.

**Video.**
1. Smart delegates; the agent answers within seconds that rendering has started.
2. The crafting call returns a prompt and an aspect ratio. Malformed or truncated output becomes a failure with nothing
   submitted.
3. Duration and resolution are **not chosen by the model**. They come from fixed defaults, or from the user's own
   stated wish passed by the orchestrator, and duration is capped by the owner's own limit.
4. An image-to-video request uses the source image's own proportions, not the crafted ratio, so the picture is not
   distorted.
5. An edit first checks the clip's size and its measured duration. If the duration cannot be measured, the check does not
   block; the provider's own check decides.
6. The adapter submits the render, logs the request identifier, and queues the first poll.
7. Each poll is one small task. A pending render queues another poll later. A finished one is downloaded and delivered
   with its cost, taken from the duration the provider reports. A failed or expired render tells the owner why. Too many
   polls end in a "timed out" notice.

## Principles and what must never break

- **A render is never retried.** A transient server error can arrive after the provider has rendered and billed. Retrying
  would pay twice, so both agents and both adapters make exactly one attempt. A task's deadline must stay above the
  agent's own timeout so a queue retry cannot re-run it.
- **Choices that cost money are never inferred.** Resolution, quality and duration are never picked by a model: fixed
  defaults apply unless the owner asked for a value, and a video's duration stays under the owner's cap. This keeps
  spend deterministic and attributable.
- **The orchestrator's fields travel in the payload, not the context.** Reading from the wrong place drops them
  silently.
- **File references are explicit fields,** because the generic file injection is text-only and would misfire on binary
  media.
- **Spend is recorded, but only after the fact and only on success.** A failed upload, a failed render or a timeout
  records nothing even if the provider billed. This is a known gap, and the logged request identifier is the only trace
  of a lost render.
- **A lost poll chain is a lost video.** If the first poll cannot be queued, the paid render has nobody waiting for it.
- **The origin channel travels through every poll.** Dropping it would send the video to the owner's last active channel
  instead.
- **Roll out a new orchestrator field in two steps:** the code first, then the stored selection text. Otherwise the
  orchestrator passes a field the deployed agent ignores.
- **Use xAI's own endpoints through the generic client, not the typed methods.** The typed methods follow another
  vendor's request shape, which xAI rejects.

## Decisions behind it

- [Image generation RFC](../../10_rfcs/IMAGE_GENERATION_RFC.md) and [video generation RFC](../../10_rfcs/VIDEO_GENERATION_RFC.md):
  why the agent crafts a prompt, why video is a separate polling shape, and the cost safeguards. Both are point-in-time
  records; the code wins.
- [Image edit with several references](../../04_solution_strategy/decisions/image_edit_multi_reference.md).
- [xAI revival](../../04_solution_strategy/decisions/grok_revival_2026_08.md): the chat adapter these agents stay
  independent of.
- [Sandbox render service](../../04_solution_strategy/decisions/sandbox_render_service.md) and
  [sandbox media tunnel](../../04_solution_strategy/decisions/sandbox_media_tunnel.md): where an owner's video is decoded.
- [Task deduplication](../../04_solution_strategy/decisions/worker_task_dedup.md).

## Where to start reading

1. `src/agents/image_generation_agent.py`: the image path.
2. `src/agents/video_generation_agent.py`: the video path and its fixed defaults.
3. `src/adapters/grok_video_adapter.py`: submit, status and download.
4. `src/services/video_generation_polling_task.py`: one poll attempt.
5. `src/services/video_generation_delivery.py`: upload, link and cost.
6. `src/infrastructure/agent_manifest.py`: how the four requests are declared.
