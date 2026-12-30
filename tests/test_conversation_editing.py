"""会話の編集ロジック(conversation/editing.py)のテスト。Qt も PySide6 も不要。実行: python tests/test_conversation_editing.py"""
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import logging; logging.getLogger("mascot").addHandler(logging.NullHandler()); logging.getLogger("mascot").propagate = False
from mascot.config import STATES
from mascot.conversation.editing import (ANIMATION_LABELS, EditSession, NEW_PROMPT, animation_choices, filter_entries, voice_status)
from mascot.conversation.model import ConversationData, Entry, Reply, default_data

P = []
def check(name, cond, extra=""):
    P.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra else ""))
def mk(i, prompt, text="x", voice="", anim=""): return Entry(i, prompt, Reply(text=text, voice=voice, animation=anim))
def sess(*es, readonly=False): return EditSession(ConversationData(entries=list(es), readonly=readonly))

# ---------- 絞り込み ----------
es = [mk("a", "こんにちは", "やっほー"), mk("b", "ありがとう", "どういたしまして"), mk("c", "Hello World", "hi")]
check("F1 空の検索語は全件(元の順序)", [e.id for e in filter_entries(es, "")] == ["a", "b", "c"] and [e.id for e in filter_entries(es, "  ")] == ["a", "b", "c"])
check("F2 セリフの一部に一致する", [e.id for e in filter_entries(es, "ありが")] == ["b"])
check("F3 返答テキストにも一致する", [e.id for e in filter_entries(es, "やっほ")] == ["a"])
check("F4 大文字小文字・全角半角を区別しない", [e.id for e in filter_entries(es, "ｈｅｌｌｏ")] == ["c"] and [e.id for e in filter_entries(es, "WORLD")] == ["c"])
check("F5 空白区切りは全語を含むものだけ(AND)", [e.id for e in filter_entries(es, "hello hi")] == ["c"] and filter_entries(es, "hello ありがとう") == [])
check("F6 一致なしは空リスト。元のリストは変わらない", filter_entries(es, "zzz") == [] and len(es) == 3)

# ---------- 音声の状態 ----------
d = Path(tempfile.mkdtemp()); (d / "v.wav").write_bytes(b"x")
check("V1 未設定は none", voice_status("", d) == "none" and voice_status(None, d) == "none")
check("V2 相対パスで存在すれば ok / 無ければ missing", voice_status("v.wav", d) == "ok" and voice_status("nai.wav", d) == "missing")
check("V3 フォルダは missing(ファイルではない)", voice_status(".", d) == "missing")

# ---------- アニメーションの選択肢 ----------
c = animation_choices()
check("A1 先頭は「(変更しない)」(値は空文字)、続いて登録済みの全状態", c[0] == ("", "(変更しない)") and [v for v, _ in c[1:]] == STATES)
check("A2 すべての状態に日本語ラベルがある", all(s in ANIMATION_LABELS for s in STATES))
c2 = dict(animation_choices({s: (s == "land") for s in STATES}))
check("A3 素材が無い状態だけ「待機で代用」と表示", "待機で代用" in c2["land"] and "待機で代用" not in c2["idle"])
check("A4 一覧に無い名前は末尾に足す", animation_choices({"idle": False, "extra": False})[-1][0] == "extra")

# ---------- 編集セッション ----------
s = sess(mk("a", "A"), mk("b", "B"), mk("c", "C"))
check("E1 変更が無ければ dirty でない", not s.dirty())
i = s.add()
check("E2 追加: 末尾に入り位置を返す。既定のセリフ。idは重複しない", i == 3 and s.entries[3].prompt == NEW_PROMPT and len({e.id for e in s.entries}) == 4 and s.dirty())
check("E3 追加直後の項目は返答が空なので error になる", len(s.errors(s.issues())) == 1)
s.mark_saved(); check("E4 mark_saved で dirty が消える", not s.dirty())
s.entries[0].prompt = "A2"; check("E5 項目の編集で dirty になり、元に戻すと dirty でなくなる", s.dirty() and (setattr(s.entries[0], "prompt", "A") or not s.dirty()))
j = s.duplicate(1)
check("E6 複製: 直後に入り、別id・「(コピー)」付き・返答は独立したコピー", j == 2 and s.entries[2].id != s.entries[1].id and s.entries[2].prompt == "B (コピー)"
      and s.entries[2].reply is not s.entries[1].reply)
s.entries[2].reply.text = "変更"; check("E7 複製の返答を変えても元は変わらない", s.entries[1].reply.text == "x")
check("E8 並べ替え: 上へ・下へ。範囲外は None で何も変えない", s.move(2, -1) == 1 and s.entries[1].prompt == "B (コピー)" and s.move(0, -1) is None and s.move(len(s.entries) - 1, 1) is None)
n = len(s.entries); nxt = s.remove(0)
check("E9 削除: 件数が減り、次に選ぶ位置を返す", len(s.entries) == n - 1 and nxt == 0)
s2 = sess(mk("a", "A")); check("E10 最後の1件を削除すると次の位置は None", s2.remove(0) is None and s2.entries == [])
check("E11 範囲外の削除・複製は None", s2.remove(5) is None and s2.duplicate(0) is None and s2.remove(-1) is None)
sc = s.saved_copy(); sc.entries[0].prompt = "別"; check("E12 saved_copy は作業コピーと独立している", s.entries[0].prompt != "別")
ro = sess(mk("a", "A"), readonly=True)
check("E13 読み取り専用では追加・複製・削除・移動が何もしない", ro.add() is None and ro.duplicate(0) is None and ro.remove(0) is None and ro.move(0, 1) is None and len(ro.entries) == 1 and not ro.dirty())

# ---------- 検査との連携 ----------
s3 = sess(mk("a", ""), mk("b", "同じ"), mk("c", "同じ"), mk("d", "音声", "t", "nai.wav", "nanika"))
iss = s3.issues(Path(tempfile.mkdtemp()), STATES)
check("I1 errors は error だけ(セリフ空)", [i.entry_id for i in s3.errors(iss)] == ["a"])
check("I2 for_entry は項目ごとに絞る", {i.level for i in s3.for_entry(iss, "d")} == {"warning"} and len(s3.for_entry(iss, "d")) == 2)
check("I3 初期データは検査に error が出ない", EditSession(default_data()).errors(EditSession(default_data()).issues(Path(tempfile.mkdtemp()), STATES)) == [])

print("\n結果:", sum(P), "/", len(P), "PASS"); sys.exit(0 if all(P) else 1)
