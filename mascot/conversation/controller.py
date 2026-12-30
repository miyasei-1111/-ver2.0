# -*- coding: utf-8 -*-
"""
「話す」の司令塔。選ばれたセリフの返答を、テキスト(吹き出し)・音声・アニメーションで連動させる。
依存: config, diagnostics, conversation.model。Qt も Character も知らない(画面・音声・アニメは「ポート」として注入される)。

  ・テキスト → アニメーション → 音声 の順に開始する。それぞれ独立して失敗でき、1つ失敗しても残りは続ける
  ・音声ファイルが無い/再生できないときは、ログに残してテキストとアニメーションだけで続ける
  ・会話の途中で別のセリフが選ばれたら、前の返答を置き換える(終了処理は二重に走らない)
  ・終了は update() が決める(Character の tick から毎フレーム呼ぶ。既存の *_until と同じ時計)。
    音声がまだ鳴っていれば、上限までテキスト・アニメーションの表示を延ばす。
    返答アニメ(1回だけ再生のもの)が最後まで再生されていなければ、それが終わるまで(上限まで)延ばす
  ・GUIスレッドからだけ使う(スレッドは使わない)
"""
import time
from dataclasses import dataclass
from typing import Callable, Iterable, Optional

from mascot.config import BASE_DIR
from mascot.conversation.model import Reply, resolve_path
from mascot.diagnostics import LOG


@dataclass
class TalkPorts:
    """画面・音声・アニメーションへの出口。使わないものは None のままでよい。"""
    show_text: Optional[Callable[[str], None]] = None               # 吹き出しに表示
    hide_text: Optional[Callable[[], None]] = None                  # 吹き出しを消す
    start_animation: Optional[Callable[[str, float], None]] = None  # (アニメ名, 終了時刻[monotonic])
    extend_animation: Optional[Callable[[float], None]] = None      # 終了時刻を延ばす
    end_animation: Optional[Callable[[], None]] = None
    play_voice: Optional[Callable[[str], bool]] = None              # 音声ファイルを再生。始められたら True
    stop_voice: Optional[Callable[[], None]] = None
    voice_busy: Optional[Callable[[], bool]] = None                 # 音声が再生中か
    known_animations: Optional[Callable[[], Iterable[str]]] = None  # 登録済みアニメ名
    animation_end: Optional[Callable[[], Optional[float]]] = None   # 再生中の返答アニメが終わる時刻[monotonic]。ループ・素材なし等で分からなければ None


@dataclass
class _Talk:
    entry_id: Optional[str]
    started: float
    ends_at: float
    hard_deadline: float
    text_shown: bool = False
    anim_started: bool = False
    voice_started: bool = False


