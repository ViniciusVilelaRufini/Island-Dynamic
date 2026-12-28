"""Runs apart from the island: turns text into the voice "Dora" (Kokoro), on this PC.

It needs other versions of some libraries than the island does, hence its own process.
In: one JSON text per line. Out: for each sentence, its size in bytes (4 bytes) and 24 kHz 16-bit sound; size 0 ends it.
"""
import json
import os
import re
import struct
import sys
from pathlib import Path


def sentences(text: str) -> list[str]:
    """Sentence by sentence, so the first is heard soon; very short ones sound better joined to the next."""
    parts: list[str] = []
    for piece in re.split(r"(?<=[.!?;:])\s+", text.strip()):
        if parts and len(parts[-1]) < 25:
            parts[-1] += " " + piece
        elif piece:
            parts.append(piece)
    if parts and len(parts[0]) > 45 and (cut := re.search(r"(?<=.{15}),\s", parts[0])):  # the first sound comes sooner
        parts[0:1] = [parts[0][:cut.start() + 1], parts[0][cut.end():]]
    return parts


def main() -> None:
    folder = Path(sys.argv[1])
    out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)  # a library that prints must not spoil the sound
    sys.path.insert(0, str(folder / "programas"))
    import numpy as np
    from kokoro_onnx import Kokoro
    voice = Kokoro(str(folder / "kokoro-v1.0.onnx"), str(folder / "voices-v1.0.bin"))
    for line in sys.stdin:
        for sentence in sentences(json.loads(line)):
            try:
                sound, _ = voice.create(sentence, voice="pf_dora", speed=1.0, lang="pt-br")
            except Exception:
                continue  # one unreadable sentence must not silence the others
            sound = np.concatenate([sound, np.zeros(3600, sound.dtype)])
            data = (np.clip(sound * 1.4, -1, 1) * 32767).astype(np.int16).tobytes()
            out.write(struct.pack("<I", len(data)) + data)
            out.flush()
        out.write(struct.pack("<I", 0))
        out.flush()


if __name__ == "__main__":
    main()
