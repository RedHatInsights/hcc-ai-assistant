# HCC assistant PR review

The GitHub Actions workflow adapts UIEAGENTS-5157's code and architecture review, report, gate, and comment to the assistant repository. It runs the model only for ready, same-repository PRs targeting the default branch. The workflow checks out trusted base code and fetches PR commits as Git objects. The reviewer reads the merge-base diff as text and runs Cursor CLI in sandboxed Ask mode with an isolated temporary workspace and the diff passed as evidence in the prompt. A separate job updates the bot's PR comment after checking that the reviewed commit is still current.

## Configure GitHub Actions

- Set the repository variable `PR_REVIEW_ENABLED` to `true` to opt in. Leave it unset until the model and secret are configured.
- `PR_REVIEW_MODEL` defaults to `cursor-grok-4.6-high`, as in UIEAGENTS-5157. Set the variable to another approved Cursor model if needed.
- Store an approved Cursor CI key as the Actions secret `CURSOR_API_KEY`, matching the masked variable used in UIEAGENTS-5157. Prefer a key issued for this repository. Cursor receives the review rubric and PR diff.
- The workflow uses GitHub-hosted Ubuntu runners, Python 3, Git, the GitHub CLI, and HTTPS to GitHub and Cursor. The installer verifies the pinned Linux x64 archive against the checksum used in UIEAGENTS-5157. It uses the runner's default TLS trust and a job-scoped `GITHUB_TOKEN` for the comment. This repository is public, so the review can fetch PR objects without persisted Git credentials.

A successful model response produces `review.md` and `review.json` as workflow artifacts. Both scores must be at least 8/10 and the review must have no high or critical findings. A complete report is uploaded before applying the gate, so findings remain visible even when the review job fails. Diff size is limited to 120,000 bytes. Missing configuration, oversized diffs, failed requests, and invalid responses fail the review job. The model review does not run application tests or replace human approval.

## Validate

Run these checks locally or inspect the workflow's validation job when review tooling changes.

```bash
python3 scripts/review/check_skills.py
python3 -m unittest discover -s scripts/review -v
```

Once the workflow is on the default branch and opted in, open a temporary ready PR in this repository with a small, non-sensitive change. Check the reviewed head, report, gate, and bot comment. Push another test commit and confirm the same comment is updated. Close the temporary PR without merging.

## Temporary post-merge smoke test

This documentation-only change exercises the live PR review workflow on a signed commit. This test PR should be closed without merging.

This follow-up commit checks that the workflow updates the existing review comment for the new head.
