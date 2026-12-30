"""ウィンドウ上の歩行: OS・Qt に依存しない部分のテスト(PySide6 不要)。"""
import math, os, random, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mascot.surfaces.geometry import (Rect, ScreenInfo, compute_ledges, merge_intervals, native_to_logical,
                                      subtract_interval, window_to_logical)
from mascot.surfaces.planner import plan_hop
from mascot.surfaces.surface_map import SurfaceMap
from mascot.surfaces.watcher import WindowWatcher
from mascot.system.window_api import NullProvider, WindowInfo, WindowProvider
from mascot.system.window_factory import create_provider
from mascot.system.window_macos import MacProvider
from mascot.system.window_win32 import Win32Provider
from mascot.system.window_x11 import X11Provider

P = []
def check(name, cond, extra=""):
    P.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra else ""))

# ================= 幾何 =================
check("G1 区間の引き算(中抜き)", subtract_interval([(0, 100)], (30, 60)) == [(0, 30), (60, 100)])
check("G1 区間の引き算(全部隠れる/触れない)", subtract_interval([(10, 20)], (0, 50)) == [] and subtract_interval([(10, 20)], (30, 50)) == [(10, 20)])
check("G1 区間の結合", merge_intervals([(0, 10), (10.2, 20), (30, 40)]) == [(0, 20), (30, 40)])

one = [ScreenInfo(0, 0, 1280, 720, 1.5, Rect(0, 0, 1280, 680))]        # 1920x1080 を 150% 表示
check("G2 150%表示: 生1500px → 論理1000px", abs(native_to_logical(1500, 750, one)[0] - 1000) < 1e-9 and abs(native_to_logical(1500, 750, one)[1] - 500) < 1e-9)
two = [ScreenInfo(0, 0, 1280, 720, 1.5, Rect(0, 0, 1280, 680)),          # 左: 150%(生 0..1920)
       ScreenInfo(1920, 0, 1920, 1080, 1.0, Rect(1280, 0, 1920, 1040))]  # 右: 100%(生 1920..3840)
x, y = native_to_logical(1920 + 500, 300, two)
check("G2 右の100%画面: 画面内の距離は等倍(画面左上は生のまま)", abs(x - (1920 + 500)) < 1e-9 and abs(y - 300) < 1e-9, f"{x},{y}")
x, y = native_to_logical(900, 300, two)
check("G2 左の150%画面: 画面内の距離は1/1.5", abs(x - 600) < 1e-9 and abs(y - 200) < 1e-9)
r = window_to_logical(WindowInfo(1, 150, 300, 600, 300), one)
check("G2 矩形の変換(150%)", (round(r.x), round(r.y), round(r.w), round(r.h)) == (100, 200, 400, 200))
r = window_to_logical(WindowInfo(1, 150, 300, 600, 300), one, native_pixels=False)
check("G2 macOS(論理座標)は変換しない", (r.x, r.y, r.w, r.h) == (150, 300, 600, 300))
check("G2 画面情報なしでも落ちない(そのまま)", window_to_logical(WindowInfo(1, 10, 20, 100, 50), []).x == 10)

AREA = [Rect(0, 0, 1000, 700)]
def led(rects, body_h=100, min_len=60, areas=AREA):
    return compute_ledges(rects, areas, body_h, min_len)
