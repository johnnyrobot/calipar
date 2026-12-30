"""Pin the public operation, schema and property names."""
import json
import os
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:///./ci_smoke.db")
os.environ.setdefault("DEMO_MODE_ENABLED", "false")

from main import app


def operations(document):
    methods = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}
    return {
        (method.upper(), path)
        for path, item in document["paths"].items()
        for method in item.keys() & methods
    }


def test_openapi_contract():
    snapshot = Path(__file__).with_name("openapi_snapshot.json")
    expected = json.loads(snapshot.read_text(encoding="utf-8"))
    actual = app.openapi()
    differences = []

    def compare(label, before, after):
        if before != after:
            differences.append(
                f"{label}: added {sorted(after - before)}, removed {sorted(before - after)}"
            )

    compare("operations", operations(expected), operations(actual))
    old = expected["components"]["schemas"]
    new = actual["components"]["schemas"]
    compare("schemas", old.keys(), new.keys())
    for name in sorted(old.keys() & new.keys()):
        compare(
            f"{name} properties",
            old[name].get("properties", {}).keys(),
            new[name].get("properties", {}).keys(),
        )

    assert not differences, "\n".join(differences)
