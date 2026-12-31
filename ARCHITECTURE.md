# アーキテクチャ(デスクトップマスコット「にょん姉貴」)最終版

起動: `python main.py`(または `python -m mascot`)。素材は `main.py` と同じ場所の `assets/` に置く。
exe化する場合のエントリは `main.py`(`python -m PyInstaller --noconsole --noconfirm main.py`。exe と同じ場所に `assets/` を置く)。

> 用語: キャラクター本体のクラスは `Character`(`ui/character.py`)。以前は `Pet` / `ui/pet.py` と呼んでいた。

## 構成と責務

```
main.py                      起動スクリプト(mascot.app.run を呼ぶだけ)
README.md                    利用者向けの説明(素材フォルダ一覧・会話機能の使い方)
mascot/
  config.py                  設定・パス・定数・設定ファイルの読み書き      ← 最下層。何にも依存しない
                               (BASE_STATES / TALK_STATES(custom1〜5) / STATES / VOICE_EVENTS / DEFAULTS)
  diagnostics.py             ログ設定
  system/                    OS依存の処理(OSごとの分岐はここに閉じ込める)
    memory.py                  メモリ使用量・未使用領域の返却
    window_api.py              【他アプリのウィンドウ取得】取得口の契約(型・理由文)
    window_factory.py          このOSで使える取得口を選ぶ(Wayland等は理由つきで無効)
    window_win32.py            Windows 実装(ctypes。追加ライブラリ不要)
    window_macos.py            macOS 実装(任意: pyobjc-framework-Quartz)
    window_x11.py              Linux X11 実装(任意: python-xlib)
  surfaces/                  【ウィンドウ上の足場】Qt にも OS にも依存しない
    geometry.py                長方形・画面情報・座標変換・足場(上端の区間)の計算
    watcher.py                 監視スレッド(全走査 0.3秒ごと / 乗っている窓だけ約10msごと)
    surface_map.py             足場の地図(着地判定・追従・補正)
    planner.py                 別ウィンドウへのジャンプの初速の計算
    walkways.py                Character に注入される窓口(WalkSurfaces)
  imaging/                   【画像管理】
    lru.py                     バイト数上限つきLRU
    backend.py                 Qt の画像処理(読込・縮小・反転・ロスレス圧縮)
    store.py                   2層キャッシュ・世代管理・読み込みスレッド・先読み
  animation/                 【アニメーション管理】
    animation.py               連番1セット。「いま表示するコマ」を返す
    sprites.py                 assets/<状態>/ を束ねる。サイズ変更・起動時の優先読み込み・素材の差し替え(apply_overrides)
    placeholder.py             素材が無いときの簡易キャラ
  audio/voice.py             【音声再生】語録の再生(play)・指定ファイルの再生(play_file。音声保護つき)
  conversation/              【会話】Qt に依存しない(データ・司令塔・編集ロジック)
    model.py                   型・検証・版の移行・旧名の読み替え・初期データ・パス変換・カスタム素材の実在確認
    store.py                   conversation.json の読込/保存
    controller.py              「話す」の司令塔(ポート経由でテキスト・アニメ・音声を連動。アニメ終了待ち)
    editing.py                 一覧の絞り込み・編集セッション(追加/複製/削除/並べ替え/未保存判定)・PNGの名前順整列
  ui/                        【画面】
    character.py               キャラクター本体(ウィンドウ・物理・入力・描画)
    settings.py                設定ダイアログ(「会話の編集...」ボタンは省略可の引数で受ける)
    speech_bubble.py           吹き出し(別ウィンドウ。Character の頭上に追従。マウス素通し)
    conversation_panel.py      会話パネル(非モーダル。セリフ一覧+検索+「話す」)
    conversation_editor.py     会話の編集画面(一覧と詳細。作業コピーを編集し、保存で store.update)
    screens.py                 Qt の画面情報 → 足場計算用の ScreenInfo
  startup/                   【起動時読み込み】
    loading_window.py          「読み込み中」画面
    bootstrap.py               起動の進行役(組み立て役。吹き出し・会話パネル・編集画面・カスタム素材の反映もここ)
    conversation_wiring.py     会話の司令塔と Character / 音声 / 吹き出しをつなぐ
  app.py                     QApplication を作って Bootstrap を動かす
tools/check_architecture.py  依存関係の自動検査
tools/diag_environment.py    環境の診断(Linux 等で、画面の構成・取得できる窓を表示する。不具合調査用)
tests/                       検証スクリプト(PySide6なしで中核ロジックを検証。使い方は tests/README.txt)
```

