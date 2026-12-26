"""Writes the files whose downloads count the handhelds, see py_modules/*/counter.py. The release
on GitHub gets those it does not have yet. One that is there is never replaced: it would count from 0 again."""

import glob
import importlib
import os
import sys

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(root, "py_modules"))
package = os.path.basename(os.path.dirname(glob.glob(os.path.join(root, "py_modules", "*", "counter.py"))[0]))
counter = importlib.import_module(f"{package}.counter")
os.makedirs(sys.argv[1], exist_ok=True)
for model in counter.models():
    with open(os.path.join(sys.argv[1], f"{model}.txt"), "w") as f:
        f.write(f"counted: {model}\n")
