#!/usr/bin/env python3
"""
November partner report checker for the Montgomery County Food Bank.

Reads the monthly CSV exports staff already pull, and writes a folder of
results for a person to review. It never changes Airtable, Link2Feed or any
other system, and it never sends anything.

Usage:
    python3 check_reports.py                 # uses ../data and the November files
    python3 check_reports.py --data DIR --out DIR --month 2026-11 --due 2026-12-03

Only the Python standard library is used, so there is nothing to install.
"""

import argparse
import csv
import html
import os
import sys
from collections import Counter, defaultdict
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))

# Column names that would mean a file carries personal details. If any input
# has one of these, the checker stops before reading further.
BLOCKED_COLUMN_WORDS = [
    "name", "first", "last", "address", "street", "phone", "email", "dob",
    "birth", "ssn", "social", "income", "benefit", "snap", "medicaid",
]
# Columns allowed even though they contain a blocked word.
ALLOWED_COLUMNS = {"label"}

AGE_COLS = ["age_0_17", "age_18_64", "age_65_plus"]
ETH_COLS = ["eth_black", "eth_hispanic", "eth_white", "eth_asian", "eth_other"]

FIX = "1 Fix before totals"
CHECK = "2 Check with partner"
FYI = "3 FYI"


# ---------------------------------------------------------------- reading

def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
        cols = rows[0].keys() if rows else []
    privacy_gate(path, cols)
    return rows


def privacy_gate(path, cols):
    """Refuse files that look like they hold names, addresses or benefits data."""
    bad = []
    for c in cols:
        lc = c.lower()
        if lc in ALLOWED_COLUMNS:
            continue
        if any(w in lc.replace("_", " ").split() or lc.startswith(w + "_") or lc == w
               for w in BLOCKED_COLUMN_WORDS):
            bad.append(c)
    if bad:
        sys.exit(
            f"STOPPED: {os.path.basename(path)} has columns that look personal: "
            f"{', '.join(bad)}.\nRemove them from the export and run again. "
            "This tool only works on partner IDs, totals and random person keys."
        )


def num(v):
    v = (v or "").strip().replace(",", "")
    if v == "":
        return None
    try:
        return int(float(v))
    except ValueError:
        return None


def fmt(n):
    return "blank" if n is None else f"{n:,}"


# ---------------------------------------------------------------- checks

