"""Piper y Kokoro: modelos ONNX ligeros en CPU."""
from common import serve


def load(folder, options):
    if options["engine"] == "piper":
        from piper import PiperVoice
        return PiperVoice.load(str(folder / options["model"]))
    from kokoro_onnx import Kokoro
    return Kokoro(str(folder / "kokoro-v1.0.onnx"), str(folder / "voices-v1.0.bin"))


def generate(model, item, options):
    import numpy
    if options["engine"] == "piper":
        from piper import SynthesisConfig
        controls = SynthesisConfig(length_scale=1 / item.get("speed", 1.0), noise_scale=item.get("noise_scale"), noise_w_scale=item.get("noise_w"))
        chunks = list(model.synthesize(item["text"], syn_config=controls))
        return numpy.concatenate([c.audio_float_array for c in chunks]), chunks[0].sample_rate
    return model.create(item["text"], voice=options["voice"], speed=item.get("speed", 1.0), lang="es-419")


if __name__ == "__main__":
    serve(load, generate)
