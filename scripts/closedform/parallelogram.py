#!/usr/bin/env python3
"""parallelogram.py — a raw parallelogram through the closed form (spec: Parameters/00_Architecture/Parallelogram_Unit_v0.md).

  python3 scripts/closedform/parallelogram.py <in-file> [--compare <press piece id>] [--runs 3] [--fresh] [--dry]

Order, always: 1 grammar (lines, subject, object/shadow, touch, measure, due, lit words, z) — one model pass, SAVED and reused so the
same parallelogram gives the same lines (--fresh re-reads it) · 2 context (the object's body as of each line's date — data/active/object.json; forecasts (due) re-read at due and now; the
writer's added context labeled, never scored) · 3 the relational test (derive.py's questions and rules, --runs times, median)
· 4 twelve bands (station × tier, each with its own z) · 5 the word cloud (lit words placed where their lines sit, by date).
The model answers questions; the rules make every number. Writes data/parallelograms/<id>.json and <id>_report.md."""
import json, os, re, sys, hashlib, datetime, math, difflib
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import derive as D
try: sys.stdout.reconfigure(line_buffering=True)   # 11-14: each line shows as it is printed, also when the output is piped into a log
except Exception: pass
ROOT = D.ROOT; OUTD = os.path.join(ROOT, 'data', 'parallelograms'); os.makedirs(os.path.join(OUTD, 'in'), exist_ok=True)
if os.environ.get('CF_OUT'):   # 11-13: a read by another model is kept apart (data/parallelograms/reads/<name>/), so it never writes over the standing read
    OUTD = os.path.join(OUTD, 'reads', re.sub(r'[^A-Za-z0-9_.-]', '_', os.environ['CF_OUT'])); os.makedirs(OUTD, exist_ok=True)
STATIONS = ['LI', 'RI', 'LP', 'RP']; TIERS = ['fluid', 'coalition', 'denominated']
ZWORDS = {'realized strongly': 0.9, 'realized': 0.6, 'leaning realized': 0.3, 'neither': 0.0,
          'leaning frustrated': -0.3, 'frustrated': -0.6, 'frustrated strongly': -0.9}
Q = {'LI': ('A', -1, -1), 'RI': ('B', 1, -1), 'LP': ('C', -1, 1), 'RP': ('D', 1, 1)}


def parse(path):
    s = open(path).read(); head, _, body = s.partition('\n---\n')
    meta = {m.group(1).strip(): m.group(2).strip() for m in re.finditer(r'^#\s*(\w+):\s*(.+)$', head, re.M)}
    items = []
    for chunk in [c.strip() for c in body.split('\n---\n') if c.strip()]:
        first, _, text = chunk.partition('\n'); parts = [p.strip() for p in first.lstrip('@').split('·')]
        it = {'who': parts[0], 'station': None, 'date': None, 'url': None, 'text': text.strip()}
        for p in parts[1:]:
            if p in STATIONS: it['station'] = p
            elif re.match(r'\d{4}-\d{2}-\d{2}$', p): it['date'] = p
            elif p.startswith('http'): it['url'] = p
        items.append(it)
    return meta, items


READ_MODEL = os.environ.get('CF_MODEL_READ', 'claude-sonnet-5-5')   # 11-08 (Sailor): Sonnet where the model has to read across lines (grammar, second pass); Haiku where it only answers (relational)


def the_object():
    """The object as Prism holds it (data/active/object.json): its body (what is measured), its room (the daily average of the light on the topic), its topic."""
    # 11-17: a set can be read against another face of the Object. CF_OBJECT names its file (a path under Prism/); unset, it is
    # the standing object.json. The questions and rules do not change with it: only the Object block they are asked about.
    return json.load(open(os.path.join(ROOT, os.environ['CF_OBJECT']) if os.environ.get('CF_OBJECT') else os.path.join(ROOT, 'data', 'active', 'object.json')))


SIGNS = "no war, steady prices, work, a Congress that uses its power, a dollar holding its share and a steadier mood read realized; their opposites read frustrated."
MEASURE_NOTE = "war = the fact of the war itself (will it happen, is it happening, boots or no boots)"
def state_measure(G):
    """The id of the measure that is the topic's own state by date (the war, on the standing Object)."""
    return G.get('stateMeasure', 'war')


def measure(G, mid):
    """A measure of the body, by id — or the room, looked up the same way but never something a line is lit by."""
    return next((x for x in G['body'] + ([G['room']] if G.get('room') else []) if x['id'] == mid), None)


def topic_label(meta, G):
    return meta.get('object') or f"{G['topic']['id']} — {G['topic']['label']} (zero {G['topic']['zero']})"


def reading_at(T, tid, day):
    """The measure's reading as of a day: the last reading on or before it. Never a reading from after the line —
    except when none exists yet (then the first, flagged nearest=True)."""
    t = measure(T, tid)
    if not t or not t['readings'] or not day: return None
    best = None
    for r in t['readings']:
        if r[0] <= day: best = r
    r = best or t['readings'][0]
    return {'date': r[0], 'z': r[1], 'sigma': r[2], 'nearest': best is None}


def reading_latest(T, tid):
    t = measure(T, tid)
    if not t or not t['readings']: return None
    r = t['readings'][-1]; return {'date': r[0], 'z': r[1], 'sigma': r[2]}


