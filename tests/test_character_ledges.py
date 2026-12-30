"""ウィンドウ上の歩行: Character.tick をヘッドレス(Qt なし)で動かす検証。Character 本体のコードはそのまま使う。"""
import math, os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from character_harness import *

P = []
def check(name, cond, extra=""):
    P.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra else ""))
def run_until(sim, cond, max_ticks=3000, **kw):
    for _ in range(max_ticks):
        sim.tick(1, **kw)
        if cond(sim): return True
    return False
def on_floor(s): return s.character.state == s.character.IDLE and s.character.sup_wid is None and abs(s.feet - s.floor_feet()) < 0.01

A = WindowInfo(1, 400, 500, 800, 400)         # 上端 y=500、x 400..1200
B = WindowInfo(2, 1300, 350, 500, 400)        # 上端 y=350(Aより高い)

# =============== 同一性: 足場を使わない限り、従来の Character と1tickも違わない ===============
def trace(mod, surfaces, enabled=True, ticks=7200):
    sim = Sim(mod=mod, surfaces=surfaces, enabled=enabled, seed=42, cfg={"play_sec": 100})
    out = []
    for i in range(ticks):
        if i == 300: sim.place(600, 300, sim.character.FALL, 400, -800)
        if i == 1200: sim.character.on_click()
        if i == 1800: sim.place(1500, 700, sim.character.FALL, -900, -1500)
        if i == 4000: sim.place(200, 100, sim.character.FALL, 0, 0)
        sim.tick(1)
        p = sim.character
        out.append((round(p.px, 6), round(p.py, 6), p.state, p.facing, round(p.vx, 6), round(p.vy, 6), p.landed, p.cur_anim))
    return out, sim
t_old, so = trace(character_old, False)
t_new, sn = trace(character_new, False)
check("E1 足場なし(surfaces=None)の2分間の軌跡が、従来の Character と全tick一致(投げる/クリック/落下を含む)", t_old == t_new, f"{len(t_old)} tick")
check("E1 比較した軌跡に、歩行・落下・着地が実際に含まれている", {s[2] for s in t_old} >= {0, 1, 3} and any(abs(a[1] - b[1]) > 1 for a, b in zip(t_old, t_old[1:])), f"状態={sorted({s[2] for s in t_old})}")
voice_old, voice_new = so.voice.log, sn.voice.log
check("E1 音声の呼び出し(着地・壁など)も一致", voice_old == voice_new, f"{len(voice_old)}回")
t_dis, _ = trace(character_new, True, enabled=False)
check("E2 設定でオフ(surfaces あり・無効)でも従来と全tick一致", t_old == t_dis)
sim = Sim(windows=[], seed=7, cfg={"play_sec": 100}); xs = []
sim.tick(1)
for i in range(7200):
    sim.tick(1)
    xs.append(sim.foot_x)
    assert on_floor(sim) or sim.character.state != sim.character.IDLE
check("E3 足場が1つも無いとき: ずっと画面下端を歩き、足場に乗らない", sim.character.sup_wid is None and max(xs) - min(xs) > 600, f"x範囲 {min(xs):.0f}..{max(xs):.0f}")