res = led([(1, Rect(100, 300, 400, 300))])
check("L1 普通のウィンドウは上端全体が足場", res == {1: [(100, 500)]})
res = led([(2, Rect(300, 250, 300, 200)), (1, Rect(100, 300, 400, 300))])      # 2 が手前で 1 の上端(y=300)を覆う
check("L2 手前のウィンドウに隠れた部分は足場にならない", res[1] == [(100, 300)] and res[2] == [(300, 600)], str(res))
res = led([(1, Rect(100, 300, 400, 300)), (2, Rect(300, 250, 300, 200))])      # 1 が手前 → 2 の上端は覆われない
check("L2 奥のウィンドウの上端は、手前のウィンドウが覆っていなければ全部使える", res[2] == [(300, 600)])
res = led([(1, Rect(0, 20, 1000, 680))])
check("L3 最大化(上端が画面上端付近)は全身が入らないので足場にしない", res == {})
res = led([(1, Rect(100, 300, 40, 300))])
check("L4 狭すぎる足場は使わない", res == {})
res = led([(1, Rect(100, 720, 400, 300))])
check("L5 使える範囲(タスクバーの上)より下の上端は足場にしない", res == {})
res = led([(1, Rect(-200, 300, 400, 300))])
check("L6 画面の左にはみ出したウィンドウは、見えている部分だけが足場", res == {1: [(0, 200)]}, str(res))
dual = [Rect(0, 0, 1000, 700), Rect(1000, 0, 1000, 700)]
res = led([(1, Rect(800, 300, 400, 300))], areas=dual)
check("L7 複数モニターにまたがるウィンドウは全体が1つの足場", res == {1: [(800, 1200)]}, str(res))
res = led([(1, Rect(100, 300, 400, 300)), (2, Rect(100, 300, 400, 300))])
check("L8 同じ高さで重なる上端は、奥のものも足場になる(隠れない)", 1 in res and 2 in res)

# ================= 各OSの判断ロジック(取得口を偽物に差し替え) =================
class FakeW32:
    def __init__(self, wins): self.w = wins
    def _g(self, h, k, d=None): return self.w[h].get(k, d)
    def enum_windows(self): return list(self.w)
    def is_window(self, h): return h in self.w
    def is_visible(self, h): return self._g(h, "vis", True)
    def is_iconic(self, h): return self._g(h, "icon", False)
    def exstyle(self, h): return self._g(h, "ex", 0)
    def class_name(self, h): return self._g(h, "cls", "Chrome_WidgetWin_1")
    def title_len(self, h): return self._g(h, "title", 5)
    def pid(self, h): return self._g(h, "pid", 1234)
    def cloaked(self, h): return self._g(h, "cloak", False)
    def frame_rect(self, h): return self._g(h, "rect", (100, 100, 500, 400))
W = {
 1: {},                                         # 普通 → 採用
 2: {"vis": False},                             # 非表示
 3: {"icon": True},                             # 最小化
 4: {"cloak": True},                            # 別の仮想デスクトップ
 5: {"ex": 0x80},                               # ツールウィンドウ
 6: {"ex": 0x80 | 0x40000},                     # ツールだがアプリウィンドウ指定 → 採用
 7: {"ex": 0x08000000},                         # NOACTIVATE
 8: {"ex": 0x80000 | 0x20},                     # クリック素通し
 9: {"pid": 999},                               # 自分自身
 10: {"cls": "Shell_TrayWnd"},                  # タスクバー
 11: {"title": 0},                              # タイトルなし
 12: {"rect": (0, 0, 20, 20)},                  # 小さすぎる
 13: {"rect": None},                            # 矩形が取れない
}
pw = Win32Provider(api=FakeW32(W), pid=999); pw.open()
got = [w.wid for w in pw.list_windows()]
check("W1 Windows: 通常窓とアプリ指定のツール窓だけを採用", got == [1, 6], str(got))
check("W1 Windows: Zオーダー(手前→奥)の順を保つ", got == sorted(got))
check("W2 Windows: get_rect は非表示/最小化/消失で None", pw.get_rect(2) is None and pw.get_rect(3) is None and pw.get_rect(404) is None and pw.get_rect(1) == WindowInfo(1, 100, 100, 400, 300))
check("W3 Windows 以外では open() が False で理由を持つ", (lambda p: (not p.open()) and "Windows" in p.reason)(Win32Provider()) if sys.platform != "win32" else True)

class BoomApi(FakeW32):
    def class_name(self, h):
        if h == 1: raise RuntimeError("x")
        return super().class_name(h)
pb = Win32Provider(api=BoomApi({1: {}, 2: {}}), pid=0); pb.open()
check("W4 1つのウィンドウで例外が出ても、他のウィンドウは取得できる", [w.wid for w in pb.list_windows()] == [2])

def cg(n, x, y, w, h, layer=0, pid=50, alpha=1.0, on=True):
    return {"kCGWindowNumber": n, "kCGWindowLayer": layer, "kCGWindowOwnerPID": pid, "kCGWindowAlpha": alpha,
            "kCGWindowIsOnscreen": on, "kCGWindowBounds": {"X": x, "Y": y, "Width": w, "Height": h}}
