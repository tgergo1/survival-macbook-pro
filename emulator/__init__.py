"""The virtual sled. The small sums in whole.py are slower with several threads, and the radios need the cores."""
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
