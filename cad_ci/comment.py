"""Rebuild review Markdown from a narrow vocabulary on both sides of the PR trust boundary."""
import re

from .checks import CODE, ID, TITLE, array, code, require, scalar, unique

MARK = "<!-- cad-ci -->"
# The first reviews used this marker. An update still finds that comment and replaces it.
PREVIOUS = "<!-- cad-diff -->"
MAX_PAIRS = 3
INPUTS = {
    "cut-diameter":"Cut diameter", "cut-radius":"Cut radius",
    "box-length":"Box length", "box-width":"Box width", "box-height":"Box height",
    "cylinder-diameter":"Cylinder diameter", "cylinder-radius":"Cylinder radius",
    "cylinder-height":"Cylinder height", "extrusion":"Extrusion distance",
    "fillet":"Fillet radius", "chamfer":"Chamfer distance",
}
SHA = re.compile("[0-9a-f]{40}")
VALUE = re.compile(r"[-a-zA-Z0-9 .*/+()^_]{1,80}")
REASONS = {"added":"added", "removed":"removed", "bores":"bores", "bounds":"bounds", "shape":"mesh only"}
ASSET = re.compile(r"https://github\.com/user-attachments/assets/[a-fA-F0-9]{8}-(?:[a-fA-F0-9]{4}-){3}[a-fA-F0-9]{12}")


def revision(value):
    return code(value, "commit", SHA)


def frames(data):
    groups = sorted(data["groups"], key=lambda k:(k not in data["unexpected"], k))
    return groups if len(groups) <= MAX_PAIRS else [None, *groups[:MAX_PAIRS]]


def image_names(data):
    """Never take a relative path or destination URL from the archive."""
    if data["status"] != "complete":
        return []
    views = data["views"]
    components = frames(data)
    require(len(views) == len(components), "incomplete view list")
    names = []
    for i,(view,k) in enumerate(zip(views, components)):
        sides = view["sides"]
        require(view["component"] == k and len(sides) == 2 and all(type(b) is bool for b in sides)
                and any(sides), "bad comparison pair")
        names.extend(f"{i}-{side}.png" for side,b in enumerate(sides) if b)
    if data.get("context") is True:
        require(len(views) == 1 and views[0]["sides"][1], "unexpected context")
        names.append("context.png")
    if "detail" in data:
        name = code(data["detail"], "detail solid")
        require(len(views)==1 and data.get("context") is True and "surface_mm" in data and
                data["groups"][components[0]].get(name) in (["shape"], ["bores"]), "invalid close-up")
        names.append("detail.png")
    return names


def tag(x, pattern=CODE):
    return "`" + code(x, "name", pattern) + "`"


def labels(items):
    return ", ".join(tag(i) for i in items[:20]) + (" and more" if len(items) > 20 else "")


def amount(x):
    return "—" if x is None else f"{scalar(x,'distance'):.4g}"


def dimensions(data):
    """Show model inputs separately from checked distances and detected holes."""
    groups = data["groups"]
    rows = []
    for row in array(data.get("dimensions", []), "feature edits", False):
        k, field = code(row["component"], "component", ID), row["field"]
        require(k in groups and field in INPUTS, "unknown feature or component")
        a,b = (scalar(row[x],"feature input") for x in ("before","after"))
        owners = array(row["features"], "features")
        for body, name in owners:
            require(code(body) in groups[k], "unrelated feature")
            code(name, "feature")
        detail = tag(owners[0][1])
        if len(owners)>1:
            detail += f" + {len(owners)-1}"
        if len(rows)<8:
            rows.append(f"{INPUTS[field]} | {a:.7g} | {b:.7g} | {b-a:+.6g} | {detail}")
    if not rows:
        return []
    extra = len(data["dimensions"])-len(rows)
    return ["", "**Model inputs · mm**", "",
            "Feature | Before | After | Δ | First matching operation",
            "--- | ---: | ---: | ---: | ---", *rows,
            *(["",f"{extra} more input changes in the manifest."] if extra else [])]


def interfaces(data):
    """Summarize changes to reported pairs, leaving the full unrounded lists in the manifest."""
    delta = data["diff"]
    gaps = array(delta["distances"], "gaps", False)
    counts = [(len(array(delta[k+"_intersections"],"intersections",False)), label)
              for k,label in (("new","new"),("resolved","resolved"),("changed","volume changed"))]
    total = sum(n for n,_ in counts)
    result = [f"Recorded gaps changed **{len(gaps)}** · Intersections " +
              " / ".join(f"**{n}** {s}" for n,s in counts)]
    if not total and not gaps:
        return result
    pairs = []
    for k,label in (("new","New overlap"),("resolved","Resolved overlap"),("changed","Volume changed")):
        for a,b in delta[k+"_intersections"][:10]:
            pairs.append(f"- {label} · {tag(a)} / {tag(b)}")
    for a,b,old,new in gaps[:10]:
        pairs.append(f"- {tag(a)} / {tag(b)} · {amount(old)} → {amount(new)} mm")
    result += ["", "<details><summary>Interface changes</summary>", "", *pairs]
    if len(pairs) < total+len(gaps):
        result.append("- More pairs in the manifest.")
    return [*result,"","</details>"]