def check_reports(reports, by_zip, expected, partners, service_zips, month, due):
    flags = []

    def flag(r, severity, check, reason, suggested=""):
        flags.append({
            "severity": severity,
            "report_id": r["report_id"],
            "partner_id": r["partner_id"],
            "partner_type": partners.get(r["partner_id"], {}).get("type", "unknown"),
            "source": r.get("source", ""),
            "check": check,
            "reason": reason,
            "suggested_fix": suggested,
            "staff_decision": "",
        })

    zip_rows = defaultdict(list)
    for z in by_zip:
        zip_rows[z["report_id"]].append(z)

    exp_keys = {(e["partner_id"], e["report_kind"]): e for e in expected}
    seen = defaultdict(list)

    for r in reports:
        p = partners.get(r["partner_id"], {})
        ptype = p.get("type", "")
        hh = num(r["total_households"])
        ppl = num(r["total_individuals"])
        ages = [num(r[c]) for c in AGE_COLS]
        eths = [num(r[c]) for c in ETH_COLS]
        age_sum = sum(a or 0 for a in ages)
        eth_sum = sum(e or 0 for e in eths)

        # Blank required fields
        blanks = [c for c in ["total_households", "total_individuals", *AGE_COLS,
                              "veterans", *ETH_COLS] if num(r.get(c)) is None]
        if blanks:
            flag(r, CHECK, "Blank fields",
                 f"These fields were left blank: {', '.join(blanks)}.",
                 "Ask the partner for the missing numbers, or confirm they were zero.")

        if hh is None or ppl is None:
            seen[(r["partner_id"], r["report_kind"])].append(r)
            continue

        # Households and people swapped
        swapped = hh > ppl and age_sum == hh
        # Extra zeros typed
        typo_factor = None
        if age_sum and ppl > age_sum * 5 and ppl % age_sum == 0:
            typo_factor = ppl // age_sum

        if swapped:
            flag(r, FIX, "Households and people swapped",
                 f"Households ({fmt(hh)}) is more than people ({fmt(ppl)}), and the age groups add "
                 f"to {fmt(age_sum)}, which matches the households number. The two boxes look swapped.",
                 f"Households {fmt(ppl)}, people {fmt(hh)}.")
        elif hh > ppl:
            flag(r, FIX, "More households than people",
                 f"Households ({fmt(hh)}) is more than people ({fmt(ppl)}). Every household has at least one person.",
                 "Ask the partner which number is right.")

        if typo_factor:
            flag(r, FIX, "Extra zeros in people served",
                 f"People served is {fmt(ppl)}, but the age groups add to {fmt(age_sum)}. "
                 f"That is exactly {typo_factor:,} times larger, which looks like extra zeros typed.",
                 f"People served {fmt(age_sum)}.")
        elif not swapped and age_sum != ppl and any(a is not None for a in ages):
            diff = age_sum - ppl
            sev = FIX if abs(diff) > max(10, 0.05 * ppl) else CHECK
            worst = max(zip(AGE_COLS, ages), key=lambda x: (x[1] or 0))
            flag(r, sev, "Age groups don't add up",
                 f"The age groups add to {fmt(age_sum)} but people served is {fmt(ppl)} "
                 f"({'+' if diff > 0 else ''}{diff:,}). The largest group is {worst[0]} at {fmt(worst[1])}.",
                 f"Check the age boxes; one is likely off by {abs(diff):,}.")

        if not swapped and not typo_factor and eth_sum != ppl and any(e is not None for e in eths):
            diff = eth_sum - ppl
            sev = FIX if abs(diff) > max(10, 0.05 * ppl) else CHECK
            flag(r, sev, "Ethnicity doesn't add up",
                 f"The five ethnicity groups add to {fmt(eth_sum)} but people served is {fmt(ppl)} "
                 f"({'+' if diff > 0 else ''}{diff:,}).",
                 "Ask the partner for the missing or extra count.")

        # People per household
        if hh and not swapped and not typo_factor and hh <= ppl:
            ratio = ppl / hh
            if ratio > 7:
                flag(r, CHECK, "Unusual household size",
                     f"{ratio:.1f} people per household ({fmt(ppl)} people, {fmt(hh)} households). Most sites are 2 to 4.",
                     "Confirm both totals with the partner.")
            if ratio == 1.0 and ptype not in ("Senior housing site", "Shelter or residential program"):
                flag(r, CHECK, "Households equal people",
                     f"Households and people are both {fmt(hh)} at a {ptype.lower() or 'site'}. "
                     "That only happens when everyone lives alone.",
                     "Ask if the households number was copied into people.")

        # Veterans
        vets = num(r.get("veterans"))
        adults = (ages[1] or 0) + (ages[2] or 0)
        if vets is not None and adults and vets > adults:
            flag(r, FIX, "More veterans than adults",
                 f"{fmt(vets)} veterans but only {fmt(adults)} adults.", "Ask the partner.")

        # Size against what the partner usually serves
        fpw = num(p.get("families_per_week"))
        if fpw and not swapped:
            exp_hh = fpw if r["report_kind"] == "Mobile market" else round(fpw * 4.33)
            if exp_hh and (hh > exp_hh * 3 or hh < exp_hh / 3):
                flag(r, CHECK, "Far from usual size",
                     f"{fmt(hh)} households this month. This partner usually serves about {fmt(exp_hh)} "
                     f"({fpw} families a week on file).",
                     "Confirm with the partner, or update the partner profile if they've grown.")

        # Percent food from MCFB
        pct = num(r.get("pct_food_from_mcfb"))
        if pct is not None and not (0 <= pct <= 100):
            flag(r, FIX, "Percent out of range",
                 f"Share of food from MCFB is {pct}%, outside 0 to 100.", "Ask the partner.")

        # Meals
        meals = num(r.get("meals_served"))
        if ptype == "Meal site" and meals is None:
            flag(r, CHECK, "Meals missing", "Meal site left meals served blank.", "Ask for meals served.")

        # Mobile market date
        dd = (r.get("date_of_distribution") or "").strip()
        if r["report_kind"] == "Mobile market":
            if not dd:
                flag(r, CHECK, "Market date missing", "Mobile market report has no market date.", "Ask for the date.")
            elif not dd.startswith(month):
                flag(r, FIX, "Market date outside month",
                     f"Market date {dd} is not in {month}.", "Check it's the right month's report.")

        # ZIP breakdown
        zr = zip_rows.get(r["report_id"], [])
        if zr:
            zsum = sum(num(z["people"]) or 0 for z in zr)
            target = age_sum if (swapped or typo_factor) else ppl
            if zsum != target:
                diff = zsum - target
                flag(r, FIX if abs(diff) > max(10, 0.05 * target) else CHECK, "ZIP totals don't match",
                     f"People by ZIP add to {fmt(zsum)} but the report says {fmt(target)} people "
                     f"({'+' if diff > 0 else ''}{diff:,}). The Houston ZIP file would be off.",
                     "Ask the partner to correct the ZIP breakdown.")
            outside = sorted({z["zip"] for z in zr if z["zip"] not in service_zips})
            if outside:
                n_out = sum(num(z["people"]) or 0 for z in zr if z["zip"] not in service_zips)
                flag(r, CHECK, "ZIP outside service area",
                     f"{fmt(n_out)} people listed under {', '.join(outside)}, which is not one of the "
                     f"{len(service_zips)} service-area ZIP codes. Could be a typo or a neighbor from outside the county.",
                     "Confirm the ZIP with the partner.")
        elif not r.get("source", "").startswith("Link2Feed"):
            flag(r, CHECK, "No ZIP breakdown",
                 "Form report has no people-by-ZIP rows, so this partner is missing from the Houston ZIP file.",
                 "Ask the partner for people by ZIP.")

        # Late
        sub = (r.get("submitted_on") or "").strip()
        if sub and sub > due:
            days = (date.fromisoformat(sub) - date.fromisoformat(due)).days
            flag(r, FYI, "Submitted late",
                 f"Submitted {sub}, {days} day{'s' if days != 1 else ''} after the {due} deadline.", "")

        if (r["partner_id"], r["report_kind"]) not in exp_keys:
            flag(r, CHECK, "Not on the checklist",
                 f"{r['partner_id']} wasn't expected to file a {r['report_kind']} report this month.",
                 "Check the partner's schedule.")

        seen[(r["partner_id"], r["report_kind"])].append(r)

    # Duplicates
    for key, rs in seen.items():
        due_n = num(exp_keys.get(key, {}).get("reports_due")) or 1
        if len(rs) > due_n:
            sig = lambda x: tuple(x[c] for c in ["total_households", "total_individuals", *AGE_COLS, *ETH_COLS])
            first = rs[0]
            for r in rs[1:]:
                same = sig(r) == sig(first)
                flag(r, FIX, "Duplicate report" if same else "Extra report",
                     (f"Same numbers as {first['report_id']} (submitted {first['submitted_on']}). "
                      "Counting both would double this partner." if same else
                      f"{key[0]} owed {due_n} {key[1]} report(s) but sent {len(rs)}. "
                      f"Different numbers from {first['report_id']}."),
                     f"Keep one; drop {r['report_id']} from totals." if same else "Ask which is the final one.")

    order = {FIX: 0, CHECK: 1, FYI: 2}
    flags.sort(key=lambda f: (order[f["severity"]], f["report_id"]))
    return flags


