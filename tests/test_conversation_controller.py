"""会話の司令塔(ConversationController)のテスト。Qt も PySide6 も不要。偽の時計と記録用のポートで動かす。"""
import logging, os, sys, tempfile
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mascot.config import STATES
from mascot.conversation.controller import ConversationController as CC, TalkPorts
from mascot.conversation.model import ConversationData, Entry, Reply
from mascot.conversation.store import ConversationStore

P = []
def check(name, cond, extra=""):
    P.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra else ""))

class Logs(logging.Handler):
    def __init__(self): super().__init__(); self.records = []
    def emit(self, r): self.records.append(r)
    def count(self, word, level=logging.WARNING): return sum(1 for r in self.records if r.levelno >= level and word in r.getMessage())
LOGS = Logs(); lg = logging.getLogger("mascot"); lg.addHandler(LOGS); lg.setLevel(logging.DEBUG); lg.propagate = False

class Clock:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t

class Rec:
    """ポートの呼び出しを記録する。raise_in に名前を入れると、そのポートは例外を出す。"""
    def __init__(self): self.log = []; self.raise_in = set(); self.play_ok = True; self.voice_playing = False; self.known = set(STATES); self.cb = {}
    def _f(self, name, ret=None):
        def f(*a):
            self.log.append((name,) + a)
            if name in self.cb: self.cb[name]()
            if name in self.raise_in: raise RuntimeError(f"{name} の失敗(テスト)")
            return ret(self) if callable(ret) else ret
        return f
    def ports(self):
        return TalkPorts(show_text=self._f("text"), hide_text=self._f("hide"), start_animation=self._f("anim"), extend_animation=self._f("extend"),
                         end_animation=self._f("end"), play_voice=self._f("voice", lambda s: s.play_ok), stop_voice=self._f("stop"),
                         voice_busy=self._f("busy", lambda s: s.voice_playing), known_animations=self._f("known", lambda s: s.known))
    def names(self): return [x[0] for x in self.log if x[0] not in ("known", "busy")]
    def count(self, n): return sum(1 for x in self.log if x[0] == n)
    def clear(self): self.log.clear()

def setup(entries, base=None, rec=None):
    base = base or Path(tempfile.mkdtemp()); rec = rec or Rec(); clock = Clock()
    st = ConversationStore(base / "c.json"); st.data = ConversationData(entries=entries)
    return CC(st, rec.ports(), clock=clock, base_dir=base), rec, clock, st, base
E = lambda i, prompt, text="", voice="", anim="": Entry(i, prompt, Reply(text, voice, anim))
def wav(base, name="v.wav"): (base / name).write_bytes(b"RIFF"); return name

# ---- 基本: 返答のテキスト・音声・アニメが連動する ----
base = Path(tempfile.mkdtemp()); v = wav(base)
ctl, rec, clk, st, _ = setup([E("a", "こんにちは", "やっほー!今日も元気?", v, "react"), E("b", "別のセリフ", "別の返答", "", "idle")], base)
check("C1 セリフを選ぶと、テキスト → アニメーション → 音声 の順に連動して始まる", ctl.say("a") and rec.names() == ["text", "anim", "voice"], str(rec.names()))
ev = {x[0]: x[1:] for x in rec.log}
check("C1 それぞれ、設定された内容が渡る(音声は実在するフルパス)", ev["text"] == ("やっほー!今日も元気?",) and ev["anim"][0] == "react" and ev["voice"] == (str(base / v),))
check("C1 返答の表示中は active", ctl.active and ctl.current_entry_id == "a")
for n in (1, 10, 100, 1000):
    c2, r2, k2, *_ = setup([E("a", "x", "あ" * n, "", "react")]); c2.say("a")
    want = min(CC.MAX_TALK_SEC, max(CC.MIN_TALK_SEC, CC.BASE_SEC + CC.SEC_PER_CHAR * n))
    check(f"C2 表示時間は文字数に応じ、下限・上限に収まる({n}文字)", abs((next(x for x in r2.log if x[0] == "anim")[2] - k2.t) - want) < 1e-9, f"{next(x for x in r2.log if x[0] == 'anim')[2] - k2.t:.2f}s")