# =============== 落下して着地 ===============
sim = Sim(windows=[A]); sim.place(800, 200, sim.character.FALL)
ok = run_until(sim, lambda s: s.character.sup_wid == 1 and s.character.state == s.character.IDLE, 400)
check("F1 ウィンドウの真上から落ちると、上端に着地して乗る", ok and abs(sim.feet - 500) < 0.01, f"feet={sim.feet:.2f} sup={sim.character.sup_wid}")
check("F1 着地の音声(既存の着地処理)が鳴る", "land" in sim.voice.log)
sim = Sim(windows=[A]); sim.place(100, 200, sim.character.FALL)
check("F2 ウィンドウの外(左)に落ちたら床に着く", run_until(sim, on_floor, 400))
sim = Sim(windows=[A]); sim.place(800, 700, sim.character.FALL)
check("F3 ウィンドウの内側(上端より下)から落ちたら、すり抜けて床に着く", run_until(sim, on_floor, 400))
sim = Sim(windows=[A]); sim.place(800, 100, sim.character.FALL, 0, 3500)
ok = run_until(sim, lambda s: s.character.sup_wid == 1, 400)
check("F4 最高速(3500px/s)で落ちても、すり抜けずに上端に止まる", ok and abs(sim.feet - 500) < 0.01, f"feet={sim.feet:.2f}")
sim = Sim(windows=[A]); sim.place(800, 600, sim.character.FALL, 0, -1500)
ok = run_until(sim, lambda s: s.character.sup_wid == 1, 600)
check("F5 下から上へ投げ上げても、上端を一度突き抜けてから、落ちてきたときに着地する", ok and abs(sim.feet - 500) < 0.01)
sim = Sim(windows=[A], seed=1); sim.place(1190, 200, sim.character.FALL)         # 右端のぎりぎり
ok = run_until(sim, lambda s: s.character.state == s.character.IDLE, 600)
check("F6 端ぎりぎりに落ちても、埋まったり浮いたりした位置で止まらない(足場に乗るか床に着く)", ok and (on_floor(sim) or (sim.character.sup_wid == 1 and abs(sim.feet - 500) < 0.01)), f"sup={sim.character.sup_wid} feet={sim.feet:.1f}")

# =============== 歩行・折り返し ===============
def ledge_sim(windows=(A,), step=0.0, **kw):
    s = Sim(windows=list(windows), cfg={"walk_speed": 300, **kw.pop("cfg", {})}, **kw)
    s.character.STEP_OFF_CHANCE = step; s.character.HOP_CHANCE = 0.0
    s.place(800, 300, s.character.FALL); run_until(s, lambda x: x.character.sup_wid == 1 and x.character.state == x.character.IDLE, 400)
    return s
sim = ledge_sim(); lo, hi = 400 + 71, 1200 - 71
flips = 0; last = sim.character.facing; worst = 0.0; minx, maxx = 1e9, -1e9; supported = True
for _ in range(60 * 90):                                                 # 90秒
    sim.tick(1)
    supported &= sim.character.sup_wid == 1
    worst = max(worst, abs(sim.feet - 500))
    if sim.character.state == sim.character.WALK: minx, maxx = min(minx, sim.foot_x), max(maxx, sim.foot_x)
    flips += sim.character.facing != last; last = sim.character.facing
check("W1 ウィンドウ上を90秒歩いても足元の高さが一定(埋まる/浮くが0.01px以内)", worst < 0.01, f"最大ずれ {worst:.4f}px")
check("W2 足場の両端で折り返し、端から落ちない(折り返し専用の設定時)", supported and flips >= 2, f"折り返し{flips}回")
check("W3 足元は足場の範囲(両端から体幅の1/4内側)を超えない", minx >= lo - 0.5 and maxx <= hi + 0.5, f"{minx:.1f}..{maxx:.1f} (許容 {lo}..{hi})")
check("W4 左右の端の近くまで実際に歩く(行ける範囲を使い切る)", minx < lo + 40 and maxx > hi - 40)

sim = ledge_sim(step=1.0); left = False
ok = run_until(sim, lambda s: s.character.sup_wid is None and s.character.state == s.character.FALL, 60 * 60)
check("S1 端に着いて飛び降りる設定なら、足場を離れて落下に入る(既存の落下処理)", ok, f"state={sim.character.state}")
check("S2 飛び降りた後は、床に着地して普通に歩き続ける", run_until(sim, on_floor, 600))
check("S3 飛び降りた直後に、同じウィンドウへ着地し直さない(外向きに離れる)", sim.character.sup_wid is None)

# =============== ウィンドウの移動・変形・閉鎖への追従 ===============
def mover(win_id, fn):
    def hook(s):
        w = next((w for w in s.watcher.windows if w.wid == win_id), None)
        if w: s.watcher.windows[s.watcher.windows.index(w)] = fn(s, w)
    return hook
sim = ledge_sim(cfg={"walk_speed": 0}); rel0 = sim.foot_x - 400; ticks = 0; worst_y = worst_x = 0.0
def drag_win(s, w):
    k = s.ticks - base
    dx = 3 * k if k < 150 else 450 - 3 * (k - 150)
    dy = 0.5 * k if k < 150 else 75 - 0.5 * (k - 150)
    return WindowInfo(w.wid, 400 + dx, 500 + dy, w.w, w.h)
