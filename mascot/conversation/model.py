# -*- coding: utf-8 -*-
"""
会話データの型・検証・版の移行・初期データ。依存: なし(標準ライブラリのみ。Qt も使わない)。

  ConversationData ─┬ version / extra(未知のキーはそのまま保存し直す)
                    ├ entries: [Entry]
                    └ custom_files: 会話用カスタム(custom1〜5)に割り当てた PNG 連番のファイル(再生順)
  Entry            … ユーザーのセリフ(prompt)と、それに対する返答(reply)を1対1で持つ。id は並べ替えても変わらない
  Reply            … 返答のテキスト・音声ファイル・アニメーション名

ファイル形式(version 1):
  {"version": 1, "entries": [{"id": "a1b2c3d4", "prompt": "こんにちは",
      "reply": {"text": "やっほー", "voice": "assets/voices/talk/hello.wav", "animation": "react"}}],
   "custom_files": {"custom1": ["my/a_001.png", "my/a_002.png"]}}      ← 任意。無ければ assets/<状態>/ の素材を使う

形式を変えるときは SCHEMA_VERSION を上げ、MIGRATIONS に「旧版の dict → 1つ新しい版の dict」の関数を足す。
(将来、1つのセリフに複数の返答を持たせるなら version 2 で reply を replies の配列にする想定)
"""
import copy
import uuid
from dataclasses import dataclass, field
from pathlib import Path

SCHEMA_VERSION = 1
MIGRATIONS = {}      # {旧バージョン: 関数(dict) -> dict}。適用すると version が1つ上がる


@dataclass
class Reply:
    text: str = ""
    voice: str = ""            # 音声ファイルのパス(プロジェクト内なら相対、それ以外は絶対。区切りは常に /)
    animation: str = ""        # 登録済みアニメーション名(空 = 変更しない)
    extra: dict = field(default_factory=dict)


@dataclass
class Entry:
    id: str
    prompt: str
    reply: Reply = field(default_factory=Reply)
    extra: dict = field(default_factory=dict)


@dataclass
class ConversationData:
    version: int = SCHEMA_VERSION
    entries: list = field(default_factory=list)
    extra: dict = field(default_factory=dict)
    custom_files: dict = field(default_factory=dict)   # {アニメ名: [PNGのパス(相対/絶対、区切りは /)...]} 再生順。空は割り当てなし
    readonly: bool = False             # True の間は保存しない(新しい版のファイル・読み込み不能など)
    migrated_from: object = None       # 古い版から変換したときの元の版(保存対象ではない)


def new_id(existing=()):
    taken = set(existing)
    while True:
        i = uuid.uuid4().hex[:8]
        if i not in taken:
            return i


def copy_data(data):
    """編集用の作業コピー(元のデータを壊さずに編集できる)。"""
    return copy.deepcopy(data)


def default_data():
    """初回起動時の初期データ(自由に編集・削除できる見本)。アニメ名は登録済みの状態名だけを使う。"""
    samples = [
        ("卵をください", "ないです", "idle"),
        ("じゃあ、牛乳を", "ないです", "idle"),
        ("小麦粉", "ない", "react"),
        ("辞めたらこの仕事！", "しょうがないさ", "idle"),
        ("じゃあ、それください", "まいどあり～", "idle"),
    ]
    entries = []
    for prompt, text, anim in samples:
        entries.append(Entry(new_id(e.id for e in entries), prompt, Reply(text=text, animation=anim)))
    return ConversationData(version=SCHEMA_VERSION, entries=entries)


# ---- 読み込み(JSON → 型)--------------------------------------------------
def migrate(raw):
    """古い版の dict を、現在の版まで順に変換する。変換できなければ ValueError。"""
    ver = raw["version"]
    while ver < SCHEMA_VERSION:
        fn = MIGRATIONS.get(ver)
        if fn is None:
            raise ValueError(f"version {ver} から {SCHEMA_VERSION} への変換が未定義です")
        raw = fn(raw)
        if not isinstance(raw, dict) or raw.get("version") != ver + 1:
            raise ValueError(f"version {ver} の変換結果が不正です")
        ver += 1
    return raw


# 旧バージョンで保存された名前を、読み込み時に現在の名前へそろえる(形式の版は変えない。次回の保存で新しい名前になる)
#   sleep → play(睡眠→遊ぶ) / getup は廃止(空 = アニメを変えない) / reaction1〜5 → custom1〜5 / reaction_files → custom_files
LEGACY_ANIMATION_NAMES = {"sleep": "play", "getup": "", **{f"reaction{i}": f"custom{i}" for i in range(1, 6)}}
LEGACY_CUSTOM_FILES_KEY = "reaction_files"


