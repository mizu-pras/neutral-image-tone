#!/usr/bin/env bash
set -euo pipefail

# neutral-image-tone installer
# Supports both project-specific and global installation across:
#   antigravity, claude, codex, cursor, opencode, gemini

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_NAME="neutral-image-tone"
SKILL_SRC="$REPO_DIR/skills/$SKILL_NAME"
RULE_SRC="$REPO_DIR/rules/$SKILL_NAME.md"

MARKER_START="<!-- neutral-image-tone:start -->"
MARKER_END="<!-- neutral-image-tone:end -->"

MODE=""
TARGET_DIR="."
AGENTS="all"
WITH_RULE=1
UNINSTALL=0

usage() {
  cat <<'EOF'
Usage: ./install.sh (--project [DIR] | --global) [OPTIONS]

Modes (choose one):
  --project [DIR]    Install into a specific project directory (default: .)
  --global           Install globally for the current user

Options:
  --agents LIST      Comma-separated agents: all (default) or subset of:
                     antigravity,claude,codex,cursor,opencode,gemini
  --skill-only       Install only the skill & script (skip rule injection)
  --uninstall        Remove installed skill and rule block cleanly
  -h, --help         Show this help message

Examples:
  ./install.sh --project .
  ./install.sh --project ~/Workspaces/my-app --agents antigravity,claude,cursor
  ./install.sh --global
  ./install.sh --project . --uninstall
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --project)
      MODE="project"
      if [[ $# -gt 1 && ! "$2" =~ ^-- ]]; then
        TARGET_DIR="$2"
        shift
      fi
      shift
      ;;
    --global)
      MODE="global"
      shift
      ;;
    --agents)
      AGENTS="$2"
      shift 2
      ;;
    --skill-only)
      WITH_RULE=0
      shift
      ;;
    --uninstall)
      UNINSTALL=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage
      exit 1
      ;;
  esac
done

if [[ -z "$MODE" ]]; then
  echo "Error: please specify --project [DIR] or --global" >&2
  usage
  exit 1
fi

validate_agents() {
  [[ "$AGENTS" == "all" ]] && return 0
  local IFS=','
  local agent
  for agent in $AGENTS; do
    case "$agent" in
      antigravity|claude|codex|cursor|opencode|gemini) ;;
      *)
        echo "Error: unknown agent '$agent'. Supported: all, antigravity, claude, codex, cursor, opencode, gemini" >&2
        exit 1
        ;;
    esac
  done
}

validate_agents

has_agent() {
  local name="$1"
  [[ "$AGENTS" == "all" ]] && return 0
  [[ ",$AGENTS," == *",$name,"* ]] && return 0
  return 1
}

inject_rule_block() {
  local file="$1"
  mkdir -p "$(dirname "$file")"
  touch "$file"

  # Remove any existing managed block first (idempotent)
  remove_rule_block "$file"

  {
    # Add separating newline if file is non-empty
    if [[ -s "$file" ]]; then
      printf '\n'
    fi
    printf '%s\n' "$MARKER_START"
    cat "$RULE_SRC"
    printf '%s\n' "$MARKER_END"
  } >> "$file"
  echo "  [rule] updated $file"
}

remove_rule_block() {
  local file="$1"
  [[ -f "$file" ]] || return 0
  if grep -qF "$MARKER_START" "$file"; then
    python3 - "$file" "$MARKER_START" "$MARKER_END" <<'PY'
import sys
from pathlib import Path

p = Path(sys.argv[1])
start, end = sys.argv[2], sys.argv[3]
lines = p.read_text(encoding="utf-8").splitlines(keepends=True)
out = []
skip = False
for line in lines:
    if start in line:
        skip = True
        continue
    if skip and end in line:
        skip = False
        continue
    if not skip:
        out.append(line)
text = "".join(out).rstrip() + ("\n" if "".join(out).strip() else "")
p.write_text(text, encoding="utf-8")
PY
  fi
}

install_cursor_mdc() {
  local file="$1"
  mkdir -p "$(dirname "$file")"
  {
    printf '%s\n' "---"
    printf '%s\n' "description: Enforce neutral white balance and prevent default AI warm/yellow tint for 2D images, illustrations, and UI assets."
    printf '%s\n' "alwaysApply: true"
    printf '%s\n' "---"
    printf '\n'
    cat "$RULE_SRC"
  } > "$file"
  echo "  [rule] wrote $file"
}

copy_skill() {
  local dest="$1"
  mkdir -p "$(dirname "$dest")"
  rm -rf "$dest"
  cp -R "$SKILL_SRC" "$dest"
  find "$dest" -type d -name "__pycache__" -exec rm -rf {} +
  find "$dest" -type f -name "*.pyc" -delete
  chmod +x "$dest/scripts/neutralize_tone.py"
  echo "  [skill] copied to $dest"
}

symlink_skill() {
  local target="$1"
  local link="$2"
  mkdir -p "$(dirname "$link")"
  rm -rf "$link"
  ln -s "$target" "$link"
  echo "  [skill] symlinked $link -> $target"
}

