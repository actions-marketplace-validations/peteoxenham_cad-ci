"""Matched surface views of the already checked SolidCraft export. No CAD kernel."""
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import struct
import subprocess
import tempfile
import zlib

from .checks import CODE, mesh_check, read, require
from .comment import INPUTS, frames

# Mesh depth matching is along the viewing ray. This is a display threshold, never a fit tolerance.
EPSILON_MM = .001
WIDTH, HEIGHT = 1080, 720


def inputs(ops):
    """Match a named primitive and owner only once. Skip expressions, tool travel and inferred sizes."""
    rows = []
    for op in ops:
        p, kind = op["params"], op["command"]
        name, action = p.get("name"), p.get("operation")
        if not isinstance(name, str) or not CODE.fullmatch(name):
            continue
        owner = p.get("body_name") or p.get("body")
        if not owner and isinstance(p.get("targets"), list) and len(p["targets"]) == 1:
            owner = p["targets"][0]
        if not isinstance(owner, str) or not CODE.fullmatch(owner):
            continue
        fields = {}
        if kind == "solid.box" and action == "new":
            fields = {f:"box-"+f for f in ("length", "width", "height")}
        elif kind == "solid.cylinder" and action in ("new", "cut"):
            role = "cut" if action == "cut" else "cylinder"
            fields = {f:role+"-"+f for f in ("diameter", "radius")}
            if action == "new":
                fields["height"] = "cylinder-height"
        elif kind == "solid.extrude" and action == "new":
            fields = {"distance":"extrusion"}
        elif kind == "solid.fillet":
            fields = {"radius":"fillet"}
        elif kind == "solid.chamfer":
            fields = {"distance":"chamfer"}
        for field, key in fields.items():
            v = p.get(field)
            if type(v) in (int, float) and abs(v) < 1e9 and math.isfinite(v):
                rows.append(((name, owner, key), v))
    counts = Counter(key for key, _ in rows)
    return {k:v for k,v in rows if counts[k] == 1}


def cylinder_walls(ops):
    """Outer walls of named, axis-aligned cylinders with at most one bevel operation."""
    def literal(v):
        return type(v) in (int, float) and -1e9 < v < 1e9

    def cylinder(p):
        axis, base = p.get("axis"), p.get("base")
        if not (isinstance(axis,list) and isinstance(base,list) and len(axis)==len(base)==3
                and all(map(literal,axis)) and axis.count(0)==2):
            return
        i = next(j for j,v in enumerate(axis) if v)
        x, y = base[(i+1)%3], base[(i+2)%3]
        radius = p.get("radius",p.get("diameter"))
        # Never resolve a PR expression. The axial span comes from the export.
        if (abs(axis[i])==1 and literal(x) and literal(y) and literal(radius) and radius>0
                and ("radius" in p) != ("diameter" in p)):
            return i, x, y, radius if "radius" in p else radius/2

    fields = {"name","body_name","operation","base","axis","height","radius","diameter"}
    walls, beveled, blocked = {}, set(), set()
    for op in ops:
        p, kind = op["params"], op["command"]
        if kind == "appearance.assign":
            continue
        name = p.get("body_name")
        if (kind == "solid.cylinder" and p.get("operation") == "new"
                and "height" in p and p.keys() <= fields
                and isinstance(name,str) and CODE.fullmatch(name) and name == p.get("name")
                and name not in walls and (spec := cylinder(p))):
            walls[name] = spec
            continue
        name, edges = p.get("body"), p.get("edges")
        if (kind == "solid.chamfer" and isinstance(name,str) and name in walls
                and p.keys() <= {"body","distance","edges","name"}
                and name not in beveled and literal(p.get("distance")) and p["distance"]>0
                and isinstance(edges,list) and 1<=len(edges)<=2):
            beveled.add(name)
            continue
        # A reference anywhere else can split, cut or transform a wall.
        pending = [p]
        while pending:
            value = pending.pop()
            if isinstance(value,dict):
                pending.extend(value.values())
            elif isinstance(value,list):
                pending.extend(value)
            elif isinstance(value,str) and value in walls:
                blocked.add(value)
    return {name:wall for name,wall in walls.items() if name not in blocked}


