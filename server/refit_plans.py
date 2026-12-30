"""Shared, fixed 1219756 ship and unit identifiers for the local refits.

Also embedded into the client overlay. Keep this file ASCII and import-free.
Slot edits map destination -> (donor ship, donor slot, number of options).
The mount order is lexical, as in the client's visual slot tables.
"""

_REFIT_UNITS = {
    '_Hull': ('H', 0xc2800), '_Artillery': ('A', 0xfa800),
    '_Torpedoes': ('T', 0x62800), '_Engine': ('E', 0xda800), '_Suo': ('S', 0x6a800)
}

# San Juan uses stock Atlanta geometry. Reserve separate projectile records
# because the same Mk 32, Mk 38 and Mk 15 rounds are used on other ships.
SAN_JUAN = 'PASC971'
SAN_JUAN_ROUNDS = {
    4248814576: (3276784624, 'PAPA971_San_Juan_HE'),
    4290757616: (3275736048, 'PAPA972_San_Juan_AP'),
    4263920624: (3276162032, 'PAPT971_San_Juan_Mk15'),
}
SAN_JUAN_REACH = 1.20
SAN_JUAN_RATE = 1.20
SAN_JUAN_TORPEDO_RANGE = 7000. / 30.  # Both banks store this in world units.


def san_juan_round(original):
    kind = original['ammoType']
    if kind == 'torpedo':
        return dict(speed=original['speed']+3., maxDist=SAN_JUAN_TORPEDO_RANGE)
    changes = dict(bulletSpeed=original['bulletSpeed']*1.30)
    if kind == 'HE':
        changes['alphaPiercingHE'] = original['alphaPiercingHE']*1.35
    return changes


def _refit(code, name, base, main=None, secondary=None, tubes=None, slots=None,
           speed=None, unit_number=None):
    # The low 20 bits identify nation and class. Never reuse a released ID.
    number = int(code[4:])
    sid = ((4095-number) << 20) | (base & 0xfffff)
    return sid, dict(base=base, code=code, name=code+'_'+name, main=main,
                     secondary=secondary, tubes=tubes, slots=slots or {}, speed=speed,
                     unit_number=unit_number or number)


REFIT_PLANS = dict((
    _refit('PASB961', 'Green_Mountain', 4179572720, speed=38.,
           slots={3:(4179572560,2,3)}),
    _refit('PASD962', 'Sledgehammer', 4281219056, main=4273911792),
    _refit('PJSB963', 'Shigure_Kai', 4276041424, main=3760142160,
           secondary=4259231440, slots={3:(3760142160,2,3)}),
    _refit('PRSD964', 'Buran', 4179506640, main=4074682352),
    _refit('PASB965', 'Badlands', 4277090288, main=4179572528,
           secondary=4179572528, slots={3:(4179572528,3,3)}),
    _refit('PASC966', 'Fog_Bank', 4273911792,
           slots={2:(4179539920,3,3), 3:(4179539920,1,3)}),
    _refit('PGSC967', 'Nordlicht', 4179539760, main=4259231440,
           tubes=4179539920, unit_number=927),
    _refit('PFSC968', 'Orage', 4179539792, main=3760109552,
           secondary=3760109008, slots={4:(3760109008,2,3)}),
    _refit('PBSC969', 'Tempest', 4179539920, main=4074682352,
           slots={3:(4074682352,2,3)}),
    _refit('PZSD970', 'Hai_Feng', 4179506384, main=4179506640,
           tubes=4281219056, slots={3:(4179507152,2,3)}),
    # PAU*971 is in use by the original US modules.
    _refit(SAN_JUAN, 'San_Juan', 4288591856, unit_number=970),
))


def refit_unit(plan, kind):
    letter, bits = _REFIT_UNITS[kind]
    number = plan['unit_number']
    code = '%sU%s%03d' % (plan['code'][:2], letter, number)
    mid = ((4095-number) << 20) | bits | (plan['base'] & 0x7ff)
    return mid, code, code+'_'+plan['code']+kind


def refit_gold(plan):
    if plan['code'] == SAN_JUAN:
        return 2275
    return {'B':8500, 'C':5950, 'D':5100}[plan['code'][3]]
