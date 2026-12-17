"""Exercise the deployed YAML with synthetic alerts and amtool, without a webhook."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import tempfile

import yaml

from discord_alerts import CONFIG, catalog_for, generate, read, rules_from_chart, severity


def verify_drift(version, rules, catalog):
    for name, level in (("FutureAlert", "warning"), ("NodeFilesystemAlmostOutOfSpace", "future")):
        try:
            catalog_for([*rules, {"alert": name, "labels": {"severity": level}}])
        except ValueError as error:
            assert name in str(error)
        else:
            raise AssertionError(f"Missing translation passed: {name} ({level})")
    source = read(CONFIG)
    assert generate(source, catalog, version, rules) == source, "Regenerate Discord templates"
    changed = deepcopy(rules)
    changed[0]["expr"] = "vector(0)"
    assert generate(source, catalog, version, changed) != source


def alert(name, level="warning", *, closed=False, **labels):
    return {
        "status": "resolved" if closed else "firing",
        "labels": {"alertname": name, "severity": level, **labels},
        "annotations": {"summary": "Original summary", "description": "Original details"},
        "startsAt": "2026-12-17T14:08:00Z",
        "endsAt": "2026-12-17T14:26:00Z" if closed else "0001-01-01T00:00:00Z",
    }


def renderer(directory, amtool):
    receivers = yaml.safe_load(read(CONFIG))["spec"]["receivers"]
    cfg = next(r for r in receivers if r["name"] == "discord")["discordConfigs"][0]
    templates = [f'{{{{ define "{field}" }}}}{cfg[field]}{{{{ end }}}}'
                 for field in ("title", "message")]
    (directory / "preview.tmpl").write_text("\n".join(templates), encoding="utf-8")

    def render(*alerts, namespace="build"):
        data = {"groupLabels": {"namespace": namespace}, "alerts": alerts}
        (directory / "input.json").write_text(json.dumps(data), encoding="utf-8")
        output = subprocess.check_output([
            amtool, "template", "render", "--template.glob=preview.tmpl",
            r'--template.text={{ template "title" . }}{{ "\n" }}{{ template "message" . }}',
            "--template.data=input.json",
        ], cwd=directory, timeout=20).decode("utf-8").strip()
        title, message = output.split("\n", 1)
        assert title and len(title.encode("utf-16-le")) <= 256 * 2
        assert message and len(message.encode("utf-16-le")) <= 4096 * 2
        assert "<no value>" not in output and "<nil>" not in output
        return output

    return render


def verify(render, rules, catalog):
    for rule in rules:
        name, level = rule["alert"], severity(rule)
        case = alert(name, level, namespace="build", pod="example-0")
        url = rule["annotations"]["runbook_url"]
        case["annotations"]["runbook_url"] = url
        text = render(case)
        entry = catalog[name]
        detail = entry["description"]
        expected = detail[level] if isinstance(detail, dict) else detail
        assert entry["title"] in text.splitlines()[0], name
        assert expected in text and entry["action"] in text, (name, level)
        assert url in text and "Original summary" not in text, name

    pod = "services-svc-core-main-1-mcl4d-hsvvx-6lz09"
    waiting = alert("KubePodNotReady", pod=pod)
    example = render(waiting)
    assert "svc-core #1" in example and "build/" + pod in example
    failed = alert("JenkinsBuildFailed", service="svc-web", build="42")
    assert "svc-web #42" in render(failed, namespace="cicd")
    failed["status"] = "resolved"
    text = render(failed)
    assert "종료" in text and "성공" not in text and "먼저 확인" not in text

    unknown = alert("Unmapped")
    assert "Original summary" in render(unknown, namespace="")
    del unknown["annotations"]["summary"]
    assert "Original details" in render(unknown)
    unknown["annotations"] = {}
    assert "상세 정보 없음" in render(unknown)
    assert "Original summary" in render(alert("NodeFilesystemAlmostOutOfSpace", "other"))

    cleared = alert("KubePodNotReady", pod="previous", closed=True)
    disk = alert("NodeFilesystemAlmostOutOfSpace", "critical", instance="node-1", mountpoint="/")
    text = render(cleared, waiting, disk)
    assert "발생 2건 · 종료 1건" in text
    assert text.index("node-1") < text.index(pod) < text.index("previous")
    assert text.count("먼저 확인") == 2
    many = render(*([waiting] * 8 + [disk]))
    assert "9건 중 6건" in many and many.count(pod) == 5 and "node-1" in many
    long = alert("🚦" * 200, pod="🚦" * 200, container="🚦" * 200)
    long["annotations"] = {"summary": "🚦" * 800, "runbook_url": "https://example.org"}
    assert "example.org" not in render(long)
    render(*([long] * 6))
    print(example)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chart", help="Local KPS chart archive")
    parser.add_argument("--amtool", default="amtool", help="amtool binary on PATH or absolute path")
    args = parser.parse_args()
    version, rules = rules_from_chart(args.chart)
    catalog = catalog_for(rules)
    verify_drift(version, rules, catalog)
    with tempfile.TemporaryDirectory() as tmp:
        verify(renderer(Path(tmp), args.amtool), rules, catalog)
    print(f"PASS: {len(rules)} KPS rules + Jenkins, fallback, grouping and size checks")
