"""Sprites.apply_overrides(カスタムの素材の差し替え)のテスト。実行: python tests/test_sprites_overrides.py  (PySide6 / numpy / Pillow が必要。test_logic2.py と同じ準備)"""
import sys, time, tempfile
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from harness import *
app = load_app()
import numpy as np
from pathlib import Path
from PIL import Image
P = []
def check(name, cond, extra=""):
    P.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra else ""))

def make_pngs(d, n, size=(160, 90), shade=0):
    d.mkdir(parents=True, exist_ok=True); out = []
    for i in range(n):
        a = np.zeros((size[1], size[0], 4), np.uint8); a[10:80, 20:140] = (200, (120 + shade + i * 7) % 256, 50, 255)
        p = d / f"{i+1:03d}.png"; Image.fromarray(a, "RGBA").save(p); out.append(p)
    return out

tmp = Path(tempfile.mkdtemp()); make_pngs(tmp / "idle", 20); make_pngs(tmp / "start", 3); make_pngs(tmp / "custom2", 3, shade=40)
ext = make_pngs(Path(tempfile.mkdtemp()) / "mine", 4, shade=80)                      # 外部の自作アニメ(4枚)
be = PilBackend(); spr = app.Sprites(100, dict(app.DEFAULTS), backend=be, asset_dir=tmp); spr.begin_startup()
while spr.store.startup_state()[0] < spr.store.startup_state()[1]: time.sleep(0.01)

check("P1 素材の無いカスタム1は idle 代用", spr.anims["custom1"].fallback)
check("P2 assets/custom2/ の素材は、そのまま使われる(3枚・1回だけ再生)", not spr.anims["custom2"].fallback and spr.anims["custom2"].count() == 3 and not spr.anims["custom2"].loop)
ch = spr.apply_overrides({"custom1": ext})
a = spr.anims["custom1"]
check("P3 PNG を割り当てると差し替わる(4枚・代用でない・1回だけ再生)", ch == ["custom1"] and not a.fallback and a.count() == 4 and not a.loop and a.files == ext)
spr.store._warm_q.clear(); time.sleep(0.3)
check("P4 差し替えたカスタムのコマを取り出せる(表示サイズに合っている)", (lambda im: im is not None and (im.w, im.h) == (spr.W, spr.H))(a.frame(0.0, False, 1.0, block=True)))
check("P5 同じ内容を再度適用しても、何もしない", spr.apply_overrides({"custom1": list(ext)}) == [])
ch = spr.apply_overrides({"custom2": ext[:2]})
check("P6 assets/ の素材があるカスタムでも、割り当てが優先される", ch == ["custom2"] and spr.anims["custom2"].count() == 2)
ch = spr.apply_overrides({"custom2": []})
check("P7 割り当てを外すと assets/<状態>/ の素材(3枚)に戻る", ch == ["custom2"] and spr.anims["custom2"].count() == 3 and not spr.anims["custom2"].fallback)
ch = spr.apply_overrides({"custom1": []})
check("P8 素材も無いカスタムは、外すと idle 代用に戻る", ch == ["custom1"] and spr.anims["custom1"].fallback)
check("P9 idle と未登録の状態名は無視される(idle は変わらない)", (lambda before: spr.apply_overrides({"idle": ext, "nope": ext}) == [] and spr.anims["idle"] is before)(spr.anims["idle"]))
check("P10 他の状態のアニメは差し替えの影響を受けない", spr.anims["start"].count() == 3 and spr.anims["idle"].count() == 20)
spr.shutdown()

print("\n結果:", sum(P), "/", len(P), "PASS"); sys.exit(0 if all(P) else 1)