if [[ "$MODE" == "project" ]]; then
  PROJECT_ROOT="$(cd "$TARGET_DIR" && pwd)"
  BASE_SKILL="$PROJECT_ROOT/.agents/skills/$SKILL_NAME"

  if [[ "$UNINSTALL" -eq 1 ]]; then
    echo "Uninstalling $SKILL_NAME from project: $PROJECT_ROOT"
    rm -rf "$BASE_SKILL"
    rm -rf "$PROJECT_ROOT/.claude/skills/$SKILL_NAME"
    rm -rf "$PROJECT_ROOT/.cursor/skills/$SKILL_NAME"
    rm -f "$PROJECT_ROOT/.cursor/rules/$SKILL_NAME.mdc"
    for f in "$PROJECT_ROOT/AGENTS.md" "$PROJECT_ROOT/GEMINI.md" "$PROJECT_ROOT/CLAUDE.md"; do
      if [[ -f "$f" ]]; then
        remove_rule_block "$f"
        echo "  [rule] cleaned $f"
      fi
    done
    echo "Done."
    exit 0
  fi

  echo "Installing $SKILL_NAME into project: $PROJECT_ROOT (agents: $AGENTS)"
  copy_skill "$BASE_SKILL"

  if has_agent "claude"; then
    symlink_skill "../../.agents/skills/$SKILL_NAME" "$PROJECT_ROOT/.claude/skills/$SKILL_NAME"
    [[ "$WITH_RULE" -eq 1 ]] && inject_rule_block "$PROJECT_ROOT/CLAUDE.md"
  fi

  if has_agent "cursor"; then
    symlink_skill "../../.agents/skills/$SKILL_NAME" "$PROJECT_ROOT/.cursor/skills/$SKILL_NAME"
    [[ "$WITH_RULE" -eq 1 ]] && install_cursor_mdc "$PROJECT_ROOT/.cursor/rules/$SKILL_NAME.mdc"
  fi

  if has_agent "antigravity" || has_agent "codex" || has_agent "opencode" || has_agent "gemini"; then
    if [[ "$WITH_RULE" -eq 1 ]]; then
      inject_rule_block "$PROJECT_ROOT/AGENTS.md"
    fi
  fi

  echo "Done! Project is ready with $SKILL_NAME."
else
  BASE_SKILL="$HOME/.agents/skills/$SKILL_NAME"
  CLI_BIN="$HOME/.local/bin/neutralize-tone"

  if [[ "$UNINSTALL" -eq 1 ]]; then
    echo "Uninstalling $SKILL_NAME globally..."
    rm -rf "$BASE_SKILL"
    rm -rf "$HOME/.claude/skills/$SKILL_NAME"
    rm -rf "$HOME/.codex/skills/$SKILL_NAME"
    rm -rf "$HOME/.cursor/skills/$SKILL_NAME"
    rm -rf "$HOME/.config/opencode/skills/$SKILL_NAME"
    rm -f "$HOME/.cursor/rules/$SKILL_NAME.mdc"
    rm -f "$CLI_BIN"
    for f in \
      "$HOME/.gemini/config/GEMINI.md" \
      "$HOME/.gemini/GEMINI.md" \
      "$HOME/.claude/CLAUDE.md" \
      "$HOME/.codex/AGENTS.md" \
      "$HOME/.config/opencode/AGENTS.md"; do
      if [[ -f "$f" ]]; then
        remove_rule_block "$f"
        echo "  [rule] cleaned $f"
      fi
    done
    echo "Done."
    exit 0
  fi

  echo "Installing $SKILL_NAME globally (agents: $AGENTS)"
  copy_skill "$BASE_SKILL"

  mkdir -p "$HOME/.local/bin"
  ln -sf "$BASE_SKILL/scripts/neutralize_tone.py" "$CLI_BIN"
  echo "  [cli] symlinked $CLI_BIN -> $BASE_SKILL/scripts/neutralize_tone.py"

  if has_agent "antigravity" || has_agent "gemini"; then
    if [[ "$WITH_RULE" -eq 1 ]]; then
      # Both Antigravity and Gemini CLI load ~/.gemini/GEMINI.md; avoid duplicating into ~/.gemini/config/GEMINI.md
      remove_rule_block "$HOME/.gemini/config/GEMINI.md"
      inject_rule_block "$HOME/.gemini/GEMINI.md"
    fi
  fi
  if has_agent "claude"; then
    symlink_skill "$BASE_SKILL" "$HOME/.claude/skills/$SKILL_NAME"
    [[ "$WITH_RULE" -eq 1 ]] && inject_rule_block "$HOME/.claude/CLAUDE.md"
  fi
  if has_agent "codex"; then
    symlink_skill "$BASE_SKILL" "$HOME/.codex/skills/$SKILL_NAME"
    [[ "$WITH_RULE" -eq 1 ]] && inject_rule_block "$HOME/.codex/AGENTS.md"
  fi
  if has_agent "opencode"; then
    symlink_skill "$BASE_SKILL" "$HOME/.config/opencode/skills/$SKILL_NAME"
    [[ "$WITH_RULE" -eq 1 ]] && inject_rule_block "$HOME/.config/opencode/AGENTS.md"
  fi
  if has_agent "cursor"; then
    symlink_skill "$BASE_SKILL" "$HOME/.cursor/skills/$SKILL_NAME"
    [[ "$WITH_RULE" -eq 1 ]] && install_cursor_mdc "$HOME/.cursor/rules/$SKILL_NAME.mdc"
  fi

  echo "Done! Global setup complete."
fi
