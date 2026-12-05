#!/usr/bin/env bash
# Install this repository's Agent Skills (https://agentskills.io) by copying each skill folder.
#   scripts/install-skills.sh [--dir DIR]... [--agents] [--check] [--list] [--remove]
#
#   (default)   install into ~/.claude/skills        (Claude Code, personal skills)
#   --dir DIR   install into DIR instead; repeatable (e.g. a project's .claude/skills)
#   --agents    also install into ~/.agents/skills   (the shared location some other agent clients read)
#   --check     validate the skills and exit; installs nothing
#   --list      show what would be installed and where
#   --remove    delete the skills of this repository from the target directories
# Re-run to update. Only folders with this repository's skill names are replaced; other skills are never touched.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd); SRC=$HERE/../skills
dirs=(); agents=0; mode=install
while [ $# -gt 0 ]; do
  case $1 in
    --dir) dirs+=("${2:?--dir needs a path}"); shift;; --agents) agents=1;;
    --check) mode=check;; --list) mode=list;; --remove) mode=remove;;
    -h|--help) sed -n '2,11p' "$0"; exit 0;; *) echo "unknown option $1" >&2; exit 2;;
  esac; shift
done
[ ${#dirs[@]} -eq 0 ] && dirs=("$HOME/.claude/skills")
[ $agents -eq 1 ] && dirs+=("$HOME/.agents/skills")
python3 "$HERE/validate-skills.py" "$SRC" || exit 1
[ "$mode" = check ] && exit 0
for d in "${dirs[@]}"; do
  for s in "$SRC"/*/; do
    n=$(basename "$s"); [ -f "$s/SKILL.md" ] || continue
    case $mode in
      list)    echo "$n -> $d/$n";;
      remove)  if [ -f "$d/$n/SKILL.md" ]; then rm -rf -- "${d:?}/${n:?}"; echo "removed $d/$n"; fi;;
      install) mkdir -p "$d"; rm -rf -- "${d:?}/${n:?}"; cp -R "$s" "$d/$n"; echo "installed $d/$n";;
    esac
  done
done
if [ "$mode" = install ]; then echo; echo "Restart the agent (or start a new session) so it re-reads its skills."; fi
