"""python report.py -> report.html, built only from the saved results files."""
import html
import json
from collections import Counter

load = lambda n: json.load(open(f"results_{n}.json"))  # noqa: E731
E = html.escape


def totals(cases, col):
    t = Counter()
    for c in cases:
        kind = "real" if c[2] is None else "fix" if c[2] else "stop"
        t[kind, "n"] += 1
        t[kind, c[col]] += 1
    t["wrong"] = sum(v for k, v in t.items() if isinstance(k, tuple) and k[1] == "WRONG DATA")
    t["broken"] = t["fix", "n"] + t["stop", "n"]
    return t


def cell(counts, days):
    order = ["repaired", "passed", "stopped or asked", "asked, right repair", "asked, wrong repair", "stopped", "false alarm", "WRONG DATA"]
    css = {"repaired": "ok", "passed": "ok", "stopped or asked": "ok", "WRONG DATA": "bad", "false alarm": "ask"}
    return "<br>".join(f'<span class="{css.get(k, "ask")}">{counts[k]} {E(k.lower())}</span>' for k in order if counts.get(k))


def main():
    test, fresh, quiet, pm = load("fresh"), load("heldout_frozen"), load("quiet"), load("pipemend")
    final, frozen = test, fresh
    a, b, z = totals(final["cases"], 3), totals(final["cases"], 4), totals(frozen["cases"], 3)
    calm = sum(q[1] == "healthy" for q in quiet)
    rows = "".join(f"<tr><th>{E(n)}</th><td>{cell(final['table']['antibody'][n], 0)}</td><td>{cell(final['table']['prototype'][n], 0)}</td></tr>"
                   for n in final["table"]["antibody"])
    group = {}
    for iid, title, want, _, o, *_ in pm:
        group.setdefault((iid, title), Counter())[o] += 1
    prow = "".join(f"<tr><th>{E(t)}</th><td>{cell(c, 0)}</td></tr>" for (_, t), c in group.items())
    pc = Counter(x[4] for x in pm)
    fixable = sum(x[2] == "fix" for x in pm)
    pct = lambda x, n: f"{100 * x / n:.1f}%"  # noqa: E731
    facts = {
        "final days": final["days"], "final broken": a["broken"], "final wrong": a["wrong"],
        "final fix rate": pct(a["fix", "repaired"], a["fix", "n"]), "prototype wrong": b["wrong"],
        "prototype fix rate": pct(b["fix", "repaired"], b["fix", "n"]),
        "frozen days": frozen["days"], "frozen broken": z["broken"], "frozen wrong": z["wrong"],
        "frozen fix rate": pct(z["fix", "repaired"], z["fix", "n"]), "frozen wrong rate": pct(z["wrong"], z["broken"]),
        "quiet": f"{calm} of {len(quiet)}", "pipemend": dict(pc), "pipemend n": len(pm), "pipemend fixable": fixable}
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Antibody 2 results</title><style>
:root{{--bg:#fbfaf7;--ink:#1d2430;--soft:#5b6472;--line:#dcd9d0;--ok:#1c6b4a;--ask:#7a5a00;--bad:#b3261e}}
@media(prefers-color-scheme:dark){{:root{{--bg:#14181f;--ink:#e8eaee;--soft:#a3acba;--line:#323945;--ok:#6fd0a3;--ask:#e0b84c;--bad:#ff8a80}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:17px/1.55 Georgia,serif}}
main{{max-width:860px;margin:auto;padding:40px 20px 80px}}h1{{font-size:38px;line-height:1.15;margin:0 0 12px}}h2{{font-size:24px;margin:48px 0 8px}}
p{{max-width:66ch}}.soft,caption{{color:var(--soft)}}dl{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:24px;margin:32px 0}}
dt{{font-size:34px;line-height:1.1}}dd{{margin:6px 0 0;color:var(--soft);font-size:15px}}
.wrap{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;font:15px/1.45 system-ui,sans-serif}}th,td{{text-align:left;vertical-align:top;padding:9px 12px 9px 0;border-bottom:1px solid var(--line)}}
tbody th{{font-weight:500}}.ok{{color:var(--ok)}}.ask{{color:var(--ask)}}.bad{{color:var(--bad);font-weight:700}}li{{margin:6px 0;max-width:66ch}}
</style></head><body><main>
<h1>Antibody 2</h1>
<p>It repairs a broken data feed only when separate evidence in the data supports the repair. Otherwise it asks a person or stops.</p>
<dl><div><dt>{a['wrong']} of {a['broken']}</dt><dd>broken batches loaded with wrong data, on {final['days']} unseen flight days</dd></div>
<div><dt>{facts['final fix rate']}</dt><dd>of fixable batches repaired exactly, with no person involved</dd></div>
<div><dt>{calm} of {len(quiet)}</dt><dd>untouched real days passed without a false alarm</dd></div>
<div><dt>{b['wrong']} of {b['broken']}</dt><dd>wrong loads by the first prototype on the same batches</dd></div></dl>
<p>The version frozen before testing did slightly worse on {frozen['days']} other held-out days: {z['wrong']} of {z['broken']} broken batches ({facts['frozen wrong rate']}) were loaded, all of them files cut short. The row-count limit was tightened after that.</p>
<h2>Real flights, injected faults</h2>
<p class="soft">Every flight that left New York on {final['days']} days between August and December 2013. Each day was judged using only the 28 days before it.</p>
<div class="wrap"><table><thead><tr><th>Fault</th><th>Antibody 2</th><th>First prototype</th></tr></thead><tbody>{rows}</tbody></table></div>
<h2>Faults designed by someone else</h2>
<p>PipeMend is an independent benchmark by Akshay Sharma. Of {len(pm)} cases that affect its transactions feed, {fixable} were fixable: {pc['repaired']} were repaired and {pc['asked, right repair']} were proposed correctly for approval. <span class="bad">{pc['WRONG DATA']} cases loaded wrong data</span>, all from one fault: amounts silently reported after fees.</p>
<p class="soft">Three bugs were fixed after the first run on these cases, so this table is not a blind test.</p>
<div class="wrap"><table><thead><tr><th>Fault</th><th>Antibody 2, 5 runs each</th></tr></thead><tbody>{prow}</tbody></table></div>
<h2>What it cannot do</h2><ul>
<li><b>Small, quiet changes.</b> If a value shifts by less than its normal daily variation and nothing else in the feed checks it, the change goes unnoticed. The self-drill lists these blind spots in advance.</li>
<li><b>Scattered typing errors.</b> On five real dirty tables from the Raha project, all 40 batches were stopped and none were repaired. It handles changes to a whole feed, not cleaning cell by cell.</li>
<li><b>Outside knowledge.</b> Currency rates, time zones and renamed status codes need a person.</li>
<li><b>Tables without a steady history.</b> On those same five tables, 12 of 40 clean batches also raised a false alarm.</li></ul>
</main></body></html>"""
    raha = load("raha")
    clean, ok = sum(v["clean batches"] for v in raha.values()), sum(v["clean batches passed"] for v in raha.values())
    assert (clean, clean - ok) == (40, 12), (clean, ok)
    assert all(v["dirty batch: stopped"] == 8 for v in raha.values())
    open("report.html", "w", encoding="utf-8").write(page)
    print(json.dumps(facts, indent=1))


main()
