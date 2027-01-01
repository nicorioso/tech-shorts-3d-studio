"""Chatterbox Multilingual con los pesos de español latinoamericano, en CPU.

Necesita una muestra de voz: el módulo solo usa voces diseñadas por Qwen3-TTS, no personas reales.
Todo lo que genera lleva la marca de agua inaudible Perth de Resemble AI.
"""
import os

from common import serve


def load(folder, options):
    import torch
    from chatterbox.models.s3gen import S3Gen
    from chatterbox.models.t3 import T3
    from chatterbox.models.t3.modules.t3_config import T3Config
    from chatterbox.models.tokenizers import MTLTokenizer
    from chatterbox.models.voice_encoder import VoiceEncoder
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    from safetensors.torch import load_file
    torch.set_num_threads(int(options.get("threads") or min(8, os.cpu_count() or 4)))
    encoder, t3, decoder = VoiceEncoder(), T3(T3Config.multilingual()), S3Gen()
    encoder.load_state_dict(load_file(folder / "ve.safetensors"))
    t3.load_state_dict(load_file(folder / "t3_es_mx_latam.safetensors"))
    decoder.load_state_dict(load_file(folder / "s3gen_v3.safetensors"), strict=False)
    tokenizer = MTLTokenizer(str(folder / "grapheme_mtl_merged_expanded_v1.json"))
    return ChatterboxMultilingualTTS(t3.eval(), decoder.eval(), encoder.eval(), tokenizer, "cpu")


def generate(model, item, options):
    import torch
    torch.manual_seed(int(item.get("seed", 1)))
    wave = model.generate(item["text"], language_id="es", audio_prompt_path=item["reference_wav"], exaggeration=item.get("exaggeration", 0.5),
                          cfg_weight=item.get("cfg_weight", 0.5), temperature=item.get("temperature", 0.8))
    return wave.squeeze(0).numpy(), model.sr


if __name__ == "__main__":
    serve(load, generate)
