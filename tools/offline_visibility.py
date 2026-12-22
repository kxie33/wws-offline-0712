"""Executed after the offline Vehicle module in the 0.7.12 client."""

_offline_original_appear = Vehicle.startAppearing
_offline_original_hide = Vehicle.startDissapearing


def _offline_unspotted(ship):
    return (not getattr(ship, 'isDestroyed', False)
            and not getattr(ship, 'isPlayer', True)
            and getattr(ship, 'isAlive', False)
            and getattr(ship, 'uiEnabled', True) == 0)


def _offline_hide(ship, *args, **kwargs):
    # Only latch an explicit fade with markers disabled. Camera fades and
    # initial resource loading alone must never put a ship into this state.
    if _offline_unspotted(ship):
        ship._offline_contact_lost = True
    return _offline_original_hide(ship, *args, **kwargs)


def _offline_appear(ship, *args, **kwargs):
    # DizzleOwner schedules tryAppear at TIMER_VISIBILITY + 1.5 even if
    # the server still has the ship concealed. Rediscovery sets uiEnabled first.
    if getattr(ship, '_offline_contact_lost', False):
        if _offline_unspotted(ship):
            return
        ship._offline_contact_lost = False
    return _offline_original_appear(ship, *args, **kwargs)


Vehicle.startDissapearing = _offline_hide
Vehicle.startAppearing = _offline_appear
