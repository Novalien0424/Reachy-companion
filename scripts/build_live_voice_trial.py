"""Build a voice trial for the robot: `build_live_voice_trial.py PLAN.json OUT.py [TREE [VOICE.json]]`.

PLAN.json is a list of `[label, sentence, seconds to wait after it]`. Needs
macOS `say` (voice Meijia) and ffmpeg. With TREE, the path of a
`reachy_companion/` working tree that has its `.venv`, the trial uses that
tree's Live tool descriptions and backend instructions in place of the
installed ones, so wording can be tried before an install; VOICE.json is a
list of `[old, new]` replacements for the voice prompt. OUT.py is then piped
to the robot: see `live_voice_trial.py`. Keep OUT.py out of Git.
"""
import sys
import gzip
import json
import base64
import pathlib
import tempfile
import subprocess


plan = json.loads(pathlib.Path(sys.argv[1]).read_text())
rows = []
with tempfile.TemporaryDirectory() as d:
    for i, (label, text, wait) in enumerate(plan):
        aiff, raw = f"{d}/{i}.aiff", f"{d}/{i}.raw"
        subprocess.run(["say", "-v", "Meijia", "-r", "160", "-o", aiff, text], check=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", aiff, "-af", "adelay=300,apad=pad_dur=0.4,loudnorm=I=-18:TP=-3", "-ac", "1", "-ar", "16000", "-f", "s16le", raw], check=True)
        rows.append((label, text, wait, base64.b64encode(gzip.compress(pathlib.Path(raw).read_bytes(), 9)).decode()))
override = None
if len(sys.argv) > 3:
    src = pathlib.Path(sys.argv[3]).expanduser()
    out = subprocess.run([str(src / ".venv/bin/python"), "-c", """
import json, sys
sys.path.insert(0, "src")
from reachy_companion.live import behavior, tool_context
print("JSON" + json.dumps({"descriptions": tool_context._DESCRIPTIONS, "parameters": tool_context._PARAMETER_DESCRIPTIONS, "backend": behavior.backend_instructions()}, ensure_ascii=False))
"""], cwd=src, capture_output=True, text=True, check=True).stdout
    override = json.loads(out[out.index("JSON") + 4:])
    override["voice"] = json.loads(pathlib.Path(sys.argv[4]).read_text()) if len(sys.argv) > 4 else []
body = (pathlib.Path(__file__).parent / "live_voice_trial.py").read_text()
filled = "UTTERANCES = " + json.dumps(rows, ensure_ascii=False) + "\nOVERRIDE = json.loads(" + repr(json.dumps(override, ensure_ascii=False)) + ")\n"
blank = "UTTERANCES: list = []  # filled in by the builder\nOVERRIDE: dict | None = None  # filled in by the builder\n"
assert body.count(blank) == 1
out = body.replace(blank, filled)
pathlib.Path(sys.argv[2]).write_text(out)
print(len(rows), "utterances,", len(out) // 1024, "KB")
