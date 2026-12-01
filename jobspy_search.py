"""Daily JobSpy scrape for data science / analytics roles in the US.

Scrapes public listings only through JobSpy's scrape_jobs (no login, no cookies,
no proxies). If a site fails, the error is reported and the other sites continue.
This script never applies to anything.

Usage:  .venv/bin/python jobspy_search.py
"""

from __future__ import annotations

import re
import sys
import traceback
from datetime import date

import pandas as pd
from jobspy import scrape_jobs

SITES = ["linkedin", "indeed", "zip_recruiter", "glassdoor"]
SEARCH_TERMS = ["Senior Data Scientist", "Data Scientist", "Senior Data Analyst", "Data Analyst"]
LOCATION = "United States"  # nationwide, so remote-US postings are included
RESULTS_WANTED = 50
HOURS_OLD = 24
COUNTRY_INDEED = "USA"
MIN_SALARY = 110_000

OUTPUT_COLUMNS = ["title", "company", "location", "date_posted", "job_url",
                  "description", "min_amount", "max_amount"]

# Titles above the target level
EXCLUDED_TITLE = re.compile(
    r"\b(director|senior\s+manager|sr\.?\s+manager|principal|staff|vp|"
    r"vice\s+president|head\s+of|head)\b",
    re.I,
)
# Titles must be on-target for the search
RELEVANT_TITLE = re.compile(r"data\s+scien|data\s+analy|analytics", re.I)
# Contract / C2C / non-full-time wording in title or description
CONTRACT_TEXT = re.compile(
    r"\b(c2c|corp[\s-]*to[\s-]*corp|w2\s+contract|contract[\s-]*to[\s-]*hire|"
    r"1099|contract\s+(role|position|assignment|opportunity)|"
    r"\d+\s*\+?\s*months?\s+contract|part[\s-]*time|temporary|internship)\b",
    re.I,
)
TITLE_CONTRACT = re.compile(r"\b(contract|contractor|c2c|temp|part[\s-]*time|intern)\b", re.I)
# Staffing / recruiting agencies (company name patterns + well-known firms)
STAFFING_COMPANY = re.compile(
    r"(staffing|recruit|talent\s+(solutions|acquisition|partners)|consulting\s+group|"
    r"\bsearch\s+(group|partners)\b|placement|workforce|\bhire\b|hiring|"
    r"robert\s+half|teksystems|insight\s+global|kforce|randstad|adecco|manpower|"
    r"aerotek|apex\s+systems|cybercoders|motion\s+recruitment|jobot|dice|"
    r"kelly\s+services|express\s+employment|hays\b|modis|akkodis|collabera|"
    r"diverse\s+lynx|infojini|synergis|harnham|lancesoft|mindlance|"
    r"russell\s+tobin|beacon\s+hill|vaco\b|addison\s+group|judge\s+group|"
    r"system\s+one|yoh\b|tek\s*ninjas|ust\s+global|cyber\s*coders|"
    r"crossover|braintrust|toptal|actalent|experis|allegis)",
    re.I,
)
STAFFING_TEXT = re.compile(
    r"(our\s+client|on\s+behalf\s+of\s+(our|a)\s+client|staffing\s+(agency|firm)|"
    r"recruiting\s+(agency|firm))",
    re.I,
)


def scrape_term(term: str) -> tuple[pd.DataFrame, dict[str, str]]:
    """Run one search term; never raise. Returns (jobs, {site: error})."""
    try:
        df = scrape_jobs(
            site_name=SITES,
            search_term=term,
            location=LOCATION,
            results_wanted=RESULTS_WANTED,
            hours_old=HOURS_OLD,
            country_indeed=COUNTRY_INDEED,
            fetch_description=True,      # full description + job type on LinkedIn
            enforce_annual_salary=True,  # hourly/monthly pay converted to yearly
            verbose=1,
        )
        errors = {k: str(v) for k, v in (df.attrs.get("errors") or {}).items()}
    except Exception as exc:  # whole call failed; report and continue
        traceback.print_exc()
        return pd.DataFrame(), {"all sites": repr(exc)}
    df = df.copy()
    df["search_term"] = term
    return df, errors


