#!/usr/bin/env python3
import os, sys
# Asegura que el directorio del proyecto esté primero en sys.path
sys.path.insert(0, os.path.dirname(__file__))

import argparse
from app.app import ScannerApp

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dev", type=int, default=None, help="Índice de /dev/videoN (0,1,2...)")
    args = parser.parse_args()
    ScannerApp(dev_index=args.dev)

if __name__ == "__main__":
    main()

