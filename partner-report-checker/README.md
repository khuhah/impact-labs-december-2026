# Partner Report Checker

**Team:** [team name]
**Problem:** Sensitive records, Track A (monthly partner reports)
**Built at:** Houston Claude Code Impact Lab, December 12, 2026

## In one line

For the Programs Manager: one command that reads November's partner report exports and hands back the reports that look wrong (with a plain reason), who hasn't reported, and people counted once by ZIP code.

## Who it's for

The **Programs Manager** at Montgomery County Food Bank. Each month they get about 90 partner reports from Airtable forms, Link2Feed and paper, and check them by eye: households against people, ZIP totals against the total, typos like 300,000 for 3,000. Totals are due to leadership by the 8th and to Houston Food Bank by the 10th and 15th. With this, the first hour of checking becomes a two-minute run and a short list to work through.

## What it does

It reads the CSV exports staff already have and writes these files to `output/`:

| File | What it is | Who uses it |
|---|---|---|
| `summary.html` | One page to read or print: every flag, who's missing, totals, ZIP counts | Programs Manager |
| `flags.csv` | One row per problem: level, report, partner, why, suggested fix, and an empty `staff_decision` column | Programs staff, to work through and record decisions |
| `followup_tracker.csv` | One row per report owed: status (on time, late, missing, needs a fix), how many times staff have contacted them, the next step, and a draft email for staff to approve | Programs Facilitator, who does the follow-up |
| `missing_reports.csv` | Partners who owed a report and didn't send one, with a draft reminder text and empty `approved_by` / `sent_on` columns | Programs Facilitator, who sends the reminders after approving them |
| `leadership_totals.csv` | Totals as submitted and totals with the "fix before totals" reports held back | Senior Manager of Programs, for the report due on the 8th |
| `unique_people_by_zip.csv` | From de-identified Link2Feed visits: visits, different people, and estimated household members per ZIP, for November and Sep to Nov | Houston ZIP-level file |

Flags come in three levels:

- **Fix before totals:** the numbers can't all be right (extra zeros, households and people swapped, age groups that don't add up, ZIP totals that don't match, a duplicate report).
- **Check with partner:** unusual but possible (blank fields, a ZIP outside the 21 service-area ZIP codes, far from the partner's usual size).
- **FYI:** submitted late.

Where it can, it says what the right number probably is. For example: "People served is 189,400, but the age groups add to 1,894. That is exactly 100 times larger, which looks like extra zeros typed." A person still decides.

## How to try it

You need Python 3 (already on most Macs). Nothing to install.

1. Download or clone this repository.
2. Open a terminal in the `partner-report-checker` folder.
3. Run `python3 check_reports.py`
4. Open `output/summary.html` in a browser.

To run on a new month, put that month's exports in a folder and point the checker at it:

```
python3 check_reports.py --data path/to/december --month 2026-12 --due 2027-01-05 \
  --reports partner_reports.csv --by-zip partner_reports_by_zip.csv \
  --expected expected_reports.csv --visits visits.csv
```

### Check one partner's upload as it arrives

If a partner uploads their report as a CSV (same columns as the monthly template), check it on its own right away:

```
python3 check_reports.py --upload samples/upload_P-014_nov.csv --upload-zip samples/upload_P-014_nov_by_zip.csv
```

It prints each problem in plain words and saves `output/upload_check.csv`. Staff decide whether to accept it or go back to the partner. The `samples/` folder has a report with a typo and a clean one to try.

Staff who use Claude can also open this folder in Claude and ask: "Run the partner report checker on this month's exports and walk me through the flags."

### Follow-up tracker

The tracker works like a small CRM for monthly reports. Staff keep `followup_log.csv` (date, partner, report kind, channel, who, outcome, notes) and add one line each time they contact a partner. The checker reads the log but never edits it. On the next run:

- Missing, no contact yet: first reminder email drafted.
- Missing, one contact: second reminder drafted.
- Missing, two or more contacts: "Call the partner."
- Report with "fix before totals" flags: an email drafted that lists the exact numbers to confirm.
- Outcome logged as "resolved", "report received", "confirmed" or "no distribution": marked Done.

Nothing is sent. The log in this repo has four sample rows, marked as samples, so the demo shows a second reminder, a call and a resolved case.

## What's real and what's faked

**Works today:**

- All the checks above run on the sample November files and produce the five output files.
- Unique people by ZIP from de-identified visits, including filling a blank ZIP from the same person's other visits and keeping anonymous visits separate.
- A privacy gate: if any input file has a column that looks like a name, address, phone, date of birth or benefits field, the checker stops before reading it.
- A follow-up tracker with a status for every partner that owed a report, an email draft for each partner that needs follow-up, and escalation from the staff follow-up log.
- Reminder drafts for every missing partner (Link2Feed partners are marked "pull from Link2Feed" instead).

**Faked or stubbed for the demo:**

- All data is the invented sample data in `../data/`. No real partner or neighbor data was used.
- `followup_log.csv` has four sample staff entries for the demo.
- Reminders are drafts in a spreadsheet. Nothing is sent; staff copy them into text or email after approving.
- "Usual size" uses `families_per_week` from the partner list, since there's no earlier month of reports in the sample. With real history it would compare to last month.
- The unique-people count only covers Link2Feed partners, because only they record a person code. Form and paper partners still report visits.

**Data:** `../data/p4a_partner_reports_nov.csv`, `p4a_partner_reports_nov_by_zip.csv`, `p4a_expected_reports_nov.csv`, `p4a_visits_deidentified.csv`, `shared_partners.csv`, `shared_zip_codes.csv`.

## How it works

`check_reports.py` is one Python file using only the standard library. Each check is a plain rule a staff member could read and argue with: does the age split add to the total, does the ZIP breakdown add to the total, is households bigger than people. When a rule fails, it looks for the likely cause (an exact 100x factor means extra zeros; households matching the age total means the boxes were swapped) and writes the reason in a sentence.

Claude built the tool with us today and is how staff would run and question it: the food bank's office staff already have Claude, so they can open the folder, run it, and ask Claude to explain a flag or adjust a reminder. Only partner IDs, totals and random person codes go in. The rules themselves are deterministic so the same files always give the same flags, which matters when leadership asks "why was this flagged?"

## What the food bank would need to use this

- **Exports:** the monthly Airtable report table and ZIP table as CSV, the reporting checklist as CSV, and a de-identified Link2Feed visit export (visit date, random person code, partner, ZIP, household size). Same columns as the sample files.
- **When:** the 4th of each month, after the due date, and again on the 7th before totals go to leadership.
- **Who runs it:** the Programs Manager (or Programs Facilitator), on their own computer.
- **Owner:** a named Programs staff member, to be confirmed by the food bank.
- **Agreed data list:** the food bank signs off on exactly which columns may go in. The privacy gate enforces it.

## What we'd build next

1. Compare each partner to its own last three months, so "far from usual" uses real history instead of the partner profile.
2. A guided fix step: staff accept or reject each suggested fix, and the checker writes a corrected CSV ready to paste back into Airtable by hand.

## Team

- [Name], [what you did]