def _str(v, what, problems, where):
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    problems.append(f"{where}: {what} が文字列ではないため空にしました({type(v).__name__})")
    return ""


def parse(raw):
    """
    JSON から読んだ値 → (ConversationData, 問題の一覧)。
    ・構造が根本的に壊れている(最上位が辞書でない・version が不正・entries がリストでない)なら ValueError
    ・個々の項目の不備は、その項目だけを飛ばして問題として返す(全体は読み込む)
    ・新しい版(SCHEMA_VERSION より大きい)は、読める範囲で読み、readonly=True にする
    """
    problems = []
    if not isinstance(raw, dict):
        raise ValueError("最上位が辞書(オブジェクト)ではありません")
    ver = raw.get("version")
    if isinstance(ver, bool) or not isinstance(ver, int) or ver < 1:
        raise ValueError(f"version が不正です: {ver!r}")
    readonly = ver > SCHEMA_VERSION
    migrated_from = None
    if readonly:
        problems.append(f"このアプリより新しい形式(version {ver})のため、読み取り専用で扱います")
    elif ver < SCHEMA_VERSION:
        raw = migrate(raw)
        migrated_from = ver
    entries_raw = raw.get("entries")
    if not isinstance(entries_raw, list):
        raise ValueError("entries がリストではありません")

    entries, seen = [], set()
    for i, e in enumerate(entries_raw):
        where = f"entries[{i}]"
        if not isinstance(e, dict):
            problems.append(f"{where}: 辞書ではないため飛ばしました")
            continue
        prompt = _str(e.get("prompt"), "prompt", problems, where).strip()
        if not prompt:
            problems.append(f"{where}: セリフ(prompt)が空または無いため飛ばしました")
            continue
        rr = e.get("reply")
        if not isinstance(rr, dict):
            problems.append(f"{where}({prompt}): reply が辞書ではないため飛ばしました")
            continue
        anim = _str(rr.get("animation"), "reply.animation", problems, where).strip()
        anim = LEGACY_ANIMATION_NAMES.get(anim, anim)                      # 旧名 → 現在の名前
        reply = Reply(text=_str(rr.get("text"), "reply.text", problems, where).strip(),
                      voice=_str(rr.get("voice"), "reply.voice", problems, where).strip(),
                      animation=anim,
                      extra={k: v for k, v in rr.items() if k not in ("text", "voice", "animation")})
        if not (reply.text or reply.voice or reply.animation):
            problems.append(f"{where}({prompt}): 返答が空(テキスト・音声・アニメーションが全て無い)ため飛ばしました")
            continue
        eid = e.get("id")
        if not isinstance(eid, str) or not eid.strip() or eid in seen:
            if isinstance(eid, str) and eid in seen:
                problems.append(f"{where}({prompt}): id が重複しているため振り直しました")
            eid = new_id(seen)
        seen.add(eid)
        entries.append(Entry(eid, prompt, reply, {k: v for k, v in e.items() if k not in ("id", "prompt", "reply")}))
    custom_raw = raw.get("custom_files")
    if custom_raw is None and LEGACY_CUSTOM_FILES_KEY in raw:             # 旧名のキーから引き継ぐ
        custom_raw = raw[LEGACY_CUSTOM_FILES_KEY]
    custom_files = _parse_custom_files(custom_raw, problems)
    data = ConversationData(version=raw["version"] if not readonly else ver, entries=entries,
                            extra={k: v for k, v in raw.items() if k not in ("version", "entries", "custom_files", LEGACY_CUSTOM_FILES_KEY)},
                            custom_files=custom_files, readonly=readonly, migrated_from=migrated_from)
    return data, problems


def _parse_custom_files(raw, problems):
    """custom_files: {名前: [パス, ...]} を読む。形が違う項目はその項目だけ飛ばす(全体は読み込む)。"""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        problems.append("custom_files が辞書ではないため無視しました")
        return {}
    out = {}
    for name, files in raw.items():
        if not isinstance(name, str) or not name.strip():
            problems.append("custom_files: 名前が文字列ではない項目を飛ばしました")
            continue
        if not isinstance(files, list) or not all(isinstance(f, str) for f in files):
            problems.append(f"custom_files[{name}]: ファイルの一覧(文字列のリスト)ではないため飛ばしました")
            continue
        files = [f.strip() for f in files if f.strip()]
        name = LEGACY_ANIMATION_NAMES.get(name.strip(), name.strip())
        if files and name:
            out[name] = files
    return out


