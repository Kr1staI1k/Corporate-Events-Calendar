set -euo pipefail
cd "$(dirname "$0")/.."

echo "== ruff =="
python -m ruff check .

echo "== pytest =="
if [ "${1:-}" = "быстро" ]; then
    python -m pytest -q -W error
else
    python -m pytest -q -W error --cov=calendar_app --cov-report=term-missing
fi
echo "Готово: все проверки пройдены."