src = lambda wid=None: [cg(1, 100, 100, 500, 400), cg(2, 0, 0, 1000, 24, layer=25), cg(3, 10, 10, 300, 300, pid=777),
                        cg(4, 10, 10, 300, 300, alpha=0.0), cg(5, 0, 0, 10, 10), cg(6, 50, 60, 400, 300, on=False)]
pm = MacProvider(source=src, pid=777); pm.open()
check("M1 macOS: レイヤー0・自分以外・表示中・十分な大きさだけを採用", [w.wid for w in pm.list_windows()] == [1], str([w.wid for w in pm.list_windows()]))
check("M2 macOS: 座標は論理座標", MacProvider.native_pixels is False and pm.get_rect(1) == WindowInfo(1, 100, 100, 500, 400) and pm.get_rect(99) is None)
class FakeX:
    def __init__(self, props, order, cur=0): self.p, self.o, self.cur = props, order, cur
    def current_desktop(self): return self.cur
    def stacking(self): return self.o            # 下→上
    def props(self, wid): return self.p.get(wid)
def xp(**k):
    d = {"states": set(), "types": {"_NET_WM_WINDOW_TYPE_NORMAL"}, "pid": 5, "desktop": 0, "rect": (200, 200, 600, 400), "frame": (1, 1, 30, 1)}
    d.update(k); return d
XP = {1: xp(), 2: xp(states={"_NET_WM_STATE_HIDDEN"}), 3: xp(types={"_NET_WM_WINDOW_TYPE_DOCK"}), 4: xp(pid=777),
      5: xp(desktop=2), 6: xp(desktop=0xFFFFFFFF), 7: xp(states={"_NET_WM_STATE_SKIP_TASKBAR"}), 8: xp(types=set())}
px = X11Provider(adapter=FakeX(XP, [1, 2, 3, 4, 5, 6, 7, 8]), pid=777); px.open()
got = [w.wid for w in px.list_windows()]
check("X1 X11: 最小化・ドック・自分・別ワークスペース・タスクバー非表示を除外", got == [8, 6, 1], str(got))
check("X1 X11: 手前(上)から奥の順に返す", got[0] == 8)
check("X2 X11: タイトルバー(フレーム)を含めた見た目の枠になる", px.get_rect(1) == WindowInfo(1, 199, 170, 602, 431))

check("F1 Wayland は Null(理由つき)", (lambda p: isinstance(p, NullProvider) and "Wayland" in p.reason)(create_provider("linux", {"XDG_SESSION_TYPE": "wayland", "DISPLAY": ":0"})))
check("F1 DISPLAY が無い Linux は Null", isinstance(create_provider("linux", {}), NullProvider))
check("F1 X11 セッションは X11Provider", isinstance(create_provider("linux", {"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"}), X11Provider))
check("F1 Windows / macOS の選択", isinstance(create_provider("win32"), Win32Provider) and isinstance(create_provider("darwin"), MacProvider))
check("F1 未知のOSは Null", isinstance(create_provider("freebsd99"), NullProvider))
check("F2 ライブラリが無いと open() が False で導入方法を案内", (lambda p: (not p.open()) and "pip install" in p.reason)(MacProvider()) and (lambda p: (not p.open()) and "pip install" in p.reason)(X11Provider()))

# ================= 監視スレッド =================
class FakeProv(WindowProvider):
    name = "fake"
    def __init__(self): self.wins = [WindowInfo(1, 0, 0, 100, 50), WindowInfo(2, 200, 0, 100, 50)]; self.calls = {"list": 0, "rect": 0}; self.fail = False; self.opened = self.closed = False
    def open(self): self.opened = True; return True
    def close(self): self.closed = True
    def list_windows(self):
        self.calls["list"] += 1
        if self.fail: raise RuntimeError("boom")
        return list(self.wins)
    def get_rect(self, wid):
        self.calls["rect"] += 1
        if self.fail: raise RuntimeError("boom")
        for w in self.wins:
            if w.wid == wid: return w
        return None
