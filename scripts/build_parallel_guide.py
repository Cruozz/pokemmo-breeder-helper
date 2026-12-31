"""Build the offline 平行五通 guide (assets/parallel-guide) from its editable sources.

The reader only loads ``reader-data.js`` (one frozen JSON object) and checks ``manifest.json``.
Edit the readable files in ``parallel-guide-src/`` instead:

    guide.json          manifest fields, regions, items, ports and content sources
    phases/NN-<id>.json one file per phase: the phase card, its route plan and every detailed
                        step together with that step's screenshots, map annotations and key shots
    atlas.json          map images shared by all phases
    map-notes.json      default point notes for atlas maps
    route-guides.json   community route maps for confusing caves

Step ``id`` values are the reader's progress keys; keep them when editing so saved progress survives.

    python scripts/build_parallel_guide.py            rebuild reader-data.js and manifest.json
    python scripts/build_parallel_guide.py --check    fail if either file is out of date
    python scripts/build_parallel_guide.py --webp     convert PNG/JPG screenshots and maps to WebP
    python scripts/build_parallel_guide.py --extract  recreate the sources from reader-data.js
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "assets" / "parallel-guide"
SOURCE = ROOT / "parallel-guide-src"
HEAD = ("(function(){const freeze=x=>{if(x&&typeof x==='object'){Object.values(x).forEach(freeze);"
        "Object.freeze(x);}return x;};Object.defineProperty(window,'guideData',{value:freeze(")
TAIL = "),writable:false,configurable:false});})();\n"
GUIDE_KEYS = ("source", "regions", "team", "utility", "items")
TAIL_KEYS = ("travelPorts", "contentSources")
MANIFEST_KEYS = ("edition", "date", "source", "draft_sha256")
NOT_LISTED = {"manifest.json"}
RASTER = {".png", ".jpg", ".jpeg"}


class GuideError(Exception):
    pass


# ---------------------------------------------------------------- readable JSON
def _scalar(value) -> bool:
    return not isinstance(value, (dict, list))


def _inline(value) -> bool:
    """Numbers and coordinate pairs stay on one line; short scalar lists too."""
    if not isinstance(value, list):
        return False
    if all(isinstance(item, (int, float)) and not isinstance(item, bool) for item in value):
        return True
    if all(isinstance(item, list) and all(isinstance(x, (int, float)) for x in item) for item in value):
        return True
    return all(_scalar(item) for item in value) and len(json.dumps(value, ensure_ascii=False)) <= 90


def _pretty(value, level: int = 0) -> str:
    pad, inner = "  " * level, "  " * (level + 1)
    if isinstance(value, dict) and value:
        rows = [f"{inner}{json.dumps(key, ensure_ascii=False)}: {_pretty(item, level + 1)}" for key, item in value.items()]
        return "{\n" + ",\n".join(rows) + "\n" + pad + "}"
    if isinstance(value, list) and value and not _inline(value):
        return "[\n" + ",\n".join(inner + _pretty(item, level + 1) for item in value) + "\n" + pad + "]"
    return json.dumps(value, ensure_ascii=False, separators=(", ", ": "))


def _write_text(path: Path, text: str) -> bool:
    data = text.encode("utf-8")
    if path.is_file() and path.read_bytes() == data:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return True


def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise GuideError(f"{path.relative_to(ROOT)}：{error}") from error


# ---------------------------------------------------------------- sources -> data
def _phase_files(source: Path) -> list[Path]:
    files = sorted((source / "phases").glob("*.json"))
    if not files:
        raise GuideError("parallel-guide-src/phases 里没有阶段文件")
    return files


def assemble(source: Path = SOURCE) -> tuple[dict, dict]:
    """Return (guideData, manifest header) built from the source tree."""
    guide = _read(source / "guide.json")
    data = {key: guide[key] for key in GUIDE_KEYS}
    data.update(phases=[], detailGuides={}, docxScreenshots={}, docxScreenshotTotal=guide["docxScreenshotTotal"],
                routeGuides=_read(source / "route-guides.json"), keyShots={})
    data.update({key: guide[key] for key in TAIL_KEYS})
    plans, visuals, step_notes = {}, {}, {}
    for path in _phase_files(source):
        record = _read(path)
        phase = record["phase"]
        pid = phase["id"]
        if pid in plans:
            raise GuideError(f"阶段编号重复：{pid}")
        steps, shots, notes, keys = [], [], {}, {}
        for index, step in enumerate(record["detailGuides"]):
            step = dict(step)
            shots.append(step.pop("visuals"))
            if "mapNotes" in step:
                notes[str(index)] = step.pop("mapNotes")
            if "keyShots" in step:
                keys[str(index)] = step.pop("keyShots")
            steps.append(step)
        data["phases"].append(phase)
        data["detailGuides"][pid] = steps
        data["docxScreenshots"][pid] = record["docxScreenshots"]
        if keys:
            data["keyShots"][pid] = keys
        plans[pid], visuals[pid], step_notes[pid] = record["routePlans"], shots, notes
    data.update(routePlans=plans, atlas=_read(source / "atlas.json"), stepVisuals=visuals,
                stepMapNotes=step_notes, mapNotes=_read(source / "map-notes.json"))
    return data, {key: guide["manifest"][key] for key in MANIFEST_KEYS}


def _asset_paths(value, found: set[str]) -> set[str]:
    if isinstance(value, dict):
        for item in value.values():
            _asset_paths(item, found)
    elif isinstance(value, list):
        for item in value:
            _asset_paths(item, found)
    elif isinstance(value, str) and value.startswith("assets/"):
        found.add(value)
    return found


def validate(data: dict, site: Path = SITE) -> list[str]:
    """Raise on anything the reader would break on; return non-fatal warnings."""
    problems = []
    phases = data["phases"]
    orders = [phase["order"] for phase in phases]
    if orders != list(range(1, len(phases) + 1)):
        problems.append(f"阶段 order 必须按文件顺序从 1 连续编号：{orders}")
    regions = {region["id"] for region in data["regions"]}
    seen_steps = set()
    for phase in phases:
        pid = phase["id"]
        if phase["region"] not in regions:
            problems.append(f"{pid}：未知地区 {phase['region']}")
        steps = data["detailGuides"][pid]
        for index, step in enumerate(steps):
            if not step.get("id"):
                problems.append(f"{pid} 第 {index + 1} 步缺少 id")
            elif step["id"] in seen_steps:
                problems.append(f"步骤 id 重复：{step['id']}")
            seen_steps.add(step.get("id"))
            if step.get("baseIndex") != index:
                problems.append(f"{step.get('id')}：baseIndex 应为 {index}")
            visual = data["stepVisuals"][pid][index]
            maps = visual.get("maps", [])
            images = maps + visual.get("shots", [])
            if "visualOrder" in visual:
                ids = [image.get("visualId") for image in images]
                order = visual["visualOrder"]
                if not all(ids) or len(set(ids)) != len(ids) or len(order) != len(ids) or set(order) != set(ids):
                    problems.append(f"{step.get('id')}：visualOrder 应包含每张配图且不重复")
            if "trail" in step:
                stops = step["trail"]
                if not stops or not step.get("action", "").strip():
                    problems.append(f"{step.get('id')}：分段路线缺少正文或路段")
                if {s["map"] for s in stops if "map" in s} != {m["id"] for m in maps}:
                    problems.append(f"{step.get('id')}：分段路线与本步地图不匹配")
                for i, stop in enumerate(stops, 1):
                    if "frame" in stop:
                        frame = stop["frame"]
                        if (not stop.get("map") or not isinstance(frame, list) or len(frame) != 4
                                or not all(isinstance(n, (int, float)) and n >= 0 for n in frame)
                                or not (0 < frame[2] <= 100 - frame[0] and 0 < frame[3] <= 100 - frame[1])):
                            problems.append(f"{step.get('id')} 路段 {i}：地图预览范围无效")
                    lines = stop.get("lines")
                    path = stop.get("path")
                    valid_steps = isinstance(lines, list) and lines and all(isinstance(v, str) and v.strip() for v in lines)
                    valid_path = isinstance(path, list) and len(path) >= 2 and all(isinstance(v, str) and v.strip() for v in path)
                    if not stop.get("title") or not valid_steps or not (stop.get("map") or valid_path):
                        problems.append(f"{step.get('id')} 路段 {i}：需要标题、走法和地图或地标顺序")
            for ref in maps:
                if ref["id"] not in data["atlas"]:
                    problems.append(f"{step.get('id')}：地图 {ref['id']} 不在 atlas.json")
        for point in phase["route"]:
            if any(not 0 <= value < len(steps) for value in point["guideIndices"]):
                problems.append(f"{pid}：地图节点 {point['name']} 指向不存在的步骤 {point['guideIndices']}")
    missing = sorted(path for path in _asset_paths(data, set()) if not (site / path).is_file())
    problems += [f"缺少图片：{path}" for path in missing]
    if problems:
        raise GuideError("\n".join(problems))
    used = _asset_paths(data, set())
    unused = sorted(str(path.relative_to(site)).replace("\\", "/") for path in (site / "assets").rglob("*")
                    if path.is_file() and path.suffix.lower() in RASTER | {".webp"}
                    and str(path.relative_to(site)).replace("\\", "/") not in used)
    return [f"未被引用的图片：{path}" for path in unused]


def reader_data(data: dict) -> str:
    return HEAD + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + TAIL


def manifest(data: dict, header: dict, site: Path = SITE, reader: str | None = None) -> str:
    files = []
    for path in sorted(site.rglob("*")):
        relative = str(path.relative_to(site)).replace("\\", "/")
        if not path.is_file() or relative in NOT_LISTED:
            continue
        content = reader.encode("utf-8") if reader is not None and relative == "reader-data.js" else path.read_bytes()
        files.append({"path": relative, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()})
    payload = {**header, "phases": len(data["phases"]),
               "steps": sum(len(steps) for steps in data["detailGuides"].values()), "files": files}
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def build(check: bool = False, source: Path = SOURCE, site: Path = SITE) -> list[str]:
    data, header = assemble(source)
    warnings = validate(data, site)
    reader = reader_data(data)
    outputs = {site / "reader-data.js": reader, site / "manifest.json": manifest(data, header, site, reader)}
    if check:
        stale = [path.name for path, text in outputs.items()
                 if not path.is_file() or path.read_bytes() != text.encode("utf-8")]
        if stale:
            raise GuideError("攻略输出与源文件不一致，请运行 python scripts/build_parallel_guide.py："
                             + "、".join(stale))
        return warnings
    for path, text in outputs.items():
        _write_text(path, text)
    return warnings


# ---------------------------------------------------------------- data -> sources
def load_reader(site: Path = SITE) -> dict:
    text = (site / "reader-data.js").read_text(encoding="utf-8")
    if not text.startswith(HEAD) or not text.endswith(TAIL):
        raise GuideError("reader-data.js 不是本脚本生成的格式")
    return json.loads(text[len(HEAD):-len(TAIL)])


def extract(site: Path = SITE, source: Path = SOURCE) -> int:
    data = load_reader(site)
    old_manifest = json.loads((site / "manifest.json").read_text(encoding="utf-8"))
    guide = {"manifest": {key: old_manifest[key] for key in MANIFEST_KEYS},
             **{key: data[key] for key in GUIDE_KEYS},
             "docxScreenshotTotal": data["docxScreenshotTotal"],
             **{key: data[key] for key in TAIL_KEYS}}
    written = [_write_text(source / "guide.json", _pretty(guide) + "\n"),
               _write_text(source / "atlas.json", _pretty(data["atlas"]) + "\n"),
               _write_text(source / "map-notes.json", _pretty(data["mapNotes"]) + "\n"),
               _write_text(source / "route-guides.json", _pretty(data["routeGuides"]) + "\n")]
    for path in (source / "phases").glob("*.json"):
        path.unlink()
    for phase in data["phases"]:
        pid = phase["id"]
        steps = []
        for index, step in enumerate(data["detailGuides"][pid]):
            step = {**step, "visuals": data["stepVisuals"][pid][index]}
            if str(index) in data["stepMapNotes"][pid]:
                step["mapNotes"] = data["stepMapNotes"][pid][str(index)]
            if str(index) in data["keyShots"].get(pid, {}):
                step["keyShots"] = data["keyShots"][pid][str(index)]
            steps.append(step)
        record = {"phase": phase, "routePlans": data["routePlans"][pid], "detailGuides": steps,
                  "docxScreenshots": data["docxScreenshots"][pid]}
        written.append(_write_text(source / "phases" / f"{phase['order']:02d}-{pid}.json", _pretty(record) + "\n"))
    return sum(written)


# ---------------------------------------------------------------- WebP
def _encode_webp(path: Path) -> tuple[bytes, str]:
    """Lossy quality 85; palette-like maps keep lossless when it is barely larger."""
    from io import BytesIO
    from PIL import Image

    with Image.open(path) as image:
        image.load()
        has_alpha = image.mode in {"RGBA", "LA"} or (image.mode == "P" and "transparency" in image.info)
        image = image.convert("RGBA" if has_alpha else "RGB")
    lossy, lossless = BytesIO(), BytesIO()
    image.save(lossy, "WEBP", quality=85, method=6)
    image.save(lossless, "WEBP", lossless=True, quality=90, method=4)
    if lossless.tell() <= lossy.tell() * 1.15:
        return lossless.getvalue(), "lossless"
    return lossy.getvalue(), "q85"


def _rename_paths(value, renamed: dict[str, str]):
    if isinstance(value, dict):
        return {key: _rename_paths(item, renamed) for key, item in value.items()}
    if isinstance(value, list):
        return [_rename_paths(item, renamed) for item in value]
    return renamed.get(value, value) if isinstance(value, str) else value


def convert_webp(site: Path = SITE, source: Path = SOURCE) -> dict:
    images = sorted(path for path in (site / "assets").rglob("*") if path.suffix.lower() in RASTER)
    renamed, before, after, modes = {}, 0, 0, {"lossless": 0, "q85": 0}
    for path in images:
        encoded, mode = _encode_webp(path)
        target = path.with_suffix(".webp")
        if target.exists():
            raise GuideError(f"目标已存在：{target.relative_to(site)}")
        target.write_bytes(encoded)
        before += path.stat().st_size
        after += len(encoded)
        modes[mode] += 1
        renamed[str(path.relative_to(site)).replace("\\", "/")] = str(target.relative_to(site)).replace("\\", "/")
    json_files = [source / "guide.json", source / "atlas.json", source / "map-notes.json", source / "route-guides.json",
                  *_phase_files(source), site / "assets" / "atlas" / "manifest.json"]
    for path in json_files:
        if path.is_file():
            _write_text(path, _pretty(_rename_paths(_read(path), renamed)) + "\n")
    for path in images:
        path.unlink()
    return {"images": len(images), "before": before, "after": after, **modes}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true", help="只检查，不写文件")
    action.add_argument("--webp", action="store_true", help="把 PNG/JPG 配图转成 WebP 并更新引用")
    action.add_argument("--extract", action="store_true", help="从 reader-data.js 重新生成源文件")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.extract:
            print(f"已写入 {extract()} 个源文件")
            return 0
        if args.webp:
            report = convert_webp()
            print(f"WebP：{report['images']} 张，{report['before'] / 2**20:.1f} MB → {report['after'] / 2**20:.1f} MB"
                  f"（无损 {report['lossless']}，有损 {report['q85']}）")
        for warning in build(check=args.check):
            print("提示：" + warning)
        print("攻略输出已是最新" if args.check else "已生成 reader-data.js 与 manifest.json")
        return 0
    except GuideError as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
