# -*- coding: utf-8 -*-
"""
会話の編集画面(「一覧と詳細」型)。依存: config, diagnostics, conversation(型・検査・編集ロジック)。

  左: セリフ一覧(追加 / 複製 / 削除 / ↑ ↓)    右: ユーザーのセリフ → 返答(テキスト・音声・アニメーション)
  ・作業コピー(store.snapshot())を編集し、「保存」で store.update() する。閉じるだけでは保存しない
  ・検査: error があると保存できない(保存ボタンを押すと理由を表示)。warning は表示のみ
  ・音声はコピーせずパスを参照する。プロジェクト内なら相対パスで保存(to_stored_path)
  ・読み取り専用のときは編集できない(一覧・試し再生は使える)
"""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImageReader
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from mascot.config import ASSET_DIR, AUDIO_EXTS, BASE_DIR, TALK_STATES
from mascot.conversation.editing import EditSession, animation_choices, custom_summary, voice_status
from mascot.conversation.model import Reply, resolve_path, to_stored_path
from mascot.diagnostics import LOG

_VOICE_TEXT = {"none": "(音声なし)", "ok": "✔ ファイルがあります", "missing": "✖ ファイルが見つかりません"}


class ConversationEditor(QDialog):
    def __init__(self, store, controller, anim_info=None, base_dir=BASE_DIR, ref_size=None):
        """
        anim_info: 呼ぶと {アニメ名: 素材が無く待機で代用されるか} を返す関数(startup から注入。ui は animation を import しない)
        ref_size : 呼ぶと待機アニメの元画像サイズ (幅, 高さ) を返す関数(カスタムの画像サイズの確認用。None なら確認しない)
        """
        super().__init__(None)
        self.store = store
        self.controller = controller
        self.base_dir = Path(base_dir)
        self._anim_info = anim_info
        self._ref_size = ref_size
        self.session = EditSession(store.snapshot())
        self._loading = False
        self._previewed = False
        self.setWindowTitle("会話の編集")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setMinimumSize(760, 460)

        root = QVBoxLayout(self)
        self.banner = QLabel("")
        self.banner.setWordWrap(True)
        self.banner.setStyleSheet("color: #b00020;")
        root.addWidget(self.banner)

        body = QHBoxLayout()
        root.addLayout(body, 1)

        # ---- 左: 一覧 ----
        left = QVBoxLayout()
        self.list = QListWidget()
        self.list.setMinimumWidth(220)
        self.list.currentRowChanged.connect(self._on_row)
        left.addWidget(self.list, 1)
        r1 = QHBoxLayout()
        self.btn_add = self._btn("追加", self._add, r1)
        self.btn_dup = self._btn("複製", self._duplicate, r1)
        self.btn_del = self._btn("削除", self._delete, r1)
        left.addLayout(r1)
        r2 = QHBoxLayout()
        self.btn_up = self._btn("↑ 上へ", lambda: self._move(-1), r2)
        self.btn_down = self._btn("↓ 下へ", lambda: self._move(1), r2)
        left.addLayout(r2)
        body.addLayout(left, 1)

        # ---- 右: 詳細 ----
        self.detail = QWidget()
        form = QFormLayout(self.detail)
        self.prompt = QLineEdit()
        self.prompt.setPlaceholderText("ユーザーのセリフ(パネルの一覧に出ます)")
        self.prompt.textChanged.connect(self._on_edit)
        form.addRow("ユーザーのセリフ", self.prompt)

        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("返答のテキスト(吹き出しに出ます。空なら吹き出しなし)")
        self.text.setMinimumHeight(90)
        self.text.textChanged.connect(self._on_edit)
        form.addRow("返答のテキスト", self.text)

        self.voice = QLineEdit()
        self.voice.setReadOnly(True)
        self.voice.setPlaceholderText("(音声なし)")
        vrow = QHBoxLayout()
        vrow.addWidget(self.voice, 1)
        self.btn_browse = self._btn("参照...", self._browse, vrow)
        self.btn_audition = self._btn("試聴", self._audition, vrow)
        self.btn_vclear = self._btn("クリア", self._clear_voice, vrow)
        form.addRow("返答の音声", vrow)
        self.voice_state = QLabel("")
        self.voice_state.setStyleSheet("color: gray;")
        form.addRow("", self.voice_state)

        self.anim = QComboBox()
        self._fill_anim_choices()
        self.anim.currentIndexChanged.connect(self._on_edit)
        form.addRow("返答用カスタムアニメーション", self.anim)

        # カスタム1〜5を選んだときだけ出す: そのカスタムに割り当てる PNG(複数選択・名前順に再生)
        self.react_box = QWidget()
        rb = QVBoxLayout(self.react_box)
        rb.setContentsMargins(0, 0, 0, 0)
        self.react_title = QLabel("")
        self.react_title.setStyleSheet("font-weight: bold;")
        rb.addWidget(self.react_title)
        self.react_state = QLabel("")
        self.react_state.setWordWrap(True)
        rb.addWidget(self.react_state)
        self.react_warn = QLabel("")
        self.react_warn.setWordWrap(True)
        self.react_warn.setStyleSheet("color: #8a6d00;")
        rb.addWidget(self.react_warn)
        rrow = QHBoxLayout()
        self.btn_react_browse = self._btn("PNG画像を選ぶ...", self._browse_custom, rrow)
        self.btn_react_clear = self._btn("割り当てを外す", self._clear_custom, rrow)
        rrow.addStretch(1)
        rb.addLayout(rrow)
        hint = QLabel("※ 選んだ PNG は名前順(001, 002, … 10)に1回だけ再生されます。待機アニメと同じ大きさのキャンバスで作ってください。"
                      "割り当ては、このカスタムを使うすべてのセリフに共通で、「保存」すると反映されます。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray;")
        rb.addWidget(hint)
        form.addRow("", self.react_box)

        self.issue_label = QLabel("")
        self.issue_label.setWordWrap(True)
        form.addRow("", self.issue_label)

        self.btn_preview = QPushButton("試し再生(テキスト・音声・アニメーションを一緒に)")
        self.btn_preview.setAutoDefault(False)
        self.btn_preview.clicked.connect(self._preview)
        form.addRow("", self.btn_preview)
        body.addWidget(self.detail, 2)

        # ---- 下: 保存 / 閉じる ----
        bottom = QHBoxLayout()
        self.status = QLabel("")
        self.status.setWordWrap(True)
        bottom.addWidget(self.status, 1)
        self.btn_save = QPushButton("保存")
        self.btn_save.setAutoDefault(False)
        self.btn_save.clicked.connect(self.save)
        bottom.addWidget(self.btn_save)
        btn_close = QPushButton("閉じる")
        btn_close.setAutoDefault(False)
        btn_close.clicked.connect(self.reject)
        bottom.addWidget(btn_close)
        root.addLayout(bottom)

        self._apply_readonly()
        self._rebuild_list(select=0 if self.session.entries else None)
        self._refresh_state()

    # ---- 部品 -----------------------------------------------------------------
    def _btn(self, label, slot, layout):
        b = QPushButton(label)
        b.setAutoDefault(False)
        b.clicked.connect(lambda _=False: slot())
        layout.addWidget(b)
        return b

    def _info(self):
        try:
            return dict(self._anim_info()) if self._anim_info else {}
        except Exception:
            LOG.exception("アニメーション情報を取得できませんでした")
            return {}

    def _fill_anim_choices(self):
        self.anim.blockSignals(True)
        self.anim.clear()
        for value, label in animation_choices(self._info()):
            self.anim.addItem(label, value)
        self.anim.blockSignals(False)

    def _apply_readonly(self):
        ro = self.session.readonly
        self.prompt.setReadOnly(ro)
        self.text.setReadOnly(ro)
        for w in (self.anim, self.btn_add, self.btn_dup, self.btn_del, self.btn_up, self.btn_down,
                  self.btn_browse, self.btn_vclear, self.btn_save, self.btn_react_browse, self.btn_react_clear):
            w.setEnabled(not ro)
        if ro:
            why = self.store.last_error or "新しい形式のファイル等のため"
            self.banner.setText(f"会話データは読み取り専用です({why})。編集・保存はできません。")

    # ---- 一覧 -----------------------------------------------------------------
    @staticmethod
    def _label(e):
        return e.prompt.strip() or "(セリフ未入力)"

    def _rebuild_list(self, select=None):
        self._loading = True
        self.list.clear()
        for e in self.session.entries:
            self.list.addItem(self._label(e))
        self._loading = False
        if select is not None and 0 <= select < self.list.count():
            self.list.setCurrentRow(select)
        else:
            self._load_current()

    def _row(self):
        r = self.list.currentRow()
        return r if 0 <= r < len(self.session.entries) else None

    def _entry(self):
        r = self._row()
        return self.session.entries[r] if r is not None else None

    def _on_row(self, _):
        if not self._loading:
            self._load_current()

    def _load_current(self):
        """選択中の項目を、右の入力欄へ読み込む。"""
        e = self._entry()
        self._loading = True
        try:
            self.detail.setEnabled(e is not None)
            self.prompt.setText(e.prompt if e else "")
            self.text.setPlainText(e.reply.text if e else "")
            self.voice.setText(e.reply.voice if e else "")
            anim = e.reply.animation if e else ""
            i = self.anim.findData(anim)
            if i < 0:                                   # 登録外の名前も、消さずに見える形で残す
                self.anim.addItem(f"{anim}(未登録)", anim)
                i = self.anim.findData(anim)
            self.anim.setCurrentIndex(i)
        finally:
            self._loading = False
        self._refresh_state()

    # ---- 入力 → 作業コピー -----------------------------------------------------------
    def _on_edit(self, *_):
        if self._loading:
            return
        e = self._entry()
        if e is None or self.session.readonly:
            return
        e.prompt = self.prompt.text()
        e.reply.text = self.text.toPlainText()
        e.reply.animation = self.anim.currentData() or ""
        item = self.list.item(self._row())
        if item is not None:
            item.setText(self._label(e))
        self._refresh_state()

    def _refresh_state(self):
        """検査結果・音声の状態・ボタンの有効/無効・未保存の表示を更新する。"""
        e = self._entry()
        ro = self.session.readonly
        r = self._row()
        n = len(self.session.entries)
        self.btn_dup.setEnabled(not ro and e is not None)
        self.btn_del.setEnabled(not ro and e is not None)
        self.btn_up.setEnabled(not ro and r is not None and r > 0)
        self.btn_down.setEnabled(not ro and r is not None and r < n - 1)
        self.btn_audition.setEnabled(e is not None and bool(e.reply.voice.strip()))
        self.btn_preview.setEnabled(e is not None)
        self.voice_state.setText(_VOICE_TEXT[voice_status(e.reply.voice, self.base_dir)] if e else "")
        self._refresh_custom_box()
        issues = self.session.issues(self.base_dir, list(self._info()) or None)
        mine = self.session.for_entry(issues, e.id) if e else []
        if mine:
            self.issue_label.setText("\n".join(("【エラー】" if i.level == "error" else "【注意】") + i.message for i in mine))
            self.issue_label.setStyleSheet("color: #b00020;" if any(i.level == "error" for i in mine) else "color: #8a6d00;")
        else:
            self.issue_label.setText("")
        errs = len(self.session.errors(issues))
        parts = []
        if self.session.dirty():
            parts.append("未保存の変更があります")
        if errs:
            parts.append(f"エラー {errs} 件(解消するまで保存できません)")
        self.status.setText(" / ".join(parts))

    # ---- 一覧の操作 -----------------------------------------------------------------
    def _add(self):
        i = self.session.add()
        if i is not None:
            self._rebuild_list(select=i)
            self.prompt.setFocus()
            self.prompt.selectAll()

    def _duplicate(self):
        r = self._row()
        i = self.session.duplicate(r) if r is not None else None
        if i is not None:
            self._rebuild_list(select=i)

    def _delete(self):
        e, r = self._entry(), self._row()
        if e is None:
            return
        ans = QMessageBox.question(self, "削除の確認", f"「{self._label(e)}」を削除しますか?\n(「保存」するまでは、ファイルは変わりません)",
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                   QMessageBox.StandardButton.No)
        if ans != QMessageBox.StandardButton.Yes:
            return
        nxt = self.session.remove(r)
        self._rebuild_list(select=nxt)
        self._refresh_state()

    def _move(self, delta):
        r = self._row()
        j = self.session.move(r, delta) if r is not None else None
        if j is not None:
            self._rebuild_list(select=j)

    # ---- 音声 -----------------------------------------------------------------------
    def _start_dir(self):
        e = self._entry()
        if e is not None and e.reply.voice.strip():
            p = resolve_path(e.reply.voice, self.base_dir)
            if p is not None and p.parent.is_dir():
                return str(p.parent)
        talk = ASSET_DIR / "voices" / "talk"
        for d in (talk, ASSET_DIR / "voices", self.base_dir):
            if d.is_dir():
                return str(d)
        return str(self.base_dir)

    def _browse(self):
        e = self._entry()
        if e is None or self.session.readonly:
            return
        exts = " ".join(f"*{x}" for x in sorted(AUDIO_EXTS))
        path, _ = QFileDialog.getOpenFileName(self, "返答の音声ファイルを選ぶ", self._start_dir(),
                                              f"音声ファイル ({exts});;すべてのファイル (*)")
        if not path:
            return
        e.reply.voice = to_stored_path(path, self.base_dir)      # コピーせずパスを参照(プロジェクト内は相対)
        self._loading = True
        self.voice.setText(e.reply.voice)
        self._loading = False
        self._refresh_state()

    def _clear_voice(self):
        e = self._entry()
        if e is None or self.session.readonly:
            return
        e.reply.voice = ""
        self._loading = True
        self.voice.setText("")
        self._loading = False
        self._refresh_state()

    def _audition(self):
        e = self._entry()
        if e is not None and e.reply.voice.strip():
            self._previewed = True
            self.controller.preview(Reply(voice=e.reply.voice))     # 音声だけを鳴らす

    def _preview(self):
        e = self._entry()
        if e is not None:
            self._previewed = True
            self.controller.preview(Reply(text=e.reply.text, voice=e.reply.voice, animation=e.reply.animation))

    # ---- カスタムの PNG 割り当て --------------------------------------------------
    def _slot(self):
        """いま選ばれているアニメが会話用カスタムなら、その名前(custom1 など)。違えば None。"""
        s = self.anim.currentData()
        return s if s in TALK_STATES else None

    def _refresh_custom_box(self):
        slot = self._slot() if self._entry() is not None else None
        self.react_box.setVisible(slot is not None)
        if slot is None:
            return
        n = TALK_STATES.index(slot) + 1
        self.react_title.setText(f"カスタム{n}に割り当てるアニメーション(PNG連番)")
        files = self.session.custom_files(slot)
        if files:
            total, missing, first = custom_summary(files, self.base_dir)
            text = f"{total}枚を割り当て中(先頭: {first})"
            if missing:
                text += f" / 見つからないファイルが {missing} 枚あります"
        else:
            text = f"割り当てなし(assets/{slot}/ の素材があればそれを、無ければ待機アニメで代用)"
        if files != list(self.store.data.custom_files.get(slot, [])):
            text += "\n(未保存: 「保存」すると、試し再生や実際の返答に反映されます)"
        self.react_state.setText(text)
        self.react_warn.setText("\n".join(self._custom_warnings(files)))
        self.btn_react_clear.setEnabled(not self.session.readonly and bool(files))

    def _custom_warnings(self, files):
        """画像サイズの確認(ヘッダだけ読む)。サイズがそろっていない・待機アニメと縦横比が違うときに知らせる。"""
        sizes = set()
        for f in files[:200]:
            p = resolve_path(f, self.base_dir)
            try:
                sz = QImageReader(str(p)).size() if p is not None else None
            except Exception:
                sz = None
            if sz is not None and sz.isValid():
                sizes.add((sz.width(), sz.height()))
        out = []
        if len(sizes) > 1:
            out.append("【注意】画像のサイズがそろっていません(コマごとに大きさがぶれて見えます)")
        if sizes and self._ref_size is not None:
            try:
                ref = self._ref_size()
            except Exception:
                ref = None
            if ref:
                w, h = sorted(sizes)[0]
                if abs((w / h) - (ref[0] / ref[1])) > 0.02 * (ref[0] / ref[1]):
                    out.append(f"【注意】待機アニメ({ref[0]}×{ref[1]})と縦横比が違います(大きさや位置がずれて見えます)")
        return out

    def _custom_start_dir(self, slot):
        files = self.session.custom_files(slot)
        if files:
            p = resolve_path(files[0], self.base_dir)
            if p is not None and p.parent.is_dir():
                return str(p.parent)
        for d in (ASSET_DIR / slot, ASSET_DIR, self.base_dir):
            if d.is_dir():
                return str(d)
        return str(self.base_dir)

    def _browse_custom(self):
        slot = self._slot()
        if slot is None or self.session.readonly:
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "カスタムに使う PNG 画像を選ぶ(複数選択)", self._custom_start_dir(slot),
                                                "PNG画像 (*.png)")
        if not paths:
            return
        self.session.set_custom_files(slot, [to_stored_path(p, self.base_dir) for p in paths])   # コピーせず参照・名前順
        self._refresh_state()

    def _clear_custom(self):
        slot = self._slot()
        if slot is None or self.session.readonly:
            return
        self.session.clear_custom_files(slot)
        self._refresh_state()

    def _refresh_anim_labels(self):
        """保存後など、素材の有無が変わったときに、選択肢の表示(「待機で代用」の注記)を更新する。選択は保つ。"""
        cur = self.anim.currentData() or ""
        self._loading = True
        try:
            self._fill_anim_choices()
            i = self.anim.findData(cur)
            if i < 0:
                self.anim.addItem(f"{cur}(未登録)", cur)
                i = self.anim.findData(cur)
            self.anim.setCurrentIndex(i)
        finally:
            self._loading = False

    # ---- 保存 / 閉じる ----------------------------------------------------------------
    def save(self):
        """検査 → error があれば止める。なければ store.update() で保存。成功したら True。"""
        if self.session.readonly:
            return False
        issues = self.session.issues(self.base_dir, list(self._info()) or None)
        errs = self.session.errors(issues)
        if errs:
            QMessageBox.warning(self, "保存できません", "次のエラーを直してください。\n\n" + "\n".join("・" + i.message for i in errs))
            return False
        ok = self.store.update(self.session.saved_copy())
        if not ok:
            QMessageBox.warning(self, "保存に失敗しました",
                                (self.store.last_error or "原因不明") + "\n\n(今回の起動中は変更が反映されます。もう一度「保存」を試せます)")
            self._refresh_state()
            return False
        self.session.mark_saved()
        self._refresh_anim_labels()
        self._refresh_state()
        warns = [i for i in issues if i.level == "warning"]
        self.status.setText("保存しました" + (f"(注意 {len(warns)} 件)" if warns else ""))
        return True

    def reject(self):
        """Esc・閉じるボタン・×(×は QDialog.closeEvent が reject を呼ぶ)。未保存なら確認する。"""
        if self.session.dirty() and not self.session.readonly:
            ans = QMessageBox.question(self, "閉じる", "保存していない変更があります。保存せずに閉じますか?",
                                       QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                       QMessageBox.StandardButton.No)
            if ans != QMessageBox.StandardButton.Yes:
                return
        if self._previewed:                 # 試し再生を残さない
            try:
                self.controller.cancel(stop_voice=True)
            except Exception:
                LOG.exception("試し再生の停止に失敗しました")
        super().reject()
