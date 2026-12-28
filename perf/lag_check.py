#!/usr/bin/env python3
"""How the page holds up when the machine is busy: the same clicks and flings under a load, frame by frame.

  python -I perf/lag_check.py --builds base=http://127.0.0.1:8800,work=http://127.0.0.1:8801 --load sw          # software GL: a very weak GPU, no lease
  gpu run --perf -t benchhub-lag -- python -I perf/lag_check.py --builds ... --load none,burn                    # the real GPU, idle and taxed

  sw    SwiftShader draws the page          cpu   CDP slows the page's processor 6 times (real GPU)
  burn  another window keeps the real GPU busy with a heavy shader (--burn sets how heavy)     none  nothing

Per scenario: fps while it moves, p95 frame time, blur slices per painted frame, and `done`, the ms from the last input to the final, still picture."""
import argparse, json, statistics as st, sys, urllib.parse
from playwright.sync_api import sync_playwright
ap = argparse.ArgumentParser(); ap.add_argument('--builds', required=True); ap.add_argument('--load', default='sw'); ap.add_argument('--burn', type=int, default=400)
ap.add_argument('--runs', type=int, default=2); ap.add_argument('--only', default='dots-swap,bars-swap,fling,scrub'); ap.add_argument('--out'); a = ap.parse_args()
PROBE = '''() => { const L = window.__lag = { t: [], on: true }; Paint.trace.on = true; Paint.trace.frames.length = 0;
  const f = t => { L.t.push(t); if (L.on) requestAnimationFrame(f); }; requestAnimationFrame(f); L.began = performance.now(); }'''
# still: eight animation frames in a row, and 150 ms, with nothing painted and nothing scrolled (a clock alone will not do: one frame can take longer than any
# pause); `done` is when the last of it happened
WAIT = '''since => new Promise(ok => { const L = window.__lag, shelf = document.getElementById('shelf'); let n = Paint.stats.painted, at = shelf.scrollLeft, last = performance.now(), calm = 0; const end = last + 9000;
  const f = () => { const now = performance.now(); if (Paint.stats.painted !== n || shelf.scrollLeft !== at) { n = Paint.stats.painted; at = shelf.scrollLeft; last = now; calm = 0; } else calm++;
    if (calm > 8 && now - last > 150 || now > end) { L.on = false; ok({ done: last - since, t: L.t.filter(x => x >= since - 20 && x <= last + 1), slices: Paint.trace.frames.filter(x => x.moving).map(x => x.slices) }); } else requestAnimationFrame(f); }; requestAnimationFrame(f); })'''
CLICK = "i => { const t = document.querySelectorAll('#tiles .tile')[i]; const s = performance.now(); t.click(); return s; }"
WHEEL = '''([sel, n]) => new Promise(ok => { const el = document.querySelector(sel), r = el.getBoundingClientRect(); let i = 0; const go = () => { el.dispatchEvent(new WheelEvent('wheel', { deltaY: 100, bubbles: true, cancelable: true, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 }));
  if (++i < n) setTimeout(go, 30); else ok(performance.now()); }; go(); })'''
BURN = '''<body style="margin:0;background:#000"><canvas id=c width=1600 height=900></canvas><script>const g=c.getContext('webgl2'),s=(t,x)=>{const h=g.createShader(t);g.shaderSource(h,x);g.compileShader(h);return h},p=g.createProgram();
g.attachShader(p,s(g.VERTEX_SHADER,`#version 300 es
void main(){vec2 v=vec2(gl_VertexID&1,gl_VertexID>>1)*4.-1.;gl_Position=vec4(v,0,1);}`));g.attachShader(p,s(g.FRAGMENT_SHADER,`#version 300 es
precision highp float;uniform float t;out vec4 o;void main(){float a=t+gl_FragCoord.x*.01;for(int i=0;i<%d;i++)a=sin(a*1.7+gl_FragCoord.y*.001)+cos(a);o=vec4(a*.01);}`));g.linkProgram(p);g.useProgram(p);
const u=g.getUniformLocation(p,'t');const f=n=>{g.uniform1f(u,n*.001);for(let i=0;i<4;i++)g.drawArrays(g.TRIANGLES,0,3);requestAnimationFrame(f)};requestAnimationFrame(f)</script>'''
out = []
with sync_playwright() as p:
    for load in a.load.split(','):
        flags = ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] if load == 'sw' else ['--ignore-gpu-blocklist', '--disable-backgrounding-occluded-windows', '--disable-renderer-backgrounding']
        b = p.chromium.launch(channel='chrome', args=flags, headless=True)
        heavy = p.chromium.launch(channel='chrome', args=flags, headless=True) if load == 'burn' else None
        if heavy: hp = heavy.new_page(viewport={'width': 1600, 'height': 900}); hp.set_content(BURN % a.burn)
        for run in range(a.runs):
            for tag, url in (x.split('=', 1) for x in a.builds.split(',')):
                for sc in a.only.split(','):
                    ctx = b.new_context(viewport={'width': 1905, 'height': 1080}, color_scheme='dark'); pg = ctx.new_page(); errs = []
                    pg.on('pageerror', lambda e: errs.append(str(e)))
                    pg.goto(url + '/index.html#' + urllib.parse.quote(json.dumps({'bars': True, 'vert': True} if sc == 'bars-swap' else {'y': 'ii'})))
                    pg.wait_for_selector('#plot canvas, #bars canvas.bar-canvas', state='attached', timeout=30000); pg.wait_for_timeout(1500)
                    if load == 'cpu': ctx.new_cdp_session(pg).send('Emulation.setCPUThrottlingRate', {'rate': 6})
                    got = []
                    pg.evaluate(PROBE)
                    if sc.endswith('swap'):
                        for i in (3, 1, 4, 2): since = pg.evaluate(CLICK, i); got.append(pg.evaluate(WAIT, since)); pg.evaluate(PROBE)
                    else:
                        since = pg.evaluate(WHEEL, ['#shelf' if sc == 'fling' else '#plot', 10]); got.append(pg.evaluate(WAIT, since))
                    d = [y - x for g in got for x, y in zip(g['t'], g['t'][1:])] or [0]
                    sl = [s for g in got for s in g['slices']]
                    out.append(dict(load=load, sc=sc, build=tag, fps=1000 / max(1, st.mean(d)), p95=sorted(d)[int(len(d) * .95)], done=st.mean(g['done'] for g in got), slices=st.mean(sl) if sl else 0, level=pg.evaluate('Paint.level?.() ?? null'), errs=errs)); ctx.close()
        if heavy: heavy.close()
        b.close()
print(f"{'load':6}{'scenario':11}{'build':7}{'fps':>7}{'p95 ms':>9}{'slices':>8}{'done ms':>9}  level")
for k in dict.fromkeys((o['load'], o['sc'], o['build']) for o in out):
    r = [o for o in out if (o['load'], o['sc'], o['build']) == k]; m = lambda f: st.median(o[f] for o in r)
    print(f"{k[0]:6}{k[1]:11}{k[2]:7}{m('fps'):7.1f}{m('p95'):9.1f}{m('slices'):8.1f}{m('done'):9.0f}  {[o['level'] for o in r]}{' ERR ' + r[0]['errs'][0] if any(o['errs'] for o in r) else ''}")
if a.out: open(a.out, 'a', encoding='utf-8').write('\n'.join(map(json.dumps, out)) + '\n')
