"""会話データ(model / store)のテスト。Qt も PySide6 も不要。"""
import json, os, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import logging; logging.getLogger("mascot").addHandler(logging.NullHandler()); logging.getLogger("mascot").propagate = False
from mascot.config import STATES
import mascot.conversation.model as M
from mascot.conversation.model import ConversationData, Entry, Reply, default_data, parse, to_json_obj, validate_entries
from mascot.conversation.store import ConversationStore

P = []
def check(name, cond, extra=""):
    P.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra else ""))
def tmpdir(): return Path(tempfile.mkdtemp())
def write(p, obj, raw=False): p.write_text(obj if raw else json.dumps(obj, ensure_ascii=False), encoding="utf-8")
def good(**k):
    e = {"id": "aaaa1111", "prompt": "こんにちは", "reply": {"text": "やっほー", "voice": "", "animation": "react"}}; e.update(k); return e

# ---------- 初回起動 ----------
d = tmpdir(); p = d / "conversation.json"; st = ConversationStore(p); st.load()
check("S1 初回起動: ファイルが無ければ初期データを生成して保存する", p.exists() and len(st.data.entries) >= 3 and json.loads(p.read_text("utf-8"))["version"] == 1)
check("S1 初期データは日本語がそのまま読める形(\\u エスケープなし)で保存される", "こんにちは" in p.read_text("utf-8"))
st2 = ConversationStore(p); st2.load()
check("S2 保存した内容を再起動後も維持する(全項目が一致)", to_json_obj(st2.data) == to_json_obj(st.data))
mt = p.stat().st_mtime_ns; time.sleep(0.02); st3 = ConversationStore(p); st3.load()
check("S2 正常なファイルは読むだけで書き換えない", p.stat().st_mtime_ns == mt)
check("S3 初期データのアニメ名は、すべて登録済みの状態名", all(e.reply.animation in STATES for e in default_data().entries))
ids = [e.id for e in default_data().entries]; check("S3 初期データのidは重複しない", len(set(ids)) == len(ids))

# ---------- 壊れたファイル ----------
for label, content in [("壊れたJSON", '{"version": 1, "entries": [ {'), ("空ファイル", ""), ("空白だけ", "  \n "), ("最上位がリスト", "[1,2,3]"),
                       ("versionなし", '{"entries": []}'), ("versionが文字列", '{"version": "1", "entries": []}'), ("entriesがリストでない", '{"version": 1, "entries": 5}'),
                       ("versionが0", '{"version": 0, "entries": []}'), ("versionが真偽値", '{"version": true, "entries": []}')]:
    d = tmpdir(); p = d / "conversation.json"; write(p, content, raw=True)
    try:
        st = ConversationStore(p); st.load(); exc = None
    except Exception as e: exc = e
    broken = list(d.glob("conversation.json.broken-*"))
    check(f"B {label}: 例外を出さず、元を .broken-* に退避して初期データで続行", exc is None and len(broken) == 1 and broken[0].read_text("utf-8") == content and len(st.data.entries) >= 3 and json.loads(p.read_text("utf-8"))["version"] == 1)
d = tmpdir(); p = d / "conversation.json"; p.write_bytes("あ".encode("cp932") + b'{"x"')
st = ConversationStore(p); st.load()
check("B 文字コードがUTF-8でないファイルも、退避して続行する", len(list(d.glob("*.broken-*"))) == 1 and len(st.data.entries) >= 3)
d = tmpdir(); p = d / "conversation.json"; p.write_bytes(b"\xef\xbb\xbf" + json.dumps({"version": 1, "entries": [good()]}, ensure_ascii=False).encode("utf-8"))
st = ConversationStore(p); st.load()
check("B UTF-8 の BOM つきファイルも読める", len(st.data.entries) == 1 and not list(d.glob("*.broken-*")))
d = tmpdir(); p = d / "conversation.json"
for i in range(3): write(p, "{broken", raw=True); ConversationStore(p).load(); time.sleep(0.01)
check("B 壊れたファイルが続いても、退避ファイルは上書きされず全部残る", len(list(d.glob("*.broken-*"))) == 3)

# ---------- 一部だけ不正 ----------
d = tmpdir(); p = d / "conversation.json"
write(p, {"version": 1, "entries": [good(), "文字列", {"id": "x1", "reply": {"text": "a"}}, {"id": "x2", "prompt": 5, "reply": {"text": "a"}},
         {"id": "x3", "prompt": "返答なし"}, {"id": "x4", "prompt": "返答が空", "reply": {"text": "", "voice": "", "animation": ""}},
         {"id": "x5", "prompt": "型が違う", "reply": {"text": ["a"], "voice": 3, "animation": "idle"}}, good(id="ok2222", prompt="調子は?")]})
