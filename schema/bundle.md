# CAD bundle

A bundle is one directory. Body identity is the mesh name. A rename is one added solid and one removed solid.

| File | Required | Role |
|---|---|---|
| `model.glb` | yes | One named mesh per solid. The pictures and the triangle comparison use this file. |
| `review.json` | yes | Boxes, bores, owners, and the optional fields below. |

`review.json` version 1:

```json
{
  "version": 1,
  "solids": {
    "bracket": {
      "bounds": {"min": [0, 0, 0], "max": [10, 4, 2]},
      "holes": [{"diameter": 6.5}]
    }
  },
  "owners": {"bracket": "frame"},
  "overlaps": [["bracket", "bolt", 0.0]],
  "gaps": [["bracket", "cover", 1.2]],
  "components": {"frame": "source-fingerprint"},
  "parameters": {"pitch": "32 mm"},
  "inputs": [["bracket_bar", "bracket", "cut-diameter", 8.0]],
  "walls": {"pin": [2, 0, 0, 3]},
  "exchanges": {"reconciled": true, "worst_bbox_mm": 0.0}
}
```

`overlaps` and `gaps` are already computed by the producer. This package does not rerun a kernel. `inputs` are literal feature dimensions. `walls` describes a simple axis-aligned cylinder so an unchanged wall can stay gray. `components` and `parameters` let the comment separate an edited source from a body that moved without one.

## Exact files and the GLB

The GLB is a faceted view. It is not required to be the same surface as a STEP file. Each mesh box must lie within 0.33 mm of the box in `review.json`, and the mesh names must be the solid names.

When the producer also commits an exact model, set `exchanges`. `reconciled` must be true and `worst_bbox_mm` must be from 0 through 0.05. A false or missing agreement is refused before a picture is drawn. Omit `exchanges` only for a mesh-only review, and say that in the producer docs. A mesh-only review does not prove that a STEP or native file matches the picture.

The GLB scene is one root and one child node per solid. The root scale is `0.001` on each axis and its rotation is Z-up millimetres into glTF. Child nodes have a name and a mesh, and no extra transform.