# ---- 音声の失敗は、会話全体を止めない ----
ctl, rec, clk, st, base = setup([E("a", "p", "返答", "なし.wav", "react")])
check("C3 音声ファイルが無くても、テキストとアニメーションは動く(音声は呼ばない)", ctl.say("a") and rec.names() == ["text", "anim"])
check("C3 原因(ファイル名)がログに残る", LOGS.count("音声ファイルが見つかりません") == 1)
clk.t += 5; ctl.update(); ctl.say("a"); clk.t += 5; ctl.update(); ctl.say("a")
check("C3 同じ不備のログは繰り返さない", LOGS.count("音声ファイルが見つかりません") == 1)
base = Path(tempfile.mkdtemp()); v = wav(base)
ctl, rec, clk, st, _ = setup([E("a", "p", "返答", v, "react")], base); rec.play_ok = False
check("C4 音声を再生できなくても(False)、会話は続く", ctl.say("a") and rec.names() == ["text", "anim", "voice"] and ctl.active)
clk.t += 3; ctl.update()
check("C4 再生できなかった場合、終了は表示時間で決まる(音声待ちで居座らない)", not ctl.active)
base = Path(tempfile.mkdtemp()); v = wav(base); (base / "dir.wav").mkdir()
ctl, rec, clk, st, _ = setup([E("a", "p", "返答", "dir.wav", "react")], base)
check("C4 音声パスがフォルダでも落ちない(ファイルではないので見つからない扱い)", ctl.say("a") and "voice" not in rec.names())
for bad in ("text", "anim", "voice"):
    base = Path(tempfile.mkdtemp()); v = wav(base); ctl, rec, clk, st, _ = setup([E("a", "p", "返答", v, "react")], base); rec.raise_in = {bad}
    try: ok = ctl.say("a"); exc = None
    except Exception as e: ok, exc = False, e
    others = {"text", "anim", "voice"} - {bad}
    check(f"C5 {bad} の処理が例外を出しても、他の2つは動き、会話は続く", exc is None and ok and others <= set(rec.names()) and ctl.active)
for bad in ("hide", "end", "busy", "extend", "known"):
    ctl, rec, clk, st, _ = setup([E("a", "p", "返答", "", "react")]); rec.raise_in = {bad}; ctl.say("a"); clk.t += 10
    try: ctl.update(); exc = None
    except Exception as e: exc = e
    check(f"C5 終了処理の {bad} が例外を出しても、update() は例外を出さず会話は終わる", exc is None and not ctl.active)

# ---- 会話の途中で別のセリフ ----
ctl, rec, clk, st, _ = setup([E("a", "A", "Aの返答", "", "react"), E("b", "B", "Bの返答", "", "idle")])
ctl.say("a"); clk.t += 1.0; rec.clear(); ctl.say("b")
check("C6 会話の途中で別のセリフを選ぶと、返答が置き換わる(消してから出し直さない=ちらつかない)", rec.names() == ["text", "anim"] and rec.log[0][1] == "Bの返答" and ctl.current_entry_id == "b")
clk.t += CC.MIN_TALK_SEC - 0.5; ctl.update()
check("C6 前のセリフの終了時刻が来ても、新しい返答は打ち切られない", ctl.active and ctl.current_entry_id == "b" and rec.count("hide") == 0)
clk.t += 3; ctl.update(); ctl.update()
check("C6 新しい返答が終わると、終了処理は1回だけ", rec.count("hide") == 1 and rec.count("end") == 1 and not ctl.active)
base = Path(tempfile.mkdtemp()); v = wav(base)
ctl, rec, clk, st, _ = setup([E("a", "A", "Aの返答", "", "react"), E("b", "B", "", v, "")], base)
ctl.say("a"); clk.t += 0.5; rec.clear(); ctl.say("b")
check("C6 次の返答がテキスト・アニメを使わないなら、前の吹き出しとアニメを片付ける", rec.count("hide") == 1 and rec.count("end") == 1 and rec.count("voice") == 1)