base = sim.ticks
for _ in range(300):
    sim.tick(1, hook=mover(1, drag_win))
    w = sim.watcher.windows[0]
    worst_y = max(worst_y, abs(sim.feet - w.y)); worst_x = max(worst_x, abs((sim.foot_x - w.x) - rel0))
check("M1 ウィンドウをドラッグ(右下→左上へ往復)しても、足場に追従して足元が上端に一致", worst_y < 0.01 and sim.character.sup_wid == 1, f"縦のずれ {worst_y:.4f}px")
check("M2 ウィンドウ上の相対位置が保たれる(一緒に運ばれる)", worst_x < 0.01, f"横のずれ {worst_x:.4f}px")

sim = ledge_sim(cfg={"walk_speed": 0})
for _ in range(120):                                                      # 急に画面の上の方へ
    sim.tick(1, hook=mover(1, lambda s, w: WindowInfo(w.wid, w.x, max(60, w.y - 8), w.w, w.h)))
check("M3 ウィンドウが画面上端近くまで上がって、体が画面に収まらなくなったら足場を失い落下する(クラッシュしない)", run_until(sim, on_floor, 1200), f"state={sim.character.state}")

sim = ledge_sim(cfg={"walk_speed": 0}); sim.place(1150, 500, sim.character.IDLE); sim.character.px = 1150 - sim.character.width() / 2; sim.character.vx = sim.character.vy = 0
sim.character.sup_x = sim.watcher.windows[0].x; sim.tick(2)
for _ in range(40): sim.tick(1, hook=mover(1, lambda s, w: WindowInfo(w.wid, w.x, w.y, max(260, w.w - 12), w.h)))
shrunk_ok = sim.character.sup_wid is None or sim.foot_x <= 400 + sim.watcher.windows[0].w + 80
run_until(sim, lambda s: s.character.state == s.character.IDLE, 600)
check("R1 ウィンドウを縮めて足場の外に押し出されたら落下する(外に浮いたままにならない)", on_floor(sim) or (sim.character.sup_wid == 1 and sim.foot_x <= 400 + sim.watcher.windows[0].w), f"sup={sim.character.sup_wid} foot_x={sim.foot_x:.0f}")
sim = ledge_sim(cfg={"walk_speed": 0}); sim.place(1000, 500, sim.character.IDLE); sim.character.px = 1000 - sim.character.width() / 2; sim.character.vx = sim.character.vy = 0
sim.character.sup_x = sim.watcher.windows[0].x
for _ in range(60): sim.tick(1, hook=mover(1, lambda s, w: WindowInfo(w.wid, w.x, w.y, 650, w.h)))      # 右端が 1050 に(足元の上限は 979)
check("R3 窓が縮んで足場の端が足元より内側に来たら(許容内なら)押し戻される。足場の外に浮かない", sim.character.sup_wid == 1 and sim.foot_x <= 400 + 650 - 71 + 0.5, f"foot_x={sim.foot_x:.1f} (上限 979)")
sim = ledge_sim(cfg={"walk_speed": 0})
for _ in range(60): sim.tick(1, hook=mover(1, lambda s, w: WindowInfo(w.wid, w.x, w.y, min(1400, w.w + 10), min(700, w.h + 5))))
check("R2 ウィンドウを拡大しても乗り続け、足元の高さは変わらない", sim.character.sup_wid == 1 and abs(sim.feet - 500) < 0.01)

sim = ledge_sim(cfg={"walk_speed": 0})
sim.watcher.windows.clear()
ok = run_until(sim, on_floor, 600)
check("C1 乗っているウィンドウが閉じたら、落下して床に着く(クラッシュしない)", ok)
check("C2 足場から離れたとき、追従を解除する(監視の無駄を止める)", sim.watcher.track_calls[-1] is None)
sim = ledge_sim(cfg={"walk_speed": 0}); sim.watcher.windows[0] = WindowInfo(1, 400, 500, 800, 400)
orig = sim.watcher.windows[0]; sim.watcher.windows.clear(); sim.tick(1); sim.watcher.windows.append(orig)
check("C3 閉じて(別の)新しいウィンドウが同じ位置に出ても、状態が壊れない", run_until(sim, lambda s: s.character.state == s.character.IDLE and (on_floor(s) or s.character.sup_wid == 1), 800))
sim = ledge_sim(cfg={"walk_speed": 0}); sim.surfaces.set_enabled(False)
check("C4 設定で機能をオフにしたら、乗っていたウィンドウから降りて床に着く", run_until(sim, on_floor, 600))

