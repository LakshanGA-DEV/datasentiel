"""What release 1.0 offered must stay. ``release_1_0.json`` lists it."""

from __future__ import annotations

import json
from pathlib import Path

from app.main import app
from datasentinel_engine.anomaly import AnomalyConfig
from datasentinel_engine.drift import DriftConfig
from datasentinel_engine.gate import GatePolicy


def test_nothing_of_release_1_0_is_missing():
    openapi = app.openapi()
    offered = set()
    for path, methods in openapi["paths"].items():
        for method, operation in methods.items():
            offered.add(f"route {method} {path}")
            offered |= {f"param {method} {path} {p['name']}" for p in operation.get("parameters", [])}
    for name, schema in openapi["components"]["schemas"].items():
        offered |= {f"schema {name}.{field}" for field in schema.get("properties", {})}
        offered |= {f"enum {name}.{value}" for value in schema.get("enum", [])}
    for model in (GatePolicy, DriftConfig, AnomalyConfig):
        offered |= {f"setting {model.__name__}.{field}" for field in model.model_fields}
    promised = json.loads((Path(__file__).parent / "release_1_0.json").read_text(encoding="utf-8"))
    assert len(promised) > 500
    assert sorted(set(promised) - offered) == []
