"""The tool of the kit's planted verifier: says whether a text file has a line longer than ten characters. Part of the
conformance kit.

    python planted_ruler.py [--with-a-long-line] FILE

It prints `fits N` and exits with status 0, or `too long N` and exits with status 1. A file that starts with `the tool
gives up` makes it exit with status 3 and print nothing: a tool that ends without answering. `--with-a-long-line`
plants a defect: it measures the file as if one long line were added.
"""
import argparse
import pathlib
import sys

if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--with-a-long-line", action="store_true")
    parser.add_argument("file", type=pathlib.Path)
    args = parser.parse_args()
    text = args.file.read_text(encoding="utf-8")
    if text.startswith("the tool gives up"):
        sys.exit(3)
    lines = text.splitlines() + (["a planted line that is too long"] if args.with_a_long_line else [])
    longest = max(map(len, lines), default=0)
    print(f"{'fits' if longest <= 10 else 'too long'} {longest}")
    sys.exit(0 if longest <= 10 else 1)
