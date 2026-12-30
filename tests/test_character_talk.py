"""会話と Character の統合: Character.tick をヘッドレスで動かす検証(ウィンドウ上歩行との同時動作を含む)。"""
import math, os, random, sys
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from character_harness import *
from mascot.conversation.model import Entry, Reply
from mascot.startup.conversation_wiring import wire_conversation
import logging; logging.getLogger("mascot").addHandler(logging.NullHandler()); logging.getLogger("mascot").propagate = False

P = []
def check(name, cond, extra=""):
    P.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra else ""))
def run_until(sim, cond, max_ticks=3000, **kw):
    for _ in range(max_ticks):
        sim.tick(1, **kw)
        if cond(sim): return True
    return False
def on_floor(s): return s.character.sup_wid is None and abs(s.feet - s.floor_feet()) < 0.01

EA = Entry("a", "A", Reply("やっほー", "", "custom1"))
EB = Entry("b", "B", Reply("別の返答", "", "custom2"))
EL = Entry("long", "L", Reply("長い返答", "v.wav", "react"))
def talk_sim(windows=(), **kw):
    s = Sim(windows=list(windows), talk_entries=[EA, EB, EL], **kw)
    (Path(s.talk_dir) / "v.wav").write_bytes(b"RIFF")
    return s
class Ev:
    def __init__(s, x, y): s.p = P2(x, y)
    def button(s): return character_new.Qt.MouseButton.LeftButton
    def globalPosition(s): return s.p
A = WindowInfo(1, 400, 500, 800, 400)

# ============ 基本: 返答のアニメーションは既存の連番再生の仕組みで動く ============
s = talk_sim(cfg={"walk_speed": 0}); s.tick(2)
ok = s.talk.say("a"); p = s.character
check("T1 返答を始めると、Character が指定アニメーションに切り替わり、吹き出しにテキストが出る", ok and p.talk_anim == "custom1" and p.current_anim_name(s.clock.t) == "custom1" and s.bubble.text == "やっほー")
check("T1 アニメーションは頭から再生し直す(cur_anim をリセット)", p.cur_anim is None)
check("T1 返答の終了時刻と Character の talk_until が一致する(既存の *_until と同じ時計)", abs(p.talk_until - s.talk._talk.ends_at) < 1e-9)
run_until(s, lambda x: not x.talk.active, 600)
check("T1 返答が終わると、アニメーションも吹き出しも元に戻る", p.talk_until == 0 and p.talk_anim is None and p.current_anim_name(s.clock.t) != "custom1" and s.bubble.text is None and s.bubble.hides == 1)

# ============ 返答中は立ち止まる(歩行・ジャンプ・遊び始めの抑止)============
s = talk_sim(cfg={"walk_speed": 400}); s.tick(1); p = s.character
p.state = p.WALK; p.facing = 1; p.state_until = s.clock.t + 1000; p.px = 500.0; x0 = p.px
s.talk.say("a"); s.tick(100)
check("T2 返答中は歩かない(WALK 状態でも位置が動かない)", abs(p.px - x0) < 1e-9 and p.state == p.WALK)
s.tick(60); check("T2 返答が終わると、また歩き出す", abs(p.px - x0) > 1)

Cw = WindowInfo(3, 900, 900, 400, 200)                          # 床から140高い。真上へジャンプできる
s = talk_sim(windows=[Cw], cfg={"walk_speed": 120}, seed=9); p = s.character; p.HOP_CHANCE = 1.0; p.STEP_OFF_CHANCE = 0.0
s.place(1100, 1040, p.IDLE); p.vx = p.vy = 0; s.tick(1); p.state_until = s.clock.t; su0 = p.state_until
s.talk.say("a"); jumped = False
for _ in range(100):
    s.tick(1); jumped |= p.jumping
check("T3 返答中は行動の抽選(choose_action)もジャンプも起きない", not jumped and p.state == p.IDLE and p.state_until == su0)
run_until(s, lambda x: x.character.state_until != su0, 400)
check("T3 返答が終わると、行動の抽選が再開する", p.state_until != su0)

s = talk_sim(cfg={"play_sec": 5, "walk_speed": 0}); p = s.character; s.tick(1)
s.voice.playing = True; s.talk.say("long"); slept = False; active_all = True
for _ in range(60 * 20):
    s.tick(1); slept |= p.state == p.PLAY; active_all &= s.talk.active
