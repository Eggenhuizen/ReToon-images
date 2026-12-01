# SPDX-License-Identifier: GPL-2.0-or-later
"""Compile selected production functions without starting the screen or HA."""
import argparse
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile


def function(source, name):
    match = re.search(r"^(?:static )?[A-Za-z_][\w *]*\b" + name + r"\([^;]*?\)\s*\{", source, re.M)
    if not match:
        raise ValueError("function not found: " + name)
    depth = 1
    tokens = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//[^\n]*|/\*.*?\*/|[{}]', re.S)
    for token in tokens.finditer(source, match.end()):
        if token.group() == "{":
            depth += 1
        elif token.group() == "}":
            depth -= 1
            if not depth:
                return source[match.start():token.end()] + "\n"
    raise ValueError("unterminated function: " + name)


def run(source, libraries=()):
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-run", action="store_true", help="cross-compile for a Toon")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="toon-test-") as temp:
        src = Path(temp) / "test.c"
        exe = args.output.resolve() if args.output else Path(temp) / "test"
        src.write_text(source)
        subprocess.run(shlex.split(os.environ.get("CC", "cc")) +
                       ["-std=gnu11", "-D_GNU_SOURCE", "-O2", "-Wall", "-Wextra", "-Wno-unused-function", "-Wno-unused-parameter"] +
                       shlex.split(os.environ.get("CFLAGS", "")) + [str(src), "-o", str(exe)] +
                       shlex.split(os.environ.get("LDFLAGS", "")) + list(libraries), check=True)
        if not args.no_run:
            subprocess.run([str(exe)], check=True)
