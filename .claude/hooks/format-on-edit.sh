#!/bin/sh
# Format the file Claude Code has just edited.
#
# Runs after every Edit or Write (see .claude/settings.json). It only formats.
# Linting stays in the check command: a linter that "fixes" a file in the middle
# of a change deletes the import that the next edit was about to use.
#
# The formatter is the one installed in the project the file belongs to, found
# by walking up from the file: .venv/bin/ruff for Python, and
# node_modules/.bin/prettier for the web application. Until those exist this
# script does nothing. It never fails an edit.

file=$(jq -r '.tool_input.file_path // .tool_response.filePath // empty')

[ -f "$file" ] || exit 0
case "$file" in
  "$CLAUDE_PROJECT_DIR"/*) ;;
  *) exit 0 ;;
esac

# Print the nearest executable "$1" in a folder at or above the edited file.
find_up() {
  dir=$(dirname "$file")
  while :; do
    if [ -x "$dir/$1" ]; then
      printf '%s\n' "$dir/$1"
      return 0
    fi
    [ "$dir" = "$CLAUDE_PROJECT_DIR" ] && return 1
    dir=$(dirname "$dir")
  done
}

case "$file" in
  *.py)
    ruff=$(find_up .venv/bin/ruff) && "$ruff" format --quiet "$file"
    ;;
  *.ts | *.tsx | *.js | *.jsx | *.mjs | *.cjs | *.css)
    prettier=$(find_up node_modules/.bin/prettier) && "$prettier" --write --log-level warn "$file"
    ;;
esac

exit 0
