"""UI audit: screenshots (desktop + mobile), axe-core violations, console/network errors, dead-button crawl."""
import json, shutil, sys, urllib.request
from playwright.sync_api import sync_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else "ui_audit_out"
import os
B = os.environ.get("APP_URL", "http://localhost:3000")
exps = json.load(urllib.request.urlopen("http://localhost:8000/api/experiments"))
real = {int(e["composition_wt_pct"]): e["id"] for e in exps if not e["is_synthetic"]}
ROUTES = [("overview", "/"), ("experiments", "/experiments"), ("experiment", f"/experiments/{real[30]}"), ("upload", "/upload"),
          ("signal", f"/signal?exp={real[10]}"), ("taps", f"/taps?exp={real[10]}"), ("anomaly", f"/anomaly?exp={real[10]}"),
          ("drift", f"/drift?exp={real[30]}"), ("comparison", "/comparison"), ("optimization", "/optimization"), ("gait", "/gait"),
          ("synthetic", "/synthetic"), ("reports", "/reports"), ("settings", "/settings")]
# npm install axe-core@4.10.2 somewhere and point AXE_JS at axe.min.js
AXE = open(os.environ.get("AXE_JS", "node_modules/axe-core/axe.min.js")).read()
report = {}
SKIP = ("delete", "remove", "reset", "generate synthetic", "generate pdf", "upload", "choose file", "create experiment", "save")
with sync_playwright() as p:
    br = p.chromium.launch(executable_path=shutil.which("google-chrome"), args=["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
    for vp_name, vp in (("desktop", {"width": 1440, "height": 900}), ("mobile", {"width": 390, "height": 844})):
        ctx = br.new_context(viewport=vp, device_scale_factor=1 if vp_name == "desktop" else 2, is_mobile=vp_name == "mobile", has_touch=vp_name == "mobile")
        for name, path in ROUTES:
            page = ctx.new_page(); errs, bad = [], []
            page.on("console", lambda m: errs.append(m.text[:160]) if m.type == "error" else None)
            page.on("pageerror", lambda e: errs.append(str(e)[:160]))
            page.on("response", lambda r: bad.append(f"{r.status} {r.url[-80:]}") if r.status >= 400 and "favicon" not in r.url else None)
            page.goto(B + path); page.wait_for_load_state("networkidle"); page.wait_for_timeout(1800)
            h = page.evaluate("document.documentElement.scrollHeight")
            overflow_x = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1")
            page.set_viewport_size({"width": vp["width"], "height": min(max(h, vp["height"]), 5000)}); page.wait_for_timeout(1200)
            page.screenshot(path=f"{OUT}/{vp_name}_{name}.png"); page.set_viewport_size(vp)
            entry = {"console_errors": errs, "http_errors": bad, "horizontal_overflow": overflow_x}
            if vp_name == "desktop":
                page.add_script_tag(content=AXE)
                res = page.evaluate("async () => (await axe.run(document, {resultTypes:['violations']})).violations.map(v => ({id:v.id, impact:v.impact, n:v.nodes.length, help:v.help, sample:v.nodes.slice(0,3).map(n=>n.target.join(' '))}))")
                entry["axe"] = res
                # dead-button crawl on a fresh load per button
                labels = page.evaluate("""() => [...document.querySelectorAll('main button, main a[href], main [role=tab], main [role=combobox]')].filter(e => e.offsetParent !== null)
                  .map((e, i) => ({i, tag: e.tagName, name: (e.getAttribute('aria-label') || e.innerText || e.title || '').trim().slice(0, 60), href: e.getAttribute('href'), disabled: e.disabled || e.getAttribute('aria-disabled') === 'true'}))""")
                entry["controls"] = len(labels)
                entry["unnamed_controls"] = [l for l in labels if not l["name"]]
                dead = []
                for l in labels:
                    if l["disabled"] or any(s in l["name"].lower() for s in SKIP) or l["tag"] == "A":
                        continue
                    pg = ctx.new_page(); reqs = []
                    pg.on("request", lambda r: reqs.append(r.url) if "/api/" in r.url else None)
                    pg.goto(B + path); pg.wait_for_load_state("networkidle"); pg.wait_for_timeout(800)
                    before = pg.evaluate("document.body.innerHTML.length"); url0 = pg.url; reqs.clear()
                    try:
                        el = pg.locator('main button, main a[href], main [role=tab], main [role=combobox]').filter(has=None).nth(l["i"])
                        el.click(timeout=3000); pg.wait_for_timeout(1500)
                        changed = pg.evaluate("document.body.innerHTML.length") != before or pg.url != url0 or reqs
                        if not changed: dead.append(l["name"])
                    except Exception as e:  # noqa
                        dead.append(l["name"] + " (click failed)")
                    pg.close()
                entry["no_visible_effect"] = dead
                links = [l["href"] for l in labels if l["tag"] == "A" and l["href"]]
                entry["links"] = sorted(set(links))
            report[f"{vp_name}:{name}"] = entry
            page.close()
        ctx.close()
    br.close()
json.dump(report, open(f"{OUT}/report.json", "w"), indent=1)
for k, v in report.items():
    issues = {kk: vv for kk, vv in v.items() if vv and kk not in ("controls", "links")}
    if issues: print(k, json.dumps(issues)[:900])
