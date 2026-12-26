"""Ask an audio-understanding model what a clip sounds like. usage: hear.py MODEL file.mp3 [more files]"""
import json, sys
sys.path.insert(0, "tools/art")
import orc
model = sys.argv[1]
Q = ("You are checking a sound effect for a toddler's animal toy. Listen and answer in JSON with keys: "
     "heard (10 words: what the sound actually is), animal (best guess of the animal or thing, one word), "
     "speech (true if any human speech or words), music (true if any music), "
     "scary (0-3, 3 = would frighten a two-year-old), clean (true if no noise, hum, clicks or cut-off), "
     "count (how many separate calls you hear). Do not guess from the file name; judge only the audio.")
for f in sys.argv[2:]:
    fmt = f.rsplit(".", 1)[-1]
    msg = [{"role": "user", "content": [{"type": "text", "text": Q},
           {"type": "input_audio", "input_audio": {"data": orc.b64file(f), "format": fmt}}]}]
    r = orc.chat(model, msg, est=0.01, _note="hear", temperature=0)
    print(f.rsplit("/", 1)[-1], "=>", r["choices"][0]["message"]["content"].strip().replace("\n", " ")[:400], flush=True)