st = ConversationStore(p); st.load()
check("P 不正な項目だけを飛ばし、正常な項目は全部読む", [e.prompt for e in st.data.entries] == ["こんにちは", "型が違う", "調子は?"], str([e.prompt for e in st.data.entries]))
check("P 不備は problems に理由つきで残る", len(st.problems) >= 6 and any("prompt" in m for m in st.problems))
bad = next(e for e in st.data.entries if e.prompt == "型が違う")
check("P 型が違う欄は空にして、使える欄(animation)は残す", bad.reply.text == "" and bad.reply.voice == "" and bad.reply.animation == "idle")
check("P 一部不正でも、ファイルは退避しない(利用者のデータを守る)", not list(d.glob("*.broken-*")))
write(p, {"version": 1, "entries": [good(id="dup"), good(id="dup", prompt="別"), good(id="", prompt="空id"), {"prompt": "idなし", "reply": {"text": "a"}}]})
st = ConversationStore(p); st.load(); ids = [e.id for e in st.data.entries]
check("P id の重複・空・欠落は、重複しない id に振り直す", len(ids) == 4 and len(set(ids)) == 4 and ids[0] == "dup" and all(ids))
st.save(); st2 = ConversationStore(p); st2.load()
check("P 振り直した id は保存後も安定", [e.id for e in st2.data.entries] == ids)

# ---------- 未知のキー(将来の拡張)----------
write(p, {"version": 1, "future_root": {"a": 1}, "entries": [good(tag="雑談", reply={"text": "a", "voice": "", "animation": "", "emotion": "happy"})]})
st = ConversationStore(p); st.load(); st.save(); out = json.loads(p.read_text("utf-8"))
check("X 未知のキー(ルート・セリフ・返答)を保存し直しても消さない", out["future_root"] == {"a": 1} and out["entries"][0]["tag"] == "雑談" and out["entries"][0]["reply"]["emotion"] == "happy")

# ---------- 版の管理 ----------
d = tmpdir(); p = d / "conversation.json"; newer = {"version": 99, "entries": [good()], "new_field": 1}; write(p, newer); before = p.read_bytes()
st = ConversationStore(p); st.load()
check("V 新しい版のファイルは読み取り専用: 読めるが、上書きしない", st.data.readonly and len(st.data.entries) == 1 and p.read_bytes() == before)
check("V 読み取り専用では保存が拒否され、理由が残る", st.save() is False and "読み取り専用" in st.last_error and st.update(st.snapshot()) is False and p.read_bytes() == before)
M.SCHEMA_VERSION = 2; M.MIGRATIONS[1] = lambda raw: {**raw, "version": 2, "migrated": True}
import mascot.conversation.store as S; S.parse = M.parse
d = tmpdir(); p = d / "conversation.json"; write(p, {"version": 1, "entries": [good()]}); orig = p.read_bytes()
st = ConversationStore(p); st.load()
check("V 古い版は順に変換し、元を .v1.bak に残して新しい版で保存し直す", st.data.version == 2 and (d / "conversation.json.v1.bak").read_bytes() == orig and json.loads(p.read_text("utf-8"))["version"] == 2)
check("V 変換で足した未知のキーも保持される", json.loads(p.read_text("utf-8")).get("migrated") is True)
M.MIGRATIONS.clear(); d = tmpdir(); p = d / "conversation.json"; write(p, {"version": 1, "entries": [good()]})
st = ConversationStore(p); st.load()
check("V 変換が未定義の古い版は、壊れたファイルとして退避し初期データで続行", len(list(d.glob("*.broken-*"))) == 1 and len(st.data.entries) >= 3)
M.SCHEMA_VERSION = 1

# ---------- 保存の安全性 ----------
d = tmpdir(); p = d / "conversation.json"; st = ConversationStore(p); st.load(); orig = p.read_bytes(); data = st.snapshot(); data.entries[0].prompt = "変更後"
real = os.replace
def boom(*a, **k): raise PermissionError("書き込み禁止(テスト)")
os.replace = boom
try: ok = st.update(data)
finally: os.replace = real
check("W 保存に失敗しても例外を出さず False を返し、理由を残す", ok is False and "保存できませんでした" in st.last_error)
check("W 保存に失敗しても、元のファイルは無傷で、一時ファイルも残らない", p.read_bytes() == orig and not list(d.glob("*.tmp")))
check("W 保存に失敗しても、この起動中は編集結果が反映される", st.data.entries[0].prompt == "変更後")
real_fsync = os.fsync
def crash(fd): raise OSError("書き込み中に失敗(テスト)")
os.fsync = crash
try: ok = st.save()
finally: os.fsync = real_fsync
check("W 書き込みの途中で失敗しても、元のファイルは壊れない(原子的な置き換え)", ok is False and p.read_bytes() == orig and not list(d.glob("*.tmp")))
check("W 失敗の後に再び保存できる", st.save() is True and json.loads(p.read_text("utf-8"))["entries"][0]["prompt"] == "変更後" and st.last_error == "")
check("W この起動で自分が作ったファイルは、控えを作らない(利用者のデータではない)", not (d / "conversation.json.bak").exists())
st = ConversationStore(p); st.load(); existing = p.read_bytes(); data = st.snapshot(); data.entries[0].prompt = "次の起動での変更"; st.update(data)
check("W 次の起動での最初の上書きの前に、既存のファイルを .bak に控える", (d / "conversation.json.bak").read_bytes() == existing)
bk = (d / "conversation.json.bak").read_bytes(); st.save(); st.save()
check("W 控えは起動中に何度保存しても、最初の1回の内容のまま", (d / "conversation.json.bak").read_bytes() == bk)
st = ConversationStore(d / "新しい" / "深い" / "conversation.json"); st.load()
check("W 保存先のフォルダが無ければ作る", (d / "新しい" / "深い" / "conversation.json").exists())
st = ConversationStore(d / "x" / "conversation.json"); st.data.entries[0].reply.extra["bad"] = {1, 2}
check("W JSONにできない値が混じっても、例外を出さず保存を断る", st.save() is False and "保存できませんでした" in st.last_error)
rd = tmpdir(); rd_file = rd / "conversation.json"; rd_file.write_text('{"version":1,"entries":[]}', "utf-8")
real_read = Path.read_text
def deny(self, *a, **k):
    if self == rd_file: raise PermissionError("読めない(テスト)")
    return real_read(self, *a, **k)