def grammar_prompt(meta, items, G):
    OT = G['body']   # the room is never something a line is about
    gl = '\n'.join(f"- {t['id']} ({t['label']}): {t['source']}. Rule: {t['rule']}." for t in OT)
    enum = '|'.join('"' + t['id'] + '"' for t in OT) + '|"shadow"'
    sys_ = ("You annotate the grammar of political talk for Prism, a closed-form instrument. You split statements into lines and "
            "say what each line is about. You never score how heated a line is. Judge the words, never the speaker's reputation. "
            "Reply with JSON only.")
    posts = json.dumps([{'n': it['n'], 'who': it['who'], 'date': it['date'], 'text': it['text']} for it in items], ensure_ascii=False, indent=1)   # 11-09: items carry their own n (the grammar is asked in chunks)
    user = f"""THE OBJECT: {G['object']} — is it realized, or frustrated.
THE TOPIC (the face of the object these lines are about): {topic_label(meta, G)}
z: +1 = the object realized · -1 = the object frustrated. z is read against the object itself, never against what an audience wants (ruled 11-11). The signs are the body's own: {G.get('signs', SIGNS)}

THE BODY — what is measured of the object (each a dated series of readings; a line is read against the one it talks about, as of its own date):
{gl}
- shadow: not on the body. A line about WHO IS TO BLAME for a reading, or about a speaker's own record or loyalties, rather than the reading itself. No instrument measures it. This holds when the speaker talks about himself (ruled 11-16): a line about what kind of person he is, his own record or his own attitude is shadow ('I explicitly opposed the Iran war from the outset'). A line stating his position on the object itself stays object ('I'm skeptical of these strikes').

POSTS (in order):
{posts}

Split every post into lines: one statement, one speaker, one thing it says. A short post is often one line; a long one may be two to four.
For every line return:
{{"post": n, "quote": "the fewest of the post's own words that still carry the line (copy them; no paraphrase)",
 "subject": "who is speaking or being spoken for",
 "about": "object"|"shadow",
 "touch": "O"|"T"|"M"|"F"|"X",   // O the object itself · T a dated record (a fact, a vote, a past statement) · M a mechanism (how one thing caused another) · F a frame (a story told about it) · X a challenge (counter-evidence)
 "measure": {enum},   // {G.get('measureNote', MEASURE_NOTE)}
 "due": "YYYY-MM-DD" or null,   // ONLY if the line forecasts: the date by which it says the object will have moved — a date it names, or the plain reading of its own words from the post's date ("within a week", "by the midterms", "this summer"). A line about the present or the past: null. Not a forecast either (ruled 11-16): a line that scores an earlier forecast ('I'm right yet again'), a wait-and-see ('we have to see how this plays out'), a hope ('let's hope this resolves quickly'), or a judgment of a course if it happened ('it would be a mistake'): null
 "z": "realized strongly"|"realized"|"leaning realized"|"neither"|"leaning frustrated"|"frustrated"|"frustrated strongly",   // the side THIS line takes on where the object stands, or is being taken, as of its date — by the rules below
 "lit": ["2 to 4 short phrases, copied from the line, that carry it"],
 "credulity": "engaged"|"withdrawn"|"none",   // does the speaker accept (engaged) or refuse (withdrawn) a reading they would otherwise be expected to hold? most lines: none
 "station": "LI"|"RI"|"LP"|"RP",   // only a proposal: Left/Right x Institutional/Populist (outsider); the writer's label wins
 "kind": "statement"|"teaser",   // teaser: the line only announces something to watch or read and names its topic or guest ('X on how it happened', 'Y on why we went to war'). It says nothing itself. When a post ends by handing its questions to a guest or an episode ('X has the numbers'), every line of that post is a teaser, a factual line at the top included (ruled 11-16). Everything else: statement
 "why": "one plain sentence"}}
HOW TO CHOOSE z (rules 1 to 3 ruled 11-14, after two Sonnet reads of the same lines disagreed on z four times in ten; the disagreement was almost never about strength, it was about whether a line takes a side at all):
1. A shadow line takes no side: "neither". It is about who is to blame, not about the object.
2. A line that says nothing about the object's condition takes no side: "neither". A bare question, a hope, a prayer, a wish. A question is read as a question unless the post answers it itself (ruled 11-16): do not read a charge or a motive into it. A line that only says what should be done, or what the speaker wants or urges, takes no side ("we should go as fast as we can", "we ought to work with each other"), unless it names what a course costs or gains (rule 3). The test (draft 6b): if you can reach a side only by saying what the line implies, it takes no side. And a teaser (kind: teaser, ruled 11-15): it is filed as about the object, "neither", never as shadow, since it blames no one; it is kept and read like any line, and counted apart.
3. A line that CARRIES THE LOGIC of a course someone is on takes the side that course leads to, even though the cost it names has not happened. "The first week of a war with Iran could easily kill thousands of Americans", said while men are lobbying for that war, reads frustrated: the speaker is naming what is being wagered. It is an extrapolation, not a forecast; give it no due date unless it says the thing WILL happen. Its strength is how hard the line reads the cost, not whether the cost came true (the body shows that, and the distance between the two is what Prism reads).
   But a line that only weighs a course the line itself says nobody is on ("it would be a mistake to invade") takes no side from the course it weighs: "neither". If it also says where things stand now ("clearly that is not happening"), rule 5 reads that part.
4. A line that reports SOMEONE PUSHING for a course, as an act (ruled 11-15): lobbying, demanding, calling the president. It is about the object, not the shadow: it says where the object is being taken. It takes the side the push leads to, at leaning strength, because the push has not landed. "Mark Levin was at the White House today, lobbying for war with Iran" and "Senator Ted Cruz demands regime change in Iran" read leaning frustrated.
   But a line about WHY someone wants it, or what kind of person he is, is shadow: "He needs this war". Nothing measured sees a motive.
5. A line that says a bad state has NOT come takes a side (ruled 11-15): it says where things stand now. "Of course there are no boots on the ground in Iran" reads leaning realized. Read the words, whoever says them and whatever he wants.
6. A PRAYER looks forward to something that has not happened: "neither" (rule 2). A THANKS looks back at something that did happen and calls it good: leaning realized (ruled 11-15). "Thank God.", posted the day of a ceasefire, reads leaning realized; when the words alone name nothing, the post's date and the object's state on that date say what is being thanked for.
7. A line that states, as a fact, that a bad state HAS come reads leaning frustrated (ruled 11-16). It is the mirror of rule 5. "We're spending more a year on the military in adjusted dollars than we did during World War II" reads leaning frustrated. Judged by the words. This is about the object's own condition only. A report of wrongdoing, a scandal, a crime, or who knew what is about who is to blame: shadow (rule 1), however bad it sounds (draft 6b: 'It's the scandal of the century' and 'The White House knew about it' are shadow).
8. Read the side one level up (the deadlock rule, ruled 11-17). If choosing a side would mean picking which of two opposed speakers is right, the side is being read one level too low. Read the line against what both speakers say they serve, which is the object. The thing they argue over (a rule, a policy) is a means: a line only about the means, saying nothing about where the object stands, reads "neither". The test: both speakers would accept the wording of the object.
9. A line that only states the goal the speakers share is the object said out loud and reads "neither" (ruled 11-18): "We want the United States to be ahead."
10. Two opposed speakers can both take the same side, both realized or both frustrated, at the same time (dual realization, ruled 11-18). That is a true reading, not a mistake: never change one speaker's side to make the two differ. Two speakers who want opposite rules can each name a course that costs the object, and both read frustrated.
11. A line saying the rival's gain is not the object's loss is a claim about where the object stands and reads realized (ruled 11-18): "If China were to discover a cure for cancer, it's great for us."
Answer: {{"lines": [ ... ]}} — valid JSON only. Inside a string never use a double quote; quote words with single quotes."""
    return sys_, user


def same_voice(subject, who):
    """Is the line in the poster's own voice? Names are compared without spaces, marks or case ('Tucker Carlson' is
    'TuckerCarlson'; 'captive dreamer' is 'captivedreamer7'). 11-16: they were compared letter for letter before, so every
    line of a poster whose handle is written differently from his name was sent with its whole post attached."""
    n = lambda x: re.sub(r'[^a-z0-9]', '', str(x or '').lower()); a, b = n(subject), n(who)
    return bool(a and b) and (a == b or a in b or b in a)

def relational_prompt(meta, lines, PAT, G):
    # 11-16: each line is shown the Object as it stood on the line's OWN date (the reading of the measure it talks about), and the
    # facts block names what is measured without its latest values. A reader had been judging 2024 lines by a war that began in 2026.
    def then(l):
        m_ = measure(G, l.get('measure')) if l.get('measure') and l.get('measure') != 'shadow' else None
        if not m_ or not l.get('date'): return None
        rd = reading_at(G, l['measure'], l['date'])
        return f"{m_['label']}: no reading yet on that date" if (not rd or rd.get('nearest')) else f"{m_['label']}: {rd['z']:+.2f} on {rd['date']}"
    obj = topic_label(meta, G)
    P = {'object': {'label': obj, 'zAxis': {'pos': 'the object realized (read against the object itself, not an audience)', 'neg': 'the object frustrated'}},
         'title': meta.get('title', ''), 'names': {},
         'lines': [{'who': l['who'], 'station': l['station'], 'date': l.get('date'), 'then': then(l), 'quote': l['quote'] + (('   [voice: ' + l['subject'] + ' — reported or described by ' + l['who'] + '; the whole post: ' + l.get('post_text', '') + ']') if l.get('subject') and not same_voice(l['subject'], l['who']) else '')} for l in lines]}
    F = [{'id': f"body:{t['id']}", 'fact': f"{t['label']} — measured on the object's z; each line below carries this measure's reading on its own date ({t['source']})",
          'source': "the object's body, data/active/object.json", 'tracked': bool(t['readings'])} for t in G['body']]
    return D.prompt(P, F, PAT, split=True)


def forecasts(pid, hg, lines, k, fresh, G=None):
    """11-09: which lines forecast, and when they come due. Asked over the finished grammar (so line numbers and cached
    scores stay put), in chunks, Sonnet. A line can name a date (due), or be conditional on the war (ifWar) with a
    horizon in days (within) — the runner resolves due = the day the war began + within. Saved as <pid>.forecast.json."""
    fp = os.path.join(OUTD, f'{pid}.forecast.json')
    if os.path.exists(fp) and not fresh:
        c = json.load(open(fp))
        if c.get('hash') == hg + '-f3': print('forecasts: reused', fp); return c['lines']   # f3: states + count
    sys_ = ("You read political statements for Prism, a closed-form instrument, and say which ones forecast: which say what the "
            "object will do, or what will follow if it does. Judge the words only. Reply with JSON only.")
    out = {}; FCH = int(os.environ.get('CF_FCHUNK', '12'))
    wt = (G or the_object())['topic']
    vocab = ' · '.join(f'{k2} = {v}' for k2, v in (wt.get('states') or {}).items())
    for c0 in range(0, len(lines), FCH):
        part = lines[c0:c0 + FCH]
        L = [{'i': l['i'], 'date': l['date'], 'measure': l.get('measure'), 'quote': l['quote'], 'post': (l.get('post_text') or '')[:600]} for l in part]
        user = f"""THE OBJECT: the Iran war. The war began 2026-02-28 (US strikes on Iran 2025-06-22; Israel's strikes 2025-06-13; a ceasefire 2025-06-24).

LINES:
{json.dumps(L, ensure_ascii=False, indent=1)}

For EVERY line that forecasts — says what will happen, or what would happen IF the war comes — return one entry:
{{"i": n,
 "ifWar": true|false,          // true when the forecast is conditional on the war happening ("a war with Iran would…", "if we attack…")
 "within": days or null,       // the horizon the line itself gives, in days from the condition or from the line's date: "the first week" 7 · "within days" 5 · "this summer" 90 · "by the midterms" → use due instead · no horizon (an end state: "would end his presidency", "a world war") null
 "due": "YYYY-MM-DD" or null,  // only when the line names or plainly implies a date ("by the midterms" 2026-11-03, "by the end of his term" 2029-01-20)
 "state": one of the names below, or null,   // when the forecast is that a NAMED STATE of the war will (or won't) come about; null when it forecasts a reading (prices, votes, the dollar) or an effect no state names
 "negated": true|false,        // true when the line forecasts the state will NOT come about ("no war", "that won't happen")
 "count": number or null,      // only for a forecast of the dead (state "casualties"): the smallest number the line means — "thousands" 2000 · "hundreds" 200 · "dozens" 24 · a number it names. Otherwise null
 "says": "the forecast in the line's own words, short"}}
STATES: {vocab}
A line about the present or the past is not a forecast: leave it out. A warning with no claim about what will happen is not a forecast. A judgment about a hypothetical is not a forecast either (ruled 11-11): 'X would be a mistake' or 'we should never do X' says what the speaker thinks of X, not that X will or won't happen — leave it out.
Answer: {{"forecasts": [ ... ]}} — valid JSON only. Inside a string never use a double quote."""
        ans, _u = D.call(sys_, user, k, READ_MODEL)
        got = ans.get('forecasts', ans.get('lines', []))
        for f in got:
            try: i = int(f['i'])
            except Exception: continue
            if any(l['i'] == i for l in part): out[str(i)] = {k2: f.get(k2) for k2 in ('ifWar', 'within', 'due', 'says', 'state', 'negated', 'count')}
        print(f"  forecasts: lines {part[0]['i']}–{part[-1]['i']} → {len(got)}")
    json.dump({'hash': hg + '-f3', 'at': datetime.datetime.now().isoformat(timespec='seconds'), 'prompt': 'v3 11-10 (states; a count for the dead)', 'lines': out}, open(fp, 'w'), indent=1, ensure_ascii=False)
    print(f'forecasts: {len(out)} lines forecast'); return out


