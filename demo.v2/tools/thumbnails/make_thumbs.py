"""Render part thumbnails from the real browser viewer (toon look, same as the app).

Usage:  cd frontend && npm run dev   (another terminal; backend too)
        pip install playwright && playwright install chromium
        python3 tools/thumbnails/make_thumbs.py [--style chibi|real] [--url http://localhost:5173/create] [--only name,name]
Writes frontend/public/assets/v1/<style>/thumbs/*.webp (needs the dev server: it uses the DEV-only debug hook).
"""
import asyncio, json, os, sys
from playwright.async_api import async_playwright
from PIL import Image
import io
URL = sys.argv[sys.argv.index('--url') + 1] if '--url' in sys.argv else 'http://localhost:5173/create'
STYLE = sys.argv[sys.argv.index('--style') + 1] if '--style' in sys.argv else 'chibi'
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'frontend', 'public', 'assets', 'v1', STYLE, 'thumbs')
# per style: base config + (name, override, (target, camera)).
# The semi-real thumbnails are the original Blender renders (kept as they were); re-render them only if needed.
STYLES = {
    'real': dict(
        base={"style": "real", "face": 1, "body": 3, "hair": 8, "accessories": [0, 0], "scale": 1,
              "colors": {"hair_color": "#3B2F2F", "eye_color": "#6AA8FF", "top_color": "#9FD8FF"}},
        jobs=[("face_01", {"face": 1}, ([0, 1.47, 0], [0.18, 1.5, 0.62])), ("face_02", {"face": 2}, ([0, 1.47, 0], [0.18, 1.5, 0.62])),
              ("body_03", {"body": 3}, ([0, 0.85, 0], [0.45, 0.95, 2.45])), ("body_04", {"body": 4}, ([0, 0.85, 0], [0.45, 0.95, 2.45])),
              ("hair_08", {"hair": 8}, ([0, 1.43, 0], [0.35, 1.5, 0.85])), ("hair_09", {"hair": 9}, ([0, 1.33, 0], [0.4, 1.45, 1.25])),
              ("acc_head_04", {"accessories": [4, 0]}, ([0, 1.5, 0], [0.3, 1.6, 0.8])), ("acc_head_06", {"accessories": [6, 0]}, ([0, 1.5, 0], [0.3, 1.6, 0.8])),
              ("acc_body_05", {"accessories": [0, 5]}, ([0, 1.38, 0], [0.12, 1.42, 0.55])), ("acc_face_07", {"accessories": [0, 7]}, ([0, 1.47, 0], [0.18, 1.5, 0.62]))]),
    'chibi': dict(
        base={"style": "chibi", "face": 101, "body": 104, "hair": 108, "accessories": [0, 0], "scale": 1,
              "colors": {"hair_color": "#7A5240", "eye_color": "#4F8FE0"}},
        jobs=[("face_101", {"face": 101}, ([0, 0.59, 0], [0.1, 0.6, 1.0])),
              ("face_102", {"face": 102}, ([0, 0.59, 0], [0.1, 0.6, 1.0])),
              ("body_104", {"body": 104}, ([0, 0.38, 0], [0.38, 0.46, 1.7])),
              ("body_105", {"body": 105}, ([0, 0.38, 0], [0.38, 0.46, 1.7])),
              ("hair_108", {"hair": 108}, ([0, 0.6, 0], [0.48, 0.64, 1.0])),
              ("hair_109", {"hair": 109}, ([0, 0.6, 0], [0.48, 0.64, 1.0])),
              ("face_103", {"face": 103}, ([0, 0.59, 0], [0.1, 0.6, 1.0])),
              ("body_106", {"body": 106}, ([0, 0.38, 0], [0.38, 0.46, 1.7])),
              ("hair_114", {"hair": 114}, ([0, 0.6, 0], [0.48, 0.66, 1.05])),
              ("hair_115", {"hair": 115}, ([0, 0.55, 0], [0.55, 0.62, 1.15])),
              ("hair_116", {"hair": 116}, ([0, 0.52, 0.02], [1.05, 0.62, 0.15])),
              ("hair_117", {"hair": 117}, ([0, 0.5, 0], [0.55, 0.58, 1.25])),
              ("hair_118", {"hair": 118}, ([0, 0.64, 0], [0.80, 0.86, 0.55])),
              ("hair_119", {"hair": 119, "face": 103, "body": 106}, ([0, 0.6, 0], [0.48, 0.66, 1.05])),
              ("hair_120", {"hair": 120, "face": 103, "body": 106}, ([0, 0.6, 0], [0.48, 0.66, 1.05])),
              ("hair_121", {"hair": 121, "face": 103, "body": 106}, ([0, 0.6, 0], [0.55, 0.66, 1.0])),
              ("hair_122", {"hair": 122, "face": 103, "body": 106}, ([0, 0.6, 0], [0.30, 0.68, 1.1])),
              ("hair_123", {"hair": 123, "face": 103, "body": 106}, ([0, 0.6, 0], [0.48, 0.66, 1.05])),
              ("hair_124", {"hair": 124, "face": 103, "body": 106}, ([0, 0.6, 0], [0.48, 0.66, 1.05])),
              ("acc_head_110", {"accessories": [110, 0]}, ([0, 0.64, 0], [0.55, 0.72, 0.95])),
              ("acc_head_111", {"accessories": [111, 0]}, ([0, 0.64, 0], [0.3, 0.72, 1.05])),
              ("acc_face_112", {"accessories": [0, 112]}, ([0, 0.56, 0], [0.25, 0.58, 0.9])),
              ("acc_body_113", {"accessories": [0, 113]}, ([0, 0.44, 0], [0.3, 0.5, 1.05])),
              ("body_125", {"body": 125}, ([0, 0.38, 0], [0.38, 0.46, 1.7])),
              ("body_126", {"body": 126, "face": 103, "hair": 114}, ([0, 0.38, 0], [0.38, 0.46, 1.7])),
              ("body_127", {"body": 127}, ([0, 0.38, 0], [0.38, 0.46, 1.7])),
              ("acc_head_128", {"accessories": [128, 0]}, ([0, 0.67, 0], [0.5, 0.78, 1.15])),
              ("acc_head_129", {"accessories": [129, 0]}, ([0, 0.68, 0], [0.3, 0.74, 1.15])),
              ("acc_head_130", {"accessories": [130, 0]}, ([0, 0.72, 0], [0.3, 0.82, 1.05])),
              ("acc_face_131", {"accessories": [0, 131]}, ([0, 0.56, 0], [0.25, 0.58, 0.9])),
              ("acc_body_132", {"accessories": [0, 132]}, ([0, 0.44, 0], [0.25, 0.5, 1.0])),
              ("acc_body_133", {"accessories": [0, 133], "hair": 114}, ([0, 0.42, 0], [-0.8, 0.58, -1.0]))]),
}
BASE = STYLES[STYLE]['base']
JOBS = STYLES[STYLE]['jobs']
if '--only' in sys.argv:   # comma list of thumbnail names: render just those (the others stay as they are)
    ONLY = set(sys.argv[sys.argv.index('--only') + 1].split(','))
    JOBS = [j for j in JOBS if j[0] in ONLY]


