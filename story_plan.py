"""Validate the revision 65 story plan used by MCP quotes and local film jobs."""

import json
import re
import unicodedata

BEATS = ('concern', 'explanation', 'process', 'result', 'action')
LINE_KEYS = ('speaker', 'text', 'kind', 'visual')


def effective_line(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', value).casefold() if c.isalnum())


class StoryPlanError(ValueError):
    def __init__(self, field, kind='field', reason='invalid value'):
        self.field = field
        self.kind = kind
        super().__init__(f'FILM_STORY_PLAN_INVALID: {field}: {reason}')


def script_error(error):
    code = str(error).partition(':')[0]
    result = dict(detail=str(error))
    if isinstance(error, (json.JSONDecodeError, UnicodeDecodeError)):
        result.update(error='FILM_SCRIPT_DRAFT_INVALID', error_kind='json',
                      next_action='fix_utf8_json_then_repeat_preflight')
        if isinstance(error, json.JSONDecodeError):
            result.update(line=error.lineno, column=error.colno)
    elif isinstance(error, OSError) or code == 'FILM_SCRIPT_DRAFT_REQUIRED':
        result.update(error='FILM_SCRIPT_DRAFT_REQUIRED' if code == 'FILM_SCRIPT_DRAFT_REQUIRED'
                      else 'FILM_SCRIPT_DRAFT_INVALID', error_kind='file_path',
                      next_action='check_local_job_file_path_and_permissions_then_retry')
    elif isinstance(error, StoryPlanError):
        result.update(error=code, error_kind=error.kind, field=error.field,
                      next_action=f'fix_story_plan_{error.kind}_then_repeat_preflight')
    elif code == 'FILM_SCRIPT_DRAFT_INVALID':
        result.update(error=code, error_kind='structure', missing_fields=['job: JSON object required'],
                      next_action='provide_job_json_object_then_repeat_preflight')
    else:
        result['error'] = code if re.fullmatch(r'(?:FILM|WRITING)_[A-Z_]+', code) else 'FILM_SCRIPT_INVALID'
    return result


def validate_story_plan(plan, closing=None):
    def text(value, limit):
        return (isinstance(value, str) and 0 < len(value) <= limit and value == value.strip()
                and all(unicodedata.category(char) not in ('Cc', 'Zl', 'Zp') for char in value))

    def invalid(field, segment=None):
        suffix = f' (segment {segment})' if segment is not None else ''
        raise StoryPlanError(field + suffix)

    def exact(obj, path, keys):
        if not isinstance(obj, dict):
            raise StoryPlanError(path, 'structure', 'expected an object')
        for key in keys:
            if key not in obj:
                raise StoryPlanError(f'{path}.{key}', reason='required')
        if len(obj) != len(keys):
            extra = next(k for k in obj if k not in keys)
            raise StoryPlanError(f'{path}.{extra}', 'structure', 'unexpected key')

    exact(plan, 'story_plan', ('version', 'concern', 'segments', 'beats'))
    if type(plan['version']) is not int or plan['version'] not in (1, 2):
        raise StoryPlanError('story_plan.version', reason='expected integer 1 or 2')
    if not text(plan['concern'], 240):
        invalid('story_plan.concern')
    v2 = plan['version'] == 2
    segments, beats = plan['segments'], plan['beats']
    if not isinstance(segments, list) or len(segments) not in (3, 4):
        raise StoryPlanError('story_plan.segments', 'structure', 'expected 3 or 4 segments')
    if not isinstance(beats, list) or len(beats) > len(BEATS):
        raise StoryPlanError('story_plan.beats', 'structure', 'expected a list of at most 5 beats')
    for index, segment in enumerate(segments, 1):
        path = f'story_plan.segments[{index - 1}]'
        exact(segment, path, ('duration_seconds', 'dialogue'))
        if type(segment['duration_seconds']) is not int or not 10 <= segment['duration_seconds'] <= 15:
            raise StoryPlanError(path + '.duration_seconds', reason='expected integer 10-15')
        if not isinstance(segment['dialogue'], list) or len(segment['dialogue']) > 8:
            raise StoryPlanError(path + '.dialogue', 'structure', 'expected a list of at most 8 lines')
        for offset, line in enumerate(segment['dialogue']):
            entry = f'{path}.dialogue[{offset}]'
            exact(line, entry, LINE_KEYS)
            if ((not v2 and line['speaker'] not in ('staff', 'customer'))
                    or (v2 and (not text(line['speaker'], 50) or re.search(r'[:：]', line['speaker'])))):
                invalid(entry + '.speaker')
            if line['kind'] not in ('question', 'answer', 'statement'):
                invalid(entry + '.kind')
            if not text(line['text'], 120) or not effective_line(line['text']):
                invalid(entry + '.text')
            if not text(line['visual'], 480):
                invalid(entry + '.visual')
    if not any(s['dialogue'] for s in segments):
        invalid('story_plan.segments.dialogue')
    previous_position = (0, 0)
    for offset, beat in enumerate(beats):
        path = f'story_plan.beats[{offset}]'
        exact(beat, path, ('type', 'segment', 'line', 'visual'))
        if beat['type'] not in BEATS:
            invalid(path + '.type')
        if type(beat['segment']) is not int or not 1 <= beat['segment'] <= len(segments):
            invalid(path + '.segment')
        if type(beat['line']) is not int:
            invalid(path + '.line')
        if not text(beat['visual'], 480):
            invalid(path + '.visual')
        segment, line = beat['segment'], beat['line']
        dialogue = segments[segment - 1]['dialogue']
        position = (segment, line)
        valid_line = not dialogue if line == 0 else 1 <= line <= len(dialogue)
        if position < previous_position or not valid_line:
            invalid(path + '.line' if not valid_line else path + '.segment')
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
        raise StoryPlanError('story_plan.segments', 'structure', 'segment count mismatch')
    for index, (approved, actual) in enumerate(zip(plan['segments'], segments), 1):
        dialogue = actual.get('dialogue') if isinstance(actual, dict) else None
        if (not isinstance(dialogue, list) or any(not isinstance(line, dict) for line in dialogue)
                or [{key: line.get(key) for key in LINE_KEYS} for line in dialogue] != approved['dialogue']
                or actual.get('duration_seconds', actual.get('planned_seconds')) != approved['duration_seconds']):
            raise StoryPlanError(f'story_plan.segments[{index - 1}]',
                                 reason=f'dialogue or duration mismatch (segment {index})')
