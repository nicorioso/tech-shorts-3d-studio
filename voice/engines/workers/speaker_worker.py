"""Parecido de timbre entre tomas (coseno entre huellas de voz). Mide constancia, no calidad.

  speaker_worker.py carpeta_modelo_chatterbox salida.json toma1.wav toma2.wav ...
"""
import json
import sys
from pathlib import Path


def main():
    import librosa
    import numpy
    from chatterbox.models.voice_encoder import VoiceEncoder
    from safetensors.torch import load_file
    encoder = VoiceEncoder()
    encoder.load_state_dict(load_file(Path(sys.argv[1]) / "ve.safetensors"))
    encoder.eval()
    files = sys.argv[3:]
    waves = [librosa.load(f, sr=16000, mono=True)[0] for f in files]
    prints = encoder.embeds_from_wavs(waves, sample_rate=16000)
    prints = prints / numpy.linalg.norm(prints, axis=1, keepdims=True)
    table = (prints @ prints.T).round(3).tolist()
    Path(sys.argv[2]).write_text(json.dumps({"files": [Path(f).stem for f in files], "similarity": table}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
