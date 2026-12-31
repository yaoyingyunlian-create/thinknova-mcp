"""Only stable, non-sensitive material reasons may leave the workspace."""


def material_code(reason):
    if reason in ('preview_unreadable', 'source_unreadable', 'authorization_missing',
                  'authorization_mismatch', 'usage_binding_mismatch', 'privacy_unverified'):
        return 'FILM_' + reason.upper()
    return 'FILM_MATERIAL_UNVERIFIED'
