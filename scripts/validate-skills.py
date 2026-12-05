#!/usr/bin/env python3
"""Validate Agent Skills (https://agentskills.io/specification) in one or more skills directories.

    scripts/validate-skills.py skills [other-dir ...]

Checks per skill folder: SKILL.md exists, frontmatter parses, `name` is 1-64 chars of [a-z0-9-], no leading/trailing
or double hyphen, equals the folder name; `description` is 1-1024 chars; optional `compatibility` <= 500 chars;
the body is under 500 lines; relative links to files resolve. Stdlib only (the frontmatter subset used here)."""
import re, sys, pathlib

def frontmatter(text):
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m: return None, text
    data, cur = {}, None
    for line in m.group(1).split("\n"):
        if re.match(r"^\S", line):
            k, _, v = line.partition(":")
            v = v.strip()
            data[k.strip()] = v.strip('"').strip("'") if v else {}
            cur = k.strip() if not v else None
        elif cur is None and line.strip():
            parent = list(data)[-1]
            if isinstance(data[parent], dict):
                k, _, v = line.strip().partition(":")
                data[parent][k.strip()] = v.strip().strip('"')
    return data, text[m.end():]

def check(skill):
    errs = []
    md = skill / "SKILL.md"
    if not md.is_file(): return [f"{skill}: SKILL.md missing"]
    text = md.read_text(encoding="utf-8")
    fm, body = frontmatter(text)
    if fm is None: return [f"{md}: no frontmatter"]
    name, desc = fm.get("name"), fm.get("description")
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name or "") or len(name) > 64:
        errs.append(f"{md}: bad name {name!r}")
    elif name != skill.name:
        errs.append(f"{md}: name {name!r} must equal folder {skill.name!r}")
    if not isinstance(desc, str) or not (1 <= len(desc) <= 1024):
        errs.append(f"{md}: description must be 1-1024 chars (got {len(desc) if isinstance(desc, str) else 'none'})")
    comp = fm.get("compatibility")
    if isinstance(comp, str) and len(comp) > 500: errs.append(f"{md}: compatibility over 500 chars")
    if len(body.splitlines()) > 500: errs.append(f"{md}: body over 500 lines")
    for target in re.findall(r"\]\((?!https?:|#|mailto:)([^)\s]+)\)", body):
        if not (skill / target.split("#")[0]).exists(): errs.append(f"{md}: broken link {target}")
    return errs

def main(dirs):
    bad, n = [], 0
    for d in map(pathlib.Path, dirs):
        for skill in sorted(p for p in d.iterdir() if p.is_dir() and not p.name.startswith(".")):
            n += 1
            e = check(skill)
            print(("FAIL " if e else "ok   ") + str(skill))
            bad += e
    for e in bad: print("  " + e)
    print(f"{n} skills, {len(bad)} problems")
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["skills"]))
