# Local models (Ollama, LM Studio, llama.cpp, vLLM) through Cheaper

## Setup

Set the gateway's local upstream to your model server's OpenAI-compatible base URL:

```bash
export CHEAPER_LOCAL_URL=http://127.0.0.1:11434/v1   # Ollama
```

Then point your tool at `http://localhost:8787/local/v1`. If `CHEAPER_LOCAL_URL` is unset, the
mount answers **503 provider_not_configured**. It never guesses a port.

## What gets recorded

- Rows are stored as `local:<model>` (for example `local:llama3.2:3b`).
- Each row is priced at **$0 with price source `local`**.
- That figure means only that no provider sends a bill. It does not count electricity or the cost
  of your hardware, and every surface that shows the source labels it this way.

## Routing

None. Calls pass through and claim no saving.

Sending simple work from a paid model to a local one would mean translating between request
formats, because a local server speaks the OpenAI format, not Anthropic Messages. That
translation is not built. The opt-in path that does exist for low-stakes work is the
OpenRouter low-stakes model (see [OpenRouter](openrouter.md)).