def dimensions(before, after, groups):
    """Literal authoring dimensions. A feature dimension need not equal a finished size."""
    old, new = before.get("inputs", {}), after.get("inputs", {})
    owners = {n:k for k,group in groups.items() for n in group}
    changed = defaultdict(list)
    for key in sorted(old.keys() & new.keys()):
        name, owner, field = key
        a, b = old[key], new[key]
        if owner in owners and abs(a-b) >= 1e-6:
            changed[(owners[owner], field, a, b)].append([owner, name])
    order = list(INPUTS)
    return [dict(component=k, field=f, before=a, after=b, features=changed[k,f,a,b])
            for k,f,a,b in sorted(changed, key=lambda x:(x[0],order.index(x[1]),*x[2:]))]


def write_mesh(path, model, ids):
    """Flat typed arrays with numeric IDs. The child never reads either checkout or any PR code."""
    with path.open("wb") as out:
        for name, (xyz, indices, normals) in mesh_check(model["glb"], model["solids"]).items():
            require(all(map(math.isfinite, normals)), "nonfinite normals")
            out.write(struct.pack("<III", ids[name], len(xyz), len(indices)))
            out.write(xyz)
            out.write(normals)
            out.write(indices)


def png(rgb):
    """Fixed-size RGB raster with no external metadata."""
    def chunk(tag, raw):
        return struct.pack(">I",len(raw)) + tag + raw + struct.pack(">I", zlib.crc32(tag+raw))
    stride = WIDTH*3
    require(len(rgb) == HEIGHT*stride, "incomplete surface image")
    header = struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 2, 0, 0, 0)
    scan = b"".join(b"\0"+rgb[i:i+stride] for i in range(0,len(rgb),stride))
    return (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",header)+
            chunk(b"IDAT",zlib.compress(scan))+chunk(b"IEND",b""))


def render(tmp, ids, sides, out, *, across, context=False, detail=False, walls=None):
    # All paths and flags are controlled by the trusted comparator.
    job = dict(ids=sorted(ids), sides=list(sides), epsilon=EPSILON_MM,
               azimuth=-2.43 if across else -1.03, elevation=.48 if context else .39,
               fill=.58 if context else .86, context=context, detail=detail)
    if walls:
        job["walls"] = {i:walls[i] for i in job["ids"] if i in walls}
    script = Path(__file__).resolve().with_suffix(".cjs")
    raw = subprocess.check_output(["node", str(script)], cwd=tmp, timeout=120,
                                  input=json.dumps(job).encode())
    size = WIDTH*HEIGHT*3
    require(len(raw)==len(sides)*size, "wrong frame count")
    for i, filename in enumerate(sides.values()):
        (out/filename).write_bytes(png(raw[i*size:(i+1)*size]))
    return read(tmp/"camera.json")


def draw(data, before, after, out):
    if not data["groups"]:
        return
    ids = {name:i+1 for i,name in enumerate(sorted(before["solids"].keys() | after["solids"].keys()))}
    walls = {ids[n]:spec for n,spec in before.get("walls",{}).items()
             if n in ids and after.get("walls",{}).get(n)==spec}
    groups = data["groups"]
    data["surface_mm"] = EPSILON_MM
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        write_mesh(tmp/"before.bin", before, ids)
        write_mesh(tmp/"after.bin", after, ids)
        for i,component in enumerate(frames(data)):
            names = set(groups[component]) if component else set().union(*groups.values())
            bounds = [m["solids"][n]["bounds"] for m in (before,after) for n in names if n in m["solids"]]
            dx,dy = [max(b["max"][k] for b in bounds)-min(b["min"][k] for b in bounds) for k in (0,1)]
            chosen = [ids[n] for n in names]
            present = [bool(names.intersection(m["solids"])) for m in (before, after)]
            sides = {j:f"{i}-{j}.png" for j in (0,1) if present[j]}
            lens = render(tmp, chosen, sides, out, across=dy>=dx, walls=walls)
            data["views"].append(dict(component=component, camera=lens, sides=present))
            if len(groups) != 1 or not present[1]:
                continue
            data["context_view"] = render(tmp, chosen, {1:"context.png"}, out, across=dy>=dx,
                                          context=True, walls=walls)
            data["context"] = True
            # Isolate a subtle change that may be concealed in the assembly.
            candidates = [n for n in sorted(names) if groups[component][n] in (["shape"],["bores"])]
            if candidates:
                name = min(candidates, key=lambda n:groups[component][n]!=["shape"])
                data["detail_view"] = render(tmp,[ids[name]],{1:"detail.png"},out,
                                             across=False,detail=True,walls=walls)
                data["detail"] = name
