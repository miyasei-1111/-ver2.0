# -*- coding: utf-8 -*-
"""起動の進行役。読み込み画面 → 素材の優先読み込み → 音声初期化 → キャラクター表示。依存: 下位の全モジュール(ここが組み立て役)。"""

import time

from PySide6.QtCore import Qt, QObject, QTimer
from PySide6.QtWidgets import QApplication

from mascot.animation.sprites import Sprites
from mascot.audio.voice import VoicePlayer
from mascot.conversation.controller import ConversationController
from mascot.config import BASE_DIR, TALK_STATES
from mascot.conversation.model import resolve_custom_files
from mascot.conversation.store import ConversationStore
from mascot.diagnostics import LOG
from mascot.imaging.store import StoreSignals
from mascot.startup.conversation_wiring import wire_conversation
from mascot.startup.loading_window import LoadingWindow
from mascot.surfaces.walkways import create_walk_surfaces
from mascot.system.memory import process_memory_mb
from mascot.ui.conversation_editor import ConversationEditor
from mascot.ui.conversation_panel import ConversationPanel
from mascot.ui.character import Character
from mascot.ui.speech_bubble import SpeechBubble


STARTUP_TIMEOUT_SEC = 20.0   # 起動読み込みの最大待ち時間(超えたら素材が揃わなくても表示する)


LOADING_MIN_SEC = 0.5        # 「読み込み中」画面を最低これだけ表示する(一瞬で消えないように)


