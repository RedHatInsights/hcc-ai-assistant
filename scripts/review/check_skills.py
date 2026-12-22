"""Check repository skill metadata and relative Markdown links."""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    skills = sorted((ROOT / ".agents/skills").glob("*/SKILL.md"))
    if not skills:
        print("No repository skills found", file=sys.stderr)
        return 1
    errors = []
    for skill in skills:
        document = skill.read_text(encoding="utf-8")
        frontmatter = re.match(r"\A---\n(.*?)\n---\n", document, re.DOTALL)
        expected_name = skill.parent.name
        if not frontmatter or not re.fullmatch(r"[a-z0-9-]{1,64}", expected_name):
            errors.append(f"{skill.relative_to(ROOT)}: invalid skill metadata")
            continue
        metadata = frontmatter[1].splitlines()
        descriptions = [line.removeprefix("description: ") for line in metadata if line.startswith("description: ")]
        names = [line.removeprefix("name: ") for line in metadata if line.startswith("name: ")]
        if names != [expected_name] or len(descriptions) != 1 or not 0 < len(descriptions[0].strip()) <= 1024:
            errors.append(f"{skill.relative_to(ROOT)}: expected a matching name and one nonempty description")
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", document):
            path = target.split("#", 1)[0]
            if not path or "://" in path:
                continue
            resolved = (skill.parent / path).resolve()
            if not resolved.is_relative_to(ROOT) or not resolved.exists():
                errors.append(f"{skill.relative_to(ROOT)}: broken repository link {target}")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"Verified metadata and local links for {len(skills)} repository skills")
    return 0


if __name__ == "__main__":
    sys.exit(main())