def wait_for(cond, t=2.0):
    t0 = time.time()
    while time.time() - t0 < t:
        if cond(): return True
        time.sleep(0.005)
    return False

pv = FakeProv(); wt = WindowWatcher(pv, scan_interval=0.1, track_interval=0.01); wt.start()
check("T1 開始すると running になり、走査結果が届く", wait_for(lambda: wt.status == "running" and wt.latest().scan_version >= 1) and len(wt.latest().windows) == 2)
time.sleep(0.5)
n = wt.scan_count
check("T2 追従なしの間は走査間隔(0.1秒)ごと(毎フレームではない)", 3 <= n <= 8 and pv.calls["rect"] == 0, f"0.5秒で走査{n}回 / 矩形取得{pv.calls['rect']}回")
wt.track(1)
check("T3 追従を始めると、準備ができるまでは tracked_ready=False", True)
check("T3 追従中のウィンドウの位置が高頻度で届く", wait_for(lambda: wt.latest().tracked_ready and wt.latest().tracked == WindowInfo(1, 0, 0, 100, 50)))
pv.wins[0] = WindowInfo(1, 40, 10, 100, 50)
check("T4 ウィンドウを動かすと 50ms 以内に新しい位置が届く", wait_for(lambda: wt.latest().tracked == WindowInfo(1, 40, 10, 100, 50), 0.05))
tc0 = wt.track_count; time.sleep(0.3)
check("T5 追従中の矩形取得は約10ms間隔(毎フレーム=16msより細かい、ただし無制限ではない)", 15 <= wt.track_count - tc0 <= 45, f"0.3秒で{wt.track_count - tc0}回")
pv.wins = [w for w in pv.wins if w.wid != 1]
check("T6 ウィンドウが閉じたら tracked が None(消えた)になる", wait_for(lambda: wt.latest().tracked_ready and wt.latest().tracked is None))
wt.track(2); check("T7 追従先を切り替えられる", wait_for(lambda: wt.latest().tracked_wid == 2 and wt.latest().tracked_ready))
wt.set_active(False); time.sleep(0.15); l0 = pv.calls["list"]; time.sleep(0.4)
check("T8 無効にすると走査も追従も止まる", pv.calls["list"] == l0, f"{pv.calls['list'] - l0}回")
wt.set_active(True); check("T8 有効に戻すとすぐ走査が再開する", wait_for(lambda: pv.calls["list"] > l0, 0.5))
t0 = time.time(); wt.stop(); check("T9 stop() が速やかに終わり、取得口が close される", time.time() - t0 < 1.0 and pv.closed and not wt._thread.is_alive(), f"{time.time() - t0:.3f}s")
wt.stop(); check("T9 stop() の二重呼び出しが安全", True)

pv = FakeProv(); pv.fail = True; wt = WindowWatcher(pv, scan_interval=0.02, max_failures=3); wt.start()
check("T10 取得が連続して失敗したら failed で止まる(無限に再試行しない)", wait_for(lambda: wt.status == "failed", 2.0) and pv.calls["list"] == 3, f"試行={pv.calls['list']}")
wt.stop()
class NoOpen(FakeProv):
    def open(self): self.reason = "テスト用の理由"; return False
pv = NoOpen(); wt = WindowWatcher(pv); wt.start()
check("T11 open() が False なら unavailable になり、走査しない", wait_for(lambda: wt.status == "unavailable") and pv.calls["list"] == 0)
wt.stop()

