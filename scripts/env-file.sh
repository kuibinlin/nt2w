# Reading .env the way Docker Compose reads it, for the scripts that start a
# process natively from it: the process then gets the value a container would.
# Sourced; the script sets env_file first.

# One value from the env file, without printing it: the last line that sets it.
# A quoted value is what is between its quotes; an unquoted one loses a
# trailing " # comment". Surrounding spaces and a Windows line ending are not
# part of either. Nothing when it is not set.
env_value() {
  env_line=$(sed -n "s/^$1=//p" "$env_file" | tail -n 1 | tr -d '\r' | sed 's/^[[:space:]]*//')
  case "$env_line" in
    \"*) env_line=${env_line#\"} && printf '%s\n' "${env_line%%\"*}" ;;
    \'*) env_line=${env_line#\'} && printf '%s\n' "${env_line%%\'*}" ;;
    *) printf '%s\n' "$env_line" | sed 's/[[:space:]]#.*$//; s/[[:space:]]*$//' ;;
  esac
}
