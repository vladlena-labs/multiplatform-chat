#!/bin/bash
cd "$(dirname "$0")" || exit 1
python3 -c 'import sys; print("MultiChat 3.0 · Python", sys.version.split()[0], flush=True); sys.exit(sys.version_info < (3,7))' || { echo 'Для запуска нужен доступный Python 3.7 или новее.'; exit 1; }
python3 -u Bridge.py &
bridge=$!
trap 'kill "$bridge" 2>/dev/null || true' EXIT
echo "При первом запуске macOS может попросить доступ к Связке ключей."
for i in {1..900}; do
  kill -0 "$bridge" 2>/dev/null || { echo "Закрой предыдущую копию чата и повтори запуск."; exit 1; }
  if curl -fsS --noproxy '*' http://127.0.0.1:18745/ready >/dev/null 2>&1; then
    /usr/bin/osascript -l JavaScript Mac-overlay.js
    exit $?
  fi
  sleep .2
done
echo "Сервис чата не запустился. Подробности выше."
exit 1
