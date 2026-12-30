"""カスタムへの PNG 割り当て(保存形式・実在確認・編集操作)のテスト。Qt 不要。実行: python tests/test_conversation_custom.py"""
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import logging; logging.getLogger("mascot").addHandler(logging.NullHandler()); logging.getLogger("mascot").propagate = False
from mascot.conversation.editing import EditSession, custom_summary, sort_png_paths
from mascot.config import STATES
from mascot.conversation.model import (SCHEMA_VERSION, ConversationData, Entry, Reply, default_data, parse,
                                       resolve_custom_files, to_json_obj)
from mascot.conversation.store import ConversationStore

P = []
def check(name, cond, extra=""):
    P.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra else ""))

# ---------- 保存形式 ----------
check("M1 形式の版は変えない(任意の項目を足しただけ)", SCHEMA_VERSION == 1)
d = default_data()
check("M2 割り当てが無ければ custom_files は書き出さない", "custom_files" not in to_json_obj(d) and d.custom_files == {})
d.custom_files = {"custom1": ["my/a_001.png", "my/a_002.png"], "custom3": ["C:/x/b.png"], "custom2": []}
obj = to_json_obj(d)
check("M3 書き出し: 空の割り当ては出さない", obj["custom_files"] == {"custom1": ["my/a_001.png", "my/a_002.png"], "custom3": ["C:/x/b.png"]})
d2, probs = parse(obj)
check("M4 読み戻すと同じになる(問題なし)", d2.custom_files == obj["custom_files"] and probs == [])
old = {"version": 1, "entries": [{"id": "a", "prompt": "p", "reply": {"text": "t"}}]}
d3, probs = parse(old)
check("M5 custom_files が無い従来のファイルも、問題なく読める", d3.custom_files == {} and probs == [])
raw = {"version": 1, "entries": [], "custom_files": {"custom1": ["a.png", " ", "b.png"], "custom2": "x.png", "custom3": [1, 2], "custom4": [], "": ["z.png"], "custom5": ["c.png"]}, "memo": "残す"}
d4, probs = parse(raw)
check("M6 壊れた項目だけ飛ばし、読める項目は読む(空白は除く)", d4.custom_files == {"custom1": ["a.png", "b.png"], "custom5": ["c.png"]} and len(probs) >= 3, str(probs))
check("M7 custom_files 自体が辞書でなければ無視して続行", parse({"version": 1, "entries": [], "custom_files": [1]})[0].custom_files == {})
check("M8 未知のキーは残り、custom_files は extra に重複しない", d4.extra == {"memo": "残す"} and to_json_obj(d4)["memo"] == "残す")

# ---------- 保存と読み込み(ファイル経由)----------
base = Path(tempfile.mkdtemp()); path = base / "c.json"
st = ConversationStore(path); st.load()
data = st.snapshot(); data.custom_files = {"custom2": ["x/1.png", "x/2.png"]}
ok = st.update(data)
st2 = ConversationStore(path); st2.load()
check("S1 保存して読み直しても、割り当てが残る", ok and st2.data.custom_files == {"custom2": ["x/1.png", "x/2.png"]})

# ---------- 実在確認 ----------
root = Path(tempfile.mkdtemp()); (root / "my").mkdir(); (root / "my" / "a.png").write_bytes(b"x"); (root / "my" / "b.PNG").write_bytes(b"x")
(root / "my" / "c.txt").write_bytes(b"x"); (root / "my" / "dir.png").mkdir()
res = resolve_custom_files({"custom1": ["my/a.png", "my/b.PNG", "my/c.txt", "my/dir.png", "my/none.png"]}, root)
ok_list, missing = res["custom1"]
check("R1 実在する PNG だけが使われる(拡張子の大文字小文字は問わない)", [p.name for p in ok_list] == ["a.png", "b.PNG"])
check("R2 PNG でない・フォルダ・無いものは「見つからない」側(再生順は保つ)", missing == ["my/c.txt", "my/dir.png", "my/none.png"])
check("R3 絶対パスも使える", resolve_custom_files({"custom1": [str(root / "my" / "a.png")]}, Path("/nonexistent"))["custom1"][0][0].name == "a.png")
check("R4 割り当てが無ければ空の結果", resolve_custom_files({}, root) == {} and resolve_custom_files(None, root) == {})

