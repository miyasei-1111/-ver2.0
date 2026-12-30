# -*- coding: utf-8 -*-
"""
会話パネル(右クリック「会話...」)。非モーダル。依存: config, diagnostics, conversation(型・絞り込み)。

  ・セリフの一覧(検索欄で絞り込み)。ダブルクリック / Enter / 「話す」ボタンで、そのセリフの返答を始める
  ・開いたまま、続けて別のセリフを選べる(返答中に選ぶと置き換わる)
  ・編集内容の保存(ConversationStore の変更通知)で一覧を自動更新する
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QDialog,
)

from mascot.conversation.editing import filter_entries
from mascot.diagnostics import LOG


class ConversationPanel(QDialog):
    def __init__(self, store, controller, open_editor=None):
        super().__init__(None)
        self.store = store
        self.controller = controller
        self.open_editor = open_editor            # 編集画面を開く関数(None なら「編集...」を出さない)
        self.setWindowTitle("会話")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setMinimumSize(320, 380)
        lay = QVBoxLayout(self)

        self.search = QLineEdit()
        self.search.setPlaceholderText("検索(セリフ・返答の一部。空白で複数語)")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh)
        self.search.returnPressed.connect(self._say_current)
        lay.addWidget(self.search)

        self.list = QListWidget()
        self.list.itemActivated.connect(self._on_activated)     # ダブルクリック / Enter
        lay.addWidget(self.list, 1)

        self.note = QLabel("")
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color: gray;")
        lay.addWidget(self.note)

        row = QHBoxLayout()
        self.btn_say = QPushButton("話す")
        self.btn_say.setDefault(True)
        self.btn_say.clicked.connect(self._say_current)
        row.addWidget(self.btn_say)
        if open_editor is not None:
            btn_edit = QPushButton("編集...")
            btn_edit.setAutoDefault(False)
            btn_edit.clicked.connect(self._edit)
            row.addWidget(btn_edit)
        row.addStretch(1)
        btn_close = QPushButton("閉じる")
        btn_close.setAutoDefault(False)
        btn_close.clicked.connect(self.close)
        row.addWidget(btn_close)
        lay.addLayout(row)

        store.add_listener(self.refresh)
        self.refresh()

    # ---- 一覧 -----------------------------------------------------------------
    def _selected_id(self):
        it = self.list.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it is not None else None

    def refresh(self, *_):
        """一覧を作り直す(選択は id で引き継ぐ)。"""
        try:
            keep = self._selected_id()
            entries = self.store.data.entries
            shown = filter_entries(entries, self.search.text())
            self.list.clear()
            for e in shown:
                it = QListWidgetItem(e.prompt)
                it.setData(Qt.ItemDataRole.UserRole, e.id)
                tip = e.reply.text or ("(音声のみ)" if e.reply.voice else "(アニメーションのみ)")
                it.setToolTip(tip)
                self.list.addItem(it)
                if e.id == keep:
                    self.list.setCurrentItem(it)
            if self.list.currentItem() is None and self.list.count():
                self.list.setCurrentRow(0)
            if not entries:
                self.note.setText("セリフがありません。「編集...」から追加してください。")
            elif not shown:
                self.note.setText("該当するセリフがありません。")
            elif self.store.data.readonly:
                self.note.setText("会話データは読み取り専用です(編集しても保存されません)。")
            else:
                self.note.setText("")
            self.btn_say.setEnabled(bool(shown))
        except Exception:
            LOG.exception("会話パネルの一覧を更新できませんでした")

    # ---- 操作 -----------------------------------------------------------------
    def _on_activated(self, item):
        self._say(item.data(Qt.ItemDataRole.UserRole))

    def _say_current(self):
        self._say(self._selected_id())

    def _say(self, entry_id):
        if entry_id is None:
            return
        try:
            self.controller.say(entry_id)
        except Exception:
            LOG.exception("会話: 話せませんでした")

    def _edit(self):
        try:
            self.open_editor()
        except Exception:
            LOG.exception("会話の編集画面を開けませんでした")

    def open_panel(self):
        """メニューから呼ばれる。すでに開いていれば前面へ出す。"""
        self.refresh()
        self.show()
        self.raise_()
        self.activateWindow()
        self.search.setFocus()