Path.read_text = deny
try: st = ConversationStore(rd_file); st.load()
finally: Path.read_text = real_read
check("R 読み込み自体に失敗(権限・ロック)したら、ファイルに一切触れず、その回は読み取り専用で続行", st.data.readonly and rd_file.read_text("utf-8") == '{"version":1,"entries":[]}' and not list(rd.glob("*.broken-*")) and st.save() is False)
d = tmpdir(); p = d / "conversation.json"; write(p, "{bad", raw=True)
real_replace = os.replace
def deny_q(src, dst):
    if str(dst).find(".broken-") >= 0: raise PermissionError("退避できない(テスト)")
    return real_replace(src, dst)
os.replace = deny_q
try: st = ConversationStore(p); st.load()
finally: os.replace = real_replace
check("R 壊れたファイルを退避できないときは、上書きして消さず、読み取り専用で続行", st.data.readonly and p.read_text("utf-8") == "{bad")

# ---------- 変更の通知 ----------
d = tmpdir(); st = ConversationStore(d / "c.json"); st.load(); calls = []
st.add_listener(lambda: (_ for _ in ()).throw(RuntimeError("通知先のバグ(テスト)"))); st.add_listener(lambda: calls.append(1))
data = st.snapshot(); data.entries.pop(); st.update(data)
check("N 変更が通知され、通知先が失敗しても他の通知先に届く", calls == [1])
snap = st.snapshot(); snap.entries[0].prompt = "ここだけ変えた"
check("N snapshot() は作業コピー(編集しても保存前のデータは変わらない)", st.data.entries[0].prompt != "ここだけ変えた")
check("N find() が id で引ける。無ければ None", st.find(st.data.entries[0].id) is st.data.entries[0] and st.find("nai") is None)

# ---------- 編集時の検査 ----------
mk = lambda i, pr, text="a", voice="", anim="": Entry(i, pr, Reply(text, voice, anim))
iss = validate_entries([mk("a", ""), mk("b", "同じ"), mk("c", "同じ"), mk("d", "空返答", "", "", ""), mk("e", "音声だけ", "", "x.wav"), mk("f", "未登録", "a", "", "nanika")],
                       base_dir=tmpdir(), known_animations=STATES)
msgs = {(i.entry_id, i.level) for i in iss}
check("E セリフが空・返答が空は error(保存を止める)", ("a", "error") in msgs and ("d", "error") in msgs)
check("E 重複・音声なし・未登録アニメ・テキスト空は warning", {("b", "warning"), ("c", "warning"), ("e", "warning"), ("f", "warning")} <= msgs)
check("E 問題のないセリフには何も出ない", validate_entries([mk("z", "ok", "a", "", "react")], base_dir=tmpdir(), known_animations=STATES) == [])

# ---------- パス ----------
base = tmpdir(); (base / "assets" / "voices").mkdir(parents=True); f = base / "assets" / "voices" / "a b.wav"; f.write_bytes(b"x"); out = tmpdir() / "外.wav"; out.write_bytes(b"x")
check("F プロジェクト内の音声は相対パス(区切りは /)で保存する", M.to_stored_path(f, base) == "assets/voices/a b.wav")
check("F プロジェクト外の音声は絶対パスで保存する", Path(M.to_stored_path(out, base)).is_absolute())
check("F 保存したパスから、元のファイルを引ける(相対・絶対とも)", M.resolve_path("assets/voices/a b.wav", base) == base / "assets" / "voices" / "a b.wav" and M.resolve_path(M.to_stored_path(out, base), base) == out)
check("F 空・空白・None は None", M.resolve_path("", base) is None and M.resolve_path("  ", base) is None and M.resolve_path(None, base) is None)

print("\n結果:", sum(P), "/", len(P), "PASS"); sys.exit(0 if all(P) else 1)
