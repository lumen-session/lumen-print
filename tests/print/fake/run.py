"""run.py PROGRAM: lumen-print on the fake module of this folder; FAKE_PRINT names what it holds (see its scene)."""
import importlib.machinery, importlib.util, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lumen_printers      # the program then finds this one already loaded


def load(path):
    loader = importlib.machinery.SourceFileLoader("print_program", path)
    program = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(program)
    return program


if __name__ == "__main__":
    program = load(sys.argv.pop(1))
    sys.exit(program.main())
