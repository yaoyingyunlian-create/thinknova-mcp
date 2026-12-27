"""Validate the revision 65 story plan used by MCP quotes and local film jobs."""

import re
import unicodedata

BEATS = ('concern', 'explanation', 'process', 'result', 'action')
LINE_KEYS = ('speaker', 'text', 'kind', 'visual')


def effective_line(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', value).casefold() if c.isalnum())


def validate_story_plan(plan, closing=None):
    def text(value, limit):
        return (isinstance(value, str) and 0 < len(value) <= limit and value == value.strip()
                and all(unicodedata.category(char) not in ('Cc', 'Zl', 'Zp') for char in value))

    def invalid(field, segment=None):
        suffix = f' (segment {segment})' if segment is not None else ''
        raise ValueError(f'FILM_STORY_PLAN_INVALID: {field}{suffix}')

    if (not isinstance(plan, dict) or set(plan) != {'version', 'concern', 'segments', 'beats'}
            or type(plan['version']) is not int or plan['version'] not in (1, 2) or not text(plan['concern'], 240)):
        invalid('story_plan')
    v2 = plan['version'] == 2
    segments, beats = plan['segments'], plan['beats']
    if not isinstance(segments, list) or len(segments) not in (3, 4):
        invalid('story_plan.segments')
    if not isinstance(beats, list) or len(beats) > len(BEATS):
        invalid('story_plan.beats')
    kinds = [beat.get('type') if isinstance(beat, dict) else None for beat in beats]
    if any(kind not in BEATS for kind in kinds):
        invalid('story_plan.beats')
    for index, segment in enumerate(segments, 1):
        if (not isinstance(segment, dict) or set(segment) != {'duration_seconds', 'dialogue'}
                or type(segment['duration_seconds']) is not int or not 10 <= segment['duration_seconds'] <= 15
                or not isinstance(segment['dialogue'], list) or len(segment['dialogue']) > 8):
            invalid('story_plan.segments', index)
        for line in segment['dialogue']:
            if (not isinstance(line, dict) or set(line) != set(LINE_KEYS)
                    or (not v2 and line.get('speaker') not in ('staff', 'customer'))
                    or (v2 and (not text(line.get('speaker'), 50) or re.search(r'[:：]', line['speaker'])))
                    or line.get('kind') not in ('question', 'answer', 'statement')
                    or not text(line.get('text'), 120) or not text(line.get('visual'), 480)):
                invalid('story_plan.segments.dialogue', index)
            if not effective_line(line['text']):
                invalid('story_plan.segments.dialogue', index)
    if not any(s['dialogue'] for s in segments):
        invalid('story_plan.segments.dialogue')
    previous_position = (0, 0)
    for kind, beat in zip(kinds, beats):
        if (not isinstance(beat, dict) or set(beat) != {'type', 'segment', 'line', 'visual'}
                or beat['type'] != kind or type(beat['segment']) is not int or not 1 <= beat['segment'] <= len(segments)
                or type(beat['line']) is not int or not text(beat['visual'], 480)):
            invalid(f'story_plan.beats.{kind}')
        segment, line = beat['segment'], beat['line']
        dialogue = segments[segment - 1]['dialogue']
        position = (segment, line)
        valid_line = not dialogue if line == 0 else 1 <= line <= len(dialogue)
        if position < previous_position or not valid_line:
            invalid(f'story_plan.beats.{kind}', segment)
        previous_position = position
    for index, segment in enumerate(segments, 1):
        for line in segment['dialogue']:
            direct_action = re.search(r'^(?:请|欢迎|记得)?\s*(?:到店|来店|私信|WhatsApp|PM\b|DM\b)|'
                                      r'^(?:please\s+)?(?:visit us|visit the shop|send us|message us|contact us)|'
                                      r'想.{0,12}(?:就|可)\s*(?:到店|来店|私信)', line['text'], re.I)
            if (re.search(r'评论区|留言区|評論區|留言區|comment below|leave (?:a |your )?comment|in the comments', line['text'], re.I)
                    or direct_action and closing is not None and line['text'] not in closing):
                invalid('story_plan.viewer_action', index)
    source = sum(segment['duration_seconds'] for segment in segments)
    return {'source_seconds': source, 'estimated_final_seconds': round(source / 1.25, 2), 'playback_rate': 1.25,
            'duration_advisory': ('BELOW_TARGET_BEFORE_TRIMMING' if source < 38 else
                                  'TRIM_TO_TARGET_WITHOUT_CUTTING_DIALOGUE' if source > 50 else None)}


def check_story_segments(plan, segments):
    if not isinstance(segments, list) or len(segments) != len(plan['segments']):
        raise ValueError('FILM_STORY_PLAN_INVALID: story_plan.segments')
    for index, (approved, actual) in enumerate(zip(plan['segments'], segments), 1):
        dialogue = actual.get('dialogue') if isinstance(actual, dict) else None
        if (not isinstance(dialogue, list) or any(not isinstance(line, dict) for line in dialogue)
                or [{key: line.get(key) for key in LINE_KEYS} for line in dialogue] != approved['dialogue']
                or actual.get('duration_seconds', actual.get('planned_seconds')) != approved['duration_seconds']):
            raise ValueError(f'FILM_STORY_PLAN_INVALID: story_plan.segments (segment {index})')
