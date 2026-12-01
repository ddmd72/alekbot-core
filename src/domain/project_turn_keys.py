"""Keys the project turn path shares between the chat handler and Smart (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.2).

`PROJECT_EXECUTION_KEY` rides the turn's context in a project channel: the project's execution setting (provider, tier,
thinking effort as stored) as a plain dict, None when the project has none; Smart builds the pinned override from it.
The metadata keys are read by the handler from the agent response's metadata: the rendered tool activity of this turn
(`render_tool_activity`, set by Smart) and the prompt size of the turn's last LLM call (not produced yet: None-safe);
`FALLBACK_ANSWER_METADATA_KEY` is set by the handler itself on a reply that is the fallback's.
"""
PROJECT_EXECUTION_KEY = "project_execution"
TOOL_ACTIVITY_METADATA_KEY = "tool_activity"
TOOL_ACTIVITY_PROMPT_METADATA_KEY = "tool_activity_prompt"   # the same activity with the model's short forms; set only when the selection is on
LAST_PROMPT_TOKENS_METADATA_KEY = "last_prompt_tokens"
FALLBACK_ANSWER_METADATA_KEY = "fallback_answer"   # on a response that is the fallback's, not the routed turn's
