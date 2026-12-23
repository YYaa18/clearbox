# Clearbox

> **See inside your agent.** Clearbox breaks black-box AI agents into visible, drag-and-drop capability blocks — and the blocks can come from any framework.

[中文](README.md) · [Roadmap](ROADMAP.md)

> [!IMPORTANT]
> Clearbox is in the **design phase**; there is no runnable release yet. The current goal is the teaching-focused MVP (v0.1). Design documents are written in Chinese; English translations will follow.

## Why

Building an agent is opaque for beginners: too many concepts, too many frameworks, and no way to see what is actually sent to the model or why a tool was called. Clearbox makes that complexity **visible on demand** instead of hiding it.

## Planned features

- **Capabilities first, frameworks as plugins** — drag "memory", "retrieval", or "reasoning"; preview compatibility and resource changes before switching implementations.
- **Prompt Lens** — see the exact prompt sent to the model, color-coded by where each part came from (your prompt, retrieved docs, memory, or text the framework injected).
- **Five layers of transparency** — structure, data, execution, code, and cost.
- **Guided lessons** — eight interactive "anatomy lessons", from a bare chat bot to a ReAct agent.
- **Zero-cost start** — lessons ship with recorded model responses, so no API key is needed; Ollama and supported OpenAI-compatible APIs are also supported.
- **Standalone export** — export a supported graph with its resources and compare the Python project’s execution with the canvas.

## Planned usage

```bash
pip install clearbox-agent
clearbox up
```

## Contributing

Lessons and framework plugins are especially welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

- Code: [Apache-2.0](LICENSE)
- Lesson content (`lessons/`): [CC BY-SA 4.0](lessons/LICENSE)
