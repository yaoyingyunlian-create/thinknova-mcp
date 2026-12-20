"""Select the installed FFmpeg's actual output timing option."""
from functools import lru_cache
import subprocess


@lru_cache(maxsize=4)
def passthrough(executable):
    try:
        help_text = subprocess.run([executable, '-hide_banner', '-h', 'full'],
                                   capture_output=True, timeout=10, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        help_text = b''
    if b'-fps_mode' not in help_text and b'-vsync ' in help_text:
        return ('-vsync', '0')
    return ('-fps_mode', 'passthrough')