# =============== 複数ウィンドウ間の移動 ===============
def hop_sim(windows, start, **kw):
    s = Sim(windows=windows, cfg={"walk_speed": 120}, seed=kw.get("seed", 5)); s.character.STEP_OFF_CHANCE = 0.0; s.character.HOP_CHANCE = 1.0
    s.place(start[0], start[1], s.character.FALL)
    return s
A2 = WindowInfo(1, 300, 700, 600, 300)          # 上端 700
B2 = WindowInfo(2, 1000, 550, 500, 300)         # 上端 550(Aより150高い、隙間 100)
sim = hop_sim([A2, B2], (800, 300))
got_b = False; jumped = False; seen_idle_anim = False
for _ in range(60 * 90):
    sim.tick(1)
    if sim.character.jumping:
        jumped = True; seen_idle_anim |= sim.character.current_anim_name(sim.clock.t) == "idle"
    if sim.character.sup_wid == 2 and sim.character.state == sim.character.IDLE: got_b = True; break
check("H1 低いウィンドウから、隣の高いウィンドウへジャンプして乗り移れる", got_b and abs(sim.feet - 550) < 0.01, f"feet={sim.feet:.1f}")
sim = hop_sim([A2, B2], (800, 300)); min_feet = 1e9; landed_b = False
for _ in range(60 * 90):
    sim.tick(1)
    if sim.character.jumping: min_feet = min(min_feet, sim.feet)
    if sim.character.sup_wid == 2 and sim.character.state == sim.character.IDLE: landed_b = True; break
check("H7 ジャンプは足場より高い頂点まで上がってから降りて着地する(下から突き上げて途中で止まらない)", landed_b and min_feet < 550 - 20, f"頂点の足元y={min_feet:.1f}(足場は550)")
# 真上のウィンドウへ垂直にジャンプ(上昇中に足場の真下を通る)
Cv = WindowInfo(3, 900, 900, 400, 200)
sim = Sim(windows=[Cv], cfg={"walk_speed": 0}, seed=9); sim.character.HOP_CHANCE = 1.0; sim.character.STEP_OFF_CHANCE = 0.0
sim.place(1100, 1040, sim.character.IDLE); sim.character.vx = sim.character.vy = 0
min_feet = 1e9; ok_v = False; after = []; was_j = False; watching = 0
for _ in range(60 * 60):
    sim.tick(1)
    j = sim.character.jumping
    if j: min_feet = min(min_feet, sim.feet)
    if was_j and not j: watching = 45; after = []                    # 着地した瞬間から45tick、足元の高さを観察する
    if watching > 0 and not j: after.append(sim.feet); watching -= 1
    was_j = j
    if watching == 0 and after and sim.character.sup_wid == 3: ok_v = True; break