class Bootstrap(QObject):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.t0 = time.monotonic()
        self.signals = StoreSignals()
        self.loading = LoadingWindow()
        self.sprites = None
        self.voice = None
        self.character = None
        self.surfaces = None          # ウィンドウ上の歩行(使えない環境では無効のまま)
        self.conversation_store = None   # 会話データ(読み込めなくても会話機能なしで続行)
        self.conversation = None
        self.bubble = None                # 吹き出し(作れなくても会話機能は続行)
        self.conv_panel = None            # 会話パネル
        self._editor_open = False
        self._finished = False
        self._aborted = False
        self._down = False
        self._finish_timer = None
        self._poll = QTimer(self)
        self._poll.setInterval(100)
        self._poll.timeout.connect(self._check_ready)

    def start(self):
        self.loading.abort_requested.connect(self.abort)
        self.signals.progress.connect(self._on_progress, type=Qt.ConnectionType.QueuedConnection)
        self.loading.show()
        self.loading.raise_()
        # 画面が描画されてから重い処理に入る(イベントループに一度戻す)
        QTimer.singleShot(30, self._step_sprites)

    def _step_sprites(self):
        if self._aborted:
            return
        try:
            self.sprites = Sprites(self.cfg["scale"], self.cfg, signals=self.signals)
        except Exception:
            LOG.exception("素材の準備に失敗しました。簡易キャラで続行します")
            self.sprites = Sprites(self.cfg["scale"], self.cfg, use_assets=False,
                                   signals=self.signals)
        self.sprites.begin_startup()           # 読み込みスレッドが動き出す
        d, t = self.sprites.store.startup_state()
        self.loading.set_progress(d, t)
        QTimer.singleShot(0, self._step_voice)

    def _step_voice(self):
        if self._aborted:
            return
        self.voice = VoicePlayer(self.cfg["volume"])   # 読み込みスレッドと並行して初期化
        self._poll.start()
        self._check_ready()

    def _on_progress(self, done, total):
        if not self._finished and not self._aborted:
            self.loading.set_progress(done, total)
            self._check_ready()

    def _ready(self):
        if self.sprites is None or self.voice is None:
            return False
        done, total = self.sprites.store.startup_state()
        return done >= total

    def _check_ready(self):
        if self._finished or self._aborted or self.sprites is None or self.voice is None:
            return
        elapsed = time.monotonic() - self.t0
        timed_out = elapsed > STARTUP_TIMEOUT_SEC
        if not (self._ready() or timed_out):
            return
        if timed_out and not self._ready():
            LOG.warning("起動の読み込みが %.0f 秒を超えたため、揃っていない分は後から読み込みます",
                        STARTUP_TIMEOUT_SEC)
        remain = LOADING_MIN_SEC - elapsed      # 読み込み画面が一瞬で消えないように
        if remain > 0:
            if self._finish_timer is None:
                self._finish_timer = QTimer(self)
                self._finish_timer.setSingleShot(True)
                self._finish_timer.timeout.connect(self._finish)
                self._finish_timer.start(int(remain * 1000) + 10)
            return
        self._finish()

    def _finish(self):
        if self._finished or self._aborted:
            return
        self._finished = True
        self._poll.stop()
        try:
            self.surfaces = create_walk_surfaces(self.cfg)   # 失敗しても画面下端の歩行は動く
            self.surfaces.start()
        except Exception:
            LOG.exception("ウィンドウ上の歩行を初期化できませんでした(画面下端のみ歩きます)")
            self.surfaces = None
        try:
            self.conversation_store = ConversationStore()
            self.conversation_store.load()               # 無い・壊れていても、初期データ等で続行する
            self._apply_custom_files()                 # Character を作る前に、カスタムへ割り当てた PNG を反映(画面に出る前なので目立たない)
            self.conversation_store.add_listener(self._apply_custom_files)     # 以後は、編集画面で保存するたびに反映
            self.conversation = ConversationController(self.conversation_store)
        except Exception:
            LOG.exception("会話データを準備できませんでした(会話機能なしで続行します)")
            self.conversation_store = self.conversation = None
        try:
            self.character = Character(self.cfg, self.sprites, self.voice, self.surfaces, self.conversation)
            self.character.show()
            self.character.play_start()
        except Exception:
            LOG.exception("キャラクターの表示に失敗しました")
            QApplication.quit()
            return
        if self.conversation is not None:
            self._setup_conversation()
        LOG.info("起動完了: %.2f 秒 / メモリ %.0f MB / %s", time.monotonic() - self.t0,
                 process_memory_mb(), self.sprites.store.stats())
        # キャラクターが表示された「後」で読み込み画面を閉じる(空白の時間を作らない)
        self.loading.raise_()
        QTimer.singleShot(250, self.loading.close)

    def _setup_conversation(self):
        """会話機能の画面(吹き出し・パネル・編集)を作ってつなぐ。どれが失敗してもアプリは続行する。"""
        try:
            self.bubble = SpeechBubble(self.character)
            self.character.bubble = self.bubble
        except Exception:
            LOG.exception("吹き出しを作れませんでした(テキストは表示されませんが続行します)")
            self.bubble = None
        try:
            wire_conversation(self.conversation, self.character, self.voice, self.sprites, bubble=self.bubble)
        except Exception:
            LOG.exception("会話機能をつなげませんでした(会話機能なしで続行します)")
            self.conversation = None
            self.character.conversation = None
            return
        try:
            self.conv_panel = ConversationPanel(self.conversation_store, self.conversation, self.open_editor)
            self.character.conversation_ui = self.conv_panel.open_panel
            self.character.conversation_editor_ui = self.open_editor
        except Exception:
            LOG.exception("会話パネルを作れませんでした(右クリックの「会話...」は出ません)")
            self.conv_panel = None

    def _apply_custom_files(self):
        """会話データの custom_files(カスタム1〜5に割り当てた PNG)を、Sprites に反映する。失敗しても続行。"""
        try:
            if self.sprites is None or self.conversation_store is None:
                return
            resolved = resolve_custom_files(self.conversation_store.data.custom_files, BASE_DIR)
            overrides = {s: [] for s in TALK_STATES}                    # 割り当てのない状態は、既定の素材に戻す
            for state, (ok, missing) in resolved.items():
                if state not in TALK_STATES:
                    LOG.warning("会話: 割り当て先「%s」は会話用カスタムではないため無視しました", state)
                    continue
                if missing:
                    LOG.warning("会話: %s に割り当てたファイルのうち %d 枚が見つからない・PNG ではないため飛ばしました(例: %s)",
                                state, len(missing), missing[0])
                overrides[state] = ok
            changed = self.sprites.apply_overrides(overrides)
            if changed:
                LOG.info("会話: カスタムの素材を差し替えました: %s", ", ".join(changed))
        except Exception:
            LOG.exception("カスタムの素材を反映できませんでした(以前の素材のまま続行します)")

    def _ref_size(self):
        """待機アニメの元画像サイズ(編集画面の縦横比の確認用)。"""
        return self.sprites.anims["idle"].ref_size()

    def _anim_info(self):
        """{アニメ名: 素材が無く待機で代用されるか}(編集画面の選択肢と検査用。ui は animation を知らないのでここで渡す)。"""
        return {name: bool(a.fallback) for name, a in self.sprites.anims.items()}

    def open_editor(self):
        """会話の編集画面を開く(パネルの「編集...」/ 設定画面の「会話の編集...」から)。同時に2つは開かない。"""
        if self._editor_open or self.conversation_store is None or self.conversation is None:
            return
        self._editor_open = True
        try:
            dlg = ConversationEditor(self.conversation_store, self.conversation, self._anim_info, ref_size=self._ref_size)
            dlg.exec()
        except Exception:
            LOG.exception("会話の編集画面でエラー")
        finally:
            self._editor_open = False

    def abort(self):
        """読み込み中の終了(読み込み画面の右クリック / Esc)。"""
        if self._aborted or self._finished:
            return
        self._aborted = True
        self._poll.stop()
        self.shutdown()
        self.loading.close()
        QTimer.singleShot(0, QApplication.quit)

    def shutdown(self):
        """読み込みスレッドと音声を止める(何度呼んでも安全)。"""
        if self._down:
            return
        self._down = True
        self._poll.stop()
        try:
            if self.conversation is not None:
                self.conversation.cancel(stop_voice=True)
            if self.bubble is not None:
                self.bubble.hide_text()
            if self.conv_panel is not None:
                self.conv_panel.close()
            if self.surfaces is not None:
                self.surfaces.stop()
            if self.sprites is not None:
                self.sprites.shutdown()
            if self.voice is not None:
                self.voice.stop()
        except Exception:
            LOG.exception("終了処理でエラー")