# ---- 終了の判定 ----
ctl, rec, clk, st, _ = setup([E("a", "A", "短い", "", "react")]); ctl.say("a"); rec.clear()
clk.t += CC.MIN_TALK_SEC - 0.01; ctl.update()
check("C7 表示時間の前は何もしない", ctl.active and rec.names() == [])
clk.t += 0.02; ctl.update()
check("C7 表示時間が過ぎたら、吹き出しとアニメを終える", not ctl.active and rec.names() == ["hide", "end"])
rec.clear(); ctl.update(); ctl.update()
check("C7 終わった後の update() は何もしない", rec.names() == [])
check("C7 終わった後に、また話せる(状態が残らない)", ctl.say("a") and ctl.active)

# ---- 音声が鳴っている間は延ばす ----
base = Path(tempfile.mkdtemp()); v = wav(base)
ctl, rec, clk, st, _ = setup([E("a", "A", "短い", v, "react")], base); ctl.say("a"); rec.voice_playing = True; rec.clear()
clk.t += CC.MIN_TALK_SEC + 0.1; ctl.update()
check("C8 表示時間を過ぎても、音声が鳴っている間は続け、アニメーションの終了時刻も延ばす", ctl.active and rec.count("extend") == 1 and rec.count("hide") == 0)
for _ in range(20): clk.t += 0.3; ctl.update()
check("C8 音声が鳴り続けている間は何度でも延びる", ctl.active)
rec.voice_playing = False; clk.t += 0.3; ctl.update()
check("C8 音声が終わると、表示も終わる", not ctl.active and rec.count("hide") == 1)
ctl, rec, clk, st, _ = setup([E("a", "A", "短い", v, "react")], base); ctl.say("a"); rec.voice_playing = True
t0 = clk.t
while ctl.active and clk.t - t0 < 200: clk.t += 0.5; ctl.update()
check("C8 音声が止まらなくても、上限(保険)で必ず終わる", not ctl.active and clk.t - t0 <= CC.MAX_TALK_SEC + CC.VOICE_EXTRA_SEC + 1, f"{clk.t - t0:.1f}s")
ctl, rec, clk, st, _ = setup([E("a", "A", "短い", v, "")], base); ctl.say("a"); rec.voice_playing = True; clk.t += 3; rec.clear(); ctl.update()
check("C8 アニメーションを使わない返答では、延長の呼び出しをしない", ctl.active and rec.count("extend") == 0)

# ---- アニメ名・セリフidの不備 ----
ctl, rec, clk, st, _ = setup([E("a", "A", "返答", "", "消えたアニメ")]); n0 = LOGS.count("登録されていない")
check("C9 登録されていないアニメ名は、アニメだけ飛ばしてテキストは出す", ctl.say("a") and rec.names() == ["text"])
clk.t += 5; ctl.update(); ctl.say("a")
check("C9 原因がログに残り、繰り返さない", LOGS.count("登録されていない") == n0 + 1)
clk.t += 5; ctl.update()
check("C9 アニメを始めていないので、終了時にアニメの終了(end)は一度も呼ばない", rec.count("end") == 0 and rec.count("hide") == 2 and not ctl.active)
ctl, rec, clk, st, _ = setup([E("a", "A", "返答", "", "react")]); rec.clear()
check("C10 存在しないセリフidは False で、何も起きない", ctl.say("nai") is False and rec.names() == [] and not ctl.active)

# ---- 打ち切り・二重クリック ----
base = Path(tempfile.mkdtemp()); v = wav(base)
ctl, rec, clk, st, _ = setup([E("a", "A", "返答", v, "react")], base); ctl.say("a"); rec.clear()
check("C11 cancel() は吹き出しとアニメを終える(音声は止めない)", ctl.cancel() is True and rec.names() == ["hide", "end"] and not ctl.active)
ctl.say("a"); clk.t += 1; rec.clear(); ctl.cancel(stop_voice=True)
check("C11 cancel(stop_voice=True) は音声も止める", rec.names() == ["hide", "end", "stop"])
rec.clear()
check("C11 何も話していないときの cancel() は何もしない", ctl.cancel() is False and rec.names() == [])
ctl, rec, clk, st, _ = setup([E("a", "A", "返答", "", "react"), E("b", "B", "別", "", "react")]); ctl.say("a"); rec.clear(); clk.t += 0.1
check("C12 同じセリフの二重クリック(0.3秒以内)は無視する", ctl.say("a") is False and rec.names() == [])
check("C12 別のセリフは受け付ける", ctl.say("b") is True)
clk.t += 0.1; rec.clear()
check("C12 直後に元のセリフへ戻すのも受け付ける(同じセリフの連続だけを無視)", ctl.say("a") is True)
clk.t += CC.DEBOUNCE_SEC + 0.01; rec.clear()
check("C12 0.3秒たてば、同じセリフをもう一度話せる", ctl.say("a") is True and rec.count("text") == 1)