# ---------- 編集操作 ----------
check("E1 名前順: 数字は大きさ順(2 は 10 より前)。重複は1つ", sort_png_paths(["a/10.png", "a/2.png", "a/1.png", "a/2.png"]) == ["a/1.png", "a/2.png", "a/10.png"])
check("E2 名前の先頭が同じでも、連番の数字で並ぶ", sort_png_paths(["w/run_12.png", "w/run_3.png", "w/run_100.png"]) == ["w/run_3.png", "w/run_12.png", "w/run_100.png"])
s = EditSession(ConversationData(entries=[Entry("a", "A", Reply(text="x"))]))
check("E3 カスタムに割り当てると、名前順に保存され、未保存扱いになる", s.set_custom_files("custom1", ["p/3.png", "p/1.png", "p/2.png"]) and s.custom_files("custom1") == ["p/1.png", "p/2.png", "p/3.png"] and s.dirty())
s.mark_saved()
check("E4 割り当てを外すと(空にすると)項目が消え、未保存扱いになる", s.clear_custom_files("custom1") and s.custom_files("custom1") == [] and "custom1" not in s.data.custom_files and s.dirty())
check("E5 カスタム以外の状態には割り当てられない", not s.set_custom_files("walk", ["a.png"]) and not s.set_custom_files("idle", ["a.png"]) and "walk" not in s.data.custom_files)
sc = s.saved_copy(); sc.custom_files["custom2"] = ["z.png"]
check("E6 保存用のコピーは、作業コピーと独立している", "custom2" not in s.data.custom_files)
ro = EditSession(ConversationData(entries=[], readonly=True))
check("E7 読み取り専用では割り当てられない", not ro.set_custom_files("custom1", ["a.png"]) and not ro.dirty())
check("E8 custom_files を戻すと未保存でなくなる", (s.set_custom_files("custom1", ["q/1.png"]), s.mark_saved(), s.set_custom_files("custom1", ["q/1.png"]))[2] and not s.dirty())
total, miss, first = custom_summary(["my/a.png", "my/none.png"], root)
check("E9 割り当ての要約: 枚数・見つからない枚数・先頭のファイル名", (total, miss, first) == (2, 1, "a.png"))
check("E10 空の割り当ての要約", custom_summary([], root) == (0, 0, ""))

# ---------- 旧バージョンのデータの読み替え(版は変えない) ----------
legacy = {"version": 1, "entries": [
    {"id": "a", "prompt": "p1", "reply": {"text": "t", "animation": "sleep"}},
    {"id": "b", "prompt": "p2", "reply": {"text": "t", "animation": "getup"}},
    {"id": "c", "prompt": "p3", "reply": {"text": "t", "animation": "reaction3"}},
    {"id": "d", "prompt": "p4", "reply": {"text": "t", "animation": "react"}}]}
dl, probs = parse(legacy)
check("L1 旧名のアニメが現在の名前に読み替わる(sleep→play / getup→空 / reaction3→custom3 / react は変わらない)", [e.reply.animation for e in dl.entries] == ["play", "", "custom3", "react"] and probs == [])
dl2, _ = parse({"version": 1, "entries": [], "reaction_files": {"reaction1": ["a.png"], "reaction2": ["b.png"]}})
check("L2 旧名のキー reaction_files から割り当てを引き継ぐ(名前も custom に)", dl2.custom_files == {"custom1": ["a.png"], "custom2": ["b.png"]} and dl2.extra == {})
check("L3 保存し直すと新しいキーだけになる", "custom_files" in to_json_obj(dl2) and "reaction_files" not in to_json_obj(dl2))
dl3, _ = parse({"version": 1, "entries": [], "custom_files": {"reaction1": ["old.png"], "custom2": ["new.png"]}})
check("L4 custom_files の中の旧名(reaction1)も読み替える", dl3.custom_files == {"custom1": ["old.png"], "custom2": ["new.png"]})
dl4, _ = parse({"version": 1, "entries": [], "custom_files": {"custom1": ["new.png"]}, "reaction_files": {"reaction1": ["old.png"]}})
check("L5 新旧のキーが両方あれば、新しい方(custom_files)を使う", dl4.custom_files == {"custom1": ["new.png"]})
dl5, probs = parse({"version": 1, "entries": [{"id": "z", "prompt": "起き上がりだけ", "reply": {"animation": "getup"}}]})
check("L6 廃止した getup だけの返答(他に何も無い)は、空の返答として飛ばし、理由を残す", dl5.entries == [] and len(probs) == 1, str(probs))
check("L7 初期データのアニメ名は、すべて現在の状態名", all(e.reply.animation in STATES for e in default_data().entries))

# ---------- 設定ファイルの旧キー(sleep_sec → play_sec)----------
import json
import mascot.config as cfgmod
tmpc = Path(tempfile.mkdtemp()); orig = cfgmod.CONFIG_PATH
try:
    cfgmod.CONFIG_PATH = tmpc / "config.json"
    c0 = cfgmod.load_config()
    check("C1 設定ファイルが無ければ既定値(play_sec=45)。旧キーは既定値に無い", c0["play_sec"] == 45 and "sleep_sec" not in cfgmod.DEFAULTS and "sleep_sec" not in c0)
    cfgmod.CONFIG_PATH.write_text(json.dumps({"sleep_sec": 77, "scale": 120}), encoding="utf-8"); c1 = cfgmod.load_config()
    check("C2 旧キー sleep_sec の値を play_sec に引き継ぎ、旧キーは残さない(他の設定はそのまま)", c1["play_sec"] == 77 and "sleep_sec" not in c1 and c1["scale"] == 120)
    cfgmod.CONFIG_PATH.write_text(json.dumps({"sleep_sec": 77, "play_sec": 20}), encoding="utf-8")
    check("C3 新旧が両方あれば play_sec を優先", cfgmod.load_config()["play_sec"] == 20)
    cfgmod.CONFIG_PATH.write_text("[1, 2]", encoding="utf-8")
    check("C4 壊れた設定ファイルでも既定値で続行", cfgmod.load_config()["play_sec"] == 45)
finally:
    cfgmod.CONFIG_PATH = orig

print("\n結果:", sum(P), "/", len(P), "PASS"); sys.exit(0 if all(P) else 1)
