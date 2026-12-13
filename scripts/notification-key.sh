#!/bin/sh
# Backs up and restores the notification key (docs/operations/backup-and-restore.md).
#
#   scripts/notification-key.sh backup FILE    write .env's NT2W_NOTIFICATION_KEY to FILE, encrypted
#   scripts/notification-key.sh restore FILE   put the key in FILE back into .env
#
# The key opens the destinations' credentials in the database, and it is never
# in the database, so no dump holds it: it is backed up here, apart from them.
# FILE is encrypted with a passphrase (AES-256, its key derived with PBKDF2),
# which openssl asks for on the terminal, or takes from
# NT2W_KEY_BACKUP_PASSPHRASE for a run with no one there. Neither the key nor
# the passphrase is printed or put on a command line. ENV_FILE names a file
# other than .env (the tests use it).
set -eu

ENV_FILE=${ENV_FILE:-.env}
VARIABLE=NT2W_NOTIFICATION_KEY
# The same options both ways. LibreSSL, macOS's openssl, reads them too.
CIPHER_OPTIONS="-aes-256-cbc -md sha256 -pbkdf2 -iter 600000 -base64"
# A Fernet key: 32 bytes in URL-safe base64.
KEY_LINE_PATTERN="$VARIABLE=[A-Za-z0-9_-]{43}="

fail() {
  echo "notification-key: $1" >&2
  exit 1
}

# openssl's passphrase option: from the variable when it is set, else the terminal.
if [ -n "${NT2W_KEY_BACKUP_PASSPHRASE:-}" ]; then
  passphrase_option="-pass env:NT2W_KEY_BACKUP_PASSPHRASE"
else
  passphrase_option=
fi

back_up() {
  file=$1
  [ ! -e "$file" ] || fail "$file already exists; name a new file"
  key_line=$(grep "^$VARIABLE=" "$ENV_FILE") || fail "$ENV_FILE has no $VARIABLE"
  printf '%s\n' "$key_line" | grep -Eqx "$KEY_LINE_PATTERN" ||
    fail "$VARIABLE in $ENV_FILE is not one key (32 bytes in URL-safe base64)"

  umask 077 # the file is readable by its owner only
  # shellcheck disable=SC2086 # the options are words, split on purpose
  if ! printf '%s\n' "$key_line" | openssl enc $CIPHER_OPTIONS -salt -out "$file" $passphrase_option; then
    rm -f "$file"
    fail "the key was not written"
  fi
  echo "Wrote $VARIABLE, encrypted, to $file. Keep it, and its passphrase, apart from the database backups."
}

restore() {
  file=$1
  [ -f "$file" ] || fail "no file $file"
  [ -f "$ENV_FILE" ] || fail "no $ENV_FILE: run make install first"
  # One answer whether openssl refuses or decrypts to something that is no key:
  # the encryption is not authenticated, so about one wrong passphrase in 256
  # decrypts by chance, and a wrong passphrase is then still the likely cause.
  # shellcheck disable=SC2086 # the options are words, split on purpose
  key_line=$(openssl enc -d $CIPHER_OPTIONS -in "$file" $passphrase_option) || key_line=
  printf '%s\n' "$key_line" | grep -Eqx "$KEY_LINE_PATTERN" ||
    fail "$file could not be opened: a wrong passphrase, or not a key backup; $ENV_FILE is unchanged"

  # Another key in .env may be the only one that opens the current database's
  # destinations; make install's random key on a new machine is another too.
  current_line=$(grep "^$VARIABLE=" "$ENV_FILE") || current_line=
  if [ "$current_line" = "$key_line" ]; then
    echo "$ENV_FILE already holds the key in $file; nothing to do."
    return
  fi
  if printf '%s\n' "$current_line" | grep -Eqx "$KEY_LINE_PATTERN"; then
    echo "$ENV_FILE holds another key. Destinations saved under it will not open after this;"
    printf 'on a machine in use, back it up first with make backup-key. Type replace to go on: '
    read -r answer
    [ "$answer" = replace ] || fail "$ENV_FILE is unchanged"
  fi

  # The line is replaced where it is, or added; the key reaches awk through its
  # environment, never on a command line that others could see.
  umask 077
  trap 'rm -f "$ENV_FILE.restoring"' EXIT
  KEY_LINE=$key_line awk -v variable="$VARIABLE" '
    index($0, variable "=") == 1 { if (!written) print ENVIRON["KEY_LINE"]; written = 1; next }
    { print }
    END { if (!written) print ENVIRON["KEY_LINE"] }
  ' "$ENV_FILE" >"$ENV_FILE.restoring"
  mv "$ENV_FILE.restoring" "$ENV_FILE"
  echo "Put $VARIABLE from $file into $ENV_FILE. Start the stack (make up) for it to be used."
}

case ${1:-} in
  backup) back_up "${2:?Usage: scripts/notification-key.sh backup FILE}" ;;
  restore) restore "${2:?Usage: scripts/notification-key.sh restore FILE}" ;;
  *)
    echo "Usage: scripts/notification-key.sh backup FILE | restore FILE" >&2
    exit 2
    ;;
esac
