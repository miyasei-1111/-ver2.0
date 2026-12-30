"""返答アニメが終わるまで表示を延ばす処理と、カスタム5つの登録のテスト。Qt 不要。実行: python tests/test_conversation_anim_end.py"""
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import logging; logging.getLogger("mascot").addHandler(logging.NullHandler()); logging.getLogger("mascot").propagate = False
from mascot.config import BASE_STATES, STATES, TALK_STATES
from mascot.conversation.controller import ConversationController as CC, TalkPorts
from mascot.conversation.editing import ANIMATION_LABELS, animation_choices
from mascot.conversation.model import ConversationData, Entry, Reply
from mascot.conversation.store import ConversationStore

P = []
def check(name, cond, extra=""):
    P.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra else ""))

class Clock:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t

class Rec:
    def __init__(self, with_end=True): self.log = []; self.anim_end = None; self.boom = False; self.with_end = with_end
    def _end(self):
        self.log.append(("animend",))
        if self.boom: raise RuntimeError("animation_end の失敗(テスト)")
        return self.anim_end
    def ports(self):
        L = self.log
        return TalkPorts(show_text=lambda t: L.append(("text", t)), hide_text=lambda: L.append(("hide",)),
                         start_animation=lambda a, u: L.append(("anim", a, u)), extend_animation=lambda u: L.append(("extend", u)),
                         end_animation=lambda: L.append(("end",)), known_animations=lambda: list(STATES),
                         animation_end=self._end if self.with_end else None)
    def count(self, n): return sum(1 for x in self.log if x[0] == n)

def setup(reply, with_end=True):
    rec = Rec(with_end); clk = Clock(); base = Path(tempfile.mkdtemp())
    st = ConversationStore(base / "c.json"); st.data = ConversationData(entries=[Entry("a", "p", reply)])
    return CC(st, rec.ports(), clock=clk, base_dir=base), rec, clk

TALK = Reply(text="あ", animation="custom1")          # テキスト表示は最短の 2 秒

# ---- カスタムの登録 ----
check("R1 会話用カスタムは5つ(custom1〜5)で、STATES の末尾に登録されている", TALK_STATES == [f"custom{i}" for i in range(1, 6)] and STATES == BASE_STATES + TALK_STATES)
check("R2 基本の状態は8つ(遊ぶ=play。睡眠 sleep と起き上がり getup は廃止)", BASE_STATES == ["idle", "walk", "play", "grabbed", "react", "land", "start", "exit"] and "sleep" not in STATES and "getup" not in STATES)
check("R3 日本語ラベル「カスタム1〜5」がある", [ANIMATION_LABELS[s] for s in TALK_STATES] == [f"カスタム{i}" for i in range(1, 6)])
check("R4 選択肢にカスタムが出る(素材なしは代用の注記つき)", dict(animation_choices({s: True for s in STATES}))["custom3"].startswith("カスタム3") and "待機で代用" in dict(animation_choices({s: True for s in STATES}))["custom3"])

# ---- アニメが表示時間より長いとき: 終わるまで延ばす ----
ctl, rec, clk = setup(TALK); ctl.say("a"); t0 = clk.t
rec.anim_end = t0 + 5.0
clk.t = t0 + 2.0; ctl.update()
ext = [x for x in rec.log if x[0] == "extend"]
check("N1 表示時間が尽きてもアニメが続いているなら、終了を延ばして続ける", ctl.active and len(ext) == 1 and abs(ext[0][1] - (t0 + 5.0 + CC.ANIM_END_MARGIN_SEC)) < 1e-9, str(ext))
clk.t = t0 + 4.0; ctl.update()
check("N2 延ばした時刻までは、確認し直さず続く", ctl.active and rec.count("animend") == 1)
clk.t = t0 + 5.0 + CC.ANIM_END_MARGIN_SEC + 0.01; ctl.update()
check("N3 アニメが終わった後に、吹き出しの消去・アニメ終了が1回ずつ呼ばれて終わる", not ctl.active and rec.count("hide") == 1 and rec.count("end") == 1)

# ---- 延ばさない場合 ----
ctl, rec, clk = setup(TALK); ctl.say("a"); rec.anim_end = None
clk.t += 2.0; ctl.update()
check("N4 終了時刻が分からない(None: ループ・素材なし等)ときは、従来どおり表示時間で終わる", not ctl.active and rec.count("extend") == 0)
ctl, rec, clk = setup(TALK); ctl.say("a"); rec.anim_end = clk.t + 1.0
clk.t += 2.0; ctl.update()
check("N5 アニメが表示時間内に終わっていれば、延ばさない", not ctl.active and rec.count("extend") == 0)
ctl, rec, clk = setup(TALK); ctl.say("a"); rec.boom = True
clk.t += 2.0
try: ctl.update(); ok = True
except Exception: ok = False
check("N6 終了時刻の確認が失敗しても例外を出さず、そこで終える", ok and not ctl.active)
ctl, rec, clk = setup(TALK, with_end=False); ctl.say("a")
clk.t += 2.0; ctl.update()
check("N7 ポートが無い(None)ときも従来どおり", not ctl.active)
ctl, rec, clk = setup(Reply(text="あ")); ctl.say("a"); rec.anim_end = clk.t + 9
clk.t += 2.0; ctl.update()
check("N8 返答にアニメが無ければ、確認も延長もしない", not ctl.active and rec.count("animend") == 0)

# ---- 上限(止まらないアニメへの保険)----
ctl, rec, clk = setup(TALK); ctl.say("a"); t0 = clk.t
steps = 0
while ctl.active and steps < 400:
    rec.anim_end = clk.t + 100.0                       # いつまでも終わらないアニメ
    clk.t += 0.5; ctl.update(); steps += 1
limit = max(CC.MIN_TALK_SEC, CC.MAX_TALK_SEC) + CC.VOICE_EXTRA_SEC
check("N9 終わらないアニメでも、上限(hard_deadline)で必ず終わる", not ctl.active and (clk.t - t0) <= limit + 0.6, f"{clk.t - t0:.1f}s <= {limit}s")

# ---- 別のセリフに置き換えたとき ----
ctl, rec, clk = setup(TALK); ctl.say("a"); rec.anim_end = clk.t + 6.0
clk.t += 2.0; ctl.update(); ctl.say("a"); rec.anim_end = None
clk.t += 2.0; ctl.update()
check("N10 置き換えた新しい返答は、自分の表示時間で終わる(前の延長を引き継がない)", not ctl.active)

print("\n結果:", sum(P), "/", len(P), "PASS"); sys.exit(0 if all(P) else 1)
