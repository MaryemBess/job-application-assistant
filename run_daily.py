"""Step 5: run the whole pipeline once. Windows Task Scheduler starts it every morning.

sync_tracker -> collect_jobs -> match_jobs -> write_letters -> send_digest -> sync_tracker -> export_powerbi
Each step's output goes to data/logs/YYYY-MM-DD.log. If a step fails, the next
ones still run with the data already there (e.g. no new offers today, but the
e-mail still goes out with yesterday's letters).

Usage:  python run_daily.py
"""
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).parent
STEPS = [
    ["sync_tracker.py"],      # first: save the statuses you typed in Excel
    ["collect_jobs.py", "--country", "fr", "de", "es", "pl", "nl:Amsterdam", "--days", "2"],
    ["match_jobs.py"],
    ["write_letters.py", "--max", "15"],
    ["send_digest.py", "--top", "15"],
    ["sync_tracker.py"],      # add today's e-mailed offers to the Excel tracker
    ["export_powerbi.py"],    # last: refresh the CSV files used by Power BI
]


def main():
    log_dir = HERE / "data" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"{datetime.now():%Y-%m-%d}.log"
    env = {**os.environ, "PYTHONUTF8": "1"}  # accents and emojis in the log on Windows
    failed = []
    with open(log_file, "a", encoding="utf-8") as log:
        log.write(f"\n===== Run started {datetime.now():%Y-%m-%d %H:%M} =====\n")
        for step in STEPS:
            log.write(f"\n--- {' '.join(step)} ---\n")
            log.flush()
            # sys.executable = the Python of the .venv that started this script
            result = subprocess.run([sys.executable, str(HERE / step[0]), *step[1:]],
                                    cwd=HERE, env=env, stdout=log, stderr=subprocess.STDOUT)
            if result.returncode != 0:
                failed.append(step[0])
                log.write(f"!!! {step[0]} failed (code {result.returncode}), continuing\n")
        log.write(f"\n===== Run finished {datetime.now():%H:%M}, "
                  f"{'failed: ' + ', '.join(failed) if failed else 'all steps OK'} =====\n")
    print(f"Done. Log: {log_file}" + (f" (failed: {', '.join(failed)})" if failed else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
