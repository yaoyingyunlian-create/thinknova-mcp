"""Standalone local preflight for an isolated copy of a store project."""
import json
import sys

import toolkit


def main():
    toolkit.utf8_stdout()
    args = sys.argv[1:]
    if args == ['verify']:
        return toolkit.verify()
    if not args or args[0] not in ('film-preflight', 'film-index', 'film-worklist'):
        raise SystemExit('TRIAL_READ_ONLY: verify / film-index / film-worklist / film-preflight')
    if args[0] == 'film-preflight' and '--script-only' not in args:
        raise SystemExit('TRIAL_SCRIPT_ONLY_REQUIRED')
    if args[0] == 'film-index' and any(arg.startswith('--s') and not arg.startswith('--source') for arg in args):
        raise SystemExit('TRIAL_CARD_WRITE_DISABLED')
    manifest = json.loads(toolkit.MANIFEST.read_text(encoding='utf-8'))
    if (manifest['version'] != 'thinknova-automation-toolkit-v3.1.99'
            or toolkit.manifest_mismatches(toolkit.ROOT, manifest)):
        raise SystemExit('TRIAL_MANIFEST_INVALID')
    return toolkit.main(offline_trial=True)


if __name__ == '__main__':
    sys.exit(main())
