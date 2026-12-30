# -*- coding: utf-8 -*-
"""
会話データの読み込み・保存(conversation.json)。依存: config, diagnostics, conversation.model。Qt は使わない。

  ・初回(ファイルが無い)は初期データを作って保存する
  ・壊れたJSON・空ファイル・形式不正は、conversation.json.broken-日時 に退避して初期データで続行する
    (利用者のデータを上書きで消さない)
  ・読み込み自体に失敗した(権限・ロック等)ときは、ファイルに一切触れず、その回は読み取り専用で動く
  ・新しい版のファイルは読み取り専用(上書きしない)。古い版は変換し、元を .v<版>.bak に残して保存し直す
  ・保存は一時ファイルに書いてから置き換える(書き込み中に落ちても元のファイルが残る)
  ・どの失敗でも例外を外へ出さない。原因は mascot.log に残し、last_error にも持つ
"""
import json
import os
import shutil
import time
from pathlib import Path

from mascot.config import CONVERSATION_PATH
from mascot.conversation.model import copy_data, default_data, parse, to_json_obj
from mascot.diagnostics import LOG

MAX_LOGGED_PROBLEMS = 20


class ConversationStore:
    def __init__(self, path=None):
        self.path = Path(path) if path else CONVERSATION_PATH
        self.data = default_data()
        self.problems = []          # 読み込み時に見つかった不備(飛ばした項目など)
        self.last_error = ""        # 直近の保存失敗の理由(成功したら空)
        self._listeners = []
        self._backed_up = False

    # ---- 読み込み ---------------------------------------------------------
    def load(self):
        """起動時に呼ぶ。どんな状態のファイルでも例外を出さず、使えるデータを self.data に入れる。"""
        self.problems = []
        p = self.path
        try:
            exists = p.exists()
        except OSError as e:
            return self._unreadable(e)
        if not exists:
            LOG.info("会話データが無いため、初期データを作成します: %s", p)
            self.data = default_data()
            self.save()
            self._notify()
            return self.data
        try:
            text = p.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as e:
            return self._broken(f"文字コードが UTF-8 ではありません({e})")
        except OSError as e:
            return self._unreadable(e)
        try:
            if not text.strip():
                raise ValueError("ファイルが空です")
            data, problems = parse(json.loads(text))
        except ValueError as e:                      # JSONDecodeError も含む
            return self._broken(str(e))
        self.data, self.problems = data, problems
        for msg in problems[:MAX_LOGGED_PROBLEMS]:
            LOG.warning("会話データ: %s", msg)
        if len(problems) > MAX_LOGGED_PROBLEMS:
            LOG.warning("会話データ: ほか %d 件の不備があります", len(problems) - MAX_LOGGED_PROBLEMS)
        if data.migrated_from is not None:
            LOG.info("会話データを version %s から %s へ変換しました", data.migrated_from, data.version)
            self._backup(suffix=f".v{data.migrated_from}.bak")
            self.save()
        self._notify()
        return self.data

    def _broken(self, reason):
        LOG.warning("会話データを読み込めません(%s)。壊れたファイルを退避して初期データで続行します: %s", reason, self.path)
        self.data = default_data()
        if self._quarantine():
            self.save()
        else:
            self.data.readonly = True        # 退避できないなら、上書きして消すことはしない
        self._notify()
        return self.data

    def _unreadable(self, err):
        LOG.error("会話データを開けません(ファイルには触れず、この回は初期データを読み取り専用で使います): %s: %s", self.path, err)
        self.data = default_data()
        self.data.readonly = True
        self.last_error = f"会話データを開けません: {err}"
        self._notify()
        return self.data

    def _quarantine(self):
        stamp = time.strftime("%Y%m%d-%H%M%S")
        for n in range(100):
            dest = self.path.with_name(f"{self.path.name}.broken-{stamp}" + (f"-{n}" if n else ""))
            if not dest.exists():
                break
        try:
            os.replace(self.path, dest)
            LOG.warning("壊れた会話データを退避しました: %s", dest)
            return True
        except OSError as e:
            LOG.error("壊れた会話データを退避できませんでした(上書きしません): %s", e)
            self.last_error = f"壊れた会話データを退避できません: {e}"
            return False

    # ---- 保存 -------------------------------------------------------------
    def _backup(self, suffix=".bak"):
        try:
            if self.path.exists():
                shutil.copy2(self.path, self.path.with_name(self.path.name + suffix))
        except OSError as e:
            LOG.warning("会話データのバックアップを作れませんでした(続行します): %s", e)

    def save(self, data=None):
        """保存する。成功したら True。失敗・読み取り専用なら False(例外は出さない)。"""
        d = data if data is not None else self.data
        if d.readonly or self.data.readonly:
            self.last_error = "読み取り専用のため保存しません"
            LOG.warning("会話データは読み取り専用のため、保存しませんでした")
            return False
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            payload = json.dumps(to_json_obj(d), ensure_ascii=False, indent=2) + "\n"
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if not self._backed_up:                  # この起動で最初に上書きする前に、元を1度だけ控える
                self._backup()
                self._backed_up = True
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except Exception as e:                       # 書けない場所・ディスク満杯・直列化できない値 など
            LOG.error("会話データを保存できませんでした: %s: %s", self.path, e)
            self.last_error = f"保存できませんでした: {e}"
            try:
                tmp.unlink()
            except OSError:
                pass
            return False
        self.last_error = ""
        return True

    # ---- 編集 -------------------------------------------------------------
    def snapshot(self):
        """編集用の作業コピー。"""
        return copy_data(self.data)

    def update(self, data):
        """編集結果を反映して保存する。保存に失敗しても、この起動中は反映する(戻り値は保存の成否)。"""
        data.readonly = self.data.readonly
        self.data = data
        ok = self.save()
        self._notify()
        return ok

    def find(self, entry_id):
        for e in self.data.entries:
            if e.id == entry_id:
                return e
        return None

    # ---- 変更の通知(一覧の更新など)-------------------------------------------
    def add_listener(self, fn):
        self._listeners.append(fn)

    def _notify(self):
        for fn in list(self._listeners):
            try:
                fn()
            except Exception:
                LOG.exception("会話データの変更通知でエラー(続行します)")