実行時に作られるファイル(プロジェクト直下。exe の場合は exe と同じ場所): `config.json`(設定)、
`conversation.json`(会話。`.bak` / `.v<版>.bak` / `.broken-日時` / `.tmp` が付くことがある)、`mascot.log`(ログ)。

## 依存の規則(上位 → 下位の一方向のみ)

```
app → startup → ui ─────────→ surfaces ─→ system ─┐
           │          └──────────────────────────┤
           ├→ animation → imaging ──────────────┤→ diagnostics → config
           ├→ audio ────────────────────────────┤
           └→ conversation ─────────────────────┘      (ui も conversation の型・検査・編集ロジックを使う)
```

| パッケージ | 依存してよい先(`tools/check_architecture.py` の `ALLOWED`) |
|---|---|
| config | なし |
| diagnostics / system | config |
| imaging / audio / conversation | config, diagnostics |
| animation | config, diagnostics, imaging |
| surfaces | config, diagnostics, system |
| ui | config, diagnostics, system, surfaces, conversation |
| startup | config, diagnostics, system, imaging, audio, animation, ui, surfaces, conversation |
| app | config, diagnostics, startup |

* **ui は animation / audio / imaging / system の取得口を import しない。** Character は Sprites・VoicePlayer・
  WalkSurfaces・ConversationController を引数で受け取る(依存性注入)。編集画面が使う「アニメごとの素材の有無」
  「待機アニメの画像サイズ」も、Bootstrap が関数で渡す。組み立ては startup/bootstrap.py だけが行う。
* **system の中も「契約(window_api)」と「選択(window_factory)」を分ける**(選択が各OSの実装を import し、
  各実装が契約を import するため、同じファイルに置くと循環する)。
* 相対 import は使わない(`from mascot.xxx import ...` に統一)。
* `__init__.py` には処理を書かない(循環インポートの温床になるため)。
* 関数の中での遅延 import も同じ規則で検査される。
* **新しいパッケージや依存を足すときは、先に ALLOWED を更新してから実装する。**
  変更のたびに `python tools/check_architecture.py` を実行する。
* `ui` で新しい Qt クラスを import したら、`tests/harness.py` の PySide6 代用品(`install_shim`)の名前一覧にも足す
  (足し忘れると、ヘッドレスのテストが ImportError で落ちる)。

## 起動の流れ

`app.run()` → ログ設定 → `QApplication` → `Bootstrap.start()`
1. 読み込み画面を表示(LoadingWindow)
2. `Sprites` を作る(素材確認。画像本体は読まない)→ 必須コマ(idle の先頭・start 全部)を読み込みスレッドへ依頼
3. 並行して `VoicePlayer` を初期化
4. 必須コマが揃う(またはタイムアウト)→ `_finish`:
   1. ウィンドウ上の歩行(`WalkSurfaces`)を作って開始(失敗しても画面下端の歩行は動く)
   2. `conversation.json` を読み込む(無い・壊れていても初期データで続行)
   3. カスタム1〜5に割り当てた PNG を `Sprites` へ反映(Character を作る前なので、画面には目立たない)。以後、会話データの保存のたびに再反映する
   4. `ConversationController` を作る
   5. `Character(cfg, sprites, voice, surfaces, conversation)` を表示し、起動アニメを再生
   6. 吹き出し・会話パネルを作って配線する(どれかが失敗しても、その機能だけ無効にして続行)
   7. 読み込み画面を閉じる