def missing_reports(reports, expected, partners, month):
    got = Counter((r["partner_id"], r["report_kind"]) for r in reports)
    out = []
    for e in expected:
        key = (e["partner_id"], e["report_kind"])
        due_n = num(e["reports_due"]) or 0
        if got[key] < due_n:
            on_l2f = e.get("on_link2feed", "").lower() == "yes"
            p = partners.get(e["partner_id"], {})
            if on_l2f:
                action = "Pull from Link2Feed (MCFB staff)"
                draft = ""
            else:
                action = "Send reminder"
                draft = (f"Hi from Montgomery County Food Bank! We haven't received your {month_name(month)} "
                         f"{e['report_kind'].lower()} report yet (partner {e['partner_id']}). It was due "
                         f"on the 3rd. Could you send it through the Airtable form this week? "
                         f"If you didn't distribute in {month_name(month)}, just reply and let us know. Thank you!")
            out.append({
                "partner_id": e["partner_id"],
                "partner_type": p.get("type", ""),
                "report_kind": e["report_kind"],
                "reports_due": due_n,
                "reports_received": got[key],
                "how_they_report": p.get("reports_monthly_by", ""),
                "action": action,
                "draft_reminder_for_staff_to_send": draft,
                "approved_by": "",
                "sent_on": "",
            })
    return out


def month_name(month):
    y, m = month.split("-")
    return date(int(y), int(m), 1).strftime("%B")


