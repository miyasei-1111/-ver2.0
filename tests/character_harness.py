"""Character.tick を Qt なしで(ヘッドレスで)動かすための土台。Character 本体のコードはそのまま使い、
Qt の描画・ウィンドウ・時計・画面だけを偽物に差し替える。"""
import importlib.util, os, random, sys, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness
harness.install_shim()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path: sys.path.insert(0, ROOT)
from mascot.surfaces.geometry import Rect, ScreenInfo
from mascot.surfaces.walkways import WalkSurfaces
from mascot.surfaces.watcher import Snapshot
from mascot.system.window_api import WindowInfo, WindowProvider
import mascot.ui.character as character_new

def _load_old(name):
    spec = importlib.util.spec_from_file_location(f"mascot.ui.character_{name}", os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", f"character_{name}.py"))
    m = importlib.util.module_from_spec(spec); sys.modules[f"mascot.ui.character_{name}"] = m; spec.loader.exec_module(m); return m
character_old = _load_old("v1")        # ウィンドウ上の歩行を追加する前の Character
character_v2 = _load_old("v2")         # 会話を統合する前の Character(ウィンドウ上の歩行は入っている)


class Clock:
    def __init__(self): self.t = 1000.0
    def monotonic(self): return self.t


class Rc:
    def __init__(self, x, y, w, h): self._v = (x, y, w, h)
    def x(self): return self._v[0]
    def y(self): return self._v[1]
    def width(self): return self._v[2]
    def height(self): return self._v[3]


class P2:                                    # QPointF の代用
    def __init__(s, x=0.0, y=0.0): s._x, s._y = float(x), float(y)
    def x(s): return s._x
    def y(s): return s._y
    def __sub__(s, o): return P2(s._x - o._x, s._y - o._y)
    def manhattanLength(s): return abs(s._x) + abs(s._y)


class Img:                                   # QImage の代用(描画テスト用)
    def __init__(s, w=100, h=100): s._w, s._h = w, h
    def width(s): return s._w
    def height(s): return s._h


class Anim:
    fallback = True
    def duration(self): return 0.5
    def frame(self, elapsed, flip=False, speed=1.0, block=False): return Img()


class FakeSprites:
    def __init__(self, W=284, H=160):
        self.W, self.H = W, H
        self.anims = {k: Anim() for k in ("idle", "walk", "play", "grabbed", "react", "land", "start", "exit", "custom1", "custom2", "custom3", "custom4", "custom5")}


class FakeVoice:
    def __init__(self): self.log = []; self.files = []; self.stops = 0; self.playing = False; self.file_ok = True
    def play(self, ev, cooldown=0.4): self.log.append(ev); return True
    def play_file(self, path, protect=False): self.files.append((path, protect)); return self.file_ok
    def stop(self): self.stops += 1
    def is_playing(self): return self.playing
    def set_volume(self, v): pass


class FakeBubble:                            # 吹き出しの代用(表示中のテキストを記録)
    def __init__(self): self.text = None; self.shown = []; self.hides = 0
    def show_text(self, t): self.text = t; self.shown.append(t)
    def hide_text(self): self.text = None; self.hides += 1


class RecPainter:                            # QPainter の代用(drawImage の位置を記録)
    RenderHint = harness._Enum()
    calls = []
    def __init__(self, *a): pass
    def __getattr__(self, n): return lambda *a, **k: None
    def drawImage(self, x, y, img): RecPainter.calls.append((x, y))


class ManualWatcher:
    """監視スレッドの代わり。走査結果は scan() を呼んだときだけ更新(=0.3秒ごとの走査を模す)。
    追従中のウィンドウの位置は、取得のたびに「いまの位置」を返す(=高頻度の追従を模す)。"""
    def __init__(self, windows):
        self.status = "running"; self.windows = list(windows); self._scan = tuple(self.windows)
        self.v = 1; self.tv = 0; self.tracked = None; self.track_calls = []
    def scan(self): self._scan = tuple(self.windows); self.v += 1
    def start(self): pass
    def stop(self, timeout=0): pass
    def set_active(self, f): pass
    def request_scan(self): self.scan()
    def track(self, wid):
        self.track_calls.append(wid)
        if wid != self.tracked: self.tracked = wid; self.tv += 1
    def _now(self):
        for w in self.windows:
            if w.wid == self.tracked: return w
        return None
    def latest(self):
        cur = self._now()
        if getattr(self, "_last", "x") != cur: self._last = cur; self.tv += 1
        return Snapshot(self.v, self._scan, self.tracked, self.tracked is not None, cur, self.tv)


class FakeProvider(WindowProvider):
    name = "fake"; native_pixels = True
    def open(self): return True


def make_screen(w=1920, h=1080, taskbar=40, dpr=1.0, nx=0, ny=0):
    lw, lh = w / dpr, h / dpr
    return ScreenInfo(nx, ny, lw, lh, dpr, Rect(nx, ny, lw, lh - taskbar / dpr))


class Sim:
    """1匹のマスコット + 偽の時計・画面・足場を束ねたシミュレーター。"""
    def __init__(self, mod=character_new, windows=(), surfaces=True, screens=None, seed=1, cfg=None, enabled=True, W=284, H=160, provider=None, talk_entries=None):
        self.mod = mod; self.clock = Clock(); self.voice = FakeVoice(); self.bubble = FakeBubble(); self.talk = None; self.store = None
        self.screens = screens or [make_screen()]
        a = self.screens[0].area
        self.screen_rc = Rc(int(a.x), int(a.y), int(a.w), int(a.h))
        mod.time = self.clock
        mod.QPointF = P2
        mod.QPainter = RecPainter
        self.app_quit = []
        mod.QApplication = types.SimpleNamespace(quit=lambda: self.app_quit.append(1))
        if talk_entries is not None:
            import tempfile
            from mascot.conversation.controller import ConversationController
            from mascot.conversation.model import ConversationData
            from mascot.conversation.store import ConversationStore
            self.talk_dir = tempfile.mkdtemp()
            self.store = ConversationStore(os.path.join(self.talk_dir, "c.json")); self.store.data = ConversationData(entries=list(talk_entries))
            self.talk = ConversationController(self.store, clock=self.clock.monotonic, base_dir=self.talk_dir)
        if hasattr(mod, "snapshot_screens"): mod.snapshot_screens = lambda: self.screens
        self.cfg = {"scale": 100, "walk_speed": 80, "volume": 80, "play_sec": 10**6, "always_on_top": False, "anim_speed": 100,
                    "react_sec": 2, "click_motion": "hop", "land_motion": "squash", "walk_on_windows": True}
        if cfg: self.cfg.update(cfg)
        self.watcher = ManualWatcher(windows)
        self.surfaces = None
        if surfaces:
            self.surfaces = WalkSurfaces(provider or FakeProvider(), watcher=self.watcher); self.surfaces.set_enabled(enabled)
        sc = self.screen_rc
        ALLOW = {"setAttribute", "setWindowFlag", "setWindowFlags", "show", "hide", "update", "close", "raise_", "setVisible"}
        sim = self
        class HP(mod.Character):
            @staticmethod
            def _bounds_at(pt): return sc
            def bounds(self):                         # キャラのいる画面の使える範囲(Qt の screenAt と同じ考え方)
                cx = self.px + self._w / 2
                for s_ in sim.screens:
                    a_ = s_.area
                    if a_.x <= cx < a_.right: return Rc(int(a_.x), int(a_.y), int(a_.w), int(a_.h))
                return sc
            def setFixedSize(self, w, h): self._w, self._h = w, h
            def width(self): return self._w
            def height(self): return self._h
            def move(self, x, y): self._mx, self._my = x, y
            def __getattr__(self, n):
                if n in ALLOW or n.startswith("__"): return lambda *a, **k: None
                raise AttributeError(n)
        random.seed(seed)
        args = (self.cfg, FakeSprites(W, H), self.voice)
        self.character = HP(*args, self.surfaces, self.talk) if mod is character_new else (HP(*args, self.surfaces) if mod is character_v2 else HP(*args))
        if self.talk is not None:
            from mascot.startup.conversation_wiring import wire_conversation
            wire_conversation(self.talk, self.character, self.voice, self.character.sprites, bubble=self.bubble)
        self.character.timer = types.SimpleNamespace(start=lambda: None)
        self.ticks = 0

    def tick(self, n=1, scan_every=18, hook=None):
        for _ in range(n):
            self.clock.t += 1 / 60; self.ticks += 1
            if self.ticks % scan_every == 0: self.watcher.scan()
            if hook: hook(self)
            self.character.tick()

    # ---- 便利関数 ----
    @property
    def feet(self): return self.character.py + self.character.height()
    @property
    def foot_x(self): return self.character.px + self.character.width() / 2
    def place(self, foot_x, feet_y, state=None, vx=0.0, vy=0.0):
        p = self.character; p.px = foot_x - p.width() / 2; p.py = feet_y - p.height()
        if state is not None: p.state = state
        p.vx, p.vy = vx, vy; p.landed = False
    def floor_feet(self): return self.screen_rc.y() + self.screen_rc.height()
    def paint(self):
        """paintEvent を1回実行し、drawImage の位置(x, y)を返す。"""
        RecPainter.calls = []; self.character.paintEvent(None); return list(RecPainter.calls)