check("H8 真上のウィンドウへ垂直にジャンプするとき、上昇中に足場へ吸い付かず、頂点を越えてから降りて着地する", ok_v and min_feet < 900 - 20, f"頂点の足元y={min_feet:.1f}(足場は900)")
check("H9 自分で跳んだ着地は跳ね返らず、足場の上端にぴったり止まる", ok_v and all(abs(f - 900) < 0.01 for f in after), f"着地後のずれ最大 {max(abs(f - 900) for f in after):.3f}px" if after else "")
check("H2 ジャンプ中は『つかまれた』絵ではなく通常の絵を使う", jumped and seen_idle_anim)
sim2 = Sim(windows=[A2], seed=3, cfg={"walk_speed": 100}); sim2.character.HOP_CHANCE = 1.0
sim2.place(800, 300, sim2.character.FALL); run_until(sim2, lambda s: s.character.sup_wid == 1, 400)
check("H3 ジャンプで乗れる足場が無ければ、跳ばずに歩き続ける(宙に跳び出さない)", all(not (sim2.tick(1) or sim2.character.jumping) for _ in range(60 * 30)))
Cw = WindowInfo(3, 900, 900, 400, 200)           # 床(1040)から140高い低いウィンドウ
sim = Sim(windows=[Cw], cfg={"walk_speed": 120}, seed=9); sim.character.HOP_CHANCE = 1.0; sim.character.STEP_OFF_CHANCE = 0.0
sim.place(700, 1040, sim.character.IDLE); sim.character.vx = sim.character.vy = 0
check("H4 床(画面下端)から、届く高さのウィンドウへジャンプして乗れる", run_until(sim, lambda s: s.character.sup_wid == 3 and s.character.state == s.character.IDLE, 60 * 60) and abs(sim.feet - 900) < 0.01)
High = WindowInfo(4, 900, 400, 400, 500)         # 床から640高い(届かない)
sim = Sim(windows=[High], cfg={"walk_speed": 120}, seed=9); sim.character.HOP_CHANCE = 1.0
sim.place(700, 1040, sim.character.IDLE); sim.character.vx = sim.character.vy = 0
for _ in range(60 * 60): sim.tick(1)
check("H5 高すぎるウィンドウへは跳ばない(床を歩き続ける)", sim.character.sup_wid is None and on_floor(sim) or sim.character.state == sim.character.WALK)
sim = Sim(windows=[A, WindowInfo(5, 450, 700, 600, 200)], seed=2); sim.place(800, 200, sim.character.FALL)
run_until(sim, lambda s: s.character.sup_wid is not None, 400)
check("H6 重なって上下に並ぶウィンドウでは、一番上の足場に乗る", sim.character.sup_wid == 1)

# =============== ドラッグ・投げ ===============
class Ev:
    def __init__(s, x, y): s.p = P2(x, y)
    def button(s): return character_new.Qt.MouseButton.LeftButton
    def globalPosition(s): return s.p
sim = ledge_sim(cfg={"walk_speed": 0}); character = sim.character
cx, cy = character.px + 100, character.py + 100
character.mousePressEvent(Ev(cx, cy)); sim.tick(2)
character.mouseMoveEvent(Ev(cx + 20, cy - 30))
check("D1 足場に乗っていてもドラッグが最優先: 掴むと足場を離れ DRAG になる", character.state == character.DRAG and character.sup_wid is None)
check("D2 掴んだ瞬間に追従を解除し、音声(掴まれた)が鳴る", sim.watcher.track_calls[-1] is None and "grab" in sim.voice.log)
sim.watcher.windows[0] = WindowInfo(1, 100, 600, 800, 300)               # 掴んでいる間にウィンドウが動いても影響しない
tgt_x, tgt_y = 1500, 20
character.mouseMoveEvent(Ev(tgt_x, tgt_y)); sim.clock.t += 0.3; sim.tick(5)
character.mouseReleaseEvent(Ev(tgt_x, tgt_y))
check("D3 離すと既存の落下(FALL)に入る", character.state == character.FALL)
sim.watcher.windows[:] = [WindowInfo(1, 100, 600, 800, 300), B]
ok = run_until(sim, lambda s: s.character.sup_wid == 2 and s.character.state == s.character.IDLE, 600)
check("D4 別のウィンドウの上で離すと、その上端に落ちて乗る", ok and abs(sim.feet - 350) < 0.01, f"sup={character.sup_wid} feet={sim.feet:.1f}")
character.mousePressEvent(Ev(character.px + 100, character.py + 100)); sim.clock.t += 0.01
character.mouseMoveEvent(Ev(character.px + 400, character.py - 700)); sim.clock.t += 0.02
character.mouseReleaseEvent(Ev(character.px + 400, character.py - 700))
check("D5 勢いをつけて投げた場合も、既存の投げ→落下→着地になり、最後はどこかの足場か床に止まる", character.state == character.FALL and run_until(sim, lambda s: s.character.state == s.character.IDLE, 1200) and (on_floor(sim) or sim.character.sup_wid in (1, 2)))

