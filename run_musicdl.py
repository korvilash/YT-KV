"""Punto de entrada para PyInstaller / ejecución directa."""
import sys

from musicdl.app import main

if __name__ == "__main__":
    sys.exit(main())