class ConversationController:
    MIN_TALK_SEC = 2.0          # 最低でもこれだけは表示する
    BASE_SEC = 1.5              # テキストの表示時間 = BASE_SEC + SEC_PER_CHAR × 文字数
    SEC_PER_CHAR = 0.12
    MAX_TALK_SEC = 15.0         # テキストだけで延ばす上限
    VOICE_EXTRA_SEC = 30.0      # 音声が鳴り続けている間に延ばせる上限(止まらない音声への保険)
    VOICE_POLL_SEC = 0.25       # 音声の終了待ちの確認間隔
    ANIM_END_MARGIN_SEC = 0.2   # 返答アニメが終わってから、最後のコマを見せておく時間
    DEBOUNCE_SEC = 0.3          # 同じセリフの二重クリック(ダブルクリック等)を無視する間隔

    def __init__(self, store, ports=None, clock=time.monotonic, base_dir=BASE_DIR):
        self.store = store
        self.ports = ports or TalkPorts()
        self._clock = clock
        self._base_dir = base_dir
        self._talk = None
        self._warned = set()            # 同じ不備のログを繰り返さない
        store.add_listener(self._warned.clear)

    # ---- 状態 -------------------------------------------------------------
    @property
    def active(self):
        return self._talk is not None

    @property
    def current_entry_id(self):
        return self._talk.entry_id if self._talk else None

    # ---- 操作 -------------------------------------------------------------
    def say(self, entry_id):
        """セリフ(entry_id)に対する返答を始める。始められたら True。"""
        entry = self.store.find(entry_id)
        if entry is None:
            LOG.warning("会話: セリフが見つかりません(id=%s)", entry_id)
            return False
        t = self._talk
        if t is not None and t.entry_id == entry_id and self._clock() - t.started < self.DEBOUNCE_SEC:
            return False
        return self._start(entry.reply, entry_id)

    def preview(self, reply):
        """編集画面の試し再生。保存済みのセリフでなくてもよい。"""
        return self._start(reply, None)

    def update(self):
        """毎フレーム呼ぶ(軽い)。表示時間が過ぎていたら、返答を終える。"""
        t = self._talk
        if t is None:
            return
        now = self._clock()
        if now < t.ends_at:
            return
        if t.voice_started and now < t.hard_deadline and self._voice_busy():
            t.ends_at = now + self.VOICE_POLL_SEC          # 音声が鳴っている間は表示を保つ
            if t.anim_started:
                self._call("アニメーションの延長", self.ports.extend_animation, t.ends_at)
            return
        if t.anim_started and now < t.hard_deadline and self.ports.animation_end is not None:
            end = self._call("アニメーションの終了時刻の確認", self.ports.animation_end)
            if end is not None and end > now:              # 返答アニメがまだ最後まで再生されていなければ、終わるまで延ばす
                t.ends_at = min(end + self.ANIM_END_MARGIN_SEC, t.hard_deadline)
                self._call("アニメーションの延長", self.ports.extend_animation, t.ends_at)
                return
        self._finish(t)

    def cancel(self, stop_voice=False):
        """返答を打ち切る(ドラッグされた・終了するなど)。"""
        t = self._talk
        if t is None:
            return False
        self._finish(t)
        if stop_voice and t.voice_started:
            self._call("音声の停止", self.ports.stop_voice)
        return True

    # ---- 内部 -------------------------------------------------------------
    def _call(self, label, fn, *args):
        """ポートを呼ぶ。失敗しても例外を外へ出さず、原因をログに残して続ける。"""
        if fn is None:
            return None
        try:
            return fn(*args)
        except Exception:
            LOG.exception("会話: %sに失敗しました(続行します)", label)
            return None

    def _warn_once(self, key, msg, *args):
        if key not in self._warned:
            self._warned.add(key)
            LOG.warning(msg, *args)

    def _voice_busy(self):
        return bool(self._call("音声の再生状態の確認", self.ports.voice_busy))

    def _duration(self, text):
        if not text:
            return self.MIN_TALK_SEC
        return min(self.MAX_TALK_SEC, max(self.MIN_TALK_SEC, self.BASE_SEC + self.SEC_PER_CHAR * len(text)))

    def _start(self, reply, entry_id):
        text = (reply.text or "").strip()
        voice = (reply.voice or "").strip()
        anim = (reply.animation or "").strip()
        if not (text or voice or anim):
            LOG.info("会話: 返答が空のため何もしません")
            return False
        p = self.ports
        now = self._clock()
        duration = self._duration(text)
        prev = self._talk
        t = _Talk(entry_id, now, now + duration, now + max(duration, self.MAX_TALK_SEC) + self.VOICE_EXTRA_SEC)
        self._talk = t                                   # 先に置き換える(途中の失敗や再入でも状態が一貫する)

        if text:                                         # 1) テキスト
            self._call("吹き出しの表示", p.show_text, text)
            t.text_shown = True
        if anim:                                         # 2) アニメーション
            known = self._call("登録アニメの取得", p.known_animations) if p.known_animations else None
            if known is not None and anim not in set(known):
                self._warn_once(("anim", anim), "会話: アニメーション「%s」は登録されていないため、変更せずに続けます", anim)
            else:
                self._call("アニメーションの開始", p.start_animation, anim, t.ends_at)
                t.anim_started = p.start_animation is not None
        if voice:                                        # 3) 音声
            path = resolve_path(voice, self._base_dir)
            try:
                found = path is not None and path.is_file()
            except OSError:
                found = False
            if not found:
                self._warn_once(("voice", voice), "会話: 音声ファイルが見つかりません(テキストとアニメーションだけで続けます): %s", voice)
            else:
                ok = self._call("音声の再生", p.play_voice, str(path))
                t.voice_started = bool(ok)
                if not ok and p.play_voice is not None:
                    self._warn_once(("voicefail", voice), "会話: 音声を再生できませんでした(続けます): %s", voice)

        if prev is not None:                             # 前の返答で出していて、今回は出さないものを片付ける
            if prev.text_shown and not t.text_shown:
                self._call("吹き出しの消去", p.hide_text)
            if prev.anim_started and not t.anim_started:
                self._call("アニメーションの終了", p.end_animation)
        return True

    def _finish(self, t):
        if self._talk is t:
            self._talk = None                            # 先に状態を空にする(ポート内から say されても安全)
        if t.text_shown:
            self._call("吹き出しの消去", self.ports.hide_text)
        # 吹き出しの消去の中から say された場合、新しい返答がアニメーションを引き継いでいる。
        # 古い返答の終了処理で、新しい返答のアニメーションを止めてはいけない
        if t.anim_started and not (self._talk is not None and self._talk.anim_started):
            self._call("アニメーションの終了", self.ports.end_animation)