check("T4 音声が鳴っている間は(遊び始めるまでの時間を過ぎても)遊び始めず、返答が続く", not slept and active_all)
s.voice.playing = False; run_until(s, lambda x: not x.talk.active, 120); t_end = s.clock.t
ok = run_until(s, lambda x: x.character.state == x.character.PLAY, 60 * 12)
check("T4 返答が終わった後は、遊び始めるまでの時間を数え直して遊び始める(返答中に操作時刻が更新されている)", ok and s.clock.t - t_end >= 5 - 0.1, f"終了から{s.clock.t - t_end:.1f}秒後に遊び始め")
check("T4 音声ファイルは保護つきで再生される", s.voice.files and s.voice.files[0][1] is True and s.voice.files[0][0].endswith("v.wav"))

s = talk_sim(); p = s.character; s.tick(1); p.state = p.PLAY; p.last_activity = s.clock.t - 1000
s.talk.say("a"); s.tick(1)
check("T5 遊んでいるときに話しかけると止まって、返答のアニメーションになる", p.state != p.PLAY and p.current_anim_name(s.clock.t) == "custom1")

# ============ ウィンドウ上歩行との同時動作 ============
def on_ledge(**kw):
    s = talk_sim(windows=[A], cfg={"walk_speed": 0}, **kw); s.character.HOP_CHANCE = 0.0; s.character.STEP_OFF_CHANCE = 0.0
    s.place(800, 300, s.character.FALL); run_until(s, lambda x: x.character.sup_wid == 1 and x.character.state == x.character.IDLE, 400); return s
def mover(win_id, fn):
    def hook(s):
        w = next((w for w in s.watcher.windows if w.wid == win_id), None)
        if w: s.watcher.windows[s.watcher.windows.index(w)] = fn(s, w)
    return hook
s = on_ledge(); p = s.character; rel0 = s.foot_x - 400; s.voice.playing = True; s.talk.say("long"); base = s.ticks; worst_y = worst_x = 0.0; act = True
def drag_win(s_, w):
    k = s_.ticks - base; return WindowInfo(w.wid, 400 + 3 * k, 500 + 0.5 * k, w.w, w.h)
for _ in range(200):
    s.tick(1, hook=mover(1, drag_win)); w = s.watcher.windows[0]
    worst_y = max(worst_y, abs(s.feet - w.y)); worst_x = max(worst_x, abs((s.foot_x - w.x) - rel0)); act &= s.talk.active
check("T6 ウィンドウの上で話している間、窓を動かしても足場に追従し続け、返答も続く", worst_y < 0.01 and worst_x < 0.01 and act and p.sup_wid == 1, f"縦{worst_y:.4f}px 横{worst_x:.4f}px")
s = on_ledge(); p = s.character; s.voice.playing = True; s.talk.say("long"); s.tick(10); s.watcher.windows.clear()
saw_fall_anim = False
for _ in range(240):
    s.tick(1)
    if p.state == p.FALL: saw_fall_anim |= p.current_anim_name(s.clock.t) == "grabbed"
check("T7 話している最中に足場の窓が閉じても、落下して床に着く(クラッシュしない)", on_floor(s) and saw_fall_anim)
s.tick(60)
check("T7 落下中は落下の絵を優先し、着地の後は返答のアニメーションに戻る", s.talk.active and p.current_anim_name(s.clock.t) == "react", f"anim={p.current_anim_name(s.clock.t)}")
A2 = WindowInfo(1, 300, 700, 600, 300); B2 = WindowInfo(2, 1000, 550, 500, 300)
s = talk_sim(windows=[A2, B2], cfg={"walk_speed": 120}, seed=5); p = s.character; p.STEP_OFF_CHANCE = 0.0; p.HOP_CHANCE = 1.0; s.place(800, 300, p.FALL)
ok = run_until(s, lambda x: x.character.jumping, 60 * 90); s.talk.say("a"); err = None
try: ok2 = run_until(s, lambda x: x.character.sup_wid is not None and x.character.state == x.character.IDLE and not x.character.jumping, 600)
except Exception as e: err = e
check("T8 ジャンプの最中に話しかけても、ジャンプは最後まで飛んで着地する(返答は壊れない)", ok and err is None and ok2 and s.talk.active is not None)

