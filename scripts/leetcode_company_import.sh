#!/usr/bin/env bash
# Author: David Choi. Purpose: process completed local LeetCode company exports.
set -euo pipefail
jun_company_home="${HERMES_HOME:-$HOME/.hermes}"
exec python3 "$jun_company_home/scripts/interview_progress.py" scan-company-exports --notify