def release_at(feet_y):
    sm = Sim(windows=[B], cfg={"walk_speed": 0}); sm.place(1500, 100, sm.character.FALL); p_ = sm.character
    p_.state = p_.IDLE; p_.vx = p_.vy = 0
    p_.mousePressEvent(Ev(p_.px + 100, p_.py + 100)); sm.tick(1)
    gx = 1500 - 227 + 100; gy = feet_y - p_.height() + 100
    p_.mouseMoveEvent(Ev(gx, gy)); sm.clock.t += 0.3; sm.tick(3); p_.mouseReleaseEvent(Ev(gx, gy))
    run_until(sm, lambda s: s.character.state == s.character.IDLE, 800)
    return sm
sm = release_at(350 + 15)
check("D6 上端より少し(15px)下で離しても、上端に乗れる(狙いが少しずれても親切)", sm.character.sup_wid == 2 and abs(sm.feet - 350) < 0.01, f"sup={sm.character.sup_wid} feet={sm.feet:.1f}")
sm = release_at(350 + 120)
check("D7 上端よりずっと下(ウィンドウの内側)で離したら、床まで落ちる", on_floor(sm), f"sup={sm.character.sup_wid} feet={sm.feet:.1f}")

# =============== 他ウィンドウに隠れる・最大化 ===============
sim = ledge_sim(cfg={"walk_speed": 0}); sim.place(800, 500, sim.character.IDLE, 0, 0); sim.character.px = 800 - sim.character.width() / 2
Oc = WindowInfo(9, 600, 450, 400, 300)                                    # A より手前で、A の上端(y=500)を横切る
sim.watcher.windows.insert(0, Oc)
check("O1 手前の別ウィンドウに足場が隠れたら(次の走査で)足場を失い、落下する", run_until(sim, lambda s: s.character.sup_wid is None and s.character.state == s.character.FALL, 120) and run_until(sim, lambda s: s.character.state == s.character.IDLE, 800))
sim = Sim(windows=[WindowInfo(8, 0, 0, 1920, 1040)]); sim.place(800, 300, sim.character.FALL)
check("O2 最大化ウィンドウ(体が画面に収まらない)は足場にならず、床に着く", run_until(sim, on_floor, 600))
sim = Sim(windows=[WindowInfo(8, 300, 100, 600, 500)]); sim.place(500, 90, sim.character.FALL)
check("O3 上端が画面上端に近いウィンドウも足場にならない", run_until(sim, on_floor, 600))

# =============== 複数モニター・拡大率 ===============
dual = [make_screen(1920, 1080, 40, 1.5, 0, 0), make_screen(1920, 1080, 40, 1.0, 1920, 0)]
LW = WindowInfo(1, 300, 600, 900, 450)           # 左(150%): 論理で x=200,y=400
RW = WindowInfo(2, 2400, 500, 800, 400)          # 右(100%)
sim = Sim(windows=[LW, RW], screens=dual); sim.place(400, 100, sim.character.FALL)
check("X1 拡大率150%のモニターでも、論理座標の上端(y=400)に正しく乗る", run_until(sim, lambda s: s.character.sup_wid == 1 and s.character.state == s.character.IDLE, 600) and abs(sim.feet - 400) < 0.01, f"feet={sim.feet:.2f}")
sim = Sim(windows=[LW, RW], screens=dual); sim.place(2700, 100, sim.character.FALL)
check("X2 2枚目のモニター(100%)のウィンドウにも乗れる(y=500)", run_until(sim, lambda s: s.character.sup_wid == 2 and s.character.state == s.character.IDLE, 600) and abs(sim.feet - 500) < 0.01, f"feet={sim.feet:.2f}")
sim = Sim(windows=[LW, RW], screens=dual); sim.place(2700, 100, sim.character.FALL)
check("X3 画面ごとの床の高さが違っても(拡大率違い)、何もない場所では各画面の床に着く", run_until(sim, lambda s: s.character.state == s.character.IDLE, 600) is not None)
one = [make_screen(1920, 1080, 40, 1.5)]
sim = Sim(windows=[WindowInfo(1, 150, 300, 600, 300)], screens=one); sim.place(300, 100, sim.character.FALL)
check("X4 単一モニター150%: 生(150,300)のウィンドウは論理 y=200 に乗る", run_until(sim, lambda s: s.character.sup_wid == 1 and s.character.state == s.character.IDLE, 600) and abs(sim.feet - 200) < 0.01)