# ---- 書き出し(型 → JSON)--------------------------------------------------
def to_json_obj(data):
    out = {"version": data.version}
    out.update({k: v for k, v in data.extra.items() if k not in ("version", "entries", "custom_files")})
    entries = []
    for e in data.entries:
        r = {"text": e.reply.text, "voice": e.reply.voice, "animation": e.reply.animation}
        r.update({k: v for k, v in e.reply.extra.items() if k not in r})
        item = {"id": e.id, "prompt": e.prompt, "reply": r}
        item.update({k: v for k, v in e.extra.items() if k not in item})
        entries.append(item)
    out["entries"] = entries
    if data.custom_files:
        out["custom_files"] = {k: list(v) for k, v in data.custom_files.items() if v}
    return out


# ---- 編集時の検査(誤編集の防止用。保存を止める error と、注意だけの warning)----------
@dataclass(frozen=True)
class Issue:
    entry_id: str
    level: str          # "error" / "warning"
    message: str


def validate_entries(entries, base_dir=None, known_animations=None):
    issues = []
    prompts = {}
    for e in entries:
        p = (e.prompt or "").strip()
        label = p or "(セリフ未入力)"
        if not p:
            issues.append(Issue(e.id, "error", "ユーザーのセリフが空です"))
        else:
            prompts.setdefault(p, []).append(e.id)
        r = e.reply
        if not (r.text.strip() or r.voice.strip() or r.animation.strip()):
            issues.append(Issue(e.id, "error", f"「{label}」の返答が空です(テキスト・音声・アニメーションのどれかが必要です)"))
        if not r.text.strip() and (r.voice.strip() or r.animation.strip()):
            issues.append(Issue(e.id, "warning", f"「{label}」は返答のテキストが空のため、吹き出しは出ません"))
        if r.voice.strip() and base_dir is not None:
            path = resolve_path(r.voice, base_dir)
            try:
                missing = path is not None and not path.is_file()
            except OSError:
                missing = True
            if missing:
                issues.append(Issue(e.id, "warning", f"「{label}」の音声ファイルが見つかりません: {r.voice}"))
        if r.animation.strip() and known_animations is not None and r.animation not in set(known_animations):
            issues.append(Issue(e.id, "warning", f"「{label}」のアニメーション「{r.animation}」は登録されていません"))
    for p, ids in prompts.items():
        if len(ids) > 1:
            for i in ids:
                issues.append(Issue(i, "warning", f"セリフ「{p}」が重複しています(一覧で区別しにくくなります)"))
    return issues


# ---- 音声ファイルのパス(保存は相対/絶対、区切りは常に /)-----------------------------
def resolve_path(value, base_dir):
    """保存されたパス → 実際のパス。空なら None。相対パスは base_dir 基準。"""
    if value is None or not str(value).strip():
        return None
    p = Path(str(value).strip())
    try:
        p = p.expanduser()
    except RuntimeError:
        pass
    return p if p.is_absolute() else Path(base_dir) / p


def to_stored_path(path, base_dir):
    """実際のパス → 保存する文字列。プロジェクト内なら相対(配布先が変わっても動く)、外なら絶対。"""
    p = Path(path)
    try:
        return p.resolve().relative_to(Path(base_dir).resolve()).as_posix()
    except (ValueError, OSError):
        return p.as_posix()


# ---- カスタム用 PNG 連番(保存されたパス → 実在するファイル)-----------------------------
def resolve_custom_files(custom_files, base_dir):
    """
    {名前: [保存されたパス...]} → {名前: ([実在するファイルのパス(再生順)], [見つからなかった保存パス])}。
    PNG 以外の拡張子・フォルダ・存在しないものは「見つからなかった」側に入れる(素材の読み込みを止めないため)。
    """
    out = {}
    for name, files in (custom_files or {}).items():
        ok, missing = [], []
        for f in files:
            p = resolve_path(f, base_dir)
            try:
                good = p is not None and p.suffix.lower() == ".png" and p.is_file()
            except OSError:
                good = False
            (ok if good else missing).append(p if good else f)
        out[name] = (ok, missing)
    return out
