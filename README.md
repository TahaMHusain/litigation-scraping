# Clark County case scraper

Use only as permitted by the court. This script opens a browser; you complete the CAPTCHA and search manually. It does not solve CAPTCHAs or download filing documents.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.venv/browsers"
.venv/bin/playwright install chromium
.venv/bin/python scrape_clark_cases.py
```

In the opened browser, search, complete the CAPTCHA, and open the first page of results. Press Enter in the terminal to start. A graphical browser session is required.

On Linux, Chromium also needs system libraries such as NSS, NSPR, and ALSA; consult your system administrator if the browser reports missing shared libraries.

Results are appended incrementally to `clark_cases.jsonl`, one JSON object per case. Case information is structured; parties, dispositions, and events are text grouped by section. Collapsed or unloaded content may be omitted. Re-running with the same output file skips saved case IDs; choose another file with `--output FILE`. Treat case data as potentially sensitive.

The court may limit a search to 200 cases. If the results warn that more cases may exist, perform narrower searches (for example by filing date) and re-run using the same output file. Results depend on the portal's coverage and currently displayed sections.

employment discrimination cases in particular
https://violationtracker.goodjobsfirst.org/