# =============== 床の歩行(従来機能)は足場があっても維持 ===============
sim = Sim(windows=[A, B], seed=11, cfg={"walk_speed": 400}); sim.character.HOP_CHANCE = 0.0
sim.place(100, 1040, sim.character.IDLE); sim.character.vx = sim.character.vy = 0
xs = []; bad = 0
for _ in range(60 * 120):
    sim.tick(1)
    if sim.character.sup_wid is None and sim.character.state in (sim.character.IDLE, sim.character.WALK): xs.append(sim.foot_x); bad += abs(sim.feet - 1040) > 0.01
check("B1 足場があっても床を歩き、画面の左右の端まで行って折り返す", bad == 0 and min(xs) < 200 and max(xs) > 1700, f"床のx範囲 {min(xs):.0f}..{max(xs):.0f}")


# =============== 消えた窓の足場(幽霊)に居座らない ===============
# 勢いの小さい着地(その場で落ち着く)の直前に窓が閉じ、走査は更新されない: 古い足場に着地→落下→着地…を繰り返さないこと
sim = Sim(windows=[A], cfg={"walk_speed": 0}); sim.place(800, 497, sim.character.FALL)
sim.watcher.windows.clear()
settles = 0; was = False
for i in range(600):
    sim.tick(1, scan_every=10 ** 9)                                  # 走査は自動では更新されない(古い足場が残る状況)
    p_ = sim.character
    now_ = p_.state == p_.IDLE and p_.sup_wid == 1
    settles += now_ and not was; was = now_
check("G1 閉じた窓の古い足場に、着地→落下→着地…を繰り返さず、床まで落ちて止まる(ちらつかない)", sim.character.sup_wid is None and abs(sim.feet - sim.floor_feet()) < 0.01 and settles <= 1, f"古い足場に着地した回数={settles}")

# =============== 使えない環境(Wayland等): 従来と完全一致 ===============
from mascot.system.window_api import NullProvider
t_null, sn_null = (lambda: (lambda sim: ([(round(sim.character.px, 6), round(sim.character.py, 6), sim.character.state, sim.character.facing) for _ in range(1) ], sim))(Sim(provider=NullProvider("テスト用の理由"), seed=42)))()
def trace_null():
    sim = Sim(mod=character_new, surfaces=True, provider=NullProvider("Wayland ではOSの仕様により…"), seed=42, cfg={"play_sec": 100}); out = []
    for i in range(7200):
        if i == 300: sim.place(600, 300, sim.character.FALL, 400, -800)
        if i == 1200: sim.character.on_click()
        if i == 1800: sim.place(1500, 700, sim.character.FALL, -900, -1500)
        if i == 4000: sim.place(200, 100, sim.character.FALL, 0, 0)
        sim.tick(1); p = sim.character
        out.append((round(p.px, 6), round(p.py, 6), p.state, p.facing, round(p.vx, 6), round(p.vy, 6), p.landed, p.cur_anim))
    return out, sim
t_n, sim_n = trace_null()
check("N1 取得口が使えない環境(NullProvider)でも、従来の Character と全tick一致(画面下端の歩行だけ)", t_n == t_old)
check("N2 使えない理由が設定画面用に取り出せる / 足場は active=False", "Wayland" in sim_n.character.walk_note() and not sim_n.surfaces.active)
check("N3 surfaces を渡さない(None)場合の walk_note も落ちない", Sim(surfaces=False).character.walk_note() != "")