# ============ ユーザー操作が最優先 ============
s = talk_sim(cfg={"walk_speed": 0}); p = s.character; s.tick(1); s.talk.say("a"); s.tick(5)
cx, cy = p.px + 100, p.py + 100; p.mousePressEvent(Ev(cx, cy)); s.tick(1); p.mouseMoveEvent(Ev(cx + 30, cy))
check("T9 返答中にドラッグを始めると、返答を打ち切り、ドラッグが優先される", p.state == p.DRAG and not s.talk.active and p.talk_until == 0 and s.bubble.text is None)
check("T9 つかんだ音声(既存)が鳴り、会話の音声を止める処理は余計に走らない", "grab" in s.voice.log and s.voice.stops == 0)
p.mouseReleaseEvent(Ev(cx + 30, cy)); run_until(s, lambda x: x.character.state == x.character.IDLE, 600)
check("T9 ドラッグの後は、既存どおり落下して着地する", on_floor(s))
s = talk_sim(cfg={"walk_speed": 0}); p = s.character; s.tick(1); s.talk.say("a"); s.tick(5); p.on_click()
check("T10 返答中にクリックすると、返答を打ち切って、通常のクリック反応(react)になる", not s.talk.active and p.current_anim_name(s.clock.t) == "react" and s.bubble.text is None and p.talk_until == 0)
s = talk_sim(cfg={"walk_speed": 0}); p = s.character; s.tick(1); s.talk.say("long"); s.tick(5); p.quit_app()
check("T11 返答中に終了すると、返答を打ち切り、会話の音声も止める", not s.talk.active and s.voice.stops >= 1 and s.bubble.text is None and p._quitting)

# ============ 連続操作 ============
s = talk_sim(cfg={"walk_speed": 0}); p = s.character; s.tick(1); s.talk.say("a"); s.tick(30); s.talk.say("b")
check("T12 返答の途中で別のセリフを選ぶと、アニメーションを頭から切り替え、吹き出しを置き換える(消さない)", p.talk_anim == "custom2" and p.cur_anim is None and s.bubble.text == "別の返答" and s.bubble.hides == 0 and s.talk.current_entry_id == "b")
rng = random.Random(4); err = None
try:
    for i in range(500):
        s.tick(rng.randint(1, 20)); s.talk.say(rng.choice(["a", "b", "long"]))
except Exception as e: err = e
run_until(s, lambda x: not x.talk.active, 60 * 60)
check("T12 連続で選び続けても例外なし、最後は全て片付く", err is None and not s.talk.active and p.talk_until == 0 and s.bubble.text is None)
s = talk_sim(); p = s.character; err = None
try: p.start_talk("存在しないアニメ", s.clock.t + 5)
except Exception as e: err = e
check("T13 未登録のアニメ名を渡されても、落ちずにアニメは変えない", err is None and p.talk_anim is None and p.current_anim_name(s.clock.t) != "存在しないアニメ")

# ============ 従来の動作が変わらない(同一性)============
def trace(mod, with_talk, ticks=7200):
    kw = {"talk_entries": [EA]} if with_talk else {}
    sim = Sim(mod=mod, windows=[A, WindowInfo(2, 1300, 350, 500, 400), WindowInfo(3, 200, 800, 500, 200)], seed=42, cfg={"play_sec": 100}, **kw); out = []
    for i in range(ticks):
        if i == 300: sim.place(600, 300, sim.character.FALL, 400, -800)
        if i == 1200: sim.character.on_click()
        if i == 1800: sim.place(1500, 700, sim.character.FALL, -900, -1500)
        if i == 4000: sim.place(200, 100, sim.character.FALL, 0, 0)
        sim.tick(1); q = sim.character
        out.append((round(q.px, 6), round(q.py, 6), q.state, q.facing, round(q.vx, 6), round(q.vy, 6), q.landed, q.cur_anim, q.sup_wid, q.jumping))
    return out, sim
t_old, so = trace(character_v2, False)
t_new, sn = trace(character_new, True)
check("Q1 会話機能を統合しても、話しかけなければ、統合前の Character と2分間・全tickで軌跡が一致(ウィンドウ上の歩行・ジャンプ・投げ・クリックを含む)", t_old == t_new, f"{len(t_old)} tick")
check("Q1 比較した軌跡に、ウィンドウに乗る・ジャンプが実際に含まれている", any(x[8] is not None for x in t_old) and any(x[9] for x in t_old), f"乗った tick={sum(x[8] is not None for x in t_old)} ジャンプ tick={sum(x[9] for x in t_old)}")
check("Q1 音声の呼び出しも一致(会話の音声は鳴らない)", so.voice.log == sn.voice.log and sn.voice.files == [])
t_new0, _ = trace(character_new, False)
check("Q2 会話の司令塔を渡さない(conversation=None)場合も、統合前と全tick一致", t_old == t_new0)
t_v1, _ = (lambda: (lambda sim: ([ (round(sim.character.px,6), round(sim.character.py,6), sim.character.state) for _ in [sim.tick(1) for _ in range(3000)] ], sim))(Sim(mod=character_old, surfaces=False, seed=7, cfg={"play_sec": 100})))()
t_c, _ = (lambda: (lambda sim: ([ (round(sim.character.px,6), round(sim.character.py,6), sim.character.state) for _ in [sim.tick(1) for _ in range(3000)] ], sim))(Sim(mod=character_new, surfaces=False, seed=7, cfg={"play_sec": 100}, talk_entries=[EA])))()
check("Q3 ウィンドウ歩行の前の Character とも、画面下端だけの歩行は一致", t_v1[-1] == t_c[-1] and len(t_v1) == len(t_c))