* 失敗しても動く部分は、ログに記録して続行する方針(会話機能・ウィンドウ上歩行・吹き出し・パネルは、それぞれ独立に無効化できる)。

## アニメーションの状態と素材

画像は `assets/<状態>/001.png …`(PNG 連番。名前順に再生。GIF 等は非対応)。素材が無い状態は待機(idle)で代用し、idle も無ければ簡易キャラ。
`assets/animation.json` で、状態ごとの fps を上書きできる(既定は全状態 24)。

| 状態 | 内容 | 再生 |
|---|---|---|
| `idle` / `walk` | 待機 / 歩行 | ループ |
| `play` | 遊ぶ(操作がないと `play_sec` 秒後に始まる。触ると止まる) | ループ |
| `grabbed` | つかまれた | ループ |
| `react` | 左クリックの反応 | 1回 |
| `land` | 着地 | 1回 |
| `start` / `exit` | 起動 / 終了 | 1回 |
| `custom1`〜`custom5` | 会話の返答用カスタムアニメーション | 1回 |

* 起動後の背景ウォームアップ: `walk, grabbed, react, land, exit`(`Sprites.WARM_ORDER`)と `play` の先頭 48 コマ。
  カスタム1〜5は先読みせず、返答の開始時に先読みを予約する。
* 音声は `assets/voices/<イベント>/`(`start / exit / click / grab / wall / land / play / resize`)。複数あれば順不同(バッグ方式)で再生する。
* 設定(`config.json`): `scale, walk_speed, volume, play_sec, always_on_top, walk_on_windows, anim_speed, react_sec, click_motion,
  land_motion, cache_core_mb, cache_bulk_mb`。旧キー `sleep_sec` は `play_sec` に引き継がれる。

## 機能と置き場所

| 機能 | 置き場所 | 状態 |
|---|---|---|
| 会話機能 | `conversation/` + `ui/`(吹き出し・パネル・編集画面)+ `startup/` | 実装済み(下の節) |
| ウィンドウ上の歩行 | `system/window_*.py` + `surfaces/` | 実装済み(下の節) |
| 複数OS対応 | OS依存の処理は `mascot/system/` に集める | Windows / macOS / X11(実機は未検証) |

* 会話機能は Character を直接 import せず、Bootstrap が `Character` に渡す(依存性注入)。
* 新しい機能を足すときの目安: Qt に依存しないロジックは、専用のパッケージ(または `conversation/` のように)に分けて、
  先に `ALLOWED` を決める。画面は `ui/`、組み立ては `startup/`。ユーザーは当面の新機能を予定していない。

## 会話機能

### データ(`conversation.json`、version 1)
```json
{"version": 1,
 "entries": [{"id": "a1", "prompt": "こんにちは",
              "reply": {"text": "やっほー", "voice": "assets/voices/talk/hello.wav", "animation": "react"}}],
 "custom_files": {"custom1": ["my/a_001.png", "my/a_002.png"]}}
```
* 1セリフ1返答。`animation` は登録済みの状態名(空なら変えない)。`custom_files` は任意(カスタム枠へ割り当てた PNG の再生順)。
* 音声・PNG はコピーせずパスで参照する(プロジェクト内は相対パス・区切りは `/`、外は絶対パス)。未知のキーは保持して書き戻す。
* 旧名の読み替え(`model.LEGACY_*`。版は上げない): 読み込み時に `sleep→play`、`getup→(アニメなし)`、`reaction1〜5→custom1〜5`、
  `reaction_files→custom_files` へ変換し、次回の保存で新しい名前になる。
* `store`: ファイルが無ければ初期データを作る。壊れたJSON・空・形式不正・文字コード違いは `.broken-日時` へ退避して初期データで続行。
  新しい版は読み取り専用、古い版は変換して `.v<版>.bak` を残す。保存は一時ファイル→置き換え。各起動の最初の上書き前に `.bak` を1回作る。
  変更は `add_listener` で通知する(パネルの一覧更新・カスタム素材の反映がこれを使う)。

