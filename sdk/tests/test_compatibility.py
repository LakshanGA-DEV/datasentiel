"""Commands, options and methods of release 1.0 must stay. ``release_1_0.json`` lists them."""

from __future__ import annotations

import argparse
import inspect
import json
from pathlib import Path

from datasentinel import cli, client


def test_nothing_of_release_1_0_is_missing():
    offered = set()

    def walk(parser: argparse.ArgumentParser, prefix: str = "") -> None:
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                for name, sub in action.choices.items():
                    offered.add(f"cli {name}")
                    walk(sub, f"{name} ")
            else:
                offered.add(f"cliopt {prefix}{'/'.join(action.option_strings) or action.dest}")

    walk(cli.parser())
    for name, item in vars(client).items():
        if inspect.isclass(item) and item.__module__ == client.__name__:
            offered |= {f"sdk {name}.{method}" for method in vars(item) if not method.startswith("_")}
    promised = json.loads((Path(__file__).parent / "release_1_0.json").read_text(encoding="utf-8"))
    assert len(promised) > 50
    assert sorted(set(promised) - offered) == []
