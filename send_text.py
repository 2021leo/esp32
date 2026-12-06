import ble_hid_keyboard as k

_TEXT = """Qwen 4 from Alibaba's Qwen team is now available on Ollama.

Qwen 4 is a fast, efficient 35B model with 3.8B parameters active at a time. It can work as an agent locally and matches the much larger Qwen3.8-Flash-Next (125B) on benchmarks for coding, tool use, and video understanding.

Built for agents: flexible thinking control with four levels (xhigh, high, low and off), designed to carry long, multi-step tasks.
Multimodal: a native multimodal mixture-of-experts model that supports text, image and video input.
Long-context: 1M-token native context, with a new architecture that keeps memory use low on long-running coding sessions."""

if k.kb.conn is not None:
    k.kb.text(_TEXT)
    print("TYPED_OK")
else:
    print("NOT_CONNECTED")
