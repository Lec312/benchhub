#!/usr/bin/env python3
"""The Local tab's speed model and its AI-answer reader, against setups that were really measured, in software GL (no GPU lease needed):

  python -I perf/serve.py . 8801 &
  python -I perf/local_check.py --base http://127.0.0.1:8801 [--shot FILE.png]

REAL holds averages over ordinary use from server logs (RTX 5090, Basalt, December 2026); an estimate must come within 25% of them with nothing
timed. Exit code 1 if anything fails."""
import argparse, json, pathlib, sys
from playwright.sync_api import sync_playwright
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import verify
ap = argparse.ArgumentParser(); ap.add_argument('--base', required=True); ap.add_argument('--shot'); a = ap.parse_args()
G, Q, I = 'Muse Glimmer 1.5', 'Qwen4 35B A3B', 'Inkling 2 Mini'
# model, bits per weight as run, tok/s in ordinary use, plain tok/s where it was timed
REAL = [(G, 3.5, 220, 78), (Q, 4.5, 443, None), (I, 4.5, 343, 240)]
bad = 0
def check(name, ok, got=''):
    global bad
    bad += not ok
    print(('ok   ' if ok else 'FAIL ') + name, got)
with sync_playwright() as p:
    b = p.chromium.launch(channel='chrome', args=verify.SW)
    errs = []
    pg = b.new_context(viewport={'width': 1905, 'height': 1080}, color_scheme='dark').new_page()
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(a.base + '/index.html'); pg.wait_for_selector('#plot canvas', state='attached', timeout=30000); pg.wait_for_timeout(1500)
    # reset to a rig, apply changes, answer every named model's row
    js = '''([o, names]) => { L = Object.assign(normLocal(null), {on: true}, o); L.meas = (o.meas || []).map(m => ({bits: 4, q: 'auto', sd: '', plain: 0, ...m, model: findLocalModel(m.model)}));
      applyPlans(); return {cal: [CAL.a, CAL.b, CAL.n], rows: Object.fromEntries(names.map(n => { const r = localRow(findLocalModel(n)); return [n, {tps: r.local_tps, plain: r.localPlainTps, q: r.local_q, note: r.localNote}]; }))}; }'''
    run = lambda o, names=(G, Q, I): pg.evaluate(js, [o, list(names)])
    base = run({})
    print('defaults on a 5090:', {k: (v['q'], round(v['tps'])) for k, v in base['rows'].items()})
    for m, bits, tps, plain in REAL:
        r = run({'prec': 'is:bits', 'bits': bits}, [m])['rows'][m]
        check(f'{m} at {bits} bits, nothing timed: real {tps}', abs(r['tps'] / tps - 1) <= .25, round(r['tps']))
        if plain: print(f'     plain: estimate {r["plain"]:.0f}, real {plain}')
    off = run({'spec': 1})['rows']
    check('Speed x 1 is plain decoding', all(abs(off[m]['tps'] - base['rows'][m]['plain']) < .01 for m in off), {m: round(v['tps']) for m, v in off.items()})
    t = run({'meas': [{'model': G, 'q': 'bits', 'bits': 3.5, 'tps': 220}]})
    check('timing Glimmer leaves the others alone', all(abs(t['rows'][m]['tps'] / base['rows'][m]['tps'] - 1) < .01 for m in (Q, I)) and t['rows'][G]['tps'] == 220, {m: round(v['tps']) for m, v in t['rows'].items()})
    t = run({'meas': [{'model': m, 'q': 'bits', 'bits': bits, 'tps': tps, 'plain': pl or 0} for m, bits, tps, pl in REAL]})
    check('all three timed: figures kept, fit within the hardware', all(t['rows'][m]['tps'] == tps for m, _, tps, _ in REAL) and t['cal'][0] >= .75 and t['cal'][1] >= .25 and t['cal'][2] == 2, t['cal'])
    for tps in (5, 30, 55, 90, 300, 5000):
        t = run({'meas': [{'model': G, 'tps': tps}]})
        check(f'Glimmer typed as {tps}: others stay possible', 0 < t['rows'][Q]['plain'] <= 1000, (round(t['rows'][Q]['plain']), [round(x, 2) for x in t['cal']]))
    old = pg.evaluate('''() => [{spec: 1, meas: []}, {spec: 1.5, meas: []}, {spec: 1.5, meas: [{model: 'x', tps: 5}]}, {spec: 1, meas: [], v: 2}].map(o => normLocal(o).spec)''')
    check('saved rigs from before', old == ['', 1.5, '', 1], old)
    ask = '''t => { L = Object.assign(normLocal(null), {on: true, name: 'before', vram: 7}); const ok = parseRigReply(t); if (ok) applyPlans();
      return {ok, miss: pasteMisses, L: structuredClone(L)}; }'''
    real = {'gpu': 'NVIDIA GeForce RTX 5090', 'count': 1, 'vram': 32, 'ram': 64, 'kwh': .17, 'measured': [
        {'model': 'Muse-Glimmer-1.5-30B-Unbound-STQ-3.50bpw-Attn4.00', 'quant': 3.5, 'tps': 220, 'speculative': True, 'plain_tps': 78},
        {'model': 'Qwen4-35B-A3B-DealignAI-Uncensored-NVFP4', 'quant': 'NVFP4', 'tps': 443, 'speculative': True},
        {'model': 'Inkling-2-Mini-Uncensored-NVFP4-q8', 'quant': 'NVFP4', 'tps': 343, 'speculative': True, 'plain_tps': 240}]}
    s = json.dumps(real, indent=1)
    prompt = pg.evaluate('LOCAL_PROMPT')
    good = lambda r: r['ok'] and r['L']['preset'] == 'rtx5090' and r['L']['ram'] == 64 and [m['tps'] for m in r['L']['meas']] == [220, 443, 343] and not r['miss']
    for name, text in {'plain': s, 'fenced, with prose and braces around it': f'Here {{as asked}} it is:\n```json\n{s}\n```\nNote: {{power}} not measured.', 'trailing commas': s.replace('}\n ]', '},\n ]').replace('\n}', ',\n}'),
                       'curly quotes': s.replace('"', '\u201d'), 'after the prompt itself': prompt + '\n' + s,
                       'units in strings': json.dumps({**real, 'vram': '32607 MiB', 'ram': '64 GB', 'kwh': '$0.17', 'measured': [{**m, 'tps': f'~{m["tps"]} tok/s'} for m in real['measured']]})}.items():
        r = pg.evaluate(ask, text); check('answer: ' + name, good(r), '' if good(r) else r)
    def rig(name, o, want, extra=lambda r: True):
        r = pg.evaluate(ask, json.dumps(o)); l = r['L']; got = (l['preset'], l['vram'], l['bw'], l['watts'])
        check('rig: ' + name, r['ok'] and got == want and extra(r), got)
    rig('only a name: nothing left of the old rig', {'gpu': 'RTX 4090', 'measured': []}, ('rtx4090', 24, 1008, 340))
    rig('two cards', {'gpu': '2x RTX 3090', 'count': 2, 'vram': 24}, ('rtx3090', 48, 1638, 620))
    rig('4070 Ti SUPER', {'gpu': 'NVIDIA GeForce RTX 4070 Ti SUPER', 'vram': 16}, ('rtx4070tis', 16, 672, 230))
    rig('Mac', {'gpu': 'Apple M4 Max', 'vram': 96, 'ram': 128}, ('m4max128', 108, 546, 75), lambda r: r['L']['ram'] == 0)
    rig('a card not listed', {'gpu': 'RTX 9999', 'vram': 40, 'bw': 2000, 'watts': 300}, ('custom', 40, 2000, 300))
    rig('the older prompt', {'name': 'RTX 5090', 'count': 1, 'vram': 32, 'bw': 1792, 'watts': 400, 'kwh': .17, 'ram': 64, 'ctx': 1048576, 'speed': 1.5, 'measured': []}, ('rtx5090', 32, 1792, 400), lambda r: r['L']['ctx'] == 32768 and r['L']['spec'] == 1.5)
    for text in ('no json', '{"foo": 1}', '{"gpu": "RTX 5090", ', prompt.split('The shape')[0]):
        r = pg.evaluate(ask, text); check('refused, rig untouched: ' + text[:24], not r['ok'] and r['L']['name'] == 'before' and r['L']['vram'] == 7)
    # the tab as a person uses it: paste the answer, read the rows, change one
    pg.evaluate("() => { L = normLocal(null); applyPlans(); panelTabNext = 'local'; document.getElementById('panel').showPopover(); }"); pg.wait_for_timeout(500)
    if a.shot: pg.screenshot(path=a.shot.replace('.png', '-default.png'))
    pg.evaluate('''t => { const d = new DataTransfer(); d.setData('text', t); document.dispatchEvent(new ClipboardEvent('paste', {clipboardData: d, bubbles: true, cancelable: true})); }''', s); pg.wait_for_timeout(700)
    vals = pg.eval_on_selector_all('#locmeas [data-meas="tps"]', 'x => x.map(e => e.value)')
    check('pasted on the tab: rows show it', vals[:3] == ['220', '443', '343'], vals)
    if a.shot: pg.screenshot(path=a.shot)
    pg.locator('#locmeas [data-meas="sd"]').first.select_option('off'); check('marking a speed as plain is kept', pg.evaluate('L.meas[0].sd') == 'off')
    pg.evaluate("document.getElementById('locadv').open = true"); f = pg.locator('[data-loc="spec"]'); f.fill('2'); f.fill(''); f.blur()
    check('emptying Speed x goes back to auto', pg.evaluate('L.spec') == '' and f.input_value() == '')
    check('no page errors', not errs, errs)
    b.close()
sys.exit(bool(bad))