async def main():
    async with async_playwright() as p:
        b=await p.chromium.launch(args=['--use-angle=swiftshader','--enable-unsafe-swiftshader'])
        pg=await b.new_page(viewport={'width':1300,'height':900})
        await pg.goto(URL); await pg.wait_for_function('window.__avatarDebug', timeout=60000); await pg.wait_for_timeout(1500)
        await pg.wait_for_selector('.loading', state='detached', timeout=90000); await pg.wait_for_timeout(800)
        if STYLE != 'real':   # each style has its own rig: switch in the UI so the viewer rebuilds the scene
            await pg.click('text=' + {'chibi': 'ちびキャラ'}[STYLE]); await pg.wait_for_timeout(1500)
            await pg.wait_for_function('window.__avatarDebug && window.__avatarDebug.avatar.toon', timeout=60000)
            await pg.wait_for_selector('.loading', state='detached', timeout=90000); await pg.wait_for_timeout(800)
        for name,over,(tgt,cam) in JOBS:
            cfg=json.loads(json.dumps(BASE)); cfg.update(over)
            await pg.evaluate("""async ([cfg,tgt,cam])=>{const d=window.__avatarDebug; const a=d.avatar;
              if(!a.__orig) a.__orig=a.update.bind(a); a.update=a.__orig;
              await a.apply(cfg); a.play('idle',0); a.mixer.setTime(0.5);
              d.controls.target.set(...tgt); d.camera.position.set(...cam); d.controls.update();
              a.update(0.016, d.camera); a.update=(dt,c)=>{};
              d.scene.traverse(o=>{if(o.morphTargetInfluences) o.morphTargetInfluences.fill(0)});}""",[cfg,tgt,cam])
            await pg.wait_for_timeout(900)
            el=await pg.query_selector('.viewport canvas'); png=await el.screenshot()
            im=Image.open(io.BytesIO(png)).convert('RGB'); w,h=im.size; s=min(w,h)
            im=im.crop(((w-s)//2,(h-s)//2,(w-s)//2+s,(h-s)//2+s)).resize((256,256),Image.LANCZOS)
            im.save(os.path.join(OUT, f'{name}.webp'), quality=85); print(name)
        await b.close()
asyncio.run(main())
