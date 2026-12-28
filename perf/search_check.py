#!/usr/bin/env python3
"""The search box: what it makes of a text, and what the keys do, in software GL (no GPU lease needed):

  python -I perf/serve.py . 8801 &
  python -I perf/search_check.py --base http://127.0.0.1:8801 [--part read|type|pages] [--shots DIR]

The parts share nothing, so they can run at the same time.

Names no figures, since the data moves; exit code 1 if anything fails."""
import argparse, pathlib, sys, urllib.parse
from playwright.sync_api import sync_playwright
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import verify
ap = argparse.ArgumentParser(); ap.add_argument('--base', required=True); ap.add_argument('--shots'); ap.add_argument('--part', choices=['read', 'type', 'pages']); a = ap.parse_args()
G = 'Muse Glimmer 1.5'
# text -> kind, model (family), a benchmark that must be among the hits
READS = [
    ('cyber glimmer', 'card', G, 'CWE-Bench'), ('glimmer cyber', 'card', G, 'AA Cyber Index'), ('Muse Glimmer 1.5 on cybersecurity benchmarks', 'card', G, 'CWE-Bench'),
    ('how does my local glimmer do at cyber?', 'card', G, 'CWE-Bench'), ('glimer cybr', 'card', G, 'CWE-Bench'), ('glimmer1.5 security', 'card', G, 'CWE-Bench'),
    ('glimmer coding', 'card', G, 'Terminal-Bench 4.1'), ('glimmer terminal bench', 'card', G, 'Terminal-Bench 4.1'), ('glimmer price', 'card', G, None), ('glimmer cy', 'card', G, 'AA Cyber Index'),
    ('glimmer c', 'model', G, None), ('glimmer', 'model', G, None), ('muse glimmer 1.5', 'model', G, None), ('glimmer foobarbaz', 'model', G, None),
    ('cyber', 'topic', None, 'CWE-Bench'), ('best cyber model', 'topic', None, 'CWE-Bench'), ('best open models for coding', 'topic', None, 'Terminal-Bench 4.1'), ('open cyber', 'topic', None, 'CWE-Bench'),
    ('terminal-bench', 'topic', None, 'Terminal-Bench 4.1'), ('cybergym', 'topic', None, 'CyberGym-E2E-AA'), ('best open models', 'topic', None, 'ECI'), ('math', 'topic', None, None),
    ('opus', 'model', None, None), ('pro', 'model', None, None), ('gpt', 'model', None, None), ('claude max, gpt', 'filter', None, None),
    ('glimmer vs opus in cyber', 'duel', None, None), ('glimmer vs opus cyber', 'duel', None, None), ('where does opus beat glimmer', 'duel', None, None), ('how does glimmer compare to opus', 'duel', None, None),
    ('glimmer vs', 'model', G, None), ('vs glimmer', 'model', G, None), ('zzqqxx', 'none', None, None), ('((', 'none', None, None), ('', 'home', None, None), ('<img src=x onerror=boom()>', None, None, None)]
bad = 0
def check(name, ok, got=''):
    global bad
    bad += not ok
    print(('ok   ' if ok else 'FAIL ') + name, got)