def comment(data, urls=None, *, link=None, notice=None, title="CAD"):
    """Ignore all artifact Markdown, prose, colors, labels, links and file paths."""
    base, head = revision(data["base"]), revision(data["head"])
    status = data["status"]
    require(data["version"] == 1 and status in ("complete","comparison-failed","render-failed"),
            "unknown review format")
    lines = [MARK, "### " + code(title, "title", TITLE), "", f"`{base[:10]}` → `{head[:10]}`", ""]
    if notice:
        lines += [notice,""]
    if status == "comparison-failed":
        lines += ["**Comparison unavailable.** Check the run before relying on this review."]
    else:
        groups = data["groups"]
        require(type(groups) is dict and len(groups) <= 500, "invalid groups")
        count = sum(len(g) for g in groups.values())
        edited = array(data["edited"], "edited", False)
        unexpected = array(data["unexpected"], "unexpected", False)
        params = array(data["parameters"], "parameters", False)
        require(set(unexpected) <= groups.keys(), "unknown flagged component")
        unique(edited, "component")
        if status == "render-failed":
            lines += ["**Rendering failed.** The comparison below is available without pictures.", ""]
        if count:
            lines += [f"**{count} changed solid{'s' if count != 1 else ''}** · " +
                      f"{len(groups)} component{'s' if len(groups)!=1 else ''}"]
        else:
            lines += ["No changes detected in named solid bounds, bores or mesh triangles."]
        if edited:
            lines += ["", "**Edited components** " + labels(edited)]
        if params:
            lines += ["", "**Shared dimensions**", ""]
            for k,old,new in params[:25]:
                before,after = ["—" if v is None else tag(v,VALUE) for v in (old,new)]
                lines.append(f"- {tag(k)} · {before} → {after}")
        if unexpected:
            lines += ["", "**Unexpected changes** " + labels(unexpected) +
                      " · No corresponding component or shared dimension edit."]
        names = image_names(data)
        if urls is None:
            urls = {n:n for n in names}  # Relative to comment.md in the downloaded review.
        else:
            require(not urls or set(urls) == set(names), "incomplete attachments")
            for url in urls.values():
                code(url, "attachment", ASSET)
        views = frames(data)
        surface = "surface_mm" in data
        epsilon = None
        if surface:
            epsilon = scalar(data["surface_mm"], "display threshold")
            require(0 < epsilon <= .1, "bad display threshold")
        if urls and None in views:
            omitted = len(groups) - MAX_PAIRS
            lines += ["",f"Overview includes all changed solids. {omitted} component pairs omitted."]
        rows = 0
        for key in views + sorted(set(groups)-set(views)):
            title = "Overview" if key is None else code(key, "component", ID)
            suffix = " · Unexpected" if key in unexpected else ""
            if key and key not in edited and params:
                suffix = " · Unedited component, shared dimensions changed"
            if rows < 90 or key in views:
                lines += ["", f"#### {title}{suffix}", ""]
            if urls and key in views:
                i = views.index(key)
                cells = [f"![{title} {name}]({urls[fn]})" if fn in urls else "Absent"
                         for name,fn in (("before",f"{i}-0.png"),("after",f"{i}-1.png"))]
                lines += ["Before | After",":---:|:---:", " | ".join(cells),""]
                if urls.get("detail.png"):
                    lines += [f"Detail · {tag(data['detail'])} | In the assembly · after",
                              ":---:|:---:",
                              f"![Changed surface]({urls['detail.png']}) | ![Assembly]({urls['context.png']})", ""]
                if surface and len(groups)==1:
                    lines += dimensions(data) + [""]
            if key:
                require(type(groups[key]) is dict and groups[key], "empty change")
                fold = surface and rows < 90
                if fold:
                    lines += [f"<details><summary>Named solids · {len(groups[key])}</summary>", ""]
                for name,why in groups[key].items():
                    unique(array(why,"changes"))
                    note = ", ".join(REASONS[reason] for reason in why)
                    if rows < 90:
                        lines.append(f"- {tag(name)} · {note}")
                    rows += 1
                if fold:
                    lines += ["","</details>"]
        if not (urls and surface and len(groups)==1):
            lines += dimensions(data)
        if rows > 90:
            lines += ["", f"{rows-90} additional solids in the manifest."]
        if urls.get("context.png") and not urls.get("detail.png"):
            lines += ["", "<details><summary>In the assembly · after</summary>", "",
                      f"![Assembly context]({urls['context.png']})", "", "</details>"]
        lines += ["", *interfaces(data)]
        if surface and urls and epsilon is not None:
            lines += ["", "Coral shows former surfaces. Teal shows revised surfaces. Gray areas match.",
                      f"Mesh depth matching threshold · {epsilon:g} mm. Faceting can affect small changes."]
    if link:
        lines += ["", "[Review files and run log]("+link+")"]
    lines += ["","Reference CAD only. This comparison cannot verify physical fit or authorize fabrication."]
    result = "\n".join(lines)
    require(len(result) <= 60000, "oversize review")
    return result