### 「話す」の流れ
* `ConversationController.say(id)` が テキスト → アニメ → 音声 の順に開始する。画面・音声・アニメへの出口は `TalkPorts` で注入され、
  `startup/conversation_wiring.py` が Character・VoicePlayer・吹き出しにつなぐ。
* 表示時間 = `1.5 + 0.12 × 文字数`秒(2〜15秒。テキストが無ければ2秒)。音声が鳴っている間は延長する(上限 +30秒)。
  **1回だけ再生のアニメが、表示時間の後も再生中なら、終わるまで延長する**(終了後に0.2秒、最後のコマを見せる。上限あり。
  `TalkPorts.animation_end` = `Character.talk_anim_end`。ループ・素材なし(待機で代用)は延長しない)。
* 同じセリフの0.3秒以内の再選択は無視。別のセリフは置き換え。ドラッグ・クリックで打ち切る。
* 話している間は、歩行・ジャンプ・遊び始めを抑止する。会話の音声は、`wall` / `land` などの偶発イベントでは途切れない。

### 画面(`ui/`)
* 右クリック「会話...」→ 会話パネル(非モーダル。検索・ダブルクリック/Enter/「話す」)→「編集...」で編集画面。設定画面の「会話の編集...」からも開く。
* 吹き出しは別ウィンドウ(フォーカスを奪わず、マウスは素通し)。自分では消えず、消すのは controller。
* 編集画面は、作業コピーを編集して「保存」で `store.update()`。エラーがあると保存できず、注意は表示のみ。
  「返答用カスタムアニメーション」でカスタム1〜5を選ぶと、PNG の割り当て欄(複数選択・名前順)が出る。

### 返答用カスタムアニメーション(`custom1`〜`custom5`、`config.TALK_STATES`)
* 素材は次のどちらか(割り当てが優先)。
  ① 編集画面で PNG を複数選択して割り当てる(`custom_files`。その枠を選んだすべてのセリフに共通)
  ② `assets/custom1/` 〜 `custom5/` に連番で置く。どちらも無ければ待機で代用。
* 反映: Bootstrap が `Sprites.apply_overrides()` を呼ぶ(起動時と、編集画面で保存するたび。変わった状態だけ作り直し、
  サイズ変更と同じ要領でキャッシュを作り直す)。見つからない・PNG でないファイルは、ログに警告して飛ばす。

## ウィンドウ上の歩行(実装済み)

* キャラクターは「画面下端」に加えて、**他アプリのウィンドウの上端**を歩く。端に着くと折り返す(65%)か、
  飛び降りる(35%)。歩き始めに、届く範囲の別ウィンドウへジャンプすることがある。
* 落下・ジャンプ・着地は**既存の FALL 状態と重力**を使う(ジャンプ=計算した初速で FALL に入るだけ)。
* 取得は毎フレームではない: 全走査は0.3秒ごと(別スレッド)、乗っている窓の位置だけ約10msごと。
* 手前のウィンドウに隠れた部分・画面に全身が収まらない高さ(最大化など)・使える範囲外は足場にならない。
  自分のアプリのウィンドウ(吹き出し・パネル等)も足場にならない(各OSの取得部分で自プロセスを除外する。実機での確認はしていない)。
* 設定の「他のウィンドウの上を歩く」でオフにできる(config: `walk_on_windows`)。

| OS | 実装 | 追加ライブラリ | 状態 |
|---|---|---|---|
| Windows | `window_win32.py`(ctypes) | 不要 | 実機未検証(判断ロジックは偽APIでテスト済み) |
| macOS | `window_macos.py` | `pyobjc-framework-Quartz` | 実機未検証 |
| Linux X11 | `window_x11.py` | `python-xlib` | 実機未検証 |
| Linux Wayland | (無効) | - | OSの仕様で他アプリの位置を取得できない。画面下端のみ歩く |

