# Security

Report a vulnerability privately to the repository owner. Do not open a public issue with a proof of concept against a private consumer, and do not attach a real CAD file.

The comparison job must stay free of secrets. The publish job must run the workflow definition from the default branch, refuse a fork, and rebuild the comment from the manifest. A token used for image attachments belongs on an environment limited to that branch. It must not be a repository secret that a pull-request job can read.

Private pictures are uploaded only after a synthetic image returns HTTP 404 to an anonymous request. If that check is inconclusive, the pictures stay in the workflow artifact.