with sync_playwright() as p:
    b = p.chromium.launch(channel='chrome', args=verify.SW)
    errs = []
    def page(hash='', vp=(1905, 1080)):
        pg = b.new_context(viewport={'width': vp[0], 'height': vp[1]}, color_scheme='dark').new_page()
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(a.base + '/index.html' + hash); pg.wait_for_selector('#plot canvas', state='attached', timeout=30000); pg.wait_for_timeout(1200)
        return pg
    def shot(pg, name):
        if a.shots: pg.wait_for_timeout(500); pg.screenshot(path=f'{a.shots}/{name}.png')
    if a.part in (None, 'read'):
        pg = page()
        read = '''t => { const q = interpret(t); return {kind: q.kind, model: q.model && familyOfModel(q.model), hits: (q.hits ?? []).map(c => c.l), fixed: q.fixed, lost: q.lost, words: q.words, q: q.q, open: q.open, a: q.a, b: q.b}; }'''
        for text, kind, model, hit in READS:
            r = pg.evaluate(read, text)
            check(repr(text), (kind is None or r['kind'] == kind) and (not model or r['model'] == model) and (not hit or hit in r['hits']), {k: v for k, v in r.items() if v and k != 'hits'} | {'hits': len(r['hits']), 'first': r['hits'][:3]})
        for m in pg.evaluate('[...models.keys()].map(m => familyOfModel(m))'):  # every model is found by its own name
            r = pg.evaluate('t => interpret(t).kind', m)
            if r not in ('model', 'filter'): check('its own name: ' + m, False, r)
        slow = pg.evaluate('''() => { const t = "how does glimmer do on cyber"; let worst = 0; for (let i = 1; i <= t.length; i++) { const s = performance.now(); interpret(t.slice(0, i)); worst = Math.max(worst, performance.now() - s); } return worst; }''')
        check('slowest keystroke under 50 ms', slow < 50, round(slow, 1))
    if a.part in (None, 'type'):
        pg = page()
        # typing, letter by letter, never empties the charts once the text is more than a model
        pg.keyboard.press('/'); shot(pg, 'home')
        pg.keyboard.type('cyber glimmer', delay=15); shot(pg, 'card')
        check('a card filters nothing', pg.evaluate('S.q') == '' and pg.evaluate('visible().length') > 10)
        pg.keyboard.press('ArrowDown'); check('arrow moves', pg.evaluate('cursor') == 1)
        pg.keyboard.press('ArrowUp'); pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
        s = pg.evaluate('({y: S.y, pins: S.pins, seen: visible().some(r => S.pins.includes(r.slug))})')
        check('Enter charts the first, pinned and in sight', len(s['pins']) == 1 and s['seen'], s); shot(pg, 'charted')
        pg.keyboard.press('Escape'); check('Esc empties the box', pg.evaluate("$('q').value === '' && !answering() && !S.q"))
        for text in ('glimmer', 'cyber', 'best open models for coding', 'glimmer vs opus in coding', 'zzqqxx', 'glimer cybr'):
            pg.keyboard.press('Escape'); pg.evaluate("$('q').focus()"); pg.keyboard.type(text); shot(pg, text.replace(' ', '-'))
    if a.part in (None, 'pages'):
        old = page('#' + urllib.parse.quote('{"q":"cyber glimmer","y":"p:vals-cyberbench-v1.1","tab":"Security"}'))
        check('an old link that held a question is answered', old.evaluate("S.q === '' && $('q').value === 'cyber glimmer' && answering() && visible().length > 5"), old.evaluate('visible().length')); shot(old, 'link')
        away = page('#' + urllib.parse.quote('{"y":"p:vals-cyberbench-v1.1"}')); away.evaluate("$('q').focus()"); away.keyboard.type('glimmer'); shot(away, 'away')
        check('says when the model is not on the chart', away.evaluate("!visible().some(r => Number.isFinite(r[S.y])) === !!$('answer').querySelector('.warn')"))
        away.keyboard.press('Escape'); away.evaluate("$('bfind').focus()"); away.keyboard.type('cyber')
        check('the benchmark search knows topics too', away.evaluate("benchmarks().some(c => c.l === 'CWE-Bench')"))
        strict = page('#' + urllib.parse.quote('{"open":"0","labs":["Meta"],"geo":["CN"]}'))
        strict.evaluate("$('q').focus()"); strict.keyboard.type('glimmer cyber'); strict.keyboard.press('Enter'); strict.wait_for_timeout(300)
        check('filters that hide it give way', strict.evaluate('visible().some(r => S.pins.includes(r.slug))'))
        small = page('', (390, 844)); small.evaluate("$('q').focus()"); small.keyboard.type('glimmer cyber'); shot(small, 'phone')
        check('fits a phone', small.evaluate("$('answer').getBoundingClientRect().right <= innerWidth && $('answer').scrollWidth <= $('answer').clientWidth"))
    check('no page errors', not errs, errs[:3])
    b.close()
print('failed:', bad); sys.exit(bool(bad))
