# The sled in the browser

`index.html` shows the 3D model, puts it together step by step and plays back a recorded run of the [virtual sled](../../emulator/README.md).
It reads five files that are made, not kept in git:

```bash
python scripts/assemble.py --write     # the order of assembly
python sim/s11_emulator.py             # the recorded run, 6 minutes, needs what emulator/README.md lists
python scripts/export_web.py           # writes sled.glb, steps.json, run.json, heard.json and notes.json to emulator/run/web
cp model/web/index.html emulator/run/web/ && python -m http.server -d emulator/run/web
```