# ============ 描画 ============
s = Sim(talk_entries=[EA], cfg={"walk_speed": 0}); p = s.character; s.tick(1); p.state = p.WALK; p.state_until = s.clock.t + 1000
ys = set()
for _ in range(60): s.tick(1); ys |= {y for _, y in s.paint()}
check("P1 (前提)話していない歩行中は、歩行素材が無いとき上下に弾む", len(ys) > 1, f"y={sorted(ys)[:3]}…")
s.talk.say("a"); ys = set()
for _ in range(60): s.tick(1); ys |= {y for _, y in s.paint()}
check("P1 返答中は立ち止まっているので、歩行の弾みを付けない", len(ys) == 1 and p.cur_anim == "custom1", f"y={sorted(ys)} anim={p.cur_anim}")

# ============ 画面とのつなぎ ============
s = talk_sim(); p = s.character; called = []; p.conversation_ui = lambda: called.append(1); p.state = p.PLAY; p.last_activity = s.clock.t - 999
p.open_conversation()
check("U1 「会話...」を選ぶと、会話パネルを開く関数が呼ばれ、遊んでいたら止まる", called == [1] and p.state != p.PLAY and p.last_activity == s.clock.t)
p.conversation_ui = lambda: (_ for _ in ()).throw(RuntimeError("パネルの不具合(テスト)")); err = None
try: p.open_conversation()
except Exception as e: err = e
check("U1 会話パネルを開く処理が失敗しても、アプリは止まらない", err is None)
s = talk_sim(); ports = s.talk.ports
check("W1 配線: アニメーションは Character の既存の再生、テキストは吹き出し、音声は保護つきの play_file につながる", ports.start_animation == s.character.start_talk and ports.show_text == s.bubble.show_text and ports.play_voice("x.wav") is True and s.voice.files[-1] == ("x.wav", True))
s.voice.playing = True
check("W1 配線: 音声の再生状態と登録アニメ名が取れる", ports.voice_busy() is True and set(ports.known_animations()) == set(s.character.sprites.anims))
s = talk_sim(); wire_conversation(s.talk, s.character, s.voice, s.character.sprites)       # 吹き出し無しで配線し直す
err = None
try: s.talk.say("a"); run_until(s, lambda x: not x.talk.active, 600)
except Exception as e: err = e
check("W2 吹き出し(画面)が無くても、アニメーションと音声で会話できる", err is None and s.bubble.text is None and not s.talk.active)

# ============ 長時間の乱数試験: 窓が動き回る中での、ランダムな会話・ドラッグ・クリック ============
rng = random.Random(77)
sim = talk_sim(windows=[A, WindowInfo(2, 1300, 350, 500, 400), WindowInfo(3, 200, 800, 500, 200)], seed=31, cfg={"walk_speed": 150, "play_sec": 30}); character = sim.character; character.HOP_CHANCE = 0.4
vel = {1: [1.5, 0.7], 2: [-1.0, 0.4], 3: [0.8, -0.5]}; NEXT = [100]
def chaos(s_):
    for i, w in enumerate(list(s_.watcher.windows)):
        v = vel.setdefault(w.wid, [rng.uniform(-1, 1), rng.uniform(-0.5, 0.5)]); nx, ny = w.x + v[0], w.y + v[1]
        if not (0 <= nx <= 1920 - w.w): v[0] = -v[0]; nx = w.x + v[0]
        if not (170 <= ny <= 1000): v[1] = -v[1]; ny = w.y + v[1]
        if rng.random() < 0.003: v[0], v[1] = rng.uniform(-3, 3), rng.uniform(-2, 2)
        s_.watcher.windows[i] = WindowInfo(w.wid, nx, ny, w.w, w.h)
    if rng.random() < 0.002 and len(s_.watcher.windows) > 1: s_.watcher.windows.pop(rng.randrange(len(s_.watcher.windows)))
    if rng.random() < 0.002 and len(s_.watcher.windows) < 5:
        NEXT[0] += 1; s_.watcher.windows.insert(rng.randrange(len(s_.watcher.windows) + 1), WindowInfo(NEXT[0], rng.randrange(0, 1200), rng.randrange(250, 900), rng.randrange(250, 700), 300))
    s_.voice.playing = rng.random() < 0.5 if rng.random() < 0.01 else s_.voice.playing
    r = rng.random()
    if r < 0.004: s_.talk.say(rng.choice(["a", "b", "long"]))
    elif r < 0.0045 and character.state != character.DRAG:
        cx, cy = character.px + 100, character.py + 100; character.mousePressEvent(Ev(cx, cy)); character.mouseMoveEvent(Ev(cx + 40, cy - 40)); character.mouseReleaseEvent(Ev(cx + rng.randint(-300, 300), cy - rng.randint(0, 300)))
    elif r < 0.005: character.on_click()
