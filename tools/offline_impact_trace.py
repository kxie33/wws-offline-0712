"""Append to the existing Vehicle module in the 1219756 offline client."""
HOOK = '''_original_shot_decal = Vehicle.onShotDecal
_decal_samples = {}
def _offline_shot_decal(self, data):
    result = _original_shot_decal(self, data)
    try:
        key = getattr(self, 'id', 0)
        count = _decal_samples.get(key, 0) + 1
        _decal_samples[key] = count
        if count in (1, 5, 25, 100):
            marks = getattr(getattr(self, 'shotDecals', None), 'decals', ())
            mark = marks[-1] if marks else None
            print '[OfflineDecal] target=%s received=%d retained=%d attached=%s size=%s pos=%s' % (key, count, len(marks), getattr(mark, 'isAttached', None), getattr(mark, 'size', None), getattr(mark, 'pos', None))
    except Exception as exc:
        print '[OfflineDecal] diagnostic failed', exc
    return result
Vehicle.onShotDecal = _offline_shot_decal
'''