def unique_people_by_zip(visits, service_zips, zip_towns, month):
    """Count each person once per ZIP. person_key is a random code, never a name."""
    # A person's ZIP: most common non-blank ZIP across all their visits.
    zips_for = defaultdict(Counter)
    for v in visits:
        if v["person_key"] and v["home_zip"]:
            zips_for[v["person_key"]][v["home_zip"]] += 1
    home = {k: c.most_common(1)[0][0] for k, c in zips_for.items()}

    def tally(rows):
        stats = defaultdict(lambda: {"visits": 0, "people": set(), "anon": 0, "hh_size": {}})
        filled = 0
        for v in rows:
            z = v["home_zip"]
            if not z and v["person_key"] in home:
                z = home[v["person_key"]]
                filled += 1
            z = z or "unknown"
            s = stats[z]
            s["visits"] += 1
            if v["person_key"]:
                s["people"].add(v["person_key"])
                # keep the latest household size for each person
                s["hh_size"][v["person_key"]] = (v["visit_date"], num(v["household_size"]) or 1)
            else:
                s["anon"] += 1
        return stats, filled

    nov = [v for v in visits if v["visit_date"].startswith(month)]
    s_m, filled_m = tally(nov)
    s_q, _ = tally(visits)
    months = sorted({v["visit_date"][:7] for v in visits})

    rows = []
    for z in sorted(set(s_q) | set(s_m), key=lambda x: (x == "unknown", x)):
        a, q = s_m.get(z), s_q.get(z)
        rows.append({
            "zip": z,
            "town": zip_towns.get(z, ""),
            "in_service_area": "yes" if z in service_zips else ("" if z == "unknown" else "no"),
            f"visits_{month}": a["visits"] if a else 0,
            f"unique_people_{month}": len(a["people"]) if a else 0,
            f"est_household_members_{month}": sum(h for _, h in a["hh_size"].values()) if a else 0,
            f"anonymous_visits_{month}": a["anon"] if a else 0,
            f"unique_people_{months[0]}_to_{months[-1]}": len(q["people"]) if q else 0,
        })
    total_people = len({v["person_key"] for v in nov if v["person_key"]})
    multi_site = Counter()
    for v in nov:
        if v["person_key"]:
            multi_site[v["person_key"]] += 0
    sites = defaultdict(set)
    for v in nov:
        if v["person_key"]:
            sites[v["person_key"]].add(v["partner_id"])
    info = {
        "visits": len(nov),
        "unique_people": total_people,
        "anonymous": sum(1 for v in nov if not v["person_key"]),
        "zip_filled": filled_m,
        "multi_site_people": sum(1 for s in sites.values() if len(s) > 1),
        "partners": len({v["partner_id"] for v in nov}),
        "months": months,
    }
    return rows, info


def leadership_totals(reports, flags):
    held = {f["report_id"] for f in flags if f["severity"] == FIX}
    cols = ["total_households", "total_individuals", *AGE_COLS, "veterans", *ETH_COLS, "meals_served"]
    clean = {c: 0 for c in cols}
    allr = {c: 0 for c in cols}
    for r in reports:
        for c in cols:
            v = num(r.get(c)) or 0
            allr[c] += v
            if r["report_id"] not in held:
                clean[c] += v
    return [{"measure": c, "all_reports_as_submitted": allr[c],
             "excluding_reports_held_for_review": clean[c]} for c in cols], held



# ---------------------------------------------------------------- follow-up tracker

LOG_FIELDS = ["date", "partner_id", "report_kind", "channel", "contacted_by", "outcome", "notes"]
DONE_OUTCOMES = ("resolved", "report received", "no distribution", "confirmed")


