"""Hindi narration for the video briefing (the same story and figures, told in Hindi).

Works on a finished report from ``narrative.build_report``: every slide keeps its data and layout, and its
narration, chapter title and question are rewritten in Hindi from that data. Finance terms that leaders use in
English every day (Revenue, Operating expenses, Net profit) stay in English, as Hindi business explainers do.
Figures are formatted exactly as in the English report; ``speak`` turns them into words the Hindi voice reads.
"""
from __future__ import annotations

import copy
import re

from cfo_agent import fmt

MONTHS = {"Jan": "जनवरी", "Feb": "फ़रवरी", "Mar": "मार्च", "Apr": "अप्रैल", "May": "मई", "Jun": "जून", "Jul": "जुलाई",
          "Aug": "अगस्त", "Sep": "सितंबर", "Oct": "अक्टूबर", "Nov": "नवंबर", "Dec": "दिसंबर"}
TITLES = {  # key: (chapter title, chapter question)
    "kpis": ("स्कोरकार्ड", None), "pnl": ("महीने दर महीने", "हर महीना एक जैसा, या बस एक अच्छा महीना?"),
    "opex": ("पैसा कहाँ गया", "खर्च किस पर हुआ?"), "cos": ("काम की लागत", "काम पूरा करने में कितना लगा?"),
    "receivables": ("आपका बकाया पैसा", "क्या पैसा सच में आया?"), "customers": ("बिल कौन भरता है", "सबसे बड़े ग्राहक कौन हैं?"),
    "hook": ("बड़ा सवाल", None), "twist": ("कहानी का ट्विस्ट", None), "recap": ("तीन बातें याद रखिए", None),
    "cta": ("अब आपकी बारी", None),
}
KICKERS = {"THE TWIST": "ट्विस्ट", "THE ANSWER": "जवाब", "RECAP": "सार", "YOUR NEXT STEP": "अगला कदम"}

m = fmt.money


def _p(v: float | None) -> str:
    return "" if v is None else f"{abs(v):.1f}%"


def _ud(v: float, up: str = "बढ़ा", down: str = "घटा") -> str:
    return up if v >= 0 else down


def _period(r: dict) -> str:
    p = r["period"]
    if p.endswith("YTD"):
        return "इस वित्त वर्ष में अब तक"
    if re.match(r"\d{4}-\d{2}$", p):
        d = r["period_display"].split()
        return f"{MONTHS.get(d[0][:3], d[0])} {d[-1]} में"
    return f"{r['period_display']} में"


def _versus(r: dict) -> str:
    if r["basis"] == "yoy":
        return "पिछले साल के मुकाबले"
    return "पिछले महीने के मुकाबले" if re.match(r"\d{4}-\d{2}$", r["period"]) else "पिछली तिमाही के मुकाबले"


def _ent(r: dict) -> str:
    return r["entity"].replace(" Pty Ltd", "")


def translate(report: dict) -> dict:
    """A Hindi copy of the report: same slides and data, Hindi narration and chapter text."""
    r = copy.deepcopy(report)
    r["lang"] = "hi"
    k = next((s["data"] for s in r["slides"] if s.get("kind") == "kpis"), None)
    mt = k["metrics"] if k else {}
    ar = (k or {}).get("receivables") or {}
    rev, np_, ox = mt.get("revenue"), mt.get("net_profit"), mt.get("operating_expenses")
    lead = next((s["data"].get("lead") for s in r["slides"] if s["key"] == "opex"), None)
    for s in r["slides"]:
        d = s.get("data", {})
        key, kind, st = s["key"], s.get("kind"), d.get("style")
        t, q = TITLES.get(key, TITLES.get(st or "", (None, None)))
        if t:
            s["title"] = t
            if s.get("chapter"):
                s["chapter"]["title"] = t
                s["chapter"]["q"] = q or f"{_period(r)}, {_versus(r)}"
        if d.get("kicker") in KICKERS:
            d["kicker"] = KICKERS[d["kicker"]]
        n = _narrate(r, s, d, kind, st, rev, np_, ox, ar, lead)
        if n:
            s["narration"] = n
    return r


