# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = [
#   "parler-tts @ git+https://github.com/huggingface/parler-tts.git@d108732cd577",
#   "soundfile",
#   "protobuf>=5.28",
# ]
# [tool.uv]
# # descript-audiotools (via parler-tts) caps protobuf below 5, but the tokenizer's sentencepiece needs
# # >= 5.28; with 5.28 everything works (tested 2026-11-28), so the cap is overridden.
# override-dependencies = ["protobuf>=5.28"]
# ///
"""Read verses aloud with a local AI voice: AI4Bharat Indic Parler-TTS, the voice "Aryan, slow".

Runs on a member's machine (a Mac with Apple silicon uses its GPU); nothing is sent anywhere. The model
(~3.5 GB) downloads once from Hugging Face, which needs a free account that has accepted the model's
terms (`uvx --from huggingface_hub hf auth login`). This script has its own environment: run it with

    uv run librarian audio todo ET-0002 -n 50          # which verses still need a recording
    uv run scripts/voice/read_aloud.py data/library/audio/todo/ET-0002.json

It writes data/library/audio/<work>/<verse>.m4a and a .json beside it, the layout librarian/audio.py
reads; then `uv run librarian --hosted audio push` sends them to the team's server.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

VOICE = "Aryan, slow"
MODEL = "ai4bharat/indic-parler-tts"
DESCRIPTION = ("Aryan speaks in a slow, calm and clear voice, reciting with a steady rhythm. "
               "The recording is very close, with no background noise.")


def main(todo_path: str) -> None:
    import soundfile as sf
    import torch
    from parler_tts import ParlerTTSForConditionalGeneration
    from transformers import AutoTokenizer

    todo = json.loads(Path(todo_path).read_text(encoding="utf-8"))
    out_root = Path(todo["audio_dir"])
    if not shutil.which("afconvert") and not shutil.which("ffmpeg"):
        raise SystemExit("needs afconvert (macOS) or ffmpeg to make the .m4a files")
    device = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
    t0 = time.time()
    model = ParlerTTSForConditionalGeneration.from_pretrained(MODEL).to(device)
    tok = AutoTokenizer.from_pretrained(MODEL)
    dtok = AutoTokenizer.from_pretrained(model.config.text_encoder._name_or_path)
    d = dtok(DESCRIPTION, return_tensors="pt").to(device)
    print(f"{MODEL} on {device}, loaded in {time.time() - t0:.0f}s; {len(todo['verses'])} verse(s)", flush=True)
    for n, v in enumerate(todo["verses"], 1):
        t = time.time()
        torch.manual_seed(0)                       # the same verse reads the same way every time
        p = tok(v["speak"], return_tensors="pt").to(device)
        audio = model.generate(input_ids=d.input_ids, attention_mask=d.attention_mask,
                               prompt_input_ids=p.input_ids, prompt_attention_mask=p.attention_mask).cpu().numpy().squeeze()
        base = out_root / v["work"] / v["id"].replace("/", "_")
        base.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as td:
            wav = Path(td) / "v.wav"
            sf.write(wav, audio, model.config.sampling_rate)
            m4a = base.with_suffix(".m4a")
            cmd = (["afconvert", "-f", "m4af", "-d", "aac", "-b", "64000", str(wav), str(m4a)] if shutil.which("afconvert")
                   else ["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-c:a", "aac", "-b:a", "64k", str(m4a)])
            subprocess.run(cmd, check=True)
        base.with_suffix(".json").write_text(json.dumps({
            "unit": v["id"], "voice": VOICE, "model": MODEL, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "text": v["iast"], "status": "ai"}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[{n}/{len(todo['verses'])}] {v['id']}: {len(audio) / model.config.sampling_rate:.1f}s in {time.time() - t:.0f}s", flush=True)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
