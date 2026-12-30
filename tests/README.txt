検証スクリプト(PySide6 なしで、キャッシュ・スレッド・先読みの中核ロジックを検証します)
  ・Qt の画像処理だけを PIL 版に差し替え、mascot パッケージの FrameStore / Animation / Sprites /
    ByteLRU は実物をそのまま使います。Qt 部分(QImage の圧縮/展開、ウィンドウ、描画、音声)は検証していません。
準備: pip install pillow numpy
      環境変数 NYN_ASSETS に、素材の assets フォルダを指定(bench_*.py だけ必要)
実行: python tests/test_logic.py / python tests/test_logic2.py   … 単体テスト(合成素材。素材不要)
      python tests/bench_old.py 100 / python tests/bench_new.py 100  … 旧方式の再現 / 新方式のメモリ比較(実素材)
      python tests/bench_resize.py                                  … サイズ変更直後の滑らかさ
      python tests/bench_trim.py                                    … 縮小後のメモリが残る原因の切り分け(Linux用)
      python tools/check_architecture.py                            … 依存関係の検査

ウィンドウ上の歩行の検証(PySide6 なし)
      python tests/test_surfaces.py     … 幾何・各OSの判断ロジック(偽のAPI)・監視スレッド・足場の地図・ジャンプ計画
      python tests/test_character_ledges.py   … Character.tick をヘッドレスで実行(落下・歩行・折り返し・窓の移動/縮小/閉鎖・ジャンプ・
                                          ドラッグ・複数モニター・20分の乱数試験・従来のCharacterとの全tick一致)
  tests/data/character_v1.py は、この機能を追加する前の Character(同一性テストの基準)。
  ※実際のOSのウィンドウ取得(ctypes / Xlib / Quartz の呼び出し)と、Qt の描画・実ウィンドウは検証していません。

会話機能の検証(PySide6 なし)
      python tests/test_conversation_store.py / test_conversation_controller.py   … データ層・司令塔
      python tests/test_character_talk.py                                               … 会話と Character の統合(ヘッドレス)
      python tests/test_conversation_editing.py                                   … 一覧の絞り込み・編集セッション・アニメ選択肢
      python tests/test_conversation_anim_end.py                                  … 返答アニメが終わるまで表示を延ばす処理・カスタム5つの登録
      python tests/test_conversation_custom.py                                  … カスタムへの PNG 割り当て(保存形式・実在確認・編集操作)
      python tests/test_sprites_overrides.py                                      … Sprites.apply_overrides(素材の差し替え。PySide6/numpy/Pillow が必要)
  ※ 吹き出し・会話パネル・編集画面(ui/speech_bubble.py, conversation_panel.py, conversation_editor.py)は Qt の画面のため、
    実機での確認が必要です(自動テストはありません)。
