# Offline & Uncensored Local Model Guide

This document evaluates running **Mark-LVII-Jarvis** completely offline using local, uncensored/abliterated open-weight models alongside local STT, TTS, and wake-word engines.

---

## 1. Local LLM Runtime Comparison

| Runtime | Pros | Cons | Fit for Mark-LVII-Jarvis |
|---|---|---|---|
| **Ollama** (Recommended) | One-command model management (`ollama pull`), native OpenAI-compatible `/v1` API, built-in GGUF/GPU offloading, Windows & Linux support. | Slightly higher memory overhead than raw `llama.cpp`. | **Best fit** — `providers/llm_openai.py` already speaks OpenAI-compatible `/v1` + streaming tool calls. |
| **llama.cpp (`llama-cpp-python`)** | Zero external daemon required, maximum control over quantization and CPU/GPU layers. | C++/CUDA/Vulkan build issues on Windows & Linux; manual GGUF downloading. | Good fallback for embedded/headless setups. |
| **LM Studio** | Polished GUI, built-in model browser, OpenAI-compatible local server. | Closed-source GUI, heavier footprint, harder to automate headless. | Good for manual desktop testing. |
| **vLLM** | Highest throughput for concurrent requests, PagedAttention. | Linux-only, requires significant VRAM, overkill for single-user voice assistant. | Not recommended for personal desktop use. |

**Recommendation**: **Ollama** (`http://127.0.0.1:11434/v1`). It requires zero C++ compilation, runs as a background service on Linux/Windows/macOS, and integrates cleanly with `providers/llm_openai.py` and `providers/llm_ollama.py`.

---

## 2. Model Candidates (Uncensored / Abliterated & Tool-Capable)

> **Note**: Always verify exact tag names and licenses on [ollama.com/library](https://ollama.com/library) or HuggingFace before pulling.

| Size Class | Candidate Models | Quantization | RAM / VRAM Needed | Tool-Calling Reliability |
|---|---|---|---|---|
| **3B – 8B** | `qwen3:8b`, `huihui_ai/qwen3-abliterated:8b`, `dolphin3:8b`, `llama3.1:8b` | `Q4_K_M` | ~6–8 GB RAM / 6 GB VRAM | **Moderate** — `qwen3:8b` and `llama3.1:8b` handle single tool calls well; complex multi-step chains may need prompt-mode fallback (`providers/schema.py`). |
| **14B** | `qwen3:14b`, `huihui_ai/qwen3-abliterated:14b`, `qwen2.5:14b` | `Q4_K_M` | ~12–16 GB RAM / 10–12 GB VRAM | **Good** — Reliable JSON/function calling and instruction following. |
| **30B+** | `qwen3:32b`, `huihui_ai/qwen3-abliterated:32b`, `dolphin-mixtral:8x7b` | `Q4_K_M` | ~24–32 GB RAM / 20–24 GB VRAM | **High** — Near-cloud quality for multi-step planning and coding. |

---

## 3. Full Offline Stack (Zero Cloud Dependencies)

1. **LLM**: Ollama (`providers/llm_ollama.py` / `providers/llm_openai.py`)
2. **Speech-to-Text (STT)**: Local Whisper via `providers/stt_whisper.py` (`faster-whisper` / `openai-whisper`)
3. **Text-to-Speech (TTS)**: Local Piper ONNX via `providers/tts_piper.py` (already bundled with `en_US-lessac-medium.onnx` and `ar_JO-kareem-low.onnx` in `providers/voices/`)
4. **Wake Word**: Local wake-word listener (`core/wake_word.py`) or `openWakeWord`
5. **Vision (Optional)**: `llava` or `qwen2.5vl` via Ollama, auto-detected by `providers/llm_openai.py`

---

## 4. Integration Design

To switch cleanly between **Gemini (online)** and **Ollama (offline)** with automatic fallback:

- `providers/llm_ollama.py`: Dedicated Ollama provider wrapper extending `providers/llm_openai.py` with `http://127.0.0.1:11434/v1` defaults and local health check (`is_ollama_running()`).
- `providers/registry.py`: Register `ollama` preset alongside `openai` and `gemini`.
- `memory/config_manager.py`: Store `llm_provider` (`gemini` | `ollama`), `ollama_base_url`, and `ollama_model`.
- `core/llm_client.py`: Route requests to Ollama when configured, falling back to Gemini if Ollama is unreachable (or vice versa when offline).

---

## 5. Common Problems & Solutions

| Problem | Solution |
|---|---|
| **Slow inference on low hardware** | Use `Q4_K_M` quantization, 3B–8B models, and enable GPU offloading (`OLLAMA_NUM_GPU`). |
| **Weak tool-calling in small models** | Use `providers/schema.py` tool-budgeting (already limits prompt size for local models) and prompt-mode tool fallback. |
| **Context length limits** | Keep `num_ctx` at `8192`–`16384` in Ollama; summarize old conversation turns in `memory/memory_manager.py`. |
| **Hallucinated commands** | Enforce strict tool-name validation (`providers/schema.py`) and reject unknown tool calls. |
| **Voice loop latency** | Stream LLM tokens directly into Piper TTS sentence-by-sentence (`providers/engine_pipeline.py`). |
| **Safety risks with uncensored models** | **Critical**: Enable `core/confirm.py` confirmation gates and a command allowlist before executing shell, file-delete, or desktop-control actions. |

---

## 6. Hardware Requirements & Setup Guide

| Tier | CPU | RAM | GPU (VRAM) | Expected Experience |
|---|---|---|---|---|
| **Minimum** | 4-core x86_64 / ARM64 | 8 GB | None (CPU-only) | 3B–4B `Q4_K_M` models; ~5–10 tok/s. |
| **Recommended** | 8-core+ | 16 GB | 8–12 GB VRAM (RTX 3060/4060+) | 8B–14B `Q4_K_M` models; ~30–60 tok/s, smooth voice loop. |
| **Enthusiast** | 12-core+ | 32+ GB | 24 GB VRAM (RTX 3090/4090) | 32B `Q4_K_M` models; fast multi-step tool use. |

### Step-by-Step Setup
```bash
# 1. Install Ollama (Linux)
curl -fsSL https://ollama.com/install.sh | sh

# 2. Pull a tool-capable local model
ollama pull qwen3:8b

# 3. Verify Ollama is serving
curl http://127.0.0.1:11434/api/tags

# 4. Run Jarvis with Ollama configured in Settings -> Providers -> Ollama
.venv/bin/python main.py
```
