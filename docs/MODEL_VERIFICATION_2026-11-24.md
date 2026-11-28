# Kernel AI — Model Verification

**Verified:** 2026-11-24

## Registry result

The existing registry contained several speculative or incorrect model IDs:

- `openai:gpt-6-astra` and `openai:gpt-6-sol` are old/alternate names, not the current flagship IDs.
- `anthropic:claude-opus-5.5` and `anthropic:claude-fable-5.2` use dots instead of the API hyphen IDs.
- `google:gemini-4-argon` was valid and remains in the registry.
- `xai:grok-2` was not returned by the model-list endpoint and is removed.
- `openai:gpt-5.3-codex` was listed, but official documentation marks it deprecated.

## Official model-list endpoint verification

| Provider | Model-list endpoint | Result |
|---|---|---|
| OpenAI | `GET https://api.openai.com/v1/models` | 200 |
| Anthropic | `GET https://api.anthropic.com/v1/models` | 200 |
| Google | `GET https://generativelanguage.googleapis.com/v1beta/models` | 200 |
| xAI | `GET https://api.x.ai/v1/models` | 200 |

## Live minimal API verification

| Model | Chat | Streaming | Tool calling |
|---|---|---|---|
| `gpt-6.2-astra` | Blocked: insufficient credits | Blocked: insufficient credits | Not live-verified |
| `claude-opus-5-5` | Blocked: credit balance too low | Blocked: credit balance too low | Not live-verified |
| `claude-sonnet-5-5` | Blocked: credit balance too low | Blocked: credit balance too low | Not live-verified |
| `gemini-4-carbon` | Blocked: quota exceeded | Blocked: quota exceeded | Not live-verified |
| `gemini-4-neon` | Blocked: quota exceeded | Blocked: quota exceeded | Not live-verified |
| `gemini-4-argon` | Blocked: quota exceeded | Blocked: quota exceeded | Not live-verified |
| `grok-4.7` | **Verified 200** | **Verified 200** | **Verified tool-call response** |

## Recommended routing

- OpenAI primary: `gpt-6.2-astra`
- Anthropic primary: `claude-opus-5-5`
- Google primary: `gemini-4-carbon`
- xAI primary: `grok-4.7`
- Kernel live default: `grok-4.7` until provider billing/quota is restored for the other models
- Fallback: `grok-4.7` and then provider-specific routine models
