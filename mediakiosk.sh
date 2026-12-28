#!/bin/sh
# Project entry point; application management remains in standalone AppSteward.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
case "${1:-help}" in
  appsteward) shift; exec /usr/bin/python3 "$ROOT/tools/appsteward.py" "$@" ;;
  run) shift; exec /usr/bin/python3 "$ROOT/tools/appsteward.py" --source "$ROOT" try-run -- "$@" ;;
  check) shift; exec /usr/bin/python3 "$ROOT/tools/appsteward.py" --source "$ROOT" try-check "$@" ;;
  demo) shift; exec /usr/bin/python3 "$ROOT/tools/appsteward.py" --source "$ROOT" try-action live-tv-demo -- "$@" ;;
  help|--help|-h)
    printf '%s\n' 'MediaKiosk:' '  ./mediakiosk.sh run [--windowed]  pracovní verze přes AppSteward' '  ./mediakiosk.sh demo             demo Živé TV přes AppSteward' '  ./mediakiosk.sh check            kontrola prostředí' '  ./mediakiosk.sh appsteward ...   správa, instalace, aktualizace a akce'
    ;;
  *) exec /usr/bin/python3 "$ROOT/tools/appsteward.py" "$@" ;;
esac
