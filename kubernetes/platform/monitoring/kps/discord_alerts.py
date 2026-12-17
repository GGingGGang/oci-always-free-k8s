"""Build the Discord fields of the GitOps AlertmanagerConfig from the Korean catalog."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import textwrap

import yaml

HERE = Path(__file__).resolve().parent
APP = HERE.parents[1] / "argocd/apps/kps.yaml"
CONFIG = HERE / "alertmanager-config.yaml"
CATALOG = HERE / "alertmanager-ko.yaml"
TEMPLATE = HERE / "discord.tmpl"
START = "          # BEGIN discord_alerts.py"
END = "          # END discord_alerts.py"
EXTERNAL = {"JenkinsBuildFailed"}


def read(path):
    return path.read_text(encoding="utf-8")


def rules_from_chart(archive=None):
    spec = yaml.safe_load(read(APP))["spec"]
    src = spec["sources"][0]
    version = src["targetRevision"]
    if not archive:
        # Isolate Helm from the user's configured aliases and stale indexes.
        with tempfile.TemporaryDirectory() as temp:
            subprocess.run(["helm", "pull", src["chart"], "--repo", src["repoURL"],
                            "--version", version, "--destination", temp,
                            "--repository-cache", str(Path(temp) / "cache"),
                            "--repository-config", str(Path(temp) / "repositories.yaml")], check=True)
            return rules_from_chart(Path(temp) / f"{src['chart']}-{version}.tgz")
    archive = Path(archive).resolve()
    info = yaml.safe_load(subprocess.check_output(["helm", "show", "chart", str(archive)]))
    if (info["name"], info["version"]) != (src["chart"], version):
        raise ValueError(f"Expected {src['chart']} {version}")
    root = HERE.parents[3]
    cmd = ["helm", "template", "kps", str(archive), "-n", spec["destination"]["namespace"],
           "--api-versions", "monitoring.coreos.com/v1",
           "--api-versions", "monitoring.coreos.com/v1/PrometheusRule"]
    for value_file in src["helm"]["valueFiles"]:
        cmd.extend(["-f", str(root / value_file.removeprefix("$values/"))])
    manifests = yaml.safe_load_all(subprocess.check_output(cmd))
    rules = [r for doc in manifests if doc and doc["kind"] == "PrometheusRule"
             for group in doc["spec"]["groups"] for r in group["rules"] if "alert" in r]
    if not rules:
        raise ValueError("No alerting rules rendered")
    return version, rules


def severity(rule):
    return rule.get("labels", {}).get("severity", "none")


def catalog_for(rules):
    catalog = yaml.safe_load(read(CATALOG))
    missing = ({r["alert"] for r in rules} | EXTERNAL) - catalog.keys()
    if missing:
        raise ValueError("Missing translations: " + ", ".join(sorted(missing)))
    for name, item in catalog.items():
        if set(item) != {"title", "description", "action"}:
            raise ValueError(f"{name}: expected title, description and action")
        details = item["description"]
        if isinstance(details, dict):
            levels = {severity(r) for r in rules if r["alert"] == name}
            if levels - details.keys():
                raise ValueError(f"{name}: missing severity {sorted(levels - details.keys())}")
            details = details.values()
        else:
            details = [details]
        for value in [item["title"], item["action"], *details]:
            if not isinstance(value, str) or not re.search("[가-힣]", value) or "\n" in value:
                raise ValueError(f"{name}: expected single-line Korean text")
    return catalog


def quote(text):
    return json.dumps(text, ensure_ascii=False)


def lookup(catalog, *, full):
    lines = []
    for i, (name, entry) in enumerate(sorted(catalog.items())):
        branch = "if" if not i else "else if"
        code = [f'{branch} eq $name {quote(name)}', '$title = ' + quote(entry["title"])]
        if full:
            detail = entry["description"]
            if isinstance(detail, dict):
                for j, (level, message) in enumerate(sorted(detail.items())):
                    code += [('else ' if j else '') + 'if eq $level ' + quote(level),
                             '$detail = ' + quote(message)]
                code.append("end")  # Unknown severity retains the source annotation.
            else:
                code.append('$detail = ' + quote(detail))
            code.append('$action = ' + quote(entry["action"]))
        lines.append("".join("{{- " + step + " -}}" for step in code))
    return "\n".join([*lines, "{{- end -}}"])


def generate(source, catalog, version, rules):
    # Only replace the marked fields. Never reserialize routes or webhook references.
    if source.count(START) != 1 or source.count(END) != 1:
        raise ValueError("Expected exactly one generated Discord section")
    before, rest = source.split(START)
    _, after = rest.split(END)
    # Require review of changed thresholds even when alert names stay the same.
    facts = sorted((r["alert"], severity(r), str(r.get("for", "")), str(r["expr"]),
                    r.get("annotations", {}).get("summary", "")) for r in rules)
    checksum = hashlib.sha256(json.dumps(facts).encode()).hexdigest()
    fields = read(TEMPLATE).strip()
    for marker, full in [("@@TITLES@@", False), ("@@MESSAGES@@", True)]:
        if fields.count(marker) != 1:
            raise ValueError(f"Expected exactly one {marker}")
        fields = fields.replace("      " + marker, textwrap.indent(lookup(catalog, full=full), "      "))
    block = f"{START} (kps {version}, rules {checksum})\n{textwrap.indent(fields, ' ' * 10)}\n{END}"
    return before + block + after


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chart", help="Local archive matching the Argo CD chart version")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check translations and GitOps output")
    mode.add_argument("--write", action="store_true", help="Regenerate the Discord fields")
    args = parser.parse_args()
    version, rules = rules_from_chart(args.chart)
    catalog = catalog_for(rules)
    source = read(CONFIG)
    result = generate(source, catalog, version, rules)
    if source != result:
        if args.check:
            sys.exit("Stale Discord config. Review rule changes and run discord_alerts.py --write")
        CONFIG.write_bytes(result.encode("utf-8"))
    names = {r["alert"] for r in rules}
    print(f"KPS {version}: {len(rules)} rules, {len(names)} alert names, {len(catalog)} translations")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError, yaml.YAMLError) as error:
        sys.exit(str(error))
