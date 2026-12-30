# -*- coding: utf-8 -*-
"""
吹き出し(返答のテキスト表示)。依存: config, diagnostics のみ。Character は「頭上の位置を読む」だけで、型としては import しない。

  ・別ウィンドウ(Tool + Frameless + StaysOnTop)。フォーカスを奪わず、マウスは素通し(クリックは後ろへ届く)
  ・Character の頭上に追従し、画面の使える範囲に収める
  ・自分では消えない(表示時間は ConversationController が決め、hide_text で消す)
  ・自プロセスのウィンドウなので、他のウィンドウの上を歩く機能の足場には入らない(取得側で自プロセスを除外)
"""
from PySide6.QtCore import QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QLabel, QWidget

from mascot.diagnostics import LOG


class SpeechBubble(QWidget):
    MAX_TEXT_W = 280        # 文字部分の最大幅(これを超えたら折り返す)
    MARGIN = 10             # 文字と枠の間
    TAIL = 12               # 下向きのしっぽの高さ
    RADIUS = 10
    GAP = 2                 # キャラクターの頭とのすきま
    FOLLOW_MS = 30          # 追従の間隔

    def __init__(self, character):
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool |
                 Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowTransparentForInput)
        super().__init__(None, flags)
        self.character = character
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.label = QLabel(self)
        self.label.setTextFormat(Qt.TextFormat.PlainText)      # セリフ中の < > などを書式として解釈しない
        self.label.setWordWrap(True)
        self.label.setStyleSheet("color: #222222; background: transparent;")
        self._tail_x = 0
        self._timer = QTimer(self)
        self._timer.setInterval(self.FOLLOW_MS)
        self._timer.timeout.connect(self.reposition)

    # ---- 表示 / 消去(TalkPorts から呼ばれる)----------------------------------
    def show_text(self, text):
        text = (text or "").strip()
        if not text:
            self.hide_text()
            return
        fm = QFontMetrics(self.label.font())
        w = max(fm.horizontalAdvance(line) for line in text.split("\n")) + 4
        w = max(24, min(self.MAX_TEXT_W, w))
        self.label.setText(text)
        self.label.setFixedWidth(w)
        h = max(self.label.heightForWidth(w), fm.height())
        self.label.setFixedSize(w, h)
        m = self.MARGIN
        self.label.move(m, m)
        self.resize(w + 2 * m, h + 2 * m + self.TAIL)
        self.reposition()
        self.show()
        self.raise_()
        self._timer.start()
        self.update()

    def hide_text(self):
        self._timer.stop()
        self.hide()

    # ---- 位置(Character の頭上。画面の使える範囲に収める)------------------------------
    def reposition(self):
        try:
            p = self.character
            head_x = p.x() + p.width() / 2                  # キャラクターの中心
            head_y = p.y() + getattr(p, "pad_top", 0)       # キャラクターの頭(上の透明余白を除く)
            scr = QGuiApplication.screenAt(self._point(head_x, head_y)) or QGuiApplication.primaryScreen()
            a = scr.availableGeometry()
            x = round(head_x - self.width() / 2)
            y = round(head_y - self.height() - self.GAP)
            x = max(a.x(), min(x, a.x() + a.width() - self.width()))
            y = max(a.y(), min(y, a.y() + a.height() - self.height()))
            self.move(x, y)
            tail = head_x - x                               # しっぽは、画面端で寄せられてもキャラクターの方を向く
            lo = self.RADIUS + 6
            hi = self.width() - self.RADIUS - 6
            new_tail = int(max(lo, min(tail, hi)))
            if new_tail != self._tail_x:
                self._tail_x = new_tail
                self.update()
        except Exception:
            LOG.exception("吹き出しの位置を更新できませんでした")
            self._timer.stop()

    @staticmethod
    def _point(x, y):
        return QPoint(int(x), int(y))

    # ---- 描画 ---------------------------------------------------------------
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        body_h = self.height() - self.TAIL
        path = QPainterPath()
        path.addRoundedRect(0.5, 0.5, self.width() - 1, body_h - 1, self.RADIUS, self.RADIUS)
        tail = QPainterPath()
        tx = self._tail_x
        tail.moveTo(QPointF(tx - 7, body_h - 1))
        tail.lineTo(QPointF(tx, body_h - 1 + self.TAIL))
        tail.lineTo(QPointF(tx + 7, body_h - 1))
        tail.closeSubpath()
        path = path.united(tail)
        p.setPen(QPen(QColor(90, 90, 90), 1.2))
        p.setBrush(QColor(255, 255, 255, 240))
        p.drawPath(path)
        p.end()
