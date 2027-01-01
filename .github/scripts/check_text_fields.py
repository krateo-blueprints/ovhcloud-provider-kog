#!/usr/bin/env python3
"""Order the chart with text the upstream chart can't take, and with text it can. Only the first must be refused, and for its text.

    python3 -I .github/scripts/check_text_fields.py chart, or config-chart     (after helm dependency update)
"""
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

LINES = ["a\nb", "a\rb", "a\u0085b", "a\u2028b", "a\u2029b", "a\u007fb"]
REASONS = ("does not match pattern", "a text field ", "the name of a label ")
KEY = ""
SETTINGS = "config" in sys.argv[1]
BASE = {"projectId": "ci"} if SETTINGS else {}
FIELDS = ["resourceGroup", "configurationName", "tokenSecretName", "serviceAccountSecretName"] if SETTINGS else ["resourceGroup"]
REFUSED = []
ACCEPTED = [("resourceGroup", "example.org"), ("resourceGroup", "ovhcloud.krateo.io")]
if SETTINGS:
    ACCEPTED += [("tokenSecretName", "123"), ("serviceAccountSecretName", ""), ("configurationName", "a: b"), ("refreshInterval", "15m"), ("kinds", ["KubernetesCluster", "PostgreSQLService"])]


def order(chart, path, value):
    if path.endswith("[]"):
        path, value = path[:-2], [value]
    elif path.endswith("{}"):
        path, value = path[:-2], {value: "1"}
    values = json.loads(json.dumps(BASE))
    at = values
    *parents, last = (KEY + path).split("/")
    for key in parents:
        at = at.setdefault(key, {})
    at[last] = value
    return subprocess.run(["helm", "template", "demo", chart, "-n", "demo", "-f", "-"], input=json.dumps(values), capture_output=True, text=True)


def main(chart):
    refused = [(path, text) for path in FIELDS for text in LINES] + REFUSED
    with ThreadPoolExecutor(4) as pool:
        bad = list(pool.map(lambda x: order(chart, *x), refused))
        good = list(pool.map(lambda x: order(chart, *x), ACCEPTED))
    wrong = [f"{path} = {ascii(value)} must be refused for its text: {got.stderr[:300]}" for (path, value), got in zip(refused, bad)
             if not got.returncode or not any(reason in got.stderr for reason in REASONS)]
    wrong += [f"{path} = {ascii(value)} must work: {got.stderr[:300]}" for (path, value), got in zip(ACCEPTED, good) if got.returncode]
    print("\n".join(wrong + [f"{chart}: {len(refused)} refused and {len(ACCEPTED)} accepted orders, {len(wrong)} wrong"]))
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
