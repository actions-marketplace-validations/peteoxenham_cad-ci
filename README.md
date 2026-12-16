# cad-ci

Compare two revisions of a named CAD assembly and post the result on a pull request. The comparison reads committed files. It does not rebuild the model and it does not decide that a part may be made.

## What a comment shows

- Solids added, removed, or changed in box, bore, or mesh.
- Edited components, shared dimensions, and bodies that changed without either.
- Reported gaps and overlap volumes that moved.
- Before and after pictures. Coral is a former surface, teal is a revised surface, and gray matches. That legend is at the end of the comment.
- Literal feature dimensions when the bundle includes them.

The depth match is 0.001 mm along the view. It hides rendering noise. Faceting can still add or hide a small change. A gray cylinder wall is used only when both revisions describe the same simple cylinder and both meshes pass the wall test. A picture is not a measured fit.

## Use the action

The bundle format is [schema/bundle.md](schema/bundle.md). Copy [templates/cad-review.yml](templates/cad-review.yml) and [templates/cad-comment.yml](templates/cad-comment.yml). Pin both `uses` lines to the same commit. Set the bundle path.

The comparison job is read-only. The comment job runs from the default branch after that job finishes. It rebuilds the comment from the manifest. It does not post Markdown written by the pull request.

Private repositories need a user token to put pictures in the comment. The Actions token cannot upload those attachments. Store `CAD_CI_ATTACHMENT_TOKEN` on an environment that only the default branch can enter, and pass it only to the comment job. The template names that environment `cad-ci`. The job uploads a blank image first and continues with real geometry only after an anonymous request gets HTTP 404. A public repository should set `private: "false"` because its images are public and the 404 check would fail.

Leave the token empty to post the text and a link to the review files.

## What the tool checks

Every review reconciles `model.glb` with `review.json`. The mesh names are the solid names, and each mesh box must lie within 0.33 mm of the reported box. The pictures, the triangle comparison, and the bore and distance lists come from those two files.

A STEP file or a SolidCraft document is an exact model. Opening one and comparing its solids takes the kernel that wrote it. This package has no kernel, and the pull-request job does not run one. Record that kernel result in `exchanges`. `reconciled` must be true and `worst_bbox_mm` must be from 0 through 0.05, or the picture is refused. A producer that already reopens those files copies the result from its reopen report. Leave `exchanges` out only for a mesh review, and say so in that project's docs. A mesh review makes no claim that a STEP file matches the picture.

## Use the command

```sh
python3 -m cad_ci compare old/cad new/cad .cache/review \
  --base-commit "$(git rev-parse OLD)" --head-commit "$(git rev-parse NEW)"
```

`python3 -m cad_ci publish` is the comment job. It reads `GITHUB_EVENT_PATH` and the `CAD_CI_*` variables documented in [AGENTS.md](AGENTS.md).

`--cli` is the path of a local SolidCraft executable, for example `solidcraft-cli`. SolidCraft screenshots the saved native documents, and those screenshots replace the drawings made from the GLB. Use the same SolidCraft version that saved the files. This is a local view for a machine that has SolidCraft. The pull-request job leaves the flag unset and reviews the mesh.
