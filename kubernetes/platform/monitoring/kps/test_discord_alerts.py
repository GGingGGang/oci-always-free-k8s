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
    link = "https://jenkins.ggang.cloud/job/services/job/svc-web/job/main/42/"
    failed["annotations"].update(description=link)
    legacy = render(failed)
    assert "파이프라인 실행 중" in legacy and link + "console" in legacy
    failed["annotations"].update(failed_stage="Build & Push", error_log="no space left on device · exit 1")
    text = render(failed, namespace="cicd")
    assert "**실패 단계** `Build & Push`" in text and "**오류 로그** `no space left on device · exit 1`" in text
    assert "[Jenkins 콘솔 열기](" + link + "console)" in text and "먼저 확인" not in text
    assert "실패 단계" in render(failed, waiting)
    assert "콘솔 열기" not in render(*([failed] * 6))
    unsafe = deepcopy(failed)
    unsafe["annotations"].update(description=link.replace(".cloud/", ".cloud.example.org/"),
                                 error_log="bad`\n@everyone" + "🚦" * 500)
    text = render(unsafe)
    assert "example.org" not in text and "@everyone" not in text and "bad`" not in text
    del unsafe["annotations"]["error_log"]
    assert "오류 로그" not in render(unsafe) and "먼저 확인" in render(unsafe)
    scan = deepcopy(failed)
    scan["annotations"].update(failed_stage="Image Scan", error_log="connection refused")
    text = render(scan)
    assert "connection refused" in text and "CRITICAL" not in text and "artifact/" not in text
    scan["annotations"].update(trivy_report="true", error_log="Trivy 검사 정책 위반")
    assert "CRITICAL" not in render(scan) and link + "artifact/trivy-report.html" in render(scan)
    scan["annotations"].update(trivy_critical_count="5", trivy_example_1="CVE-2099-1234 · openssl",
                               trivy_example_2="GHSA-abcd-1234-abcd · @demo/pkg",
                               trivy_example_3="CVE-2099-9999 · curl")
    text = render(scan, namespace="cicd")
    assert "Trivy 취약점으로 빌드 차단" in text and "CRITICAL 5건" in text
    assert text.count("• ") == 3 and "CVE-2099-1234 · openssl" in text
    assert link + "artifact/trivy-report.html" in text and link + "console" in text
    assert "오류 로그" not in text and "Trivy 검사 정책 위반" not in text
    crowded = render(*([scan] * 6))
    assert crowded.count("CRITICAL 5건") == 6 and "CVE-" not in crowded and "artifact/" not in crowded
    scan["annotations"]["description"] = "https://example.org/job/other/42/"
    assert "example.org" not in render(scan) and "artifact/" not in render(scan)
    scan["annotations"]["description"] = link
    scan["status"] = "resolved"
    text = render(scan)
    assert "CRITICAL" not in text and "CVE-" not in text and "artifact/" not in text and "차단" not in text
    failed["status"] = "resolved"
    text = render(failed)
    assert "종료" in text and "성공" not in text and "먼저 확인" not in text
    assert "실패 단계" not in text and "오류 로그" not in text and "콘솔 열기" not in text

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
