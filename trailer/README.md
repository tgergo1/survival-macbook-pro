# Feature trailer

A 71-second film made from `model/osint_sled.blend`. Both screens in it (`screens.py`) are invented, and the sled is a concept that has not been built.

```
pip install bpy==5.3.0 pillow numpy opencv-python-headless       # Python 3.13; also needs ffmpeg and the Inter fonts
SAMPLES=8 PERCENT=85 python trailer/shots.py frames all            # 1,536 frames; --part 0/4 to 3/4 shares them between four processes
python trailer/mix.py audio mix.wav                                # music, narrator and effects, made with ElevenLabs
python trailer/edit.py frames mix.wav trailer.mp4                  # titles, colour, cut
```

- The film is cut on a two-second grid because the music runs at 120 BPM. `SHOTS` in `shots.py` and `CUT` in `edit.py` hold the same times.
- `python trailer/edit.py frames mix.wav out --stills 18,45` writes single pictures to check titles.
- The audio files are not in the repo. `mix.py` lists the names it expects.
- The shots use the sled as it was when the film was made, with the old antenna blade. To render them again, check out commit `159e9cc`; they do not run on the current model with the antenna cover.
- On a 4-core machine without a graphics card the frames take about 4 hours.
