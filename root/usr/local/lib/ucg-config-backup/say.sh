# shellcheck shell=bash
# One line of the container's start-up output, with the time stamp every
# such line starts with. Errors pass "ERROR: ..." and go to stderr (>&2).
ucg_say() {
    printf '[%(%Y-%m-%d %H:%M:%S)T] %s\n' -1 "$*"
}
