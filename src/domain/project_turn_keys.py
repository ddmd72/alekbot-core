"""Keys the project turn path shares between the chat handler and Smart (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.2).

`PROJECT_SLUG_CONTEXT_KEY` rides the turn's context in a project channel (Smart offers no `propose_memory_facts` there);
the two metadata keys are read by the handler from the agent response's metadata when Smart provides them: the rendered
tool activity of this turn, and the prompt size of the turn's last LLM call.
"""
PROJECT_SLUG_CONTEXT_KEY = "project_slug"
TOOL_ACTIVITY_METADATA_KEY = "project_tool_activity"
LAST_PROMPT_TOKENS_METADATA_KEY = "last_prompt_tokens"
FALLBACK_ANSWER_METADATA_KEY = "fallback_answer"   # set by the handler on a response that is the fallback's, not the routed turn's
