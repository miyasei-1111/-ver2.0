# -*- coding: utf-8 -*-
"""
会話の編集・絞り込みのロジック。依存: config, diagnostics, conversation.model。Qt は使わない(画面から切り離してテストできる)。

  filter_entries   … 一覧の検索(セリフ・返答のテキストに、空白区切りの全語が含まれるもの)
  EditSession      … 編集画面の作業コピー(追加・複製・削除・並べ替え・未保存の判定・検査)
  voice_status     … 音声ファイルの存在確認(画面の表示用)
  animation_choices… アニメーション選択肢(値, 表示名)の一覧
  sort_png_paths   … 選んだ PNG を名前順(001, 002, ... 10 を数字の大きさ順)に並べる
  custom_summary … カスタムに割り当てた PNG 連番の状態(枚数・見つからない数)
"""
import re
import unicodedata
from pathlib import Path

from mascot.config import STATES, TALK_STATES
from mascot.conversation.model import (
    Entry, Reply, copy_data, new_id, resolve_path, to_json_obj, validate_entries,
)

NEW_PROMPT = "新しいセリフ"
ANIMATION_LABELS = {
    "idle": "待機", "walk": "歩行", "play": "遊ぶ", "grabbed": "つかまれた",
    "react": "クリック反応", "land": "着地", "start": "起動", "exit": "終了",
}
ANIMATION_LABELS.update({s: f"カスタム{i}" for i, s in enumerate(TALK_STATES, 1)})   # 会話の返答用


def _norm(s):
    return unicodedata.normalize("NFKC", s or "").casefold()


def filter_entries(entries, query):
    """query の空白区切りの語が、すべて(セリフか返答テキストのどちらかに)含まれる項目だけを、元の順序で返す。"""
    terms = _norm(query).split()
    if not terms:
        return list(entries)
    out = []
    for e in entries:
        hay = _norm(e.prompt) + "\n" + _norm(e.reply.text)
        if all(t in hay for t in terms):
            out.append(e)
    return out


def voice_status(value, base_dir):
    """音声欄の状態: "none"(未設定)/ "ok"(ファイルあり)/ "missing"(見つからない)。"""
    path = resolve_path(value, base_dir)
    if path is None:
        return "none"
    try:
        return "ok" if path.is_file() else "missing"
    except OSError:
        return "missing"


def animation_choices(anim_info=None):
    """
    [(値, 表示名)]。先頭は「(変更しない)」。anim_info は {状態名: 素材が無く待機で代用されるか} (None なら注記なし)。
    登録済みの状態は STATES の順。anim_info にだけある名前は末尾に足す。
    """
    info = dict(anim_info or {})
    names = [n for n in STATES if (not info or n in info)] + [n for n in info if n not in STATES]
    out = [("", "(変更しない)")]
    for n in names:
        label = ANIMATION_LABELS.get(n, n)
        if info.get(n):
            label += "(素材なし: 待機で代用)"
        out.append((n, label))
    return out


def _natural_key(path):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", unicodedata.normalize("NFKC", Path(path).stem).lower())]


def sort_png_paths(paths):
    """名前順(数字は大きさ順: 2.png は 10.png より前)。同じ名前の重複は1つにする。再生順になる。"""
    seen, out = set(), []
    for p in sorted((str(x) for x in paths), key=lambda x: (_natural_key(x), x)):
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def custom_summary(files, base_dir):
    """(枚数, 見つからない枚数, 先頭のファイル名)。files は保存されたパスの一覧。"""
    missing = 0
    for f in files:
        p = resolve_path(f, base_dir)
        try:
            if p is None or not p.is_file():
                missing += 1
        except OSError:
            missing += 1
    return len(files), missing, (Path(files[0]).name if files else "")


class EditSession:
    """編集画面の作業コピー。store.snapshot() を渡して使う。画面は、ここを通して項目を増減・並べ替えする。"""

    def __init__(self, data):
        self.data = data
        self._baseline = to_json_obj(data)

    # ---- 状態 -------------------------------------------------------------
    @property
    def entries(self):
        return self.data.entries

    @property
    def readonly(self):
        return bool(self.data.readonly)

    def dirty(self):
        return to_json_obj(self.data) != self._baseline

    def mark_saved(self):
        self._baseline = to_json_obj(self.data)

    def saved_copy(self):
        """store.update() に渡すコピー(作業コピーそのものは渡さない。保存に失敗しても編集を続けられる)。"""
        return copy_data(self.data)

    # ---- 操作(戻り値は、操作後に選ぶべき位置。できなければ None)--------------------
    def add(self):
        if self.readonly:
            return None
        self.entries.append(Entry(new_id(e.id for e in self.entries), NEW_PROMPT, Reply()))
        return len(self.entries) - 1

    def duplicate(self, i):
        if self.readonly or not self._ok(i):
            return None
        src = copy_data(self.entries[i])
        src.id = new_id(e.id for e in self.entries)
        src.prompt = f"{src.prompt} (コピー)" if src.prompt.strip() else src.prompt
        self.entries.insert(i + 1, src)
        return i + 1

    def remove(self, i):
        """削除して、次に選ぶ位置(無ければ None)を返す。"""
        if self.readonly or not self._ok(i):
            return None
        del self.entries[i]
        return min(i, len(self.entries) - 1) if self.entries else None

    def move(self, i, delta):
        j = i + delta
        if self.readonly or not self._ok(i) or not self._ok(j):
            return None
        self.entries[i], self.entries[j] = self.entries[j], self.entries[i]
        return j

    def _ok(self, i):
        return isinstance(i, int) and 0 <= i < len(self.entries)

    # ---- 会話用カスタムへのファイル割り当て ------------------------------------------
    def custom_files(self, state):
        return list(self.data.custom_files.get(state, []))

    def set_custom_files(self, state, paths):
        """state(例: custom1)に PNG を割り当てる。名前順に並べ直す。空なら割り当てなし。変えられたら True。"""
        if self.readonly or state not in TALK_STATES:
            return False
        files = sort_png_paths(paths)
        if files:
            self.data.custom_files[state] = files
        else:
            self.data.custom_files.pop(state, None)
        return True

    def clear_custom_files(self, state):
        return self.set_custom_files(state, [])

    # ---- 検査 -------------------------------------------------------------
    def issues(self, base_dir=None, known_animations=None):
        return validate_entries(self.entries, base_dir, known_animations)

    @staticmethod
    def errors(issues):
        return [i for i in issues if i.level == "error"]

    @staticmethod
    def for_entry(issues, entry_id):
        return [i for i in issues if i.entry_id == entry_id]
