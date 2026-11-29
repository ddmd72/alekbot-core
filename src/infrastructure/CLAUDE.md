# Infrastructure — rules and traps

- **`ALL_DESCRIPTORS` (`agent_manifest.py`) is the registry.** `build_application_graph` registers only what the list
  holds; an agent that is built but missing from it gets no delegation. Orchestrators are not in it by design.
- **An intent registered twice is a WARNING and the later one wins** (`AgentRegistry.register`): two descriptors claiming
  one intent do not fail, one of them silently stops being routed.
- **`context_schemas` fields merge by name and the first wins**
  (`BaseAgent._build_delegate_tool_declaration`): two intents declaring the same field must describe it identically,
  or the model sees only the first description. A new context field ships its code first, then the token that tells the
  model to send it (tokens ship by upload, so the order is yours to keep).
- **`task_complexity` travels as a string** in `context` and `TaskExecutionResolver.resolve` parses it; an unknown
  value logs `invalid_task_complexity` and returns no override, with no error. A complexity `provider_override` is a
  `ProviderRegistry` key, not a vendor name, and is not checked against `allowed_providers`: an unknown key raises
  `ValueError` at resolve time.
- **Only Smart uses the turn clock:** `DelegationEngine.execute(use_turn_clock=True)` is passed by
  `SmartResponseAgent` alone; engines run by the task and drive specialists pass `False` and get no wrap-up, notice or
  chat-since note.
- **Whoever attaches a native temp file must delete it:** `DelegationEngine.execute` removes the paths its tool results
  carry (`file_data["path"]`); a caller that opens a file outside the engine owns the `os.unlink`.
- **A gathered child's failure is that child's** (`delegation_engine.py::_gathered_failure`): a specialist's exception
  or its own `CancelledError` becomes a failed tool result and leaves its siblings' answers intact; only a cancel of the
  turn itself (`cancelling()`) and a non-`Exception` `BaseException` propagate. A new gather over tool calls or fan-out
  legs routes its results through it.
