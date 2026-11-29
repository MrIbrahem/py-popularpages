#!/bin/bash
# toolforge-jobs run export-json --image python3.13 --command "~/REPOS_2026/py-popularpages/export_yearly_json.sh" --mem 1G
# use bash strict mode
set -euo pipefail

source ~/www/python/venv/bin/activate

cd ~/REPOS_2026/py-popularpages

python3 -m py_port.scripts.export_yearly_json --wiki en.wikipedia --views-dir ~/popular_pages_dir/data_backup/views