def read_log(path):
    """The follow-up log is staff's own record. The checker reads it and never rewrites it."""
    if not os.path.exists(path):
        with open(path, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(LOG_FIELDS)
        return []
    return read_csv(path)


def followup_tracker(reports, flags, expected, partners, log, month, due):
    by_key = defaultdict(list)
    for r in reports:
        by_key[(r["partner_id"], r["report_kind"])].append(r)
    flags_by_report = defaultdict(list)
    for f in flags:
        flags_by_report[f["report_id"]].append(f)
    contacts = defaultdict(list)
    for l in sorted(log, key=lambda x: x.get("date", "")):
        contacts[(l["partner_id"], l.get("report_kind") or "")].append(l)

    mname = month_name(month)
    rows = []
    for e in expected:
        key = (e["partner_id"], e["report_kind"])
        pid, kind = key
        p = partners.get(pid, {})
        rs = by_key.get(key, [])
        on_l2f = e.get("on_link2feed", "").lower() == "yes"
        hist = contacts.get(key, []) + contacts.get((pid, ""), [])
        hist.sort(key=lambda x: x.get("date", ""))
        last = hist[-1] if hist else {}
        closed = (last.get("outcome", "").strip().lower().startswith(DONE_OUTCOMES))

        rflags = [f for r in rs for f in flags_by_report[r["report_id"]] if f["check"] != "Submitted late"]
        fix = [f for f in rflags if f["severity"] == FIX]
        chk = [f for f in rflags if f["severity"] == CHECK]
        sub = min((r.get("submitted_on") or "" for r in rs), default="")
        days_late = (date.fromisoformat(sub) - date.fromisoformat(due)).days if sub and sub > due else 0

        subject = body = ""
        if not rs:
            status = "Missing"
            if on_l2f:
                next_step = "Pull numbers from Link2Feed (MCFB staff)"
            elif len(hist) >= 2:
                next_step = f"Call the partner ({len(hist)} reminders already logged)"
            else:
                n = len(hist) + 1
                next_step = "Send first reminder (draft ready)" if n == 1 else "Send second reminder (draft ready)"
                subject = f"{'Reminder' if n == 1 else 'Second reminder'}: {mname} {kind.lower()} report for {pid}"
                body = (f"Hello,\n\nWe haven't received your {mname} {kind.lower()} report yet (partner {pid}). "
                        f"It was due on {due}. "
                        + (f"We know things are busy; this is our second note since {hist[-1]['date']}. "
                           if n > 1 else "")
                        + "Could you submit it this week? If you didn't distribute in "
                        f"{mname}, just reply and let us know so we can close it out.\n\n"
                        "Thank you for everything you do,\nMontgomery County Food Bank Programs Team")
        elif fix or chk:
            status = "Reported, needs a fix" if fix else "Reported, check with partner"
            next_step = ("Confirm numbers with partner (draft ready)" if fix
                         else "Optional: confirm with partner (draft ready)")
            items = "\n".join(f"  - {f['check']}: {f['reason']}" for f in fix + chk)
            subject = f"Quick check on your {mname} report ({', '.join(r['report_id'] for r in rs)})"
            body = (f"Hello,\n\nThank you for sending your {mname} report. A few numbers didn't line up, "
                    f"and we want to get them right before totals go out:\n\n{items}\n\n"
                    "Could you reply with the correct numbers, or tell us if what you sent is right? "
                    "Thank you!\n\nMontgomery County Food Bank Programs Team")
        else:
            status = "Reported late" if days_late else "Reported on time"
            next_step = "Done"

        if closed and next_step != "Done":
            next_step = f"Done ({last.get('outcome')})"
            subject = body = ""

        rows.append({
            "partner_id": pid,
            "partner_type": p.get("type", ""),
            "report_kind": kind,
            "how_they_report": p.get("reports_monthly_by", ""),
            "status": status,
            "report_ids": " ".join(r["report_id"] for r in rs),
            "submitted_on": sub,
            "days_late": days_late,
            "open_flags": len(rflags),
            "times_contacted": len(hist),
            "last_contact": f"{last.get('date', '')} {last.get('channel', '')}: {last.get('outcome', '')}".strip(" :") if last else "",
            "next_step": next_step,
            "draft_email_subject": subject,
            "draft_email_body": body,
        })
    order = {"Missing": 0, "Reported, needs a fix": 1, "Reported, check with partner": 2,
             "Reported late": 3, "Reported on time": 4}
    rows.sort(key=lambda r: (r["next_step"].startswith("Done"), order[r["status"]], r["partner_id"]))
    return rows

# ---------------------------------------------------------------- writing

def write_csv(path, rows, fields=None):
    fields = fields or (list(rows[0].keys()) if rows else [])
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def write_html(path, month, reports, flags, missing, zip_rows, zip_info, totals, held, due, tracker):
    e = html.escape
    sev_css = {FIX: "fix", CHECK: "check", FYI: "fyi"}
    n_fix = len(held)
    n_check = len({f["report_id"] for f in flags if f["severity"] == CHECK} - held)
    clean_n = len(reports) - len({f["report_id"] for f in flags if f["severity"] != FYI})

    def table(rows, cols, cls=""):
        h = "".join(f"<th>{e(c)}</th>" for c in cols)
        b = "".join("<tr>" + "".join(f"<td>{e(str(r.get(c, '')))}</td>" for c in cols) + "</tr>" for r in rows)
        return f'<table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>'

    late = [f for f in flags if f["check"] == "Submitted late"]
    late_html = ("<p><b>Submitted late (" + str(len(late)) + "):</b> " +
                 ", ".join(f'{e(f["report_id"])} ({e(f["reason"].split(",")[1].split(" after")[0].strip())})' for f in late) +
                 ". These are in flags.csv as FYI.</p>") if late else ""
    flag_rows = "".join(
        f'<tr class="{sev_css[f["severity"]]}"><td><span class="pill {sev_css[f["severity"]]}">'
        f'{e(f["severity"][2:])}</span></td><td>{e(f["report_id"])}</td><td>{e(f["partner_id"])}</td>'
        f'<td>{e(f["check"])}</td><td>{e(f["reason"])}</td><td>{e(f["suggested_fix"])}</td></tr>'
        for f in flags if f["check"] != "Submitted late")
    zcols = list(zip_rows[0].keys()) if zip_rows else []
    tot_rows = [{"Measure": t["measure"].replace("_", " "),
                 "As submitted": f'{t["all_reports_as_submitted"]:,}',
                 "Without held reports": f'{t["excluding_reports_held_for_review"]:,}'} for t in totals]
    miss_rows = [{"Partner": m["partner_id"], "Type": m["partner_type"], "Report": m["report_kind"],
                  "Next step": m["action"], "Draft (staff approve before sending)": m["draft_reminder_for_staff_to_send"]}
                 for m in missing]

    sc = Counter(t["status"] for t in tracker)
    status_line = ", ".join(f"{v} {k.lower()}" for k, v in sorted(sc.items(), key=lambda x: -x[1]))
    status_line = f"{len(tracker)} reports owed: " + status_line
    todo = [t for t in tracker if not t["next_step"].startswith("Done")]
    stcss = {"Missing": "fix", "Reported, needs a fix": "fix", "Reported, check with partner": "check"}
    todo_html = "".join(
        f'<div class="card"><div><span class="pill {stcss.get(t["status"], "fyi")}">{e(t["status"])}</span> '
        f'<b>{e(t["partner_id"])}</b> · {e(t["partner_type"])} · {e(t["report_kind"])}'
        f'{" · contacted " + str(t["times_contacted"]) + "x, last " + e(t["last_contact"]) if t["times_contacted"] else ""}</div>'
        f'<div class="next">Next: {e(t["next_step"])}</div>'
        + (f'<details><summary>Draft email: {e(t["draft_email_subject"])}</summary><pre>{e(t["draft_email_body"])}</pre></details>'
           if t["draft_email_body"] else "")
        + "</div>" for t in todo) or "<p>No follow-ups needed.</p>"
    doc = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>Partner report check, {e(month_name(month))} {e(month[:4])}</title>
<style>
body{{font:15px/1.45 -apple-system,Segoe UI,Roboto,sans-serif;color:#1d232a;max-width:1100px;margin:24px auto;padding:0 20px}}
h1{{font-size:24px;margin:0 0 4px}} h2{{font-size:18px;margin:32px 0 8px;border-bottom:1px solid #ddd;padding-bottom:4px}}
.sub{{color:#5b6570;margin:0 0 20px}}
.tiles{{display:flex;gap:12px;flex-wrap:wrap}} .tile{{flex:1;min-width:150px;border:1px solid #dde1e5;border-radius:8px;padding:12px}}
.tile b{{display:block;font-size:26px}} .tile span{{color:#5b6570;font-size:13px}}
table{{border-collapse:collapse;width:100%;font-size:13.5px}} th,td{{text-align:left;padding:6px 8px;border-bottom:1px solid #eceef0;vertical-align:top}}
th{{background:#f5f6f7;font-weight:600}}
.pill{{display:inline-block;border-radius:10px;padding:1px 8px;font-size:12px;font-weight:600;white-space:nowrap}}
.pill.fix{{background:#fde2e1;color:#a4161a}} .pill.check{{background:#fff1cc;color:#7a5300}} .pill.fyi{{background:#e6eef7;color:#2b4a6f}}
.card{{border:1px solid #dde1e5;border-radius:8px;padding:10px 14px;margin:8px 0}} .next{{margin-top:4px;font-weight:600}} pre{{white-space:pre-wrap;background:#f9fafb;padding:10px;border-radius:6px;font:13px/1.4 inherit}} summary{{cursor:pointer;color:#2b4a6f;margin-top:4px}}
.note{{background:#f5f6f7;border-radius:8px;padding:10px 14px;color:#3a434c;font-size:13.5px}}
@media print{{h2{{break-before:auto}} body{{margin:0}}}}
</style></head><body>
<h1>Partner report check: {e(month_name(month))} {e(month[:4])}</h1>
<p class="sub">For the Programs team to review. Nothing here has been changed in Airtable or Link2Feed, and no reminders have been sent.</p>
<div class="tiles">
<div class="tile"><b>{len(reports)}</b><span>reports received</span></div>
<div class="tile"><b>{n_fix}</b><span>reports to fix before totals</span></div>
<div class="tile"><b>{n_check}</b><span>more to check with the partner</span></div>
<div class="tile"><b>{clean_n}</b><span>reports with no issues</span></div>
<div class="tile"><b>{len(missing)}</b><span>reports not received</span></div>
<div class="tile"><b>{zip_info['unique_people']:,}</b><span>different people in Link2Feed visits ({zip_info['visits']:,} visits)</span></div>
</div>

<h2>1. Reports that look wrong</h2>
<p class="note">Each flag says what the checker saw. A person decides what to do: call the partner, fix it in Airtable, or mark it fine. Record that in the staff_decision column of flags.csv.</p>
<table><thead><tr><th>Level</th><th>Report</th><th>Partner</th><th>Check</th><th>Why it was flagged</th><th>Suggested fix</th></tr></thead><tbody>{flag_rows}</tbody></table>
{late_html}

<h2>2. Follow-up board: who to contact</h2>
<p class="note">{e(status_line)}. Drafts are not sent. A staff member reads each one, sends it from their own email or phone, and adds a line to followup_log.csv (date, partner, channel, outcome). The next run picks that up: a second reminder after one, a phone call after two, and "Done" once the outcome is resolved.</p>
{todo_html}

<h2>3. Totals for leadership (due the 8th)</h2>
<p class="note">"Without held reports" leaves out the {n_fix} reports marked "Fix before totals" ({e(", ".join(sorted(held)))}). Once those are corrected, re-run the checker.</p>
{table(tot_rows, ["Measure", "As submitted", "Without held reports"])}

<h2>4. People counted once, by ZIP (Link2Feed visits)</h2>
<p class="note">From {zip_info['visits']:,} de-identified visits at {zip_info['partners']} Link2Feed partners in {e(month_name(month))}: {zip_info['unique_people']:,} different people.
{zip_info['multi_site_people']:,} of them visited more than one pantry, so adding up partner reports would count them twice.
{zip_info['anonymous']:,} anonymous visits have no person code and can't be de-duplicated; they're shown separately.
{zip_info['zip_filled']:,} visits with a blank ZIP were placed using that person's ZIP from another visit. Each person is a random code; no names are used.</p>
{table(zip_rows, zcols)}

<p class="sub" style="margin-top:28px">Generated by check_reports.py. Deadline used for late reports: {e(due)}.</p>
</body></html>"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)


# ---------------------------------------------------------------- one upload

REQUIRED = ["report_id", "partner_id", "report_kind", "total_households", "total_individuals",
            *AGE_COLS, "veterans", *ETH_COLS]


def check_upload(a):
    """Check a single partner's uploaded CSV the moment it arrives."""
    d = lambda f: os.path.join(a.data, f)
    rows = read_csv(a.upload)
    missing_cols = [c for c in REQUIRED if c not in (rows[0].keys() if rows else [])]
    if missing_cols:
        sys.exit(f"This file is missing columns: {', '.join(missing_cols)}. "
                 "Ask the partner to use the monthly report template.")
    for r in rows:
        r.setdefault("source", "CSV upload")
    by_zip = read_csv(a.upload_zip) if a.upload_zip else []
    partners = {p["partner_id"]: p for p in read_csv(d(a.partners))}
    zips = read_csv(d(a.zips))
    service = {z["zip"] for z in zips if z.get("in_mcfb_service_area", "yes") == "yes"}
    expected = read_csv(d(a.expected))
    flags = check_reports(rows, by_zip, expected, partners, service, a.month, a.due)
    os.makedirs(a.out, exist_ok=True)
    out = os.path.join(a.out, "upload_check.csv")
    write_csv(out, flags, ["severity", "report_id", "partner_id", "partner_type", "source", "check",
                           "reason", "suggested_fix", "staff_decision"])
    ids = ", ".join(sorted({r["report_id"] for r in rows}))
    if not flags:
        print(f"{ids}: no problems found. Ready for staff to accept.")
        return
    print(f"{ids}: {len(flags)} thing(s) for staff to look at (saved to {out}):")
    for f in flags:
        print(f"  [{f['severity'][2:]}] {f['check']}: {f['reason']}")
        if f["suggested_fix"]:
            print(f"      Suggested: {f['suggested_fix']}")


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=os.path.join(HERE, "..", "data"), help="folder with the CSV exports")
    ap.add_argument("--out", default=os.path.join(HERE, "output"), help="folder to write results")
    ap.add_argument("--month", default="2026-11", help="reporting month, YYYY-MM")
    ap.add_argument("--due", default="2026-12-03", help="report deadline, YYYY-MM-DD")
    ap.add_argument("--reports", default="p4a_partner_reports_nov.csv")
    ap.add_argument("--by-zip", default="p4a_partner_reports_nov_by_zip.csv")
    ap.add_argument("--expected", default="p4a_expected_reports_nov.csv")
    ap.add_argument("--visits", default="p4a_visits_deidentified.csv")
    ap.add_argument("--partners", default="shared_partners.csv")
    ap.add_argument("--zips", default="shared_zip_codes.csv")
    ap.add_argument("--log", default=os.path.join(HERE, "followup_log.csv"),
                    help="staff's follow-up log (date, partner, channel, outcome); read, never rewritten")
    ap.add_argument("--upload", help="check one partner's uploaded report CSV on its own")
    ap.add_argument("--upload-zip", help="that partner's people-by-ZIP CSV, if they sent one")
    a = ap.parse_args()
    if a.upload:
        return check_upload(a)

    d = lambda f: os.path.join(a.data, f)
    reports = read_csv(d(a.reports))
    by_zip = read_csv(d(a.by_zip))
    expected = read_csv(d(a.expected))
    visits = read_csv(d(a.visits))
    partners = {p["partner_id"]: p for p in read_csv(d(a.partners))}
    zips = read_csv(d(a.zips))
    service_zips = {z["zip"] for z in zips if z.get("in_mcfb_service_area", "yes") == "yes"}
    zip_towns = {z["zip"]: z["town"] for z in zips}

    flags = check_reports(reports, by_zip, expected, partners, service_zips, a.month, a.due)
    missing = missing_reports(reports, expected, partners, a.month)
    zip_rows, zip_info = unique_people_by_zip(visits, service_zips, zip_towns, a.month)
    totals, held = leadership_totals(reports, flags)
    log = read_log(a.log)
    tracker = followup_tracker(reports, flags, expected, partners, log, a.month, a.due)

    os.makedirs(a.out, exist_ok=True)
    write_csv(os.path.join(a.out, "flags.csv"), flags,
              ["severity", "report_id", "partner_id", "partner_type", "source", "check",
               "reason", "suggested_fix", "staff_decision"])
    write_csv(os.path.join(a.out, "missing_reports.csv"), missing,
              ["partner_id", "partner_type", "report_kind", "reports_due", "reports_received",
               "how_they_report", "action", "draft_reminder_for_staff_to_send", "approved_by", "sent_on"])
    write_csv(os.path.join(a.out, "unique_people_by_zip.csv"), zip_rows)
    write_csv(os.path.join(a.out, "leadership_totals.csv"), totals)
    write_csv(os.path.join(a.out, "followup_tracker.csv"), tracker)
    write_html(os.path.join(a.out, "summary.html"), a.month, reports, flags, missing,
               zip_rows, zip_info, totals, held, a.due, tracker)

    print(f"Checked {len(reports)} reports for {a.month}.")
    print(f"  {len(held)} to fix before totals, {len(flags)} flags in all -> output/flags.csv")
    print(f"  {len(missing)} reports not received -> output/missing_reports.csv")
    print(f"  {sum(1 for t in tracker if not t['next_step'].startswith('Done'))} partners to follow up, drafts ready -> output/followup_tracker.csv")
    print(f"  {zip_info['unique_people']:,} different people from {zip_info['visits']:,} visits -> output/unique_people_by_zip.csv")
    print(f"  Open output/summary.html to review everything on one page.")


if __name__ == "__main__":
    main()
