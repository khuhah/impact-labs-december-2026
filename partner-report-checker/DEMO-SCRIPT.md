# 90-second demo script

Screen-record with you talking. Have a terminal open in `partner-report-checker/` and `output/summary.html` ready in a browser tab.

| Time | Show | Say |
|---|---|---|
| 0:00–0:10 | Title slide or the README | "We're [team], and we took Problem 4, Track A: monthly partner reports for the Montgomery County Food Bank." |
| 0:10–0:30 | `data/p4a_partner_reports_nov.csv` open in a spreadsheet | "Every month the Programs Manager gets about 90 partner reports and checks them by eye. A typo like 189,400 people instead of 1,894 can slip into totals that go to leadership by the 8th and to Houston Food Bank by the 15th." |
| 0:30–0:40 | Terminal: run `python3 check_reports.py` | "They export the reports as CSVs, like today, and run one command. Nothing to install, and it never touches Airtable or Link2Feed." |
| 0:40–1:05 | `summary.html`: tiles, then the red "Fix before totals" rows | "Nine reports can't be right. Here, extra zeros: the age groups add to 1,894, exactly 100 times smaller. Here, households and people were swapped. Here, a duplicate that would double a partner. Each one says why, and suggests the fix." |
| 1:05–1:15 | Section 2 (follow-up board), open one draft, then section 4 | "The follow-up board works like a small CRM. P-010 got one reminder with no reply, so a second one is drafted. P-081 has had two, so the next step is a phone call. Staff log each contact in one CSV, and nothing is sent without them. And from de-identified visits, 1,814 different people by ZIP, where 349 visited more than one pantry and would have been counted twice." |
| 1:15–1:25 | `flags.csv` with the empty staff_decision column | "A person decides every flag and approves every reminder. It only uses partner IDs and random person codes, and it refuses a file with names or addresses in it." |
| 1:25–1:30 | README "What we'd build next" | "Next: compare each partner to its own last three months. The Programs Manager gets back the first hour of every month." |