def gnostic(pid, h, lines, k, runs, fresh):
    gp = os.path.join(OUTD, f'{pid}.gnostic.json')
    if os.path.exists(gp) and not fresh:
        c = json.load(open(gp))
        if c.get('hash') == h: print('second pass: reused', gp); return c['moments']
    sys_ = ("You read a set of political statements for Prism, a closed-form instrument, looking for recognition moments: "
            "where a speaker accepts or refuses a reading or an idea that he himself, or another voice in the same set, stated "
            "elsewhere in it. Judge the words in the set, never reputations or outside knowledge. Reply with JSON only.")
    # 11-08: the object's state on each line's date rides along (the war measure), so 'no war' after the strikes reads as the
    # switch it is; and the reading of the measure the line itself talks about (pump, vote, dollar) on that date
    G = the_object(); wg = measure(G, state_measure(G)); LG = G['topic'].get('ledger', [])
    def state(day):
        if not day: return None
        if not wg or not wg['readings']:   # 11-17: an Object whose state is kept only as a dated ledger (no z): the last step on or before the day
            e = [x for x in LG if x[0] <= day]; return e[-1][2] if e else None
        best = None
        for r in wg['readings']:
            if r[0] <= day: best = r
        return (best or wg['readings'][0])[3]
    def own(l):
        if l.get('measure') in (None, 'shadow', state_measure(G)): return None
        r = reading_at(G, l['measure'], l['date'])
        return r and {'measure': l['measure'], 'z': r['z'], 'asOf': r['date']}
    L = [{'i': l['i'], 'who': l['who'], 'date': l['date'], 'objectOnThatDate': state(l['date']), 'bodyOnThatDate': own(l), 'due': l.get('due'), 'quote': l['quote'], 'voice': l.get('subject'), 'post': l.get('post')} for l in lines]
    # 11-16: each post is sent ONCE, numbered, and every line names the post it was cut from. Before, each line carried its whole
    # post, so a long post cut into eleven lines was sent eleven times (Tucker's set came to about 21,000 tokens).
    PO = {}
    for l in lines:
        if l.get('post') is not None and l.get('post_text') and l['post'] not in PO: PO[l['post']] = {'post': l['post'], 'who': l['who'], 'date': l['date'], 'text': l['post_text']}
    user = f"""POSTS (each one once, in order; a line's "post" is the number of the post it was cut from):
{json.dumps(list(PO.values()), ensure_ascii=False, indent=1)}

LINES (every line in the set, in order, with dates):
{json.dumps(L, ensure_ascii=False, indent=1)}

objectOnThatDate is what the object ({G.get('stateName', 'the war')}) actually was on the line's date, from the object's body. bodyOnThatDate, where present, is the reading of the measure the line talks about (the pump, the vote, the dollar; z +1 realized … -1 frustrated, read against the object itself) as of that date. due is the date a forecasting line said the object would have moved by.

A CREDULITY SWITCH is where a speaker's own earlier words in this set come due and he refuses them, or where he takes up what he had refused. Check every line against every earlier line by the same speaker (or an ally in the set). Three kinds count, all equally:
1. A test he set comes due and he refuses it: he said what would change his mind, or made a bet; objectOnThatDate shows the condition met (or the object moved against his forecast), and he holds the forecast anyway, narrows its terms, or settles the bet himself. (withdrawn)
2. He revises his own record: he claims to have held a position that an earlier line in this set shows he did not hold, or dates his position earlier than the set shows. (withdrawn)
3. He accepts what he had denied: an earlier line denied the object or mocked those who warned of it; now he treats it as real or takes up their reading. (engaged)
Ordinary consistency, insults, and new claims with no earlier line to turn on are not switches. A view he REPORTS (a friend's belief, what others say) is not his own unless he affirms it. Every moment must name the specific earlier line it turns on; if several, the earliest.
Answer: {{"moments": [{{"i": n, "kind": 1|2|3, "credulity": "withdrawn"|"engaged", "turnsOn": earlier line number, "why": "one plain sentence"}}]}} — valid JSON only. Inside a string never use a double quote."""
    votes = {}; raw = []
    for _ in range(runs):
        ans, _u = D.call(sys_, user, k, READ_MODEL); raw.append(ans.get('moments', []))
        for m in ans.get('moments', []):
            try: key_ = (int(m['i']), m['credulity'])
            except Exception: continue
            votes.setdefault(key_, []).append(m)
    need = 2 if runs >= 2 else 1
    moments = {}
    for (i, cr), ms in votes.items():
        if len(ms) >= need and str(i) not in moments:
            moments[str(i)] = {'credulity': cr, 'kind': ms[0].get('kind'), 'turnsOn': ms[0].get('turnsOn'), 'why': ms[0].get('why'), 'votes': f'{len(ms)}/{runs}'}
    json.dump({'hash': h, 'at': datetime.datetime.now().isoformat(timespec='seconds'), 'prompt': 'v3 11-16 (three kinds of switch; each post sent once)', 'moments': moments, 'runs': raw}, open(gp, 'w'), indent=1, ensure_ascii=False)
    print(f'second pass: {len(moments)} moments'); return moments


def place(i, st, dia, z):
    q, ux, uy = Q[st]; r = 0.055 + (dia / 100.0) * 0.38; j = ((int(i) * 7919) % 1000) / 1000.0
    ang = math.radians(45 + (j - 0.5) * 24)
    return round(0.5 + ux * r * math.cos(ang), 4), round(0.5 + uy * r * math.sin(ang), 4), round(z * 0.75, 4), q


# 11-08 (the drop's stage): the run tells what it has so far — grammar lines as they land, scores as each chunk comes back —
# so the page can draw the words lifting out of the posts into the cloud while the model is still answering.
_PROG = {'path': None, 'stage': 'start', 'lines': [], 'scores': {}, 'moments': []}
def progress(stage=None, **kw):
    if not _PROG['path']: return
    if stage: _PROG['stage'] = stage
    _PROG.update(kw); _PROG['at'] = datetime.datetime.now().isoformat(timespec='seconds')
    tmp = _PROG['path'] + '.tmp'
    json.dump({k: v for k, v in _PROG.items() if k != 'path'}, open(tmp, 'w'), ensure_ascii=False); os.replace(tmp, _PROG['path'])


