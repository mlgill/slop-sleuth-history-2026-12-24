#!/bin/sh
# Invoke from the root of this repository. Keep the inputs and outputs outside Git.
set -eu
scratch=$(mktemp -d)
echo "Working in $scratch"
bench="$PWD/benchmark/edits"
cd "$scratch"
curl -q -fsSL --max-filesize 112513250 \
  https://huggingface.co/datasets/PleIAs/US-PD-Newspapers/resolve/39dc0a2a0113609fdcc2f865a25a6d8bafd1f5e6/ak_albatross_ver01.parquet -o paper.parquet
uv run --python 3.10.15 "$bench/../extract.py" paper.parquet rows.json
export PYTHONHASHSEED=0
for project in upstream sleuth; do
  if [ "$project" = upstream ]; then
    repo=eric-tramel/slop-guard
    rev=7ef2113c52f1b4765287f90ac0741b2051d66fcb
  else
    repo=mlgill/slop-sleuth
    rev=fa0d18e15f5ecc8f4a66a978c4b8d9ee52aa63d1
  fi
  git init -q "$project"
  (
    cd "$project"
    git fetch -q --depth=1 "https://github.com/$repo.git" "$rev"
    git checkout -q --detach FETCH_HEAD
    uv sync --locked --python 3.13.17 --no-dev
    uv run --no-sync python "$bench/measure.py" "$project" ../rows.json > "../$project.json"
    if [ "$project" = sleuth ]; then
      uv sync --locked --extra viz --group viewer-test --no-dev
      uv run --no-sync python "$bench/measure.py" viewer ../rows.json > ../viewer.json
      uv run --no-sync playwright install chromium --only-shell
      uv run --no-sync python "$bench/browser.py" > ../browser.json
    fi
  )
done
