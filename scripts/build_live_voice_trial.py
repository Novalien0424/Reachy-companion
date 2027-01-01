"""Build a voice trial for the robot: `build_live_voice_trial.py PLAN.json OUT.py [TREE [VOICE.json]]`.

PLAN.json is a list of `[label, sentence, seconds to wait after it]`, or
`{"say": that list, "facts": [made-up memories, newest first]}`. Needs
macOS `say` (voice Meijia) and ffmpeg. With TREE, the path of a
`reachy_companion/` working tree that has its `.venv`, the trial uses that
tree's Live tool descriptions and backend instructions in place of the
installed ones, so wording can be tried before an install; VOICE.json is a
list of `[old, new]` replacements for the voice prompt, and with `facts` the
session starts with that tree's memory text. OUT.py is then piped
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
facts = []
if isinstance(plan, dict):
    plan, facts = plan["say"], plan.get("facts", [])
rows = []
with tempfile.TemporaryDirectory() as d:
    for i, (label, text, wait) in enumerate(plan):
        aiff, raw = f"{d}/{i}.aiff", f"{d}/{i}.raw"
        subprocess.run(["say", "-v", "Meijia", "-r", "160", "-o", aiff, text], check=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", aiff, "-af", "adelay=300,apad=pad_dur=0.4,loudnorm=I=-18:TP=-3", "-ac", "1", "-ar", "16000", "-f", "s16le", raw], check=True)
        rows.append((label, text, wait, base64.b64encode(gzip.compress(pathlib.Path(raw).read_bytes(), 9)).decode()))
override = None
brief = ""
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
    if facts:
        out = subprocess.run([str(src / ".venv/bin/python"), "-c", """
import json, sys, tempfile
sys.path.insert(0, "src")
from reachy_companion.memory import add_memory_fact, memory_brief
with tempfile.TemporaryDirectory() as home:
    for fact in reversed(json.loads(sys.argv[1])):
        add_memory_fact(home, fact)
    print("JSON" + json.dumps(memory_brief(home), ensure_ascii=False))
""", json.dumps(facts)], cwd=src, capture_output=True, text=True, check=True).stdout
        brief = json.loads(out[out.index("JSON") + 4:])
body = (pathlib.Path(__file__).parent / "live_voice_trial.py").read_text()
filled = "UTTERANCES = " + json.dumps(rows, ensure_ascii=False) + "\nOVERRIDE = json.loads(" + repr(json.dumps(override, ensure_ascii=False)) + ")\nFACTS = " + json.dumps(facts, ensure_ascii=False) + "\nBRIEF = " + json.dumps(brief, ensure_ascii=False) + "\n"
blank = "UTTERANCES: list = []  # filled in by the builder\nOVERRIDE: dict | None = None  # filled in by the builder\nFACTS: list = []  # filled in by the builder: made-up shared memories, newest first\nBRIEF: str = \"\"  # filled in by the builder: the tree's startup memory text for FACTS\n"
assert body.count(blank) == 1
out = body.replace(blank, filled)
pathlib.Path(sys.argv[2]).write_text(out)
print(len(rows), "utterances,", len(out) // 1024, "KB")
