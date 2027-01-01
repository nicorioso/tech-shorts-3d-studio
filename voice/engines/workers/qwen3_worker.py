"""Qwen3-TTS en CPU: VoiceDesign (voz descrita con texto) o Base (voz fijada con una muestra propia)."""
import os

from common import serve


def load(folder, options):
    import torch
    from qwen_tts import Qwen3TTSModel
    torch.set_num_threads(int(options.get("threads") or min(8, os.cpu_count() or 4)))
    return {"tts": Qwen3TTSModel.from_pretrained(str(folder), device_map="cpu", dtype=torch.float32, attn_implementation="sdpa"), "prompts": {}}


def generate(model, items, options):
    """Un lote comparte semilla y muestreo; cada toma conserva su texto y su instrucción."""
    import torch
    first, tts = items[0], model["tts"]
    torch.manual_seed(int(first.get("seed", 1)))
    sampling = {k: first[k] for k in ("temperature", "top_p", "top_k", "subtalker_temperature") if first.get(k) is not None}
    sampling["max_new_tokens"] = int(first.get("max_new_tokens", 400))
    texts, languages = [i["text"] for i in items], ["Spanish"] * len(items)
    if first.get("reference_wav"):
        prompts = []
        for item in items:
            key = (item["reference_wav"], item["reference_text"])
            if key not in model["prompts"]:
                model["prompts"][key] = tts.create_voice_clone_prompt(ref_audio=key[0], ref_text=key[1])
            prompts += model["prompts"][key]
        return tts.generate_voice_clone(text=texts, language=languages, voice_clone_prompt=prompts, **sampling)
    return tts.generate_voice_design(text=texts, language=languages, instruct=[i["instruct"] for i in items], **sampling)


generate.batched = True


if __name__ == "__main__":
    serve(load, generate)