def is_kept(row: pd.Series) -> tuple[bool, str]:
    title = str(row.get("title") or "")
    company = str(row.get("company") or "")
    desc = str(row.get("description") or "")
    job_type = str(row.get("job_type") or "").lower()

    if not RELEVANT_TITLE.search(title):
        return False, "off-target title"
    if EXCLUDED_TITLE.search(title):
        return False, "seniority title"
    if job_type and "fulltime" not in job_type:
        return False, "not full-time"
    if TITLE_CONTRACT.search(title) or CONTRACT_TEXT.search(desc[:6000]):
        return False, "contract/C2C/part-time"
    if STAFFING_COMPANY.search(company) or STAFFING_TEXT.search(desc[:3000]):
        return False, "staffing agency"
    pay = row.get("max_amount")
    if pd.isna(pay):
        pay = row.get("min_amount")
    if pd.notna(pay) and pay < MIN_SALARY:
        return False, "salary < 110k"
    return True, ""


def main() -> int:
    today = date.today().isoformat()
    frames, scraped_per_term, all_errors = [], {}, {}
    for term in SEARCH_TERMS:
        print(f"\n=== Scraping: {term} ===", flush=True)
        df, errors = scrape_term(term)
        scraped_per_term[term] = len(df)
        if not df.empty:
            per_site = df["site"].value_counts().to_dict()
            print(f"  {len(df)} jobs  {per_site}")
        for site, err in errors.items():
            all_errors.setdefault(site, []).append(f"{term}: {err}")
            print(f"  !! {site} failed: {err}")
        frames.append(df)

    raw = pd.concat([f for f in frames if not f.empty], ignore_index=True) if any(
        not f.empty for f in frames) else pd.DataFrame(columns=OUTPUT_COLUMNS + ["site", "job_type", "search_term"])

    # Combined raw output (requested columns)
    raw_out = raw.reindex(columns=OUTPUT_COLUMNS)
    raw_out.to_csv(f"jobs-{today}.csv", index=False)
    raw_out.to_excel(f"jobs-{today}.xlsx", index=False)

    # Filter + clean
    deduped = raw.drop_duplicates(subset="job_url", keep="first")
    verdicts = deduped.apply(is_kept, axis=1, result_type="expand") if not deduped.empty else pd.DataFrame(columns=[0, 1])
    deduped = deduped.assign(_keep=verdicts[0], _reason=verdicts[1]) if not deduped.empty else deduped
    filtered = deduped[deduped["_keep"]] if not deduped.empty else deduped
    filtered = filtered.sort_values("max_amount", ascending=False, na_position="last")
    filt_out = filtered.reindex(columns=OUTPUT_COLUMNS + ["site", "search_term"])
    filt_out.to_csv(f"jobs-{today}-filtered.csv", index=False)
    filt_out.to_excel(f"jobs-{today}-filtered.xlsx", index=False)

    # Summary
    print("\n" + "=" * 70)
    print(f"SUMMARY  ({today}, posted in last {HOURS_OLD}h)")
    print("=" * 70)
    print("Scraped per term:")
    for term, n in scraped_per_term.items():
        print(f"  {term:<24} {n}")
    print(f"  {'TOTAL (raw)':<24} {len(raw)}")
    print(f"Unique by job_url:           {len(deduped)}")
    if not deduped.empty:
        print("Removed by reason:")
        for reason, n in deduped.loc[~deduped["_keep"], "_reason"].value_counts().items():
            print(f"  {reason:<24} {n}")
    print(f"Survived filters:            {len(filtered)}")
    if all_errors:
        print("Site errors (skipped, others continued):")
        for site, errs in all_errors.items():
            print(f"  {site}: {errs[0]}" + (f" (+{len(errs)-1} more)" if len(errs) > 1 else ""))

    top = filtered.dropna(subset=["max_amount"]).head(10)
    print("\nTop 10 by salary (annualised max):")
    if top.empty:
        print("  (no surviving jobs list a salary)")
    for i, r in enumerate(top.itertuples(), 1):
        lo = f"${r.min_amount:,.0f}" if pd.notna(r.min_amount) else "?"
        print(f"{i:>2}. ${r.max_amount:,.0f} (min {lo}) | {r.title} | {r.company} | "
              f"{r.location} | {r.site}\n    {r.job_url}")
    print(f"\nFiles: jobs-{today}.csv/.xlsx (raw), jobs-{today}-filtered.csv/.xlsx (filtered)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
