#!/bin/bash
# toolforge-jobs run med --image python3.13 --command "~/REPOS_2026/py-popularpages/med.sh"
# use bash strict mode
set -euo pipefail

source ~/www/python/venv/bin/activate

# toolforge-jobs run med-26 --image python3.13 --command "~/med_26.sh" --mem 1G
cd ~/REPOS_2026/py-popularpages

python3 py_port/generate_report.py --wiki en.wikipedia --project Medicine --dry-run --debug --month 2026-07
python3 py_port/generate_report.py --wiki en.wikipedia --project Medicine --dry-run --debug --month 2026-08
python3 py_port/generate_report.py --wiki en.wikipedia --project Medicine --dry-run --debug --month 2026-09
python3 py_port/generate_report.py --wiki en.wikipedia --project Medicine --dry-run --debug --month 2026-10
