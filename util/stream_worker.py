"""Streamlink reads sensitive arguments from an anonymous stdin pipe, not OS argv."""

import json
import runpy
import sys

if __name__ == "__main__":
    sys.argv = ["streamlink", *json.load(sys.stdin)]
    runpy.run_module("streamlink", run_name="__main__", alter_sys=True)