def _narrate(r, s, d, kind, st, rev, np_, ox, ar, lead) -> list[str] | None:
    if st == "hook" and rev and np_:
        out = [f"{_period(r)} {_ent(r)} का Revenue {_p(rev['pct'])} {_ud(rev['delta'])}।"]
        if np_["pct"] is not None and np_["pct"] < rev["pct"]:
            out += [f"तो मुनाफ़ा भी {_p(rev['pct'])} बढ़ा होगा, है ना?",
                    f"नहीं। Net profit सिर्फ़ {_p(np_['pct'])} {_ud(np_['delta'])}।", "तो सवाल ये है, बाकी पैसा गया कहाँ?"]
            d["q"] = "तो बाकी पैसा गया कहाँ?"
        else:
            out += [f"और मुनाफ़ा उससे भी तेज़, {_p(np_['pct'])} {_ud(np_['delta'])}।", "चलिए देखते हैं, ये हुआ कैसे।"]
            d["q"] = "ये हुआ कैसे?"
        return out
    if kind == "kpis":
        mt = d["metrics"]
        gm, nm = mt["gross_margin"]["current"], mt["net_margin"]["current"]
        out = ["पहले देखते हैं स्कोरकार्ड।",
               f"Revenue {m(mt['revenue']['current'])} रहा, {_versus(r)} {_p(mt['revenue']['pct'])} {_ud(mt['revenue']['delta'], 'ज़्यादा', 'कम')}।",
               f"Gross profit {m(mt['gross_profit']['current'])}, और margin {gm:.1f}%।",
               f"Operating expenses {m(mt['operating_expenses']['current'])}, यानी {_p(mt['operating_expenses']['pct'])} {_ud(mt['operating_expenses']['delta'], 'बढ़े', 'घटे')}।",
               f"Net profit {m(mt['net_profit']['current'])}, margin {nm:.1f}%।"]
        if ar:
            out.append(f"और ग्राहकों पर {m(ar['total'])} बकाया है, जिसमें से {m(ar['overdue'])} की तारीख निकल चुकी है।")
        out.append(f"आसान भाषा में: क्लाइंट ने जो हर 100 डॉलर दिए, उनमें से {round(nm)} डॉलर आपके पास बचे।")
        return out
    if kind == "pnl":
        ms = [x for x in d["months"] if x.get("in_period", True)]
        if not ms:
            return None
        best = max(ms, key=lambda x: x["revenue"])
        a, b = ms[0], ms[-1]
        mn = lambda x: MONTHS.get(x["label"], x["label"])  # noqa: E731
        out = ["क्या कमाई हर महीने एक जैसी रही, या बस एक अच्छा महीना था?",
               f"सबसे अच्छा महीना {mn(best)} रहा, {m(best['revenue'])} की कमाई के साथ।"]
        if len(ms) > 1:
            out.append(f"{mn(a)} में कमाई {m(a['revenue'])} थी, और {mn(b)} में {m(b['revenue'])}।")
            out.append(f"Net margin {a['net_margin']:.1f}% से {_ud(b['net_margin'] - a['net_margin'], 'बढ़कर', 'घटकर')} {b['net_margin']:.1f}% हो गया।")
        out.append(f"कुल मिलाकर, Net profit {m(d.get('totals', {}).get('net_profit', 0))} रहा।")
        return out
    if kind == "lines":
        met, lines = d.get("metric", {}), d.get("lines", [])
        if s["key"] == "opex":
            out = ["अब सवाल ये: पैसा खर्च कहाँ हुआ?",
                   f"Operating expenses {m(met.get('current', 0))} रहे, यानी Revenue का {d.get('share_of_revenue', 0):.1f}%।"]
            ld, why = d.get("lead") or {}, (d.get("why") or {}).get("account") or {}
            if ld:
                out.append(f"सबसे बड़ा बदलाव {ld['name']} में आया, {m(abs(ld['delta']))} {_ud(ld['delta'])}।")
            if why:
                out.append(f"और इसका ज़्यादातर हिस्सा {why['name']} से आया।")
            return out
        out = ["काम पूरा करने में कितना खर्च आया?",
               f"Cost of sales {m(met.get('current', 0))} रही, Revenue का {d.get('share_of_revenue', 0):.1f}%।"]
        if lines:
            out.append(f"सबसे बड़ा हिस्सा {lines[0]['name']} का है, {m(lines[0]['current'])}।")
        return out
    if kind == "receivables":
        a = d["receivables"]
        prev = a.get("previous") or {}
        out = ["अब असली सवाल: क्या पैसा सच में आया?", f"ग्राहकों पर {m(a['total'])} बकाया है।",
               f"इसमें से {m(a['overdue'])}, यानी {a['overdue'] / max(a['total'], 1) * 100:.0f}%, की तारीख निकल चुकी है।"]
        dso = f"पैसा आने में औसतन {round(a.get('dso', 0))} दिन लगते हैं"
        out.append(dso + (f", पिछले साल {round(prev['dso'])} दिन लगते थे।" if prev.get("dso") else "।"))
        if a.get("customers"):
            c = a["customers"][0]
            out.append(f"सबसे ज़्यादा बकाया {re.sub(r' [(][A-E][)]$', '', c['customer'])} पर है, {m(c['balance'])}।")
        return out
    if kind == "customers":
        top = d["top"]
        it = top["items"][:5]
        if not it:
            return None
        share = sum(x["share"] for x in it)
        return ["तो बिल भरता कौन है?", f"सबसे बड़ा ग्राहक {it[0]['name']} है, {m(it[0]['revenue'])} के साथ।",
                f"टॉप पाँच ग्राहक मिलकर Revenue का {share:.0f}% देते हैं।",
                f"कुल {top.get('customers', 0)} ग्राहक हैं, " + ("यानी कमाई किसी एक ग्राहक पर टिकी नहीं है।" if share < 40 else "यानी कुछ ग्राहकों पर निर्भरता ज़्यादा है।")]
    if st == "twist" and rev and ox:
        faster = (ox["pct"] or 0) > (rev["pct"] or 0)
        d["sub"] = "खर्च, कमाई से तेज़ बढ़ा" if faster else "कमाई, खर्च से तेज़ बढ़ी"
        return ["और अब, कहानी का ट्विस्ट।",
                f"Revenue {_p(rev['pct'])} {_ud(rev['delta'])}, लेकिन Operating expenses {_p(ox['pct'])} {_ud(ox['delta'], 'बढ़े', 'घटे')}।",
                "यानी खर्च, कमाई से तेज़ बढ़ रहा है।" if faster else "यानी कमाई, खर्च से तेज़ बढ़ रही है। ये अच्छी ख़बर है।",
                f"सबसे बड़ा कारण: {lead['name']}।" if lead else "इस पर नज़र रखनी होगी।"]
    if st == "recap" and rev:
        items = [f"Revenue {_p(rev['pct'])} {_ud(rev['delta'], 'बढ़कर', 'घटकर')} {m(rev['current'])}।"]
        if ox:
            items.append(f"Operating expenses {_p(ox['pct'])} {_ud(ox['delta'], 'बढ़े', 'घटे')}" + (f", सबसे ज़्यादा {lead['name']}।" if lead else "।"))
        if ar:
            items.append(f"{m(ar['overdue'])} बकाया, और पैसा आने में {round(ar.get('dso', 0))} दिन।")
        d["items"], d["headline"] = items, "तीन बातें याद रखिए"
        return ["तीन बातें याद रखिए।"] + [f"{w}: {x}" for w, x in zip(("पहली", "दूसरी", "तीसरी"), items)]
    if st == "cta":
        d["headline"], d["ask"] = "अब आपकी बारी", "AI असिस्टेंट से पूछिए"
        return ["अब आपकी बारी।", "किसी भी आँकड़े पर सवाल पूछिए। AI असिस्टेंट हर जवाब सीधे खातों से देगा।",
                "और कोई बदलाव क्यों हुआ, उसकी वजह जोड़िए, ताकि अगली वीडियो में वो भी बताया जाए।"]
    if st == "custom_hook":
        return [f"{d.get('title', '')}।", f"आपने {len(d.get('points', []))} बातें बताईं।",
                "चलिए एक-एक करके देखते हैं, और हर बात को खातों से मिलाते हैं।"]
    if st == "message":
        return ["और आपकी आख़िरी बात:", f"{d.get('text', '')}।"] + ([f"खाते भी यही कहते हैं: {d['check']}।"] if d.get("check") and d.get("check_ok") else [])
    if kind == "focus":
        big = d.get("big") or {}
        out = [f"आपकी बात: {s['title']}।"]
        if big:
            out.append(f"खाते क्या कहते हैं? {big.get('label', '').replace(' change', '')} में {m(abs(big['value']))} का बदलाव, {_p(big.get('pct'))}।")
        return out
    return None


_MONEY = re.compile(r"([+\-]?)\$(\d[\d,]*(?:\.\d+)?)\s?([KMB])?")


def speak(text: str) -> str:
    """What the Hindi voice should say: '$2.72M' -> '2.72 मिलियन डॉलर', '14.7%' -> '14.7 प्रतिशत'."""
    unit = {"K": " हज़ार", "M": " मिलियन", "B": " बिलियन", None: ""}
    t = _MONEY.sub(lambda g: f"{g.group(2)}{unit[g.group(3)]} डॉलर", text)
    t = re.sub(r"(\d)%", r"\1 प्रतिशत", t)
    t = re.sub(r"\bFY(\d{4})", r"एफ़ वाई \1", t).replace("YTD", "").replace(" vs ", " बनाम ")
    return t
