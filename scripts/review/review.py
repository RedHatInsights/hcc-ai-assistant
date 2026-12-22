"""Review a Git diff and render a GitHub report without giving the model tools."""

import argparse
import html
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / ".agents/skills/hcc-pr-review/SKILL.md"
MAX_DIFF_BYTES = 120_000
MAX_RESPONSE_BYTES = 256_000
SEVERITIES = ("low", "medium", "high", "critical")
MARKER = "<!-- hcc-pr-review -->"

FINDING_SCHEMA = {
    "type": "object",
    "properties": {
        "severity": {"type": "string", "enum": list(SEVERITIES)},
        "path": {"type": "string"},
        "line": {"type": "integer", "minimum": 1},
        "issue": {"type": "string"},
        "fix": {"type": "string"},
    },
    "required": ["severity", "path", "line", "issue", "fix"],
}
REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "code_score": {"type": "integer", "minimum": 1, "maximum": 10},
        "architecture_score": {"type": "integer", "minimum": 1, "maximum": 10},
        "findings": {"type": "array", "items": FINDING_SCHEMA, "maxItems": 10},
    },
    "required": ["summary", "code_score", "architecture_score", "findings"],
}


def pull_request_diff(base, head):
    if any(not re.fullmatch(r"[0-9a-f]{40}", ref) for ref in (base, head)):
        raise ValueError("Review base and head must be full commit SHAs")
    merge_base = subprocess.check_output(["git", "merge-base", base, head], cwd=ROOT, text=True).strip()
    command = [
        "git",
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--submodule=short",
        merge_base,
        head,
        "--",
    ]
    with subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE) as process:
        patch = process.stdout.read(MAX_DIFF_BYTES + 1)
        if len(patch) > MAX_DIFF_BYTES:
            process.kill()
            raise ValueError("Diff exceeds the review limit. Split the PR or request human review")
        if process.wait():
            raise ValueError("Could not read the requested diff")
    if not patch:
        raise ValueError("No changes to review")
    files = subprocess.check_output(
        ["git", "diff", "--name-only", "-z", merge_base, head, "--"],
        cwd=ROOT,
    )
    changed_paths = set(files.decode("utf-8", errors="replace").rstrip("\0").split("\0"))
    return merge_base, patch.decode("utf-8", errors="replace"), changed_paths


def request_review(patch, model, api_key):
    if not re.fullmatch(r"gemini-[0-9a-z.-]+", model) or not api_key:
        raise ValueError("Configure a Gemini model and the PR_REVIEW_GEMINI_API_KEY secret")
    request = Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        data=json.dumps(
            {
                "systemInstruction": {"parts": [{"text": SKILL.read_text(encoding="utf-8")}]},
                "contents": [{"role": "user", "parts": [{"text": patch}]}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "responseJsonSchema": REVIEW_SCHEMA,
                },
            }
        ).encode(),
    )
    try:
        with urlopen(request, timeout=120) as response:
            data = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as error:
        raise ValueError(f"Gemini returned HTTP {error.code}") from None
    except (TimeoutError, URLError):
        raise ValueError("Gemini connection failed or timed out") from None
    if len(data) > MAX_RESPONSE_BYTES:
        raise ValueError("Gemini response exceeded the size limit")
    try:
        candidate = json.loads(data)["candidates"][0]
        if candidate["finishReason"] == "STOP":
            parts = candidate["content"]["parts"]
            return json.loads("".join(part.get("text", "") for part in parts if not part.get("thought")))
    except (KeyError, IndexError, TypeError, ValueError):
        pass
    raise ValueError("Gemini did not return a complete structured review")


def validate_review(result, changed_paths):
    if not isinstance(result, dict) or result.keys() != REVIEW_SCHEMA["properties"].keys():
        raise ValueError("Review has missing or unexpected fields")
    if not isinstance(result["summary"], str) or not 0 < len(result["summary"].strip()) <= 2000:
        raise ValueError("Invalid review summary")
    for score in (result["code_score"], result["architecture_score"]):
        if type(score) is not int or not 1 <= score <= 10:
            raise ValueError("Review scores must be integers from 1 to 10")
    if not isinstance(result["findings"], list) or len(result["findings"]) > 10:
        raise ValueError("Invalid findings list")
    for finding in result["findings"]:
        if not isinstance(finding, dict) or finding.keys() != FINDING_SCHEMA["properties"].keys():
            raise ValueError("Finding has missing or unexpected fields")
        for field in ("path", "issue", "fix"):
            if not isinstance(finding[field], str) or not 0 < len(finding[field].strip()) <= 1000:
                raise ValueError(f"Invalid finding {field}")
        if (
            finding["path"] not in changed_paths
            or type(finding["line"]) is not int
            or finding["line"] < 1
            or finding["severity"] not in SEVERITIES
        ):
            raise ValueError("Finding has an invalid location or severity")


def gate_passes(result):
    return min(result["code_score"], result["architecture_score"]) >= 8 and not any(
        finding["severity"] in ("high", "critical") for finding in result["findings"]
    )


def literal(text):
    # Keep model output from introducing markup, links, or actionable mentions.
    return html.escape(text).replace("@", "&#64;")


def render_report(result, base, head):
    status = "Passed" if gate_passes(result) else "Needs review"
    lines = [
        MARKER,
        "## HCC assistant PR review",
        "",
        (
            f"**Gate:** {status} · **Code:** {result['code_score']}/10"
            f" · **Architecture:** {result['architecture_score']}/10"
        ),
        f"Merge base `{base}` · PR head `{head}`",
        "",
        f"<pre>{literal(result['summary'])}</pre>",
    ]
    for finding in result["findings"]:
        lines += [
            "",
            f"**{finding['severity'].capitalize()}**",
            (
                f"<pre>{literal(finding['path'])}:{finding['line']}\n"
                f"{literal(finding['issue'])}\nSuggested fix: {literal(finding['fix'])}</pre>"
            ),
        ]
    lines += ["", "AI-assisted review of the PR diff. Application tests were not run by this job."]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    try:
        base, patch, changed_paths = pull_request_diff(args.base, args.head)
        result = request_review(
            patch,
            os.environ.get("PR_REVIEW_MODEL", ""),
            os.environ.get("PR_REVIEW_GEMINI_API_KEY", ""),
        )
        validate_review(result, changed_paths)
        args.output.mkdir(parents=True, exist_ok=False)
        details = {"base": base, "head": args.head, "passed": gate_passes(result), **result}
        (args.output / "review.json").write_text(json.dumps(details, indent=2) + "\n", encoding="utf-8")
        (args.output / "review.md").write_text(render_report(result, base, args.head), encoding="utf-8")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"PR review error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