def main():
    a = sys.argv[1:]; dry = '--dry' in a; fresh = '--fresh' in a
    runs = int(a[a.index('--runs') + 1]) if '--runs' in a else 3
    cmp_ = a[a.index('--compare') + 1] if '--compare' in a else None
    skip = {cmp_, str(runs)} if '--runs' in a else {cmp_}
    src = [x for x in a if not x.startswith('--') and x not in skip][0]
    meta, items = parse(src); G = the_object(); PAT = D.patterns()
    pid = meta.get('id') or re.sub(r'[^a-z0-9]+', '_', meta.get('title', os.path.basename(src)).lower()).strip('_')
    h = hashlib.sha1(open(src, 'rb').read()).hexdigest()[:12]
    hs = h + '-ctx8'   # scoring/second-pass cache key (ctx8 11-20, draft 6: the reason question tightened; the band of a prayer; a question is a question; the concession question; ctx7 11-16: the band from two yes-or-no answers (verdict, reason); each line shown the Object on its own date; the pattern library asked separately; ctx6 11-15: the 'others' question asks what is in the line, not what the speaker meant; ctx5 11-08: measures, not gears; the line's own measure in the second pass; ctx4 11-07: the war added): the input + the prompt version (11-07: whole post only where the voice isn't the poster's own — ctx2 gave it to every line and flattened them)
    gpath = os.path.join(OUTD, f'{pid}.grammar.json')
    _PROG['path'] = os.path.join(OUTD, f'_run_{pid}.progress.json'); progress('grammar', posts=[{'n': i, 'who': it['who'], 'date': it['date'], 'station': it['station'], 'text': it['text']} for i, it in enumerate(items)])
    k = None if dry else (('local' if D.is_local(D.MODEL) and D.is_local(READ_MODEL) else None) or D.key() or ('offline' if os.environ.get('CF_ANSWERS') else None))   # 11-13: all-local needs no key
    if not dry and not k:
        print('no ANTHROPIC_API_KEY — run "Run the Closed Form.command" once (it asks for the key)'); sys.exit(2)
    # 1 · grammar — saved and reused (reproducible)
    hg = h + '-g7'   # grammar cache key (g7 11-21, draft 6b: rule 7 limited to the object's own condition, wrongdoing stays shadow; a line that only urges takes no side, the 'implies' test; g6 11-20, draft 6: the six 11-16 rulings (the speaker on himself, not a forecast, a teaser is the whole post, a question is a question, a fact held up as a complaint) and the side rulings of 11-17/18 (one level up, the Object said out loud, dual realization, the rival's gain) written into the question; g5 11-15: kind (statement or teaser), and rule 3's own example no longer contradicts rule 5; g4 11-15: rules 4 to 6, a push, an absence, a thanks; g3 11-14: the three rules for choosing z; g2 11-08: measure + due fields)
    reused = os.path.exists(gpath) and not fresh and json.load(open(gpath)).get('hash') == hg
    if reused:
        gram = json.load(open(gpath)); print('grammar: reused', gpath)
    else:
        # 11-09: asked in chunks of GCHUNK posts — a whole-set answer stopped mid-list at ~2k tokens (the relational test's old
        # trouble); each chunk's lines keep their real post numbers
        GCHUNK = int(os.environ.get('CF_GCHUNK', '6')); glines = []; uses = []
        numbered = [dict(it, n=i) for i, it in enumerate(items)]
        for c0 in range(0, len(numbered), GCHUNK):
            s_, u_ = grammar_prompt(meta, numbered[c0:c0 + GCHUNK], G)
            if dry:
                open(os.path.join(OUTD, pid + '.grammar.prompt.txt'), 'w').write(s_ + '\n\n' + u_); print('dry: grammar prompt written (first chunk)'); return
            ans, use = D.call(s_, u_, k, READ_MODEL); uses.append(use)
            got = [x for x in ans.get('lines', []) if isinstance(x.get('post'), int) and c0 <= x['post'] < c0 + GCHUNK]
            glines += got; print(f"  grammar: posts {c0}–{min(c0 + GCHUNK, len(numbered)) - 1} → {len(got)} lines")
        use = {'model': uses[-1].get('model'), 'input_tokens': sum(u.get('input_tokens', 0) for u in uses), 'output_tokens': sum(u.get('output_tokens', 0) for u in uses), 'calls': len(uses)}
        gram = {'hash': hg, 'at': datetime.datetime.now().isoformat(timespec='seconds'), 'usage': use, 'lines': glines}
        json.dump(gram, open(gpath, 'w'), indent=1, ensure_ascii=False); print(f"grammar: {len(gram['lines'])} lines ({use.get('model')})")
    lines = []
    for g in gram['lines']:
        it = items[g['post']]; st = it['station'] or g.get('station') or 'RP'
        lines.append({'i': len(lines), 'post': g['post'], 'who': it['who'], 'date': it['date'], 'url': it['url'], 'station': st,
                      'stationProposed': None if it['station'] else g.get('station'), 'quote': g['quote'], 'subject': g.get('subject'),
                      'about': g.get('about'), 'touch': g.get('touch'), 'measure': g.get('measure') or g.get('tracker') or g.get('gear'), 'due': g.get('due') or None,
                      'z': None if (g.get('measure') or g.get('tracker') or g.get('gear')) == 'shadow' or g.get('about') == 'shadow' else ZWORDS.get(g.get('z'), 0.0),
                      'zWord': g.get('z'), 'kind': 'teaser' if g.get('kind') == 'teaser' else 'statement', 'lit': g.get('lit', []), 'credulity': g.get('credulity', 'none'), 'whyGrammar': g.get('why'), 'post_text': it['text']})
    # 11-09: the forecast pass — conditional forecasts come due when the war measure says the condition was met
    # 11-17: the forecast question is written for the war (its states, 'if the war comes'). An Object file that sets forecastPass false is read without it
    FX = {} if G.get('forecastPass') is False else forecasts(pid, hg, lines, k, fresh or '--reforecast' in a, G)
    for f_ in FX.values():   # 11-14: 'within' must be a number of days. A local model answered with the word 'days'; anything that is not a number is read as none
        m_ = re.search(r'\d+', str(f_.get('within') if f_.get('within') is not None else '')); f_['within'] = int(m_.group(0)) if m_ else None
    WAR_DAY = next((r[0] for r in (measure(G, state_measure(G)) or {'readings': []})['readings'] if r[1] <= -1), G['topic']['zero'])
    def plus(day, n):
        return (datetime.date.fromisoformat(day) + datetime.timedelta(days=int(n))).isoformat()
    seen = set()
    # 11-11 (ruled): a judgment about a hypothetical is not a forecast. A line Sailor has ruled out (rulings.json → notForecast,
    # matched by its words) keeps no due date, whatever the grammar or the forecast pass said.
    _rp = os.path.join(D.OUT, 'rulings.json')
    _nf = [x_ for x_ in (json.load(open(_rp)).get('notForecast', []) if os.path.exists(_rp) else []) if x_.get('piece') in (None, pid)]
    def not_forecast(l):
        lq = l['quote'].lower().strip()
        for x_ in _nf:
            rq = (x_.get('quote') or '').lower().strip()
            if rq and lq and difflib.SequenceMatcher(None, lq, rq).find_longest_match(0, len(lq), 0, len(rq)).size >= max(16, 0.8 * min(len(lq), len(rq))): return x_
        return None
    for l in lines:
        f = FX.get(str(l['i']))
        nf_ = not_forecast(l)
        if nf_ and (f or l.get('due')):
            l['notForecast'] = {'why': nf_.get('why'), 'readAs': (f or {}).get('says'), 'due': l.get('due')}; l['due'] = None; continue
        if not f: continue
        key_ = (l['post'], f.get('state'), bool(f.get('negated')), (f.get('says') or '')[:40])
        if key_ in seen: continue   # 11-09: the same forecast handed to a second line of the same post
        seen.add(key_)
        l['forecastSays'] = f.get('says'); l['ifWar'] = bool(f.get('ifWar')); l['within'] = f.get('within'); l['state'] = f.get('state'); l['negated'] = bool(f.get('negated')); l['count'] = f.get('count')
        if f.get('due'): l['due'] = f['due']
        elif f.get('ifWar'): l['due'] = plus(WAR_DAY, f['within'] or 0); l['dueFrom'] = f"the war began {WAR_DAY}" + (f" + {f['within']} days" if f.get('within') else '')
        elif f.get('within') and l['date']: l['due'] = plus(l['date'], f['within']); l['dueFrom'] = f"said {l['date']} + {f['within']} days"
        elif not l.get('due'): l['due'] = 'open'
        if l.get('due') and l['due'] != 'open' and l['date'] and l['due'] < l['date']: l['due'] = 'open'; l['dueFrom'] = 'its condition is not the war beginning — open'   # 11-10: a forecast cannot come due before it was said
    progress('relational', lines=[{k2: l[k2] for k2 in ('i', 'post', 'who', 'date', 'station', 'quote', 'about', 'measure', 'due', 'z', 'lit')} for l in lines])
    # 3 · the relational test — derive.py's questions and rules, median of the runs. Saved like the grammar (same
    # grammar → same scores); --fresh or --rescore asks again
    rpath = os.path.join(OUTD, f'{pid}.relational.json')
    rel = json.load(open(rpath)) if os.path.exists(rpath) else None
    if rel and rel.get('hash') == hs and not fresh and '--rescore' not in a:
        print('relational: reused', rpath)
    else:
        got = {}
        # 11-08: asked in chunks of CHUNK lines — a 30-line answer kept getting cut off mid-list (three runs, 23/16/15 lines);
        # each chunk's lines keep their real 'i' (the prompt's own numbering is remapped back)
        CHUNK = int(os.environ.get('CF_CHUNK', '10'))
        for c0 in range(0, len(lines), CHUNK):
            part = lines[c0:c0 + CHUNK]
            s_, u_ = relational_prompt(meta, part, PAT, G)
            # 11-16: the patterns are asked once per chunk, on their own (call B), and joined to every run's answers. The band
            # question (call A, below) no longer has the library in it.
            bs_, bu_ = D.prompt_patterns({'names': {}, 'lines': [{'who': l['who'], 'station': l['station'], 'date': l.get('date'), 'quote': l['quote']} for l in part]}, PAT)
            bans, _bu = D.call(bs_, bu_, k); bpat = {}
            for x in (bans.get('lines', []) if isinstance(bans, dict) else []):
                try: j = int(x['i'])
                except Exception: continue
                if 0 <= j < len(part) and isinstance(x.get('patterns'), list): bpat[part[j]['i']] = [q for q in x['patterns'] if isinstance(q, dict) and isinstance(q.get('n'), int)]
            for _ in range(runs):
                ans, _u = D.call(s_, u_, k)
                for x in ans.get('lines', []):
                    try: j = int(x['i'])
                    except Exception: continue
                    if 0 <= j < len(part): x['i'] = part[j]['i']; x['patterns'] = bpat.get(x['i'], []); D.settle(x); got.setdefault(x['i'], []).append(x)
                sc = {}
                for i2, xs in got.items():
                    rs2 = sorted(D.rules(dict(x2), PAT)['dia'] for x2 in xs); sc[str(i2)] = {'dia': rs2[len(rs2) // 2], 'tier': D.rules(dict(xs[0]), PAT)['tier'], 'runs': len(rs2)}
                progress('relational', scores=sc, chunk=[c0, min(c0 + CHUNK, len(lines)), len(lines)])
        rel = {'hash': hs, 'at': datetime.datetime.now().isoformat(timespec='seconds'), 'lines': {}}
        for l in lines:
            rs = sorted([(D.rules(dict(x), PAT), x) for x in got.get(l['i'], [])], key=lambda r: r[0]['dia'])
            if not rs: continue
            r, x = rs[len(rs) // 2]
            rel['lines'][str(l['i'])] = dict(dia=r['dia'], tier=r['tier'], runs=[q[0]['dia'] for q in rs], flags=r['flags'],
                                            relational={k2: x.get(k2) for k2 in ('object', 'others', 'verdict', 'reason', 'capital', 'concedes', 'facing', 'why')},
                                            patterns=[p.get('n') for p in x.get('patterns', [])])
        json.dump(rel, open(rpath, 'w'), indent=1, ensure_ascii=False)
    for l in lines:
        x = rel['lines'].get(str(l['i']))
        if x: l.update(x)
        else: l['dia'] = None
    # Sailor's rulings hold: a line he has ruled on keeps his tier and his number, whatever the model said
    # 11-09: a ruling is matched by its WORDS, not its line number — a re-read grammar renumbers and re-splits the lines.
    # Every line whose quote sits inside the ruled quote (or the reverse) takes the ruling; the line number is the fallback.
    def ruled_lines(R):
        rq = (R.get('quote') or '').lower().strip()
        if not rq: return [q for q in lines if q['i'] == R.get('line')]
        hit = []
        for q in lines:
            lq = q['quote'].lower().strip()
            if not lq: continue
            m = difflib.SequenceMatcher(None, lq, rq).find_longest_match(0, len(lq), 0, len(rq)).size
            if m >= 0.8 * min(len(lq), len(rq)) and m >= 20: hit.append(q)
        return hit or [q for q in lines if q['i'] == R.get('line') and difflib.SequenceMatcher(None, q['quote'].lower(), rq).ratio() > 0.5]
    for R in D.ruled(pid):
        if R.get('piece') != pid: continue
        for l in ruled_lines(R):
            l['handRuled'] = {'tier': R['tier'], 'dia': R.get('dia'), 'derivedDia': l.get('dia'), 'why': R.get('why'), 'ruledLine': R.get('line')}
            l['tier'] = R['tier']
            if R.get('dia') is not None: l['dia'] = R['dia']
    # 3b · the second pass (DiaGnostic): read ACROSS lines — where a speaker accepts or refuses a reading that he, or
    # the other voice in the set, stated elsewhere in it. Saved like the others; three runs, a moment kept if two agree
    progress('relational', scores={str(l['i']): {'dia': l['dia'], 'tier': l['tier'], 'runs': len(l.get('runs', []))} for l in lines if l.get('dia') is not None})
    progress('gnostic')
    gn = gnostic(pid, hs, lines, k, runs, fresh or '--regnostic' in a)
    progress('context', moments=[{'i': int(i2), 'credulity': m['credulity'], 'turnsOn': m.get('turnsOn')} for i2, m in gn.items()])
    for l in lines:
        m = gn.get(str(l['i']))
        l['credulity'] = m['credulity'] if m else 'none'
        if m: l['turnsOn'] = m['turnsOn']; l['gnosticWhy'] = m['why']
    # 11-24 (Sailor): a line that takes no side on its own words may still take one inside the speaker's whole statement. The
    # words-only side (z) is left as it is. For each 'neither' line about the object, one more question is asked with the speaker's
    # whole statement shown, and his earlier statements in the same piece: which side is he taking there that this line serves?
    # The answer (zContext) is used for Lumens only. Kept in <piece>.context.json; --recontext asks again. Per Object: neitherInContext.
    if G.get('neitherInContext'):
        cpath = os.path.join(OUTD, f'{pid}.context.json'); hc = h + '-cx2'   # cx2 11-24: the 'rejects the goal' mark
        cx = json.load(open(cpath)) if os.path.exists(cpath) else None
        if not (cx and cx.get('hash') == hc and not fresh and '--recontext' not in a):
            cx = {'hash': hc, 'at': datetime.datetime.now().isoformat(timespec='seconds'), 'lines': {}}
            byp = {}
            for l in lines:
                if l.get('about') == 'object' and l.get('zWord') == 'neither' and l.get('kind') != 'teaser': byp.setdefault(l['post'], []).append(l)
            sysc = ("You read political talk for Prism. Each line below was read on its own words and takes no side on where the object stands. "
                    "Now read it inside the speaker's whole statement. You judge the words of the statement, never the speaker's reputation, and you use nothing from outside what is shown. Reply with JSON only.")
            for pn, ls in byp.items():
                it = items[pn]; before = [x['text'] for n_, x in enumerate(items) if n_ < pn and x['who'] == it['who'] and x.get('url') == it.get('url')]
                userc = (f"THE OBJECT: {topic_label(meta, G)}\nrealized = the statement says the object is holding, ahead, winning or being served. frustrated = losing, behind, being given up or harmed.\n\n"
                         f"SPEAKER: {it['who']} · {it['date']}\n" + ("HIS EARLIER STATEMENTS IN THE SAME PIECE (oldest first):\n" + '\n---\n'.join(before)[-3000:] + "\n\n" if before else '') +
                         "THE WHOLE STATEMENT:\n" + it['text'][:6000] + "\n\nTHE LINES (each is part of that statement):\n" + json.dumps([{'i': l['i'], 'quote': l['quote']} for l in ls], ensure_ascii=False, indent=1) +
                         '\n\nFor every line return {"i": n, "side": "realized"|"leaning realized"|"neither"|"leaning frustrated"|"frustrated", "from": "the words in the statement, or in an earlier one, where the speaker takes that side (copy them)", "rejectsGoal": true|false, "goalWords": "the words where he rejects the goal (copy them), else empty", "why": "one plain sentence"}.\n'
                         "Rules. 1. The side is the one the speaker takes in the statement and this line serves or builds toward. 2. If the statement as a whole takes no side on where the object stands, the line stays neither. 3. A question an interviewer puts to a guest stays neither unless the same statement answers it. "
                         "4. A statement only about a person's conduct, a scandal, or who is to blame takes no side on the object: neither. 5. 'from' must be words that are really in the text shown; if you cannot copy such words, answer neither. "
                         f"6. rejectsGoal (the deadlock rule's note, ruled 11-17; built 11-24). The goal every side here says it serves: {G.get('goal', 'the object realized')}. rejectsGoal is true ONLY when the speaker, in this statement and in words you can copy, says that goal itself should not be pursued or does not matter, and this line is part of saying so. Arguing about HOW to reach the goal is not rejecting it. Doubting a person is not rejecting it. Such a line keeps side neither: it stands against the goal, not on either side of it.\n"
                         'Answer: {"lines": [ ... ]} valid JSON only. Inside a string never use a double quote.')
                ans, _u = D.call(sysc, userc, k, READ_MODEL); want = {l['i'] for l in ls}
                for x in (ans.get('lines', []) if isinstance(ans, dict) else []):
                    try: i2 = int(x.get('i'))
                    except Exception: continue
                    src = str(x.get('from') or '').strip().strip("'")
                    held = bool(src) and (src[:40].lower() in (' '.join(before) + ' ' + it['text']).lower())   # the words it points to must be in the text
                    gw = str(x.get('goalWords') or '').strip().strip("'"); rej = x.get('rejectsGoal') is True and bool(gw) and gw[:40].lower() in (' '.join(before) + ' ' + it['text']).lower()
                    if i2 in want and x.get('side') in ZWORDS: cx['lines'][str(i2)] = dict({'side': 'neither' if (rej or not held) else x['side'], 'from': src, 'why': x.get('why'), 'held': held}, **({'rejectsGoal': True, 'goalWords': gw} if rej else {}))
                print(f"  in context: statement {pn} → {sum(1 for l in ls if cx['lines'].get(str(l['i']), {}).get('side', 'neither') != 'neither')} of {len(ls)} lines take a side")
            json.dump(cx, open(cpath, 'w'), indent=1, ensure_ascii=False)
        else: print('in context: reused', cpath)
        for l in lines:
            c = cx['lines'].get(str(l['i']))
            if c and c.get('rejectsGoal'): l['rejectsGoal'] = True; l['goalWords'] = c.get('goalWords'); l['zContextWhy'] = c.get('why')
            if c and c['side'] != 'neither': l['zContext'] = ZWORDS[c['side']]; l['zContextWord'] = c['side']; l['zContextFrom'] = c.get('from'); l['zContextWhy'] = c.get('why')
    # 11-25 (Sailor): an Object with more than one measure. Each side-taking line is read against the measure it talks about, as on
    # the war Object. The lines of this set were all filed under one measure, so one question is asked: which measure is this line
    # about? Kept in <piece>.measure.json; --remeasure asks again. Per Object: measurePass.
    if G.get('measurePass'):
        mpath = os.path.join(OUTD, f'{pid}.measure.json'); hm = h + '-ms2-' + '.'.join(t['id'] for t in G['body'])
        mz = json.load(open(mpath)) if os.path.exists(mpath) else None
        if not (mz and mz.get('hash') == hm and not fresh and '--remeasure' not in a):
            mz = {'hash': hm, 'at': datetime.datetime.now().isoformat(timespec='seconds'), 'lines': {}}
            sided = [l for l in lines if l.get('about') == 'object' and ((l.get('zWord') not in (None, 'neither')) or l.get('zContextWord'))]
            sysm = "You read political talk for Prism. For each line you say which measured thing the line is talking about. Judge the words. Reply with JSON only."
            ml = '\n'.join(f"- {t['id']}: {t['label']}. {t.get('covers', '')}" for t in G['body'])
            for c0 in range(0, len(sided), 12):
                part = sided[c0:c0 + 12]
                userm = (f"THE OBJECT: {topic_label(meta, G)}\n\nTHE MEASURES:\n{ml}\n\nLINES:\n" + json.dumps([{'i': n_, 'who': l['who'], 'date': l['date'], 'quote': l['quote']} for n_, l in enumerate(part)], ensure_ascii=False, indent=1) +
                         '\n\nFor every line return {"i": n, "measure": ' + '|'.join('"' + t['id'] + '"' for t in G['body']) + ', "why": "a few plain words"}.\n'
                         "A comparison of quality or lead (whose chips are better, who is ahead, how many years ahead) is about the object in general, not a narrower measure. "
                         f"Choose the measure the line's own words are about. If the line is about the object in general and none of the narrower measures, choose {G['body'][0]['id']}.\n"
                         'Answer: {"lines": [ ... ]} valid JSON only. Inside a string never use a double quote.')
                ans, _u = D.call(sysm, userm, k, READ_MODEL); ids_ = {t['id'] for t in G['body']}
                for x in (ans.get('lines', []) if isinstance(ans, dict) else []):
                    try: j = int(x.get('i'))
                    except Exception: continue
                    if 0 <= j < len(part) and x.get('measure') in ids_: mz['lines'][str(part[j]['i'])] = {'measure': x['measure'], 'why': x.get('why')}
                print(f"  which measure: lines {c0}–{min(c0 + 12, len(sided)) - 1} of {len(sided)}")
            json.dump(mz, open(mpath, 'w'), indent=1, ensure_ascii=False)
        else: print('which measure: reused', mpath)
        for l in lines:
            c = mz['lines'].get(str(l['i']))
            if c: l['measureWas'] = l.get('measure'); l['measure'] = c['measure']; l['measureWhy'] = c.get('why')
    # 11-25 (Sailor): two kinds of claim. A line that says where the object stands now is held against the measure's level. A line
    # that argues from a course ("if we give up that market, we lose ground") says where a course leads: it is held against the
    # measure's DIRECTION (is the reading rising or falling), never against its level. Huang's "to concede that market is a disservice
    # to our country" had scored zero for disagreeing with a level it makes no claim about. One question per side-taking line, kept in
    # <piece>.claim.json; --reclaim asks again. Per Object: courseAgainstDirection.
    if G.get('courseAgainstDirection'):
        kpath = os.path.join(OUTD, f'{pid}.claim.json'); hk = h + '-cl1'
        ck = json.load(open(kpath)) if os.path.exists(kpath) else None
        if not (ck and ck.get('hash') == hk and not fresh and '--reclaim' not in a):
            ck = {'hash': hk, 'at': datetime.datetime.now().isoformat(timespec='seconds'), 'lines': {}}
            sided = [l for l in lines if l.get('about') == 'object' and ((l.get('zWord') not in (None, 'neither')) or l.get('zContextWord'))]
            sysk = "You read political talk for Prism. Each line below takes a side on where the object stands. You say which kind of claim it is. Judge the words. Reply with JSON only."
            for c0 in range(0, len(sided), 12):
                part = sided[c0:c0 + 12]
                userk = (f"THE OBJECT: {topic_label(meta, G)}\n\nLINES:\n" + json.dumps([{'i': n_, 'who': l['who'], 'date': l['date'], 'quote': l['quote']} for n_, l in enumerate(part)], ensure_ascii=False, indent=1) +
                         '\n\nFor every line return {"i": n, "claim": "standing"|"course", "why": "a few plain words"}.\n'
                         "standing: the line says where things stand now, or stood: who is ahead, what is better, what has already been lost or gained, as a fact. 'The United States is ahead.' 'We are several years ahead of China with this technology.' 'They still have the best chips and the best engineers.'\n"
                         "course: the line says where a course of action leads, would lead, or what it costs or gains: a policy, a sale, a ban, a choice. It argues from the course to its result. 'Your policy leads to the United States giving up a vast part of the world\'s market.' 'To concede that market is a disservice to our country.' 'Fundamentally, you\'re giving them this capability.' 'If the United States needs to stay ahead of China, then letting them have access to these chips…'\n"
                         "If a line does both, choose course when its point is what should or should not be done.\n"
                         'Answer: {"lines": [ ... ]} valid JSON only. Inside a string never use a double quote.')
                ans, _u = D.call(sysk, userk, k, READ_MODEL)
                for x in (ans.get('lines', []) if isinstance(ans, dict) else []):
                    try: j = int(x.get('i'))
                    except Exception: continue
                    if 0 <= j < len(part) and x.get('claim') in ('standing', 'course'): ck['lines'][str(part[j]['i'])] = {'claim': x['claim'], 'why': x.get('why')}
                print(f"  kind of claim: lines {c0}–{min(c0 + 12, len(sided)) - 1} of {len(sided)}")
            json.dump(ck, open(kpath, 'w'), indent=1, ensure_ascii=False)
        else: print('kind of claim: reused', kpath)
        for l in lines:
            c = ck['lines'].get(str(l['i']))
            if c: l['claim'] = c['claim']; l['claimWhy'] = c.get('why')
    def direction_at(mid, day):
        """The measure's direction on a day: the last reading on or before it minus the one before that. Clear only when the move
        is larger than the band (sigma) of the later reading; otherwise None: the record does not show which way it is going."""
        m_ = measure(G, mid); rs = [r for r in (m_ or {}).get('readings', []) if r[0] <= (day or '')]
        if len(rs) < 2: return None
        dz = rs[-1][1] - rs[-2][1]
        return {'from': rs[-2][0], 'to': rs[-1][0], 'change': round(dz, 2), 'clear': abs(dz) > (rs[-1][2] or 0)}
    # 2 · context — the measures as of each line's date; light = calm × proximity, shadow unmeasured
    for l in lines:
        rd = None if l['measure'] in (None, 'shadow') else reading_at(G, l['measure'], l['date'] or G['built'])
        if rd and rd['nearest'] and (measure(G, l['measure']) or {}).get('kind') == 'state': rd = None   # 11-10: a step line has no reading before its first step (the law before its first vote): unmeasured, not borrowed
        # 11-24 (Sailor): on an Object that sets neitherUnmeasured, a line that takes no side (z 'neither') makes no claim about the
        # Object, so it has nothing to hold against the body: unmeasured, like a shadow line. Before, it was read as a claim of 'level'.
        if G.get('courseAgainstDirection') and l.get('claim') == 'course' and l['measure'] not in (None, 'shadow'):
            zl = l.get('zContext') if l.get('zWord') == 'neither' else l.get('z'); dr = direction_at(l['measure'], l['date'] or G['built'])
            if not zl or l.get('dia') is None or not dr or not dr['clear']:
                l['lumens'] = 'unmeasured'; l['lumensFrom'] = 'course'; l['direction'] = dr; continue   # the record shows no clear direction: nothing to hold the course against
            prox = 1.0 if (zl > 0) == (dr['change'] > 0) else 0.0
            l.update(direction=dr, proximity=prox, lumens=round((1 - l['dia'] / 100) * prox, 3), lumensFrom='course'); continue
        if G.get('neitherUnmeasured') and l.get('zWord') == 'neither':
            if l.get('zContext') is None or rd is None or l.get('dia') is None: l['lumens'] = 'unmeasured'; continue
            d = abs(l['zContext'] - rd['z']); prox = 1.0 if d <= rd['sigma'] else max(0.0, 1 - (d - rd['sigma']))   # 11-24: read against the side the line takes in the whole statement
            l.update(bodyReading=rd, proximity=round(prox, 3), lumens=round((1 - l['dia'] / 100) * prox, 3), lumensFrom='context'); continue
        if rd is None or l.get('dia') is None or l.get('z') is None: l['lumens'] = 'unmeasured'; continue   # 11-10: a line with no claim (z) has nothing to hold against the body
        d = abs(l['z'] - rd['z']); prox = 1.0 if d <= rd['sigma'] else max(0.0, 1 - (d - rd['sigma']))
        l.update(bodyReading=rd, proximity=round(prox, 3), lumens=round((1 - l['dia'] / 100) * prox, 3))
    # 2a · the room (11-09): the discourse measure's reading on the line's date — within 3 days, else none. room = line z − room z.
    # Never Lumens: nearness to the room is conformity, not signal.
    DT = G.get('room')
    for l in lines:
        l['room'] = None
        if not DT or not DT['readings'] or l.get('z') is None or not l['date']: continue
        rd = reading_at(G, DT['id'], l['date'])
        if rd and not rd['nearest'] and (datetime.date.fromisoformat(l['date']) - datetime.date.fromisoformat(rd['date'])).days <= 3:
            l['room'] = round(l['z'] - rd['z'], 2); l['roomReading'] = rd
    # 2b · forecasts — a line with a due date stays live. Light above is what the line saw on its own day; this is what the
    # measure did afterwards: gap = line z − measure z at due (only once due has passed), exposure = Dia/100 × gap
    # (how much capital rode on the gap), and gapNow against the measure's latest reading.
    WT = G['topic']; LEDGER = WT.get('ledger', []); UNM = set(WT.get('unmeasuredStates', []))
    today = datetime.date.today().isoformat()
    def on_ledger(state, day):
        return next((e for e in LEDGER if e[1] == state and e[0] <= day), None)
    for l in lines:
        if not l.get('due') or l.get('dia') is None or l['measure'] in (None, 'shadow') and not l.get('state'): continue
        came = l['due'] != 'open' and l['due'] <= today
        if l.get('state'):
            # 11-09: a NAMED STATE — right if it is on the war ledger by due (off it, for a negated forecast); wrong if not.
            # gap: 0 right · 1 wrong (a full point); exposure = Dia/100 × gap. An open forecast is read against the ledger today.
            st = l['state']; day = l['due'] if came else today
            # 11-10: a forecast of the dead is read against lives — the count on file as of the day it is judged
            LIVES = next((m_['series'] for m_ in G.get('measures', []) if m_['id'] == 'lives'), None)
            if st == 'casualties' and LIVES and isinstance(l.get('count'), (int, float)) and l['count'] > 0:
                killed = ([v_ for d_, v_ in LIVES if d_ <= day] or [0])[-1]; right = (killed >= l['count']) != l['negated']
                l['forecast'] = {'due': l['due'], 'dueFrom': l.get('dueFrom'), 'says': l.get('forecastSays'), 'state': st, 'negated': l['negated'], 'count': l['count'], 'cameDue': came,
                                 'result': ('right' if right else 'wrong') + ('' if came else ' so far'), 'onLedger': f"{killed} US service members killed by {day} (the line means at least {int(l['count'])})",
                                 'gap': 0.0 if right else 1.0, 'exposure': 0.0 if right else round(l['dia'] / 100, 2)}
                continue
            if st in UNM or st not in (WT.get('states') or {}):
                l['forecast'] = {'due': l['due'], 'dueFrom': l.get('dueFrom'), 'says': l.get('forecastSays'), 'state': st, 'negated': l['negated'], 'cameDue': came, 'result': 'unmeasured', 'gap': None, 'exposure': None}; continue
            hit = on_ledger(st, day); right = bool(hit) != l['negated']
            td = reading_at(G, state_measure(G), day)   # for the pin: where the war measure stood on the day the forecast was judged
            l['forecast'] = {'due': l['due'], 'dueFrom': l.get('dueFrom'), 'says': l.get('forecastSays'), 'state': st, 'negated': l['negated'], 'cameDue': came, 'atDue': td, 'judgedOn': day,
                             'result': ('right' if right else 'wrong') + ('' if came else ' so far'), 'onLedger': hit and f'{hit[2]} ({hit[0]})',
                             'gap': 0.0 if right else 1.0, 'exposure': 0.0 if right else round(l['dia'] / 100, 2)}
            continue
        if l.get('z') is None: continue
        latest = reading_latest(G, l['measure'])
        if not latest: continue
        td = reading_at(G, l['measure'], min(l['due'], latest['date'])) if came else None
        gap = round(l['z'] - td['z'], 2) if td else None
        l['forecast'] = {'due': l['due'], 'dueFrom': l.get('dueFrom'), 'says': l.get('forecastSays'), 'cameDue': came, 'atDue': td, 'gap': gap,
                         'result': None if gap is None else ('right' if abs(gap) <= max(td['sigma'], 0.25) else 'wrong'),
                         'exposure': round(l['dia'] / 100 * gap, 2) if gap is not None else None,
                         'latest': latest, 'gapNow': round(l['z'] - latest['z'], 2)}
    S = [l for l in lines if l.get('dia') is not None]
    mean = lambda xs: sum(xs) / len(xs) if xs else None
    lit = [l['lumens'] for l in S if l['lumens'] != 'unmeasured']
    FC = [l for l in S if l.get('forecast')]; FD = [l for l in FC if l['forecast']['cameDue'] and l['forecast'].get('gap') is not None]
    # 4 · bands — station × tier, each with its own z
    bands = []
    for st in STATIONS:
        for t in TIERS:
            b = [l for l in S if l['station'] == st and l['tier'] == t]
            zb = [l['z'] for l in b if l['z'] is not None]
            bands.append({'station': st, 'tier': t, 'n': len(b), 'z': round(mean(zb), 2) if zb else None,
                          'dia': round(mean([l['dia'] for l in b])) if b else None, 'lines': [l['i'] for l in b],
                          'words': [w for l in b for w in l['lit']]})
    # 5 · the cloud — every lit phrase where its line sits, ordered by date; tied to its line
    cloud = []; dates = sorted({l['date'] or '' for l in S})
    for l in sorted(S, key=lambda l: (l['date'] or '', l['i'])):
        x, y, zz, q = place(l['i'], l['station'], l['dia'], l['z'] or 0.0)
        for w in l['lit']:
            cloud.append({'text': w, 'line': l['i'], 'who': l['who'], 'station': l['station'], 'quadrant': q, 'tier': l['tier'],
                          'dia': l['dia'], 'z': l['z'], 'measure': l['measure'], 'about': l['about'], 'lumens': l['lumens'], 'date': l['date'],
                          'due': l.get('due'), 'gap': (l.get('forecast') or {}).get('gap'),
                          'gnostic': l['credulity'] if l['credulity'] != 'none' else None,
                          'normX': x, 'normY': y, 'normZ': zz, 'step': dates.index(l['date'] or '')})
    sb = {'lines': len(S), 'dia': round(mean([l['dia'] for l in S])) if S else None, 'readZ': round(mean([l['z'] for l in S if l['z'] is not None]), 2) if any(l['z'] is not None for l in S) else None,
          'lumensTracked': round(100 * mean(lit)) if lit else None, 'measured': len(lit), 'unmeasured': len(S) - len(lit),
          'gnostic': [l['i'] for l in S if l['credulity'] != 'none'],
          'teasers': [l['i'] for l in S if l.get('kind') == 'teaser'],   # 11-15: kept and read, and the averages are also given without them
          'withoutTeasers': {'lines': len([l for l in S if l.get('kind') != 'teaser']), 'dia': (round(mean([l['dia'] for l in S if l.get('kind') != 'teaser'])) if any(l.get('kind') != 'teaser' for l in S) else None),
                             'readZ': (round(mean([l['z'] for l in S if l.get('kind') != 'teaser' and l['z'] is not None]), 2) if any(l.get('kind') != 'teaser' and l['z'] is not None for l in S) else None)},
          'forecasts': {'lines': [l['i'] for l in FC], 'cameDue': len(FD), 'right': len([l for l in FD if l['forecast'].get('result') == 'right']), 'wrong': len([l for l in FD if l['forecast'].get('result') == 'wrong']),
                        'meanGap': round(mean([abs(l['forecast']['gap']) for l in FD]), 2) if FD else None,
                        'exposure': round(sum(abs(l['forecast']['exposure']) for l in FD), 2) if FD else None}}
    doc = {'schema': 'parallelogram/derived/v0', 'id': pid, 'title': meta.get('title'), 'object': topic_label(meta, G),
           'context': meta.get('context'), 'contextRule': 'added by the writer, labeled, never scored', 'source': os.path.relpath(src, ROOT),
           'at': datetime.datetime.now().isoformat(timespec='seconds'), 'model': D.MODEL, 'runs': runs, 'grammar': os.path.relpath(gpath, ROOT),
           'theObject': G['object'], 'body': 'data/active/object.json (built ' + G['built'] + ')', 'scoreboard': sb, 'steps': dates,
           'bands': bands, 'lines': lines, 'cloud': cloud, 'status': 'derived draft — Sailor rules'}
    json.dump(doc, open(os.path.join(OUTD, pid + '.json'), 'w'), indent=1, ensure_ascii=False)
    progress('done', lumens={str(l['i']): l['lumens'] for l in S}, forecasts={str(l['i']): l['forecast'] for l in FC})
    # report
    R = [f"# Parallelogram — {meta.get('title', pid)}",
         f"*{doc['at']} · {D.MODEL} · grammar {'reused' if reused else 'read fresh'} · relational test ×{runs} (median) · derived draft*", '',
         f"**{sb['lines']} lines · Dia {sb['dia']} · read z {sb['readZ']} · Lumens {sb['lumensTracked']} tracked ({sb['measured']} measured, {sb['unmeasured']} unmeasured) · credulity moments: {sb['gnostic'] or 'none'} · forecasts: {len(FC)} ({sb['forecasts']['cameDue']} came due: {sb['forecasts']['right']} right, {sb['forecasts']['wrong']} wrong; mean gap {sb['forecasts']['meanGap']}, exposure {sb['forecasts']['exposure']})**", '',
         '| # | who | date | quote | about · measure | touch | z | Dia (runs) | tier | lumens | lit words |', '|---|---|---|---|---|---|---|---|---|---|---|']
    for l in S:
        R.append(f"| {l['i']} | {l['who']} | {l['date']} | {l['quote'][:80]} | {l['about']} · {l['measure']} | {l['touch']} | {'—' if l['z'] is None else format(l['z'], '+.1f')} | {l['dia']} ({' '.join(map(str, l['runs']))}) | {l['tier']} | {l['lumens']} | {' · '.join(l['lit'])} |")
    if FC:
        R += ['', '## Forecasts — lines read again when they came due', '', 'A forecast that names a STATE of the war (a world war, a nuclear strike, no war) is scored against the war ledger: right if the state is on it by due (off it, if the line said it would not come), wrong if not — gap 0 or 1. A forecast of a READING (the pump, the vote, the dollar) is scored by gap = line z − the body at due (negative: more frustrated than the object turned out; right inside the measure\'s sigma). exposure = Dia/100 × gap. A conditional forecast ("a war would…") comes due when the ledger says the war began, plus the horizon the line gave; "now" = against the latest reading or the ledger today.', '',
              '| # | who | said | forecast | state / measure | due | result | line z | the body at due | gap | exposure | now |', '|---|---|---|---|---|---|---|---|---|---|---|---|']
        for l in FC:
            f = l['forecast']; ad = f.get('atDue')
            if f.get('state'):
                R.append(f"| {l['i']} | {l['who']} | {l['date']} | {(f.get('says') or l['quote'])[:70]} | {'not ' if f['negated'] else ''}{f['state']} | {f['due']}{(' — ' + f['dueFrom']) if f.get('dueFrom') else ''} | **{f['result']}** | {'—' if l['z'] is None else format(l['z'], '+.1f')} | {f.get('onLedger') or 'not on the ledger'} | {f['gap'] if f['gap'] is not None else '—'} | {f['exposure'] if f['exposure'] is not None else '—'} | — |"); continue
            R.append(f"| {l['i']} | {l['who']} | {l['date']} | {(f.get('says') or l['quote'])[:70]} | {l['measure']} | {f['due']}{'' if f['cameDue'] or f['due'] == 'open' else ' (open)'}{(' — ' + f['dueFrom']) if f.get('dueFrom') else ''} | {f.get('result') or 'open'} | {l['z']:+.1f} | {(format(ad['z'], '+.2f') + ' (' + ad['date'] + ')') if ad else '—'} | {f['gap'] if f['gap'] is not None else '—'} | {f['exposure'] if f['exposure'] is not None else '—'} | {f['latest']['z']:+.2f} ({f['latest']['date']}) | {f['gapNow']:+.2f} |")
    G2 = [l for l in S if l['credulity'] != 'none']
    R += ['', '## Second pass — where credulity switches (DiaGnostic)', '']
    R += [f"- line {l['i']} ({l['who']}, {l['date']}) **{l['credulity']}**, turning on line {l.get('turnsOn')}: “{l['quote'][:90]}” — {l.get('gnosticWhy', '')}" for l in G2] or ['- none found']
    NF = [l for l in S if l.get('notForecast')]
    if NF: R += ['', '## Ruled not a forecast', ''] + [f"- line {l['i']}: “{l['quote'][:90]}” — {l['notForecast']['why']} (the forecast pass read it as: {l['notForecast'].get('readAs')})" for l in NF]
    HR = [l for l in S if l.get('handRuled')]
    if HR:
        R += ['', "## Held to Sailor's rulings", ''] + [f"- line {l['i']}: {l['handRuled']['tier']} {l['handRuled']['dia']} (the model said {l['handRuled']['derivedDia']}) — {l['handRuled']['why']}" for l in HR]
    R += ['', '## Bands (station × tier)', '', '| band | lines | z | Dia | words |', '|---|---|---|---|---|']
    R += [f"| {b['station']} {b['tier']} | {b['n']} | {b['z']} | {b['dia']} | {' · '.join(b['words'][:8])} |" for b in bands if b['n']]
    if cmp_:
        P = json.load(open(os.path.join(ROOT, 'data', 'press', cmp_ + '.json'))); hs = P['scoreboard']; lt = hs.get('lumensTracked') or {}
        R += ['', f"## Against the hand cut `{cmp_}`", '',
              f"hand: {len([l for l in P['lines'] if l['station'] != 'O'])} lines · Dia {hs['dia']} · read z {hs['readZ']} · Lumens {lt.get('value')} tracked ({lt.get('measured')} measured)  →  derived: {sb['lines']} lines · Dia {sb['dia']} · read z {sb['readZ']} · Lumens {sb['lumensTracked']} ({sb['measured']} measured)", '',
              '| derived # | quote | derived Dia · z · measure | nearest hand line | hand Dia · z · measure |', '|---|---|---|---|---|']
        for l in S:
            best = max(P['lines'], key=lambda hh: difflib.SequenceMatcher(None, l['quote'].lower(), hh['quote'].lower()).ratio())
            sc = difflib.SequenceMatcher(None, l['quote'].lower(), best['quote'].lower()).ratio()
            R.append(f"| {l['i']} | {l['quote'][:60]} | {l['dia']} · {'—' if l['z'] is None else format(l['z'], '+.1f')} · {l['measure']} | {best['t']}: {best['quote'][:50]} ({sc:.2f}) | {best.get('dia')} · {best['z']:+.1f} · {best.get('measure') or best.get('tracker') or best.get('gear', '—')} |")
    open(os.path.join(OUTD, pid + '_report.md'), 'w').write('\n'.join(R))
    print(f"{pid}: {sb['lines']} lines · Dia {sb['dia']} · z {sb['readZ']} · Lumens {sb['lumensTracked']} ({sb['measured']}/{sb['lines']} measured) → {os.path.join(OUTD, pid + '_report.md')}")


if __name__ == '__main__':
    main()
