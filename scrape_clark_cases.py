#!/usr/bin/env python3
"""Collect public case details from a manually completed Clark County search."""

import argparse
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import Page, sync_playwright


PORTAL = "https://www.clarkcountycourts.us/portal"
GRID = "#Grid"
RESULTS_TAB = 'a[href="#tcBody_1"]'
def scrape_details(page: Page, case_number: str) -> dict:
    page.wait_for_function(
        """number => {
          const section = document.querySelector('#tcBody_2 #divCaseInformation_body');
          return section && section.innerText.includes(number);
        }""",
        arg=case_number,
        timeout=30000,
    )
    return page.locator("#tcBody_2").evaluate(
        """root => {
          const info = root.querySelector('#divCaseInformation_body');
          const fields = {};
          for (const p of info.querySelectorAll('p')) {
            const label = p.querySelector('.text-muted');
            if (label) {
              const lines = p.innerText.trim().split(/\\n+/);
              fields[label.innerText.trim()] = lines.slice(1).join(' ').trim();
            }
          }
          const section = id => {
            const element = root.querySelector('#' + id);
            return element ? element.innerText.trim() : null;
          };
          return {
            case_information: fields,
            caption: info.querySelector('p.text-primary')?.innerText.trim() ?? null,
            parties: section('partyInformationDiv'),
            dispositions: section('dispositionInformationDiv'),
            events_and_hearings: section('eventsInformationDiv')
          };
        }"""
    )


def read_existing(path: Path) -> set[str]:
    if not path.exists():
        return set()
    ids = set()
    with path.open(encoding="utf-8") as file:
        for line_number, line in enumerate(file, 1):
            try:
                record = json.loads(line)
                ids.add(record["case_id"])
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError(f"Invalid record in {path} at line {line_number}") from exc
    return ids


def next_page(page: Page, grid_selector: str) -> bool:
    grid = page.locator(grid_selector)
    pager = grid.locator(":scope > .k-pager-wrap")
    if pager.count() != 1:
        raise RuntimeError(f"Cannot find a unique pager for {grid_selector}")
    next_button = pager.locator('a[title="Go to the next page"]')
    if next_button.count() != 1:
        raise RuntimeError(f"Cannot find the next-page button for {grid_selector}")
    if "k-state-disabled" in (next_button.get_attribute("class") or ""):
        return False
    old_info = pager.locator(".k-pager-info").inner_text()
    next_button.click()
    page.wait_for_function(
        """({selector, oldInfo}) => {
          const info = document.querySelector(selector + ' > .k-pager-wrap .k-pager-info');
          return info && info.innerText.trim() !== oldInfo.trim();
        }""",
        arg={"selector": grid_selector, "oldInfo": old_info},
        timeout=30000,
    )
    return True


def scrape_results(page: Page, output: Path, delay: float) -> None:
    seen = read_existing(output)
    print(f"Previously saved: {len(seen)} cases. Appending to {output}")
    warning = page.locator(GRID).locator("xpath=ancestor::*[@role='tabpanel'][1]").inner_text()
    if "could have returned more" in warning:
        print("WARNING: This search hit the portal's result limit. Run narrower searches.", file=sys.stderr)

    with output.open("a", encoding="utf-8") as file:
        while True:
            grid = page.locator(GRID)
            rows = grid.locator(":scope > table > tbody > tr.k-master-row")
            row_count = rows.count()
            print(f"Results page: {row_count} party groups")
            if row_count == 0:
                raise RuntimeError("No party groups found; search results may not be loaded.")

            for index in range(row_count):
                row = grid.locator(":scope > table > tbody > tr.k-master-row").nth(index)
                expand = row.locator(":scope > td.k-hierarchy-cell > a.k-plus")
                if expand.count():
                    expand.click()
                card = row.locator("xpath=following-sibling::tr[1]").locator(".party-card")
                card.wait_for(state="attached", timeout=30000)
                party_id = card.get_attribute("data-party-id")
                if not party_id or not party_id.isalnum():
                    raise RuntimeError("Party group has no valid identifier.")
                case_grid_selector = f"#CaseResultsGrid_{party_id}"
                case_grid = page.locator(case_grid_selector)
                case_grid.wait_for(state="visible", timeout=30000)

                while True:
                    links = case_grid.locator("a.caseLink")
                    cases = [
                        {
                            "case_id": links.nth(i).get_attribute("data-caseid"),
                            "case_number": links.nth(i).inner_text().strip(),
                        }
                        for i in range(links.count())
                    ]
                    if not cases:
                        raise RuntimeError(f"No cases found in party group {party_id}.")
                    for case in cases:
                        case_id, number = case["case_id"], case["case_number"]
                        if not case_id or not case_id.isalnum() or not number:
                            raise RuntimeError(f"Invalid case link: {case}")
                        if case_id in seen:
                            continue
                        print(f"Reading {number}", flush=True)
                        case_grid.locator(f'a.caseLink[data-caseid="{case_id}"]').first.click()
                        data = scrape_details(page, number)
                        if data["case_information"].get("Case Number") != number:
                            raise RuntimeError(f"Case details do not match {number}.")
                        record = {"case_id": case_id, **data}
                        file.write(json.dumps(record, ensure_ascii=False) + "\n")
                        file.flush()
                        seen.add(case_id)
                        page.locator(RESULTS_TAB).click()
                        page.locator(case_grid_selector).wait_for(state="visible", timeout=30000)
                        time.sleep(delay)
                    if not next_page(page, case_grid_selector):
                        break
                    time.sleep(delay)
            if not next_page(page, GRID):
                break
            time.sleep(delay)
    print(f"Done. {len(seen)} distinct cases in {output}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("clark_cases.jsonl"))
    parser.add_argument("--delay", type=float, default=2.0, help="Seconds between cases/pages")
    args = parser.parse_args()
    if args.delay < 0:
        parser.error("--delay must not be negative")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        try:
            page = browser.new_page()
            page.goto(PORTAL, wait_until="domcontentloaded")
            input(
                "In the browser, complete the CAPTCHA and run your search. "
                "Open Search Results at its first page, then press Enter here: "
            )
            page.locator(GRID).wait_for(state="visible", timeout=10000)
            selected = page.locator(f"{GRID} > .k-pager-wrap .k-state-selected").inner_text()
            if selected.strip() != "1":
                raise RuntimeError("Select the first results page before starting.")
            scrape_results(page, args.output, args.delay)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