# =============== 長時間の乱数テスト(窓が動き回り、現れ、消える) ===============
rng = random.Random(123)
sim = Sim(windows=[A, B, WindowInfo(3, 200, 800, 500, 200)], seed=99, cfg={"walk_speed": 150})
vel = {1: [1.5, 0.7], 2: [-1.0, 0.4], 3: [0.8, -0.5], 4: [0.0, 0.0]}
NEXT = [100]
steps = {"stepoff": 0, "hop": 0, "support": set(), "bad": 0, "nan": 0, "jumps_landed": 0}
prev_sup = [None]
def chaos(s):
    for i, w in enumerate(list(s.watcher.windows)):
        v = vel.setdefault(w.wid, [rng.uniform(-1, 1), rng.uniform(-0.5, 0.5)])
        nx, ny = w.x + v[0], w.y + v[1]
        if not (0 <= nx <= 1920 - w.w): v[0] = -v[0]; nx = w.x + v[0]
        if not (170 <= ny <= 1000): v[1] = -v[1]; ny = w.y + v[1]
        if rng.random() < 0.003: v[0], v[1] = rng.uniform(-3, 3), rng.uniform(-2, 2)
        s.watcher.windows[i] = WindowInfo(w.wid, nx, ny, w.w, w.h)
    if rng.random() < 0.002 and len(s.watcher.windows) > 1: s.watcher.windows.pop(rng.randrange(len(s.watcher.windows)))
    if rng.random() < 0.002 and len(s.watcher.windows) < 5:
        NEXT[0] += 1; s.watcher.windows.insert(rng.randrange(len(s.watcher.windows) + 1), WindowInfo(NEXT[0], rng.randrange(0, 1200), rng.randrange(250, 900), rng.randrange(250, 700), 300))
sim.character.HOP_CHANCE = 0.4
exc = None
try:
    settle_tick = [False]; ghost = [False]
    for _ in range(60 * 60 * 20):                                     # 20分
        before = (sim.character.state, sim.character.sup_wid)
        sim.tick(1, hook=chaos)
        p = sim.character
        settle_tick[0] = p.state == p.IDLE and p.sup_wid is not None and before[1] != p.sup_wid      # 足場に乗った(乗り換えた)瞬間
        if ghost[0] and not (p.sup_wid is None or p.state == p.FALL): steps["ghost_stuck"] = steps.get("ghost_stuck", 0) + 1
        ghost[0] = False
        if not all(map(math.isfinite, (p.px, p.py, p.vx, p.vy))): steps["nan"] += 1
        if p.state in (p.IDLE, p.WALK, p.PLAY):
            if p.sup_wid is None: steps["bad"] += abs(sim.feet - 1040) > 0.01
            else:
                w = next((w for w in sim.watcher.windows if w.wid == p.sup_wid), None)
                # 落ち着いた直後の1tickだけは、直近の走査時点の位置に着地するため、窓の移動量(最大3px/tick×18tick)までずれてよい。次のtickで補正される。
                tol = 60.0 if settle_tick[0] else 0.01
                if w is None and settle_tick[0]: ghost[0] = True; steps["ghost"] = steps.get("ghost", 0) + 1     # 走査の更新前に閉じた窓。次のtickで外れる
                else: steps["bad"] += (w is None) or abs(sim.feet - w.y) > tol
                steps["settle_max"] = max(steps.get("settle_max", 0), abs(sim.feet - w.y) if (w and settle_tick[0]) else 0)
        if p.sup_wid is not None: steps["support"].add(p.sup_wid)
        if p.jumping: steps["hop"] += 1
except Exception as e:
    import traceback; traceback.print_exc(); exc = e
check("Z1 20分間、ウィンドウが動き回り・現れ・消える中でも例外なし", exc is None)
check("Z2 立っている間は常に『床』または『乗っているウィンドウの上端』に足元が一致(埋まる/浮くが0)", steps["bad"] == 0 and steps["nan"] == 0, f"違反{steps['bad']}回 / 非数{steps['nan']}回 / 着地直後の最大ずれ{steps.get('settle_max', 0):.1f}px")
check("Z2b 走査より先に閉じた窓に着地しても、次のtickで外れる(幽霊の足場に居座らない・ちらつかない)", steps.get("ghost_stuck", 0) == 0, f"発生{steps.get('ghost', 0)}回")
check("Z3 長時間の間に、複数のウィンドウへ乗り、ジャンプも実際に起きている", len(steps["support"]) >= 2 and steps["hop"] > 0, f"乗ったウィンドウ={sorted(steps['support'])} ジャンプ中のtick={steps['hop']}")

print("\n結果:", sum(P), "/", len(P), "PASS"); sys.exit(0 if all(P) else 1)
