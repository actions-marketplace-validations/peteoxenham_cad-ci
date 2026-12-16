"""Read-only comparison of two committed assemblies. No external packages or feature replay."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile

from . import surface
from .checks import bundle, diff as fit_diff, mesh_check, pretty, require
from .comment import comment, frames, revision


def mesh_signatures(model, names):
    """Hash each candidate's triangles, independent of material, vertex IDs and facet order."""
    out = {}

    def visit(name, coords, indices):
        if name not in names:
            return
        pts = [coords[i:i+3].tobytes() for i in range(0, len(coords), 3)]
        tris = [b"".join(sorted(pts[j] for j in indices[i:i+3])) for i in range(0, len(indices), 3)]
        out[name] = hashlib.sha256(b"".join(sorted(tris))).digest()

    mesh_check(model["glb"], model["solids"], visit=visit)
    return out


def edited(before, after):
    return sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))


def agreed(model):
    """A producer that ships exact files must say they were reconciled before a GLB is reviewed."""
    block = model.get("exchanges")
    if not block:
        return
    require(block.get("reconciled") is True, "native and STEP exchange were not reconciled")
    error = block.get("worst_bbox_mm")
    require(type(error) in (int, float) and 0 <= error <= 0.05, "exchange bounds disagree")


def compare(before, after):
    agreed(before)
    agreed(after)
    delta = fit_diff(before, after)
    sources = edited(before["components"], after["components"])
    old, new = before["parameters"], after["parameters"]
    params = [[k, old.get(k), new.get(k)] for k in edited(old, new)]
    common = before["solids"].keys() & after["solids"].keys()
    candidates = common.difference(delta["bounds"], delta["bores"])
    delta["shape"] = edited(mesh_signatures(before, candidates), mesh_signatures(after, candidates))
    changed = {}
    for reason in ("added", "removed", "bounds", "bores", "shape"):
        for name in delta[reason]:
            changed.setdefault(name, []).append(reason)
    groups = {}
    for name, reasons in sorted(changed.items()):
        component = (after if name in after["owners"] else before)["owners"][name]
        groups.setdefault(component, {})[name] = reasons
    # A contact change may involve a stationary neighbour. Don't flag it as a moved body.
    return dict(diff=delta, groups=dict(sorted(groups.items())), edited=sources,
                dimensions=surface.dimensions(before, after, groups),
                unexpected=sorted(set(groups).difference(sources)) if not params else [],
                parameters=params, fingerprints=edited(before["fingerprints"], after["fingerprints"]),
                mesh_compared=len(candidates))


def camera(before, after, names):
    """One fixed lens enclosing the union of both poses, including additions and deletions."""
    boxes = [m["solids"][n]["bounds"] for m in (before, after) for n in names if n in m["solids"]]
    lo = [min(b["min"][i] for b in boxes) for i in range(3)]
    hi = [max(b["max"][i] for b in boxes) for i in range(3)]
    target = [(a+b)/2 for a,b in zip(lo,hi)]
    # Place the long horizontal axis across the frame. Width is 1.5 times height.
    yaw = -1.00 if hi[1]-lo[1] >= hi[0]-lo[0] else -.57
    fov, pitch = .55, .84
    return dict(target=target, yaw=yaw, pitch=pitch, fov=fov,
                distance=max(1, 1.86 * math.dist(hi,lo)))


def snapshot(cli, model, visible, lens, target, color, *, context=False):
    """Draw the saved design. The visibility command changes only the in-memory view."""
    args = [cli, "snapshot"]
    hidden = sorted(model["solids"].keys() - visible)
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "view.json"
        if context:
            for n in hidden:
                args += ["--body", n+":opacity=0"]
        else:
            script.write_text(json.dumps({"commands": [
                {"command": "browser.visibility", "params": {"folder": "all", "visible": False}},
                {"command": "browser.visibility", "params": {"items": sorted(visible), "visible": True}}]}))
            args += [str(script), "--in"]
        args += [str(model["sc"]), "--out", str(target), "--camera", json.dumps(lens),
                 "--width", "1080", "--height", "720", "--no-grid", "--no-axes"]
        for n in sorted(visible):
            args += ["--body", f"{n}:opacity=1,color=#{color}"]
        subprocess.run(args, check=True, timeout=840, env=dict(os.environ, SOLIDCRAFT_GPU="cpu"))
        require(target.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"), "snapshot did not produce a PNG")


def draw(cli, data, before, after, out, title="CAD"):
    if not cli:
        return surface.draw(data, before, after, out)
    # Optional local comparison of whole bodies in the saved native documents.
    groups = data["groups"]
    shots = []
    for component in frames(data):
        names = set(groups[component]) if component else set().union(*groups.values())
        lens = camera(before, after, names)
        views = {"component": component, "camera": lens, "sides": []}
        for model in (before, after):
            present = names.intersection(model["solids"])
            views["sides"].append(bool(present))
            if present:
                shots.append((model, present, lens, len(data["views"]), len(views["sides"])-1))
        data["views"].append(views)
    if not shots:
        return
    persist(out, data, title)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(snapshot, cli, m, names, lens, out/f"{index}-{side}.png",
                               ("b3bccb","6acec4")[side]) for m,names,lens,index,side in shots]
        for job in results:
            job.result()
        if len(groups) == 1 and data["views"][0]["sides"][1]:
            names = set(next(iter(groups.values()))) & after["solids"].keys()
            lens = data["views"][0]["camera"]
            context = dict(lens, yaw=-.66, pitch=.72, distance=lens["distance"]*1.22)
            snapshot(cli, after, names, context, out/"context.png", "45aca9", context=True)
            data["context"] = True


def persist(folder, data, title="CAD"):
    (folder/"manifest.json").write_text(pretty(data), encoding="utf-8")
    (folder/"comment.md").write_text(comment(data, title=title), encoding="utf-8")


def execute(before, after, base, head, cli, out, title="CAD"):
    """Compare two loaded assemblies and write the manifest even when drawing fails."""
    out.mkdir(parents=True, exist_ok=False)
    data = dict(version=1, base=revision(base), head=revision(head), status="comparison-failed", views=[])
    persist(out, data, title)
    data.update(compare(before, after), status="render-failed")
    persist(out, data, title)
    draw(cli, data, before, after, out, title)
    data["status"] = "complete"
    persist(out, data, title)


def run(base, head, cli, out, *, base_commit=None, head_commit=None, title="CAD"):
    """Compare two bundle directories. Commit IDs are labels stored in the manifest."""
    execute(bundle(base), bundle(head), base_commit or "0" * 40, head_commit or "1" * 40, cli, out, title)