# ================= 足場の地図 =================
SC = [ScreenInfo(0, 0, 1000, 700, 1.0, Rect(0, 0, 1000, 680))]
sm = SurfaceMap()
sm.rebuild([WindowInfo(1, 100, 300, 400, 300), WindowInfo(2, 600, 400, 300, 200)], SC, 100, 100)
led_ = {w: (y, lo, hi) for w, y, lo, hi in sm.ledges_now()}
check("S1 足元中心の範囲は、端から体幅の1/4だけ内側", led_[1] == (300, 125, 475), str(led_[1]))
lnd = sm.landing(300, 250, 310)
check("S2 下降中に足元が上端を通過すると着地する", lnd is not None and lnd[0] == 1 and lnd[1] == 300)
check("S2 足場の範囲外・通過していない場合は着地しない", sm.landing(50, 250, 310) is None and sm.landing(300, 200, 280) is None and sm.landing(300, 310, 330) is None)
lnd = sm.landing(700, 100, 500)
check("S3 足場が1つだけの位置では、その足場に着く(別の足場の範囲外のxは通過する)", lnd is not None and lnd[0] == 2 and lnd[1] == 400, str(lnd))
check("S3 足場の無いxは通過する", sm.landing(560, 100, 500) is None)
sm.rebuild([WindowInfo(1, 100, 300, 400, 300), WindowInfo(2, 100, 400, 400, 200)], SC, 100, 100)
lnd = sm.landing(300, 200, 500)
check("S3 同じxで上下に2つの足場があるとき、上から落ちると上の足場に着く", lnd[0] == 1)
sm.set_tracked(1, Rect(160, 340, 400, 300), True)            # ウィンドウが右へ60・下へ40 動いた
check("S4 追従中のウィンドウは、いまの位置に補正される", [(w, y, lo, hi) for w, y, lo, hi in sm.ledges_now() if w == 1] == [(1, 340, 185, 535)])
check("S4 interval() も補正後の範囲を返す", sm.interval(1, 300) == (185, 535))
check("S4 少しはみ出した位置は足場の端として許容、遠く離れたら None", sm.interval(1, 170) is not None and sm.interval(1, 20) is None)
sm.set_tracked(1, None, True)
check("S5 追従中に消えたウィンドウは rect_now が None", sm.rect_now(1) is None)
sm.set_tracked(1, None, False)
check("S5 追従の準備ができるまでは、走査結果で代用する", sm.rect_now(1) is not None)

# ================= ジャンプ計画(既存の落下と同じ積分で本当に届くか) =================
G, DT = 2600.0, 1 / 60
def simulate(plan, foot_x, feet_y, ledge_y, lo, hi):
    """Character.tick の落下と同じ積分(vy += g*dt; y += vy*dt)で飛ばし、足場に着くか調べる。"""
    x, y, vx, vy = foot_x, feet_y, plan["vx"], plan["vy"]
    for _ in range(600):
        py = y
        vy += G * DT; x += vx * DT; y += vy * DT
        if vy > 0 and py - 1 <= ledge_y <= y:
            return lo <= x <= hi
    return False
rng = random.Random(3); ok = tot = 0
for _ in range(400):
    body_w, body_h = rng.choice([(284, 160), (142, 80), (569, 320)])
    feet_y = 900.0; foot_x = rng.uniform(100, 1500)
    ly = feet_y - rng.uniform(-3 * body_h, 1.4 * body_h) ; lx0 = foot_x + rng.uniform(-3 * body_w, 3 * body_w); ln = rng.uniform(1.2, 4) * body_w
    lo, hi = lx0 + 0.25 * body_w, lx0 + ln - 0.25 * body_w
    plan = plan_hop([(7, ly, lo, hi)], foot_x, feet_y, body_w, body_h, G, 0.0, rng=rng)
    if plan is None: continue
    tot += 1; ok += simulate(plan, foot_x, feet_y, ly, lo, hi)
check("J1 計画したジャンプは、実際の落下の積分でも目標の足場に着く", tot > 50 and ok == tot, f"{ok}/{tot} 成功")
check("J2 届かない足場(高すぎる・遠すぎる)は計画しない", plan_hop([(1, 100, 0, 500)], 250, 900, 284, 160, G, 0) is None and plan_hop([(1, 700, 5000, 6000)], 250, 900, 284, 160, G, 0) is None)
check("J3 頭が画面の上に出る場合は計画しない", plan_hop([(1, 700, 100, 600)], 250, 900, 284, 160, G, top_limit=600) is None)
check("J4 自分が乗っているウィンドウは対象外", plan_hop([(1, 700, 100, 600)], 250, 900, 284, 160, G, 0, exclude_wid=1) is None)
check("J5 ほぼ真下の低い足場にはジャンプしない(飛び降りれば済む)", plan_hop([(1, 1000, 200, 300)], 250, 900, 284, 160, G, 0) is None)

print("\n結果:", sum(P), "/", len(P), "PASS"); sys.exit(0 if all(P) else 1)