* 使えない環境(ライブラリ無し・Wayland・取得失敗が続いた場合)では自動で画面下端だけの歩行に戻り、
  理由は設定画面に表示される(`mascot.log` にも記録)。
* 権限: Windows は不要。macOS は位置・大きさ・レイヤーだけを読み、タイトルは読まないので、画面収録の許可は
  不要な想定(未検証)。もし必要になった場合は取得が空になり、画面下端のみの歩行になる。
* 座標: OSの生の座標(Windows/X11 はデバイスピクセル)を、Qt の座標へ変換して使う
  (`surfaces/geometry.py`。複数モニター・拡大率違いの変換は実機で未検証)。
* 注意: 「常に最前面に表示」をオフにしていると、ウィンドウをクリックしたときキャラクターがその後ろに
  隠れることがある。この機能を使うときは併用を推奨。

## 検証(`tests/`、詳細は `tests/README.txt`)

PySide6 なしで、Qt を代用品(`harness.py`)に差し替えて検証する。必要なもの: `pip install pillow numpy`。

| スクリプト | 対象 | 件数 |
|---|---|---|
| `test_logic.py` / `test_logic2.py` | 画像キャッシュ・スレッド・先読み | 20 / 8 |
| `test_surfaces.py` | 幾何・各OSの判断ロジック・監視スレッド・足場・ジャンプ計画 | 64 |
| `test_character_ledges.py` | Character.tick のヘッドレス実行(旧 Character との全tick一致を含む) | 61 |
| `test_conversation_store.py` / `_controller.py` | 会話のデータ層・司令塔 | 52 / 55 |
| `test_conversation_editing.py` / `_anim_end.py` / `_custom.py` | 編集ロジック・アニメ終了待ち・カスタム割り当てと旧名の読み替え | 29 / 14 / 34 |
| `test_sprites_overrides.py` | Sprites.apply_overrides(素材の差し替え) | 10 |
| `test_character_talk.py` | 会話と Character の統合(旧 Character との全tick一致を含む) | 41 |
| `bench_*.py` | メモリ・滑らかさの計測(合否なし。実素材と `NYN_ASSETS` が必要。`bench_trim.py` は Linux 専用) | - |

* `tests/data/character_v1.py` / `character_v2.py` は、機能追加前の Character(同一性テストの基準)。**本体と同じ変更を入れて、基準を保つ**。
* 検証していないもの: Qt の実ウィンドウ・描画・音声・読み込み画面、実際のOSのウィンドウ取得、
  吹き出し・会話パネル・編集画面の実機での操作(ロジックの部分はテスト済み)。

## 既知の制限

* Linux(X11)では、キャラクターの窓の透明な余白も入力を受けるため、透明な画素へのクリックは無視する(後ろのウィンドウには届かない)。
  Linux でウィンドウ上を歩くには `python-xlib` が必要(無ければ画面下端のみ)。
* 足場の更新は最大0.3秒遅れる。サイズ変更直後・400% の「遊ぶ」アニメは動きが粗くなることがある。
* カスタム素材の反映(保存の瞬間)に、全アニメのキャッシュを一度作り直すので、数コマ粗くなる可能性がある。
* `assets/animationspeed.json` は読まれない(コードが読むのは `assets/animation.json`)。元の挙動のまま。
* 音声保護(`play_file` の `protect`)のテストと、会話機能のミューテーションテストは、今回は見送った。

## 未実施の分割(次の段階の候補)

* `ui/character.py`(約660行)は、ウィンドウ・物理(歩行/落下/壁)・入力(クリック/ドラッグ)・描画・メニューが
  1クラスに同居している。「機能維持」を優先して手を入れていない。
  分けるなら、物理(`ui/physics.py`)→ 描画(`ui/painter.py`)の順が安全。
* 分割の前に、Character の物理計算を Qt から切り離した単体テストを用意すること。