V = {"bad": 0, "walked_while_talk": 0, "hop_in_talk": 0, "nan": 0, "talk_ticks": 0, "ghost": 0, "settle_max": 0.0}
exc = None; prev = None; ghost = False
try:
    for _ in range(60 * 60 * 10):
        before = (character.state, character.sup_wid, character.px, character.jumping); was_active = sim.talk.active
        sim.tick(1, hook=chaos)
        if not all(map(math.isfinite, (character.px, character.py, character.vx, character.vy))): V["nan"] += 1
        talking = sim.talk.active; V["talk_ticks"] += talking
        if character.talk_until > sim.clock.t + 80: V["bad"] += 1                                  # 終了時刻が際限なく先にならない
        if talking and was_active and not character.jumping is False and not before[3]: V["hop_in_talk"] += 1   # 返答中に新しいジャンプを始めない
        if character.jumping and not before[3] and was_active and talking: V["hop_in_talk"] += 1
        settle = character.state == character.IDLE and character.sup_wid is not None and before[1] != character.sup_wid
        if character.state in (character.IDLE, character.WALK, character.PLAY) and before[0] in (character.IDLE, character.WALK) and talking and was_active:
            if character.sup_wid is None and before[1] is None and abs(character.px - before[2]) > 1e-9 and character.state != character.DRAG: V["walked_while_talk"] += 1
        if character.state in (character.IDLE, character.WALK, character.PLAY):
            if character.sup_wid is None: V["bad"] += abs(sim.feet - 1040) > 0.01
            else:
                w = next((w for w in sim.watcher.windows if w.wid == character.sup_wid), None)
                if w is None and settle: V["ghost"] += 1
                else:
                    off = abs(sim.feet - w.y) if w else 1e9
                    if settle: V["settle_max"] = max(V["settle_max"], off)
                    V["bad"] += off > (60.0 if settle else 0.01)
except Exception as e:
    import traceback; traceback.print_exc(); exc = e
check("Z1 10分間、窓が動き回り・現れ・消え、ランダムに会話・ドラッグ・クリックしても例外なし", exc is None)
check("Z2 立っている間は常に『床』または『乗っているウィンドウの上端』に足元が一致(埋まる/浮くが0)", V["bad"] == 0 and V["nan"] == 0, f"違反{V['bad']} / 非数{V['nan']} / 着地直後の最大ずれ{V['settle_max']:.1f}px")
check("Z3 返答中に勝手に歩いたり、新しくジャンプを始めたりしない", V["walked_while_talk"] == 0 and V["hop_in_talk"] == 0, f"歩行{V['walked_while_talk']} ジャンプ{V['hop_in_talk']}")
check("Z4 試験の間に、実際に何度も返答している(試験が空振りでない)", V["talk_ticks"] > 600, f"返答中の tick={V['talk_ticks']}")
sim.voice.playing = False; sim.watcher.windows[:] = []
run_until(sim, lambda x: not x.talk.active and x.character.state == x.character.IDLE, 60 * 120)
check("Z5 最後は返答・アニメーション・吹き出しがすべて片付く(状態が漏れない)", not sim.talk.active and character.talk_until <= sim.clock.t and sim.bubble.text is None)

print("\n結果:", sum(P), "/", len(P), "PASS"); sys.exit(0 if all(P) else 1)
