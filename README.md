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

Private repositories need a user token to put pictures in the comment. The Actions token cannot upload those attachments. Store `CAD_DIFF_ATTACHMENT_TOKEN` on an environment that only the default branch can enter, and pass it only to the comment job. The job uploads a blank image first and continues with real geometry only after an anonymous request gets HTTP 404. A public repository should set `private: "false"` because its images are public and the 404 check would fail.

Leave the token empty to post the text and a link to the review files.

## Use the command

```sh
python3 -m cad_ci compare old/cad new/cad .cache/review \
  --base-commit "$(git rev-parse OLD)" --head-commit "$(git rev-parse NEW)"
```

`python3 -m cad_ci publish` is the comment job. It reads `GITHUB_EVENT_PATH` and the `CAD_CI_*` variables documented in [AGENTS.md](AGENTS.md).

`--cli solidcraft-cli` draws the saved native documents instead of the GLB. The pull-request action does not do that. Use the same SolidCraft version that wrote the files.

## Producers with more than a GLB

If a STEP file or a native file is part of the revision, the producer has to reconcile those exact files before this tool sees them, and record that in `exchanges`. This package will not draw a review that claims the exact files disagree. It will not open the STEP file itself.

A workshop that already checks a reopen report should keep that check, then call this library with `exchanges.reconciled` set from it. The GLB remains the view that is drawn. The reopen check is what ties that view to the exact files.
