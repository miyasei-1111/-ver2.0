# -*- coding: utf-8 -*-
"""assets/<状態>/ の連番を束ねて Animation を作る。サイズ変更・起動時の優先読み込みを仲介。依存: imaging, animation, config, diagnostics。"""

import json
import re
from pathlib import Path

from mascot.animation.animation import Animation
from mascot.animation.placeholder import placeholder_frames
from mascot.config import STATES as ALL_STATES, ASSET_DIR, DEFAULTS
from mascot.diagnostics import LOG
from mascot.imaging.backend import QtImageBackend
from mascot.imaging.store import FrameStore


STARTUP_IDLE_FRAMES = 12 # 起動時に必ず読む idle のコマ数


PLAY_HEAD_FRAMES = 48    # 遊びアニメは先頭だけ背景で読む(残りは再生時に読む)


def natural_key(path):
    """001.png, 2.png, 10.png ... を数字の大きさ順に並べるためのキー"""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", path.stem)]


class Sprites:
    """
    assets/<状態>/ 内の PNG 連番を管理する(001.png, 002.png ...)。
    すべてのコマは同じキャンバスサイズで作ってください(基準は idle の1コマ目)。
    起動時に読むのは idle の先頭と start だけ。残りは背景で少しずつ読む。
    """
    STATES = list(ALL_STATES)
    LOOP = {s: s in ("idle", "walk", "play", "grabbed") for s in ALL_STATES}   # 会話用カスタムは1回だけ再生
    DEFAULT_FPS = {s: 24 for s in ALL_STATES}
    BASE_H = 160   # scale=100% のときの高さ(px)
    # 起動後に背景で圧縮層へ入れておく順番(idle の残りと play の先頭は最後)
    WARM_ORDER = ["walk", "grabbed", "react", "land", "exit"]

    def __init__(self, scale, cfg=None, backend=None, use_assets=True, signals=None, asset_dir=None):
        cfg = cfg or DEFAULTS
        self.asset_dir = Path(asset_dir) if asset_dir else ASSET_DIR
        self.signals = signals
        self.be = backend or QtImageBackend()
        self.store = FrameStore(self.be, core_mb=cfg.get("cache_core_mb", 160),
                                bulk_mb=cfg.get("cache_bulk_mb", 96), signals=signals)
        fps = dict(self.DEFAULT_FPS)
        try:   # assets/animation.json で {"walk": 12} のようにfpsを上書き可能
            for k, v in json.loads((self.asset_dir / "animation.json").read_text("utf-8")).items():
                if k in fps and float(v) > 0:
                    fps[k] = float(v)
        except Exception:
            pass

        files = {s: (self._find_files(s) if use_assets else []) for s in self.STATES}
        has_idle = bool(files["idle"])
        self._fps = fps
        self._has_idle = has_idle
        self._use_assets = use_assets

        self.anims = {}
        if has_idle:
            idle = Animation("idle", fps["idle"], True, store=self.store, files=files["idle"])
        else:
            idle = Animation("idle", 5.0, True, store=self.store, raw=placeholder_frames("idle"))
        self.anims["idle"] = idle
        for s in self.STATES[1:]:
            self.anims[s] = self._make_anim(s, files[s])
        self.W = self.H = 0
        self.scale = scale
        self._apply_scale(scale)

    def _make_anim(self, state, files):
        """状態の Animation を作る(素材があればそれ、無ければ idle で代用、idle も無ければ簡易キャラ)。"""
        idle = self.anims["idle"]
        if files:
            a = Animation(state, self._fps[state], self.LOOP[state], store=self.store, files=list(files))
        elif self._has_idle:                       # 素材が無い状態は idle で代用(絵は共用)
            a = Animation(state, self._fps["idle"], self.LOOP[state], store=self.store, base=idle)
        else:
            a = Animation(state, 5.0, self.LOOP[state], store=self.store, raw=placeholder_frames(state))
        a.idle = idle
        return a

    def apply_overrides(self, overrides):
        """
        指定ファイルで状態の連番を差し替える(会話用カスタム用)。overrides = {状態名: [PNGのパス(再生順)]}。
        ・空のリストは「割り当てなし」: assets/<状態>/ の素材(無ければ idle 代用)に戻す
        ・idle と、未登録の状態名は対象外(無視する)
        ・内容が変わらない状態には何もしない。変わったときだけ、サイズ変更と同じ要領でキャッシュを作り直す
        戻り値: 差し替えた状態名のリスト。
        """
        changed = []
        for state, files in (overrides or {}).items():
            if state == "idle" or state not in self.anims:
                continue
            want = [Path(f) for f in files] or (self._find_files(state) if self._use_assets else [])
            if [Path(f) for f in self.anims[state].files] == want:      # 変わらなければ何もしない(idle 代用中の files は空)
                continue
            self.anims[state] = self._make_anim(state, want)
            changed.append(state)
        if changed:
            self._apply_scale(self.scale)          # 登録し直した連番に表示サイズを伝え、古いキャッシュを捨てる
            self.store.start()
            self.schedule_warm()
        return changed

    def _find_files(self, state):
        files = []
        try:
            d = self.asset_dir / state
            if d.is_dir():
                files = sorted(d.glob("*.png"), key=natural_key)
            if not files and (self.asset_dir / f"{state}.png").exists():
                files = [self.asset_dir / f"{state}.png"]   # 単体PNGも1コマとして許可
        except OSError:
            LOG.exception("素材フォルダを読めません: %s", state)
        return files

    def _apply_scale(self, scale):
        """表示サイズを決めて、古いサイズのキャッシュを捨てる(画像は読まない)。"""
        self.scale = scale
        ref = self.anims["idle"].ref_size()
        ref_w, ref_h = ref if ref else (200, 200)
        self.H = max(16, round(self.BASE_H * scale / 100))
        self.W = max(16, round(ref_w * self.H / ref_h))
        self.store.set_target(self.W, self.H)
        for a in self.anims.values():
            a.set_target(self.W, self.H)

    def set_scale(self, scale):
        """サイズ変更。待たずに戻る。必要なコマは再生しながら背景で作り直す。"""
        self._apply_scale(scale)
        self.store.start()
        self.schedule_warm()

    def startup_items(self):
        """表示を始めるのに必要なコマ: idle の先頭と、起動アニメ(start)全部。"""
        items = []
        idle, start = self.anims["idle"], self.anims["start"]
        if idle.usable:
            items += [("idle", i) for i in range(min(STARTUP_IDLE_FRAMES, len(idle.files)))]
        if start.usable:
            items += [("start", i) for i in range(len(start.files))]
        return items

    def schedule_warm(self):
        items = []
        for name in self.WARM_ORDER:
            a = self.anims[name]
            if a.usable:
                items += [(name, i) for i in range(len(a.files))]
        idle, play = self.anims["idle"], self.anims["play"]
        if idle.usable:
            items += [("idle", i) for i in range(STARTUP_IDLE_FRAMES, len(idle.files))]
        if play.usable:
            items += [("play", i) for i in range(min(PLAY_HEAD_FRAMES, len(play.files)))]
        self.store.warm(items)

    def begin_startup(self):
        """起動に必須のコマを最優先で、続けて背景ウォームアップを開始する。"""
        self.store.begin_startup(self.startup_items())
        self.store.start()
        self.schedule_warm()

    def shutdown(self):
        self.store.shutdown()
