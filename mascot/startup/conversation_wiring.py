# -*- coding: utf-8 -*-
"""会話の司令塔を、Character・音声・(吹き出し)につなぐ。依存: conversation のみ。Qt も使わない(つなぎ方をここに集め、テストできるようにする)。"""
from mascot.conversation.controller import TalkPorts


def wire_conversation(controller, character, voice, sprites, bubble=None):
    """
    返答のテキスト・アニメーション・音声の出口を、既存の仕組みにつなぐ。
      アニメーション … Character の既存の連番再生(start_talk / extend_talk / end_talk)
      音声           … VoicePlayer.play_file(protect=True: 着地・壁の音で途切れさせない)
      テキスト       … 吹き出し(bubble)。None の間は表示しない
    """
    controller.ports = TalkPorts(
        show_text=bubble.show_text if bubble is not None else None,
        hide_text=bubble.hide_text if bubble is not None else None,
        start_animation=character.start_talk,
        extend_animation=character.extend_talk,
        end_animation=character.end_talk,
        animation_end=character.talk_anim_end,
        play_voice=lambda path: voice.play_file(path, protect=True),
        stop_voice=voice.stop,
        voice_busy=voice.is_playing,
        known_animations=lambda: list(sprites.anims.keys()),
    )