# ---- 試し再生・編集中の変更・空・ポートなし ----
ctl, rec, clk, st, _ = setup([]); r = Reply("試し", "", "react")
check("C13 preview(): 保存していない返答も再生でき、データには入らない", ctl.preview(r) and rec.names() == ["text", "anim"] and st.data.entries == [] and ctl.current_entry_id is None)
ctl, rec, clk, st, _ = setup([E("a", "A", "返答", "", "react")]); ctl.say("a"); data = st.snapshot(); data.entries.clear(); st.update(data); clk.t += 5
try: ctl.update(); exc = None
except Exception as e: exc = e
check("C14 話している最中にセリフが削除されても、最後まで正常に終わる", exc is None and not ctl.active and rec.count("hide") == 1)
ctl, rec, clk, st, _ = setup([E("a", "A", "", "", "react"), E("b", "B", "", "", "")])
check("C15 テキストが空でも、アニメだけで話せる(吹き出しは出さない)", ctl.say("a") and rec.names() == ["anim"])
clk.t += 5; ctl.update(); rec.clear()
check("C15 テキストが空なら、終了時に吹き出しを消さない", rec.names() == [] )
st.data.entries.append(Entry("c", "C", Reply("", "", "")))
check("C15 返答が全て空なら、話さず False", ctl.say("c") is False and rec.names() == [])
st2 = ConversationStore(Path(tempfile.mkdtemp()) / "c.json"); st2.data = ConversationData(entries=[E("a", "A", "返答", "", "react")])
c0 = CC(st2, TalkPorts(), clock=clk)
c0.say("a"); clk.t += 100
try: c0.update(); exc = None
except Exception as e: exc = e
check("C16 ポートが1つも無くても落ちない", exc is None and not c0.active)

# ---- 連打・再入 ----
ctl, rec, clk, st, _ = setup([E(str(i), f"S{i}", f"返答{i}", "", "react") for i in range(5)])
for i in range(2000): clk.t += 0.31; ctl.say(str(i % 5))
clk.t += 30; ctl.update()
check("C17 2000回の連続選択でも、状態が漏れず、終了処理は最後に1回だけ", not ctl.active and rec.count("hide") == 1 and rec.count("end") == 1 and rec.count("text") == 2000)
ctl, rec, clk, st, _ = setup([E("a", "A", "返答A", "", "react"), E("b", "B", "返答B", "", "idle")]); ctl.say("a"); clk.t += 5
rec.cb["hide"] = lambda: (rec.cb.pop("hide"), ctl.say("b"))
ctl.update()
check("C18 終了処理の途中(吹き出しを消す処理の中)で別の返答が始まっても、新しい返答は消されない", ctl.active and ctl.current_entry_id == "b" and rec.count("end") == 0, str(rec.names()))
ctl, rec, clk, st, _ = setup([E("a", "A", "返答A", "", "react"), E("b", "B", "返答B", "", "idle")]); ctl.say("a"); clk.t += 5
rec.cb["end"] = lambda: (rec.cb.pop("end"), ctl.say("b"))
ctl.update()
check("C18 アニメ終了処理の中で別の返答が始まっても、状態が壊れない", ctl.active and ctl.current_entry_id == "b")
clk.t += 5; ctl.update()
check("C18 その後、新しい返答も正常に終わる", not ctl.active)

print("\n結果:", sum(P), "/", len(P), "PASS"); sys.exit(0 if all(P) else 1)
