"""run.py PROGRAM: lumen-print on the fake module of this folder; FAKE_PRINT names what it holds (see its scene)."""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import lumen_printers      # the program then finds this one already loaded
from helpers import load


if __name__ == "__main__":
    program = load(sys.argv.pop(1))
    sys.exit(program.main())
