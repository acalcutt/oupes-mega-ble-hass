# Quick context/throughput benchmark against the local Ollama on 192.168.2.92.
# Measures prompt-processing speed (prefill) at several prompt sizes, and
# generation speed (decode) with a short generate call. No secrets involved.
import json, time, urllib.request

BASE = "http://192.168.2.92:11434"
MODEL = "qwen4:35b-a3b-256k"

def post(path, body):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=1800) as r:
        return json.load(r)

FILLER = "the quick brown fox jumps over the lazy dog. "  # ~9 tokens per repetition

def gen(prompt_tokens, max_tokens):
    reps = prompt_tokens // 9
    prompt = FILLER * reps
    t0 = time.perf_counter()
    r = post("/api/generate", {"model": MODEL, "prompt": prompt, "raw": True,
                                "stream": False, "options": {"num_predict": max_tokens}})
    wall = time.perf_counter() - t0
    pe = r.get("prompt_eval_count", 0)
    ped = r.get("prompt_eval_duration") or 1
    ed = r.get("eval_duration") or 1
    print(f"prompt={reps*9:>7} tok (server counted {pe:>7}) | prefill {pe/(ped/1e9):>8.1f} tok/s | "
          f"decode {r.get('eval_count',0)/(ed/1e9):>6.1f} tok/s | wall {wall:6.1f}s")
    return wall

if __name__ == "__main__":
    # warm the model / page weights into VRAM
    gen(128, 1)
    for target in (8_000, 32_000, 100_000):
        gen(target, 1)
    # decode speed over a longer generation
    gen(10_000, 300)