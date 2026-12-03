"""Собирает data/edge_cases.json из исходного набора и дополнений.

python -X utf8 scripts/build_edge_cases.py
"""
import argparse
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "datasets" / "source-extra" / "jury_edge_cases.json"
EXTRA = ROOT / "datasets" / "source-extra" / "edge_cases_extra.py"
OUTPUT = ROOT / "data" / "edge_cases.json"


def load_extra(path):
    spec = importlib.util.spec_from_file_location("edge_cases_extra", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_reply(case):
    for text in [case.get("reply")] + case.get("replies", []):
        if text is None:
            continue
        if len(text) > 300 or text.rstrip().endswith(".") or "—" in text or "–" in text:
            raise ValueError(f"{case['id']}: ответ не по правилам чата: {text!r}")


def build(source=SOURCE, extra=EXTRA):
    raw = json.loads(Path(source).read_text(encoding="utf-8"))
    module = load_extra(extra)
    cases = []
    for original in raw["cases"]:
        item = deepcopy(original)
        patch = deepcopy(module.PATCHES.get(item["id"], {}))
        for group_no, phrases in enumerate(patch.pop("add_keywords", [])):
            if group_no < len(item["keywords"]):
                item["keywords"][group_no] = list(dict.fromkeys(item["keywords"][group_no] + phrases))
        item["examples"] += [text for text in patch.pop("add_examples", []) if text not in item["examples"]]
        item["reject_examples"] += [text for text in patch.pop("add_rejects", [])
                                    if text not in item["reject_examples"]]
        item.update(patch)
        item.setdefault("category", item["id"].split("_")[0])
        cases.append(item)
    cases.extend(deepcopy(module.CASES))
    seen = set()
    for item in cases:
        if item["id"] in seen:
            raise ValueError("повтор id: " + item["id"])
        seen.add(item["id"])
        check_reply(item)
        for pattern in item.get("patterns", []) + item.get("exclude_patterns", []):
            re.compile(pattern)
    return {
        "schema_version": 2,
        "language": "ru",
        "description": raw["description"] + " Дополнено ситуациями про вузы, погоду, инъекции и ложные предпосылки.",
        "origin": raw["origin"],
        "keyword_semantics": raw["keyword_semantics"] + " patterns: регулярные выражения по нормализованному тексту.",
        "settings_note": "Флаги ASTANA_SNOW_NOW и USE_SYSTEM_CLOCK находятся в arena/edge.py",
        "cases": cases,
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args(argv)
    data = build()
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    examples = sum(len(case["examples"]) for case in data["cases"])
    rejects = sum(len(case["reject_examples"]) for case in data["cases"])
    print(f"{args.output.name}: ситуаций {len(data['cases'])}, примеров {examples}, контрпримеров {rejects}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
