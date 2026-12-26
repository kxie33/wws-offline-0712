"""Offline 1219756 fitting balance. Shared by the server and the client overlay."""

# Native ship tree edges: tier X ship, required hull, tier XI ship.
# Both ends use IDs. Only GameParams uses names for nextShips.
NATIVE_XI_LINKS = (
    (4276041424, 3339464400, 4178523856),  # Yamato -> Satsuma
    (4277090288, 3318493168, 4178524144),  # Montana -> Maine
    (4179539760, 3349950256, 4178491184),  # Hindenburg -> Clausewitz
    (4179572560, 3339464528, 4178523984),  # Republique -> Patrie
)

# The 15.11 PCM numbers overlap the local ARP catalog. Allocate independent
# 1219756 IDs. Slot numbers are zero-based. Never include special ARP clones.
XI_CARRIERS = ('PJSA111','PBSA111','PASA111')
XI_SURFACE = ('PRSC111','PBSB111','PJSD111','PISB011','PRSB111','PGSB111','PFSC111',
              'PFSB111','PISC111','PJSC021','PZSD111','PASC011','PASB111','PBSC111',
              'PJSB111','PGSC111','PRSD111','PWSD111','PASD111','PASC111')
XI_TORPEDO = ('PJSD111','PFSC111','PISC111','PJSC021','PZSD111','PBSC111',
              'PGSC111','PRSD111','PWSD111','PASD111')
XI_MODS = {}
for number, (label,slot,template,ships,effects) in enumerate((
        ('Movement',1,'PCM021_Engine_Mod_I',XI_SURFACE,
         dict(engineCritProb=.8,engineRepairTime=.8,SGCritProb=.8,SGRepairTime=.8)),
        ('Torpedo',2,'PCM014_Torpedo_Mod_III',XI_TORPEDO,
         dict(xiTorpedoSpeed=1.05,GTCritProb=.6,GTRotationSpeed=1.2)),
        ('Duration',4,'PCM023_DamageControl_Mod_II',XI_SURFACE,dict(xiWorkTime=1.1)),
        ('Auxiliary',5,'PCM018_AirDefense_Mod_III',XI_SURFACE+XI_CARRIERS,dict(AAAura=1.15,GSShotDelay=.8)),
        ('Fighter',3,'PCM017_Airplanes_Mod_III',XI_CARRIERS,dict(airplanesFighterVitalityTime=1.075)),
        ('TorpedoBomber',3,'PCM017_Airplanes_Mod_III',XI_CARRIERS,dict(xiBomberHealth=1.075)),
        ('DiveBomber',3,'PCM017_Airplanes_Mod_III',XI_CARRIERS,dict(xiDiveHealth=1.075)),
        ('AirTorpedo',2,'PCM009_FlightControl_Mod_I',XI_CARRIERS,dict(xiAirTorpedoSpeed=1.05)),
        # Optional adaptations of the tier X predecessors' unique upgrades.
        ('Satsuma',5,'PCM013_MainGun_Mod_III',('PJSB111',),dict(GMIdealRadius=.76,GMRotationSpeed=.935)),
        ('Maine',4,'PCM035_SteeringGear_Mod_III',('PASB111',),
         dict(SGRudderTime=.4,SGRepairTime=.1,burnTime=.75,floodTime=.75)),
        ('Patrie',5,'PCM013_MainGun_Mod_III',('PFSB111',),dict(GMShotDelay=.7,burnTime=1.075,floodTime=1.075)),
        ('Clausewitz',4,'PCM035_SteeringGear_Mod_III',('PGSC111',),
         dict(xiRepairTime=1.3,SGRudderTime=.55,burnTime=.4,floodTime=.4))),98):
    ident = 4192391088-(number-97)*1048576
    price = 5000000 if number>=106 else (125000,250000,500000,1000000,2000000,3000000)[slot]
    XI_MODS[ident] = ('PCM%03d_XI_%s'%(number,label),slot,template,price,effects,ships)


def dive_axes(normal, outer, manual):
    # The narrowest standard HE template (Hakuryu) is the minimum
    # footprint. Native AP point drops otherwise fit inside a BB beam.
    scale = .85 * (.9 if manual else 1.)
    return tuple(scale * (max(base, floor) + .70 * max(0., wide - base))
                 for base, wide, floor in zip(normal, outer, (4.47, 11.175)))


_LOWER = set(('GMCritProb GMRepairTime GMIdealRadius GMShotDelay GSIdealRadius '
              'GSShotDelay GTCritProb GTRepairTime GTShotDelay PMCritProb '
              'PMDetonationProb PMRepairTime SGCritProb SGRepairTime SGRudderTime '
              'airplanesPrepareTime burnProb burnTime engineBackwardUpTime '
              'engineCritProb engineForwardUpTime engineRepairTime floodProb floodTime '
              'visibilityDistCoeff').split())
_HIGHER = set(('AAAura AAMaxDist ADMaxHP GMMaxDist GMMaxHP GMRotationSpeed '
               'GSMaxDist GSMaxHP GTMaxHP GTRotationSpeed airDefenseDispWorkTime '
               'airplanesAmmoCount airplanesAntiAirAura airplanesBomberVitalityTime '
               'airplanesFighterVitalityTime airplanesSpeed crashCrewWorkTime '
               'engineBackwardForsageMaxSpeed engineBackwardForsagePower '
               'engineForwardForsageMaxSpeed engineForwardForsagePower rlsSearchWorkTime '
               'scoutWorkTime shootShift smokeGeneratorLifeTime smokeGeneratorWorkTime '
               'sonarSearchWorkTime speedBoosterWorkTime visionDistCoeff '
               'visionTorpedoCoeff visionXRayShipCoeff').split())


# Legendary multipliers are final, including the existing tradeoffs. The
# same table feeds the port descriptions and the server. Keep unrelated
# template fields (e.g. engine physics on Des Moines) on their old path.
LEGENDARY = {
    'PCM043': dict(GMRotationSpeed=1.6,SGRudderTime=.35,SGRepairTime=.1),
    'PCM044': dict(GMShotDelay=.66,GMMaxDist=.94,GMRotationSpeed=.9675),
    'PCM045': dict(GMShotDelay=.72,GSShotDelay=.65,GMMaxDist=.98,GMRotationSpeed=.9825),
    'PCM046': dict(GMIdealRadius=.76,GMShotDelay=.85,GMRotationSpeed=.9525),
    'PCM047': dict(SGRudderTime=.4,SGRepairTime=.1,burnTime=.65,floodTime=.45),
    'PCM048': dict(GMIdealRadius=.78,GMMaxDist=1.18,SGRudderTime=.6),
    'PCM049': dict(GMRepairTime=.15,SGRudderTime=.55,burnTime=.35,floodTime=.1),
    'PCM050': dict(GMMaxDist=1.2,GMShotDelay=.76,visibilityDistCoeff=1.05),
    'PCM051': dict(visibilityDistCoeff=.85,shootShift=1.18,smokeGeneratorWorkTime=3.25,
                   smokeGeneratorLifeTime=.925),
    'PCM052': dict(engineForwardUpTime=.15,engineBackwardUpTime=.15,SGRudderTime=.55,rlsSearchWorkTime=.975),
    'PCM053': dict(rlsSearchWorkTime=1.4,airDefenseDispWorkTime=1.5,sonarSearchWorkTime=1.5),
    'PCM054': dict(GMIdealRadius=.73,GMMaxDist=1.2,GMRotationSpeed=.9675),
    'PCM055': dict(GMMaxDist=1.2,GMShotDelay=.82,GMRotationSpeed=.935),
    'PCM056': dict(visibilityDistCoeff=.85,GTShotDelay=.7),
    'PCM057': dict(GTShotDelay=.55,GTCritProb=1.125,GTRotationSpeed=.8),
    'PCM058': dict(visibilityDistCoeff=.75,shootShift=1.12,GTShotDelay=1.025,GMShotDelay=1.075),
    'PCM059': dict(GMShotDelay=.78,GTShotDelay=.75,rlsSearchWorkTime=.925,smokeGeneratorLifeTime=.925),
    'PCM060': dict(GMShotDelay=.66,GTShotDelay=1.025,GMRotationSpeed=.9825),
    'PCM061': dict(airplanesBomberVitalityTime=1.55,airplanesSpeed=.9875),
    'PCM062': dict(airplanesSpeed=1.12,airplanesFighterVitalityTime=1.25),
}

TRADEOFF_SIX = frozenset(('PCM013','PCM014','PCM052'))


def sixth_factor(field,value):
    penalty = (value<1.) != (field in _LOWER)
    return round(max(.1,1.+(value-1.)*(.5 if penalty else 1.1)),8)


def _base_upgrade(field, value, code):
    if code == 'PCM006' and field == 'GMShotDelay':
        return .85
    if value == 1 or field not in _LOWER | _HIGHER:
        return value
    if (value < 1) != (field in _LOWER):
        return 1. + (value - 1.) * .5
    if field in ('GMRotationSpeed', 'GTRotationSpeed'):
        return max(1.5, 1. + (value - 1.) * 2.5)
    scale = 2. if field in ('burnProb', 'floodProb', 'GMIdealRadius') else 1.5
    return round(max(.1, 1. + (value - 1.) * scale), 8)


def upgrade(field,value,code=None):
    if code in LEGENDARY and field in LEGENDARY[code] and value!=1.:
        return LEGENDARY[code][field]
    tuned = _base_upgrade(field,value,code)
    if code in TRADEOFF_SIX and field in _LOWER | _HIGHER:
        return sixth_factor(field,tuned)
    return tuned


# Imported variants whose legacy counterparts already have a unique upgrade.
# Use exact installed names. PISC110 is Castilla here, not Venezia.
UNIQUE_VARIANTS = {
    'PCM043': 'PBSB920_MC_Conqueror', 'PCM046': 'PJSB710_FBO_Yamato',
    'PCM047': 'PASB820_BA_Montana', 'PCM048': 'PJSC890_CLR_Zao',
    'PCM049': 'PGSC890_Azur_Hindenburg', 'PCM056': 'PGSD910_East_Z_52',
    'PCM057': 'PJSD890_AZUR_Shimakaze', 'PCM061': 'PASA110_Midway',
    'PCM062': 'PJSA110_Hakuryu',
}

# 15.11 unique upgrades on 1219756 hulls. Separate IDs avoid the ARP and XI
# ranges. Effects starting with xi are applied by the offline battle only.
# Charge deltas are additive and are never multiplied like timing factors.
UNIQUE_MODS = {}
UNIQUE_CHARGES = {}
def _unique(number,label,slot,owners,effects,charges=None):
    key=4192391088-(number-97)*1048576
    template='PCM046_Special_Mod_I_Yamato' if slot==5 else 'PCM047_Special_Mod_I_Montana'
    UNIQUE_MODS[key]=('PCM%03d_Unique_%s'%(number,label),slot,template,5000000,effects,owners.split())
    if charges:
        UNIQUE_CHARGES[key]=charges


_unique(110,'Daring',4,'PBSD110_Daring',
        dict(visibilityDistCoeff=.85,xiTorpedoSpeed=1.2,GTShotDelay=.7,GMShotDelay=1.12))
_unique(111,'Kleber',5,'PFSD110_Kleber PFSD810_Colorful_Kleber',
        dict(visibilityDistCoeff=.73,GMShotDelay=1.3))
_unique(112,'Harugumo',4,'PJSD210_Harugumo',
        dict(smokeGeneratorLifeTime=1.45,smokeGeneratorWorkTime=2.25,GMShotDelay=.9),{'*':1})
_unique(113,'Kremlin',5,'PRSB110_Sovetskaya_Rossiya',
        dict(GMShotDelay=.72,GMMaxDist=.94),{'*':1})
# RTS planes use deck servicing instead of a per-squadron boost gauge.
_unique(114,'Audacious',5,'PASA210_Audacious',
        dict(visibilityDistCoeff=.82,engineForwardUpTime=.25,engineBackwardUpTime=.25,
             SGRudderTime=.6,airplanesPrepareTime=.7))
_unique(115,'ARPYamato',5,'PJSB700_ARP_Yamato',
        dict(GMIdealRadius=.75,GMRotationSpeed=.935))
_unique(116,'Halland',5,'PWSD110_Halland',dict(xiBoostBonus=1.12),{'*':1})
# The local Venezia has sonar instead of an exhaust smoke generator.
_unique(117,'Venezia',4,'PISC003_Venezia',dict(xiSonarReload=.4,sonarSearchWorkTime=1.4),{'sonar':2})
_unique(118,'Petropavlovsk',5,'PRSC310_Petropavlovsk PRSC920_PostApoc_Petropavlovsk',
        dict(xiAPDamage=1.12,GMIdealRadius=.78,xiWorkTime=.875))
_unique(119,'Richthofen',5,'PGSA110_Manfred_Richthofen PGSA910_Pinata_Richthofen',
        dict(xiBomberHealth=1.3,xiAirTorpedoArming=.85,xiAirTorpedoDamage=1.15))
_unique(120,'Elbing',5,'PGSD210_Elbing',
        dict(xiBoostBonus=1.16,GMRotationSpeed=2.2,GMShotDelay=.85,GMMaxDist=.96))
# Local air support is a spotter. Vermont has no ASW reload and Colombo
# pays the reduced one-charge penalty on its catapult instead of smoke.
_unique(121,'GoudenLeeuw',5,'PGSC010_Gouden_Leeuw',
        dict(scoutWorkTime=1.5,GMMaxDist=1.24),{'scout':1})
_unique(122,'Vermont',4,'PASB110_Vermont',dict(AAAura=1.4,GMShotDelay=.8))
_unique(123,'Colombo',5,'PISB110_Cristoforo_Colombo',
        dict(GMIdealRadius=.78,GMShotDelay=.85),{'scout':-1,'fighter':-1})


def skill(field, value):
    if field == 'launcherCoefficient':
        return .75
    if field == 'bomberCoefficient':
        return .65
    if field in ('critRudderTimeCoefficient', 'burnTimePenalty', 'consumablePlaneSpeedCoefficient',
                 'fightersSpeedCoefficient'):
        return 1. + (value - 1.) * .5
    if field.startswith('chanceToSetOnFireBonus'):
        return value * .5 if value < 0 else value * 2.
    if field == 'torpedoRangeCoefficient':
        return 1. + abs(1. - value)
    if field == 'probabilityBonus':
        return value * 2.
    if field == 'additionalConsumables':
        return value + 1 if value else 0
    if field in ('bigGunBonus', 'smallGunBonus', 'timeStep', 'fightersEfficiencyCoefficient'):
        return value * 1.5
    if field in ('alertMinDistance', 'healthPerLevel', 'torpedoSpeedBonus'):
        return int(value * 1.5 + .5)
    if 'Coefficient' in field or field.endswith('Coef') or field in ('atbaIdealRadiusHi','atbaIdealRadiusLo'):
        return round(max(.1, 1. + (value - 1.) * 1.5), 8)
    # Keep skill IDs, HP step, Boolean switches and formation sizes intact.
    return value


def flood_factor(skills):
    # Torpedo Armament Expertise also increases flooding buildup. Half bonus in retraining.
    return 1. + min(1., max(0., (1. - skills.get(4, {}).get('launcherCoefficient', 1.)) / .25))


# Native component fields omitted by the compact battle catalog.
EXTRA = {
    'PCM001': {'GMCritProb': 0.8, 'GMRepairTime': 0.8, 'PMCritProb': 0.8, 'PMDetonationProb': 0.8, 'PMRepairTime': 0.8},
    'PCM002': {'GTCritProb': 0.8, 'GTRepairTime': 0.8},
    'PCM004': {'ADMaxHP': 1.2},
    'PCM005': {'GSMaxHP': 1.2},
    'PCM006': {'GMRotationSpeed': 1.15},
    'PCM007': {'GTRepairTime': 0.9, 'GTRotationSpeed': 1.2},
    'PCM013': {'GMRotationSpeed': 0.87},
    'PCM014': {'GTCritProb': 1.5},
    'PCM021': {'engineCritProb': 0.8, 'engineRepairTime': 0.8},
    'PCM022': {'SGCritProb': 0.8, 'SGRepairTime': 0.8},
    'PCM024': {'engineBackwardForsageMaxSpeed': 2.4, 'engineForwardForsageMaxSpeed': 2.4},
    'PCM026': {'visionDistCoeff': 1.2},
    'PCM030': {'GMCritProb': 0.8, 'GMMaxHP': 1.5, 'GMRepairTime': 0.8, 'GTCritProb': 0.8, 'GTMaxHP': 1.5, 'GTRepairTime': 0.8},
    'PCM031': {'ADMaxHP': 2.0, 'GSMaxHP': 2.0},
    'PCM032': {'PMDetonationProb': 0.3},
    'PCM033': {'GTRotationSpeed': 1.2},
    'PCM034': {'GMRotationSpeed': 1.2, 'GTRotationSpeed': 1.2},
    'PCM035': {'SGRepairTime': 0.2},
    'PCM043': {'GMRotationSpeed': 1.13, 'SGRepairTime': 0.2},
    'PCM044': {'GMRotationSpeed': 0.87},
    'PCM045': {'GMRotationSpeed': 0.93},
    'PCM046': {'GMRotationSpeed': 0.81},
    'PCM047': {'SGRepairTime': 0.3},
    'PCM049': {'GMRepairTime': 0.5},
    'PCM052': {'engineBackwardForsageMaxSpeed': 3.0, 'engineBackwardForsagePower': 1.2, 'engineForwardForsageMaxSpeed': 5.0, 'engineForwardForsagePower': 1.2},
    'PCM054': {'GMRotationSpeed': 0.87},
    'PCM055': {'GMRotationSpeed': 0.87},
    'PCM057': {'GTCritProb': 1.5, 'GTRotationSpeed': 0.2},
    'PCM060': {'GMRotationSpeed': 0.93},
}


# Native slots are zero-based. These factors are final, never scaled again.
# Keep the old event ability available to existing saves.
KLEIN_ID = 3956448528
KLEIN_NAME = 'PXY322_Hiei_Klein'
KLEIN = dict(workTime=20., reloadTime=35., numConsumables=5, consumableType='invulnerable')
HIEI_SHELLS = {4292854480: (3350184656, 'PJPA901_Hiei_HE'),
               4293903056: (3349136080, 'PJPA902_Hiei_AP'),
               4258251472: (3348087504, 'PJPA903_Hiei_AP5')}


def hiei_shell(shell):
    if shell['ammoType'] == 'HE':
        return dict(alphaPiercingHE=shell['alphaPiercingHE']*1.3)
    # De Marre scales penetration by v^1.38. Preserve the desired 30% gain.
    return dict(bulletSpeed=shell['bulletSpeed']*6., bulletKrupp=shell['bulletKrupp']*1.3/6.**1.38,
                bulletDetonator=.004, bulletDetonatorThreshold=45.,
                bulletRicochetAt=60., bulletAlwaysRicochetAt=78.)


# Standard 0.7.12 credit upgrades, priced by installed slot, not icon template.
ARP_SLOT_COST = tuple(base*130//100 for base in
                      (125000,250000,500000,1000000,2000000,3000000))

HIEI_MODS = {
    4224896944: ('PCM066_Hiei_Armor', 0, 'PCM030_MainWeapon_Mod_I', ARP_SLOT_COST[0],
                 dict(GMMaxHP=2., GMCritProb=.4, GMRepairTime=.5)),
    4223848368: ('PCM067_Hiei_Seal', 1, 'PCM020_DamageControl_Mod_I', ARP_SLOT_COST[1],
                 dict(burnProb=.6, floodProb=.6, burnTime=.7, floodTime=.7)),
    4222799792: ('PCM068_Hiei_Battery', 2, 'PCM012_SecondaryGun_Mod_II', ARP_SLOT_COST[2],
                 dict(AAAura=1.5, AAMaxDist=1.25, GSShotDelay=.8)),
    4228042672: ('PCM063_Hiei_Main', 3, 'PCM006_MainGun_Mod_II', ARP_SLOT_COST[3],
                 dict(GMRotationSpeed=1.5, GMShotDelay=.8)),
    4226994096: ('PCM064_Hiei_Control', 4, 'PCM033_Guidance_Mod_I', ARP_SLOT_COST[4],
                 dict(GMIdealRadius=.8, GSIdealRadius=.7, GMMaxDist=1.15, GSMaxDist=1.3)),
    4225945520: ('PCM065_Hiei_Drive', 5, 'PCM024_Engine_Mod_II', ARP_SLOT_COST[5],
                 dict(engineForwardUpTime=.5, engineBackwardUpTime=.5, SGRudderTime=.7)),
}


# Low 16 bits are 1219756 material IDs. Keep non-armored mesh faces empty.
def hiei_plates(plates):
    doubled = (56, 61, 49, 57, 64, 87, 94, 103)
    def thickness(key, mm):
        if mm <= 0:
            return mm
        material = int(key) & 65535
        belt = material == 101 and mm >= 150
        value = max(32., mm*2 if belt or material in doubled else mm)
        if material in (59,60,61,62,63,64,65,66,67,76,77,78,79):
            return 280. if material == 64 and value == 240 else max(200., value)
        if material in (49,57,87,94,103):
            return max(80., value)
        if material == 56 and value == 304:
            return 334.
        if material in (46,91) and value == 76:
            return 150.
        return max(38., value)
    return {k:thickness(k,v) for k,v in plates.items()}


# North Carolina's upgraded 1219756 hull. Range is in battle units.
HIEI_AA = ((167.,1.51*1.1,True),(117.,2.385*1.1,True),(67.,1.584*1.1,False))


# Keep the standard inventory and other Japanese ships untouched.
NANO, NANO_PREMIUM, HIEI_RADAR = (KLEIN_ID-i*1048576 for i in (1,2,3))
HIEI_ABILITIES = {
    NANO: (4293042096,'PXY323_Hiei_Nano',dict(consumableType='crashCrew',workTime=15.,reloadTime=75.,numConsumables=-1)),
    NANO_PREMIUM: (4284653488,'PXY324_Hiei_NanoPremium',dict(consumableType='crashCrew',workTime=15.,reloadTime=60.,numConsumables=-1)),
    HIEI_RADAR: (4274167728,'PXY325_Hiei_Radar',dict(consumableType='rls',distShip=550.,distTorpedo=10./.03,workTime=90.,reloadTime=80.,numConsumables=3)),
}
REBUILD, REBUILD_PREMIUM = HIEI_RADAR-1048576, HIEI_RADAR-2097152
HIEI_REPAIRS = {
    4291993520: dict(consumableType='regenCrew',workTime=25.,regenerationHPSpeed=.02,reloadTime=80.,numConsumables=3),
    4283604912: dict(consumableType='regenCrew',workTime=25.,regenerationHPSpeed=.02,reloadTime=70.,numConsumables=4),
}
HIEI_ABILITIES.update({
    REBUILD: (4291993520,'PXY326_Hiei_Rebuild',HIEI_REPAIRS[4291993520]),
    REBUILD_PREMIUM: (4283604912,'PXY327_Hiei_RebuildPremium',HIEI_REPAIRS[4283604912]),
})

TAKAO, MAYA = 3552491216, 3542005456
ARP_CRUISERS = {TAKAO:'PJSC708_ARP_Takao', MAYA:'PJSC718_ARP_Maya'}
TAKAO_ENGINE = 4221751216
ARP_MODS = dict(HIEI_MODS)
ARP_MODS[TAKAO_ENGINE] = ('PCM069_Takao_Drive',3,'PCM024_Engine_Mod_II',ARP_SLOT_COST[3],
                          dict(engineForwardUpTime=.2,engineBackwardUpTime=.2,SGRudderTime=.7))
TAKAO_STEALTH, MAYA_CONTROL = 4220702640,4219654064
ARP_MODS[TAKAO_STEALTH] = ('PCM070_Takao_Stealth',4,'PCM027_ConcealmentMeasures_Mod_I',ARP_SLOT_COST[4],
                           dict(visibilityDistCoeff=.8,shootShift=1.2))
ARP_MODS[MAYA_CONTROL] = ('PCM071_Maya_Control',5,'PCM012_SecondaryGun_Mod_II',ARP_SLOT_COST[5],
                          dict(GSMaxDist=1.3,GSShotDelay=.75,GMIdealRadius=.8,GMMaxDist=1.15))


MAYA_DRIVE, MAYA_LOOKOUT, TAKAO_LOOKOUT = (4208119728,4207071152,4206022576)
CRUISER_UPGRADES = {MAYA_DRIVE:MAYA, MAYA_LOOKOUT:MAYA, TAKAO_LOOKOUT:TAKAO}
ARP_MODS[MAYA_DRIVE] = ('PCM082_Maya_Drive',3,'PCM024_Engine_Mod_II',ARP_SLOT_COST[3],
                        dict(engineForwardUpTime=.5,engineBackwardUpTime=.5,SGRudderTime=.7))
LOOKOUT = dict(visionDistCoeff=1.3,visionTorpedoCoeff=1.3,visionXRayShipCoeff=1.75)
ARP_MODS[MAYA_LOOKOUT] = ('PCM083_Maya_Lookout',4,'PCM026_LookoutStation_Mod_I',ARP_SLOT_COST[4],
                          dict(LOOKOUT,AAAura=1.2))
ARP_MODS[TAKAO_LOOKOUT] = ('PCM084_Takao_Lookout',5,'PCM026_LookoutStation_Mod_I',ARP_SLOT_COST[5],
                           dict(LOOKOUT))
for n, sid, label in ((0,MAYA,'Maya'),(2,TAKAO,'Takao')):
    for offset, (suffix,slot,base,effects) in enumerate((
            ('Seal',1,'PCM020_DamageControl_Mod_I',dict(burnProb=.7,floodProb=.7)),
            ('Aim',2,'PCM033_Guidance_Mod_I',dict(GMRotationSpeed=1.5,GMShotDelay=.85,
              GMIdealRadius=.86,GTRotationSpeed=1.5,GSMaxDist=1.075,GSIdealRadius=.9)))):
        key = MAYA_CONTROL-(1+n+offset)*1048576
        CRUISER_UPGRADES[key] = sid
        ARP_MODS[key] = ('PCM%03d_%s_%s'%(72+n+offset,label,suffix),slot,base,ARP_SLOT_COST[slot],effects)


YAMATO = 3560912592
ARP_VISUAL_SHIPS = (3552523984,3552491216,3542005456,YAMATO)
ARP_TRACER_ALIASES = {4256154320:(3337601744,'PJPA913_ARP_152_HE'),
                      4290757328:(3336553168,'PJPA914_ARP_127_HE')}
ARP_TORPEDO_FX = 3335504592
YAMATO_MODS = {}
for _id, (_name, _slot, _base, _price, _effects) in HIEI_MODS.items():
    _code = int(_name[3:6])+13
    YAMATO_MODS[_id-13*1048576] = ('PCM%03d_Yamato_'%_code+_name.split('_')[-1],
                                   _slot, _base, _price, dict(_effects))
    if _slot==5:
        YAMATO_MODS[_id-13*1048576][-1]['SGRudderTime'] = .5
ARP_MODS.update(YAMATO_MODS)
YAMATO_SHELLS = {4276077264:(3341796048,'PJPA909_Yamato_HE'),
                 4277125840:(3340747472,'PJPA910_Yamato_AP')}

YAMATO_SECONDARY = {
    4273980112:(3339698896,'PJPA911_Yamato_155_HE',60.,960.),
    4290757328:(3338650320,'PJPA912_Yamato_127_HE',50.,None)}

MUSASHI_SECONDARY = {
    4273980112:(3331310288,'PJPA919_Musashi_155_AP',4275028688,1080.),
    4290757328:(3330261712,'PJPA920_Musashi_127_HE',YAMATO_SECONDARY[4290757328][0],805.)}


def yamato_secondary(gun,musashi=False):
    item,speed,a,b = gun['ammo'][0]
    alias,_,_,velocity = YAMATO_SECONDARY[item]
    large = item==4273980112
    if musashi:
        alias,_,_,velocity=MUSASHI_SECONDARY[item]
        gun=dict(gun,ammoTypes=['AP' if large else 'HE'])
    return dict(gun,ammo=[[alias,velocity or speed,a,b]],
                delay=3. if large else gun['delay']*.7,
                distance=(14246. if large else 7200.)/30.,
                dispersion=[dict(p,sigma=2.1) if large else p for p in gun['dispersion']])

def yamato_shell(shell):
    spec = hiei_shell(shell)
    if shell['ammoType']=='HE':
        spec.update(bulletSpeed=920.)
    if shell['ammoType']=='AP':
        spec.update(alphaDamage=shell['alphaDamage']+1000.,bulletDetonator=.0055,
                    bulletRicochetAt=65.,bulletAlwaysRicochetAt=82.)
    return spec

def _yamato_base_plates(plates):
    def plate(k,v):
        mat = int(k)&65535
        if not v:
            return v
        if v<32:
            return 40.
        if v==32:
            return 50.
        if mat==61 and v==410:
            return v+120.
        if mat==64:
            return 450.
        if mat==66:
            return {230:400.,340:420.}.get(v,v)
        if mat in (59,65) and v==350:
            return 480.
        if mat==57 and v==57:
            return 90.
        return v
    return {k:plate(k,v) for k,v in plates.items()}

def yamato_plates(plates):
    def reinforced(key,mm):
        mat = int(key)&65535
        if mm<=0:
            return mm
        if mat in (56,59,61,62,63,64,65,66):
            return mm+150.
        if mat in (12,47,48,49,55,57,58,69,92,93,94,101,102,103):
            return mm+80.
        return mm
    return {k:reinforced(k,v) for k,v in _yamato_base_plates(plates).items()}

def arp_mod_owner(item):
    if item in YAMATO_MODS:
        return 'PJSB700_ARP_Yamato'
    if item in CRUISER_UPGRADES:
        return ARP_CRUISERS[CRUISER_UPGRADES[item]]
    if item in (TAKAO_ENGINE,TAKAO_STEALTH):
        return ARP_CRUISERS[TAKAO]
    if item==MAYA_CONTROL:
        return ARP_CRUISERS[MAYA]
    return 'PJSB708_Hiei_Arpeggio'


ARP_HE, ARP_AP, ARP_SEC, ARP_TORP = 4285514448,4286563024,4290757328,4275454672
ARP_AMMO = {
    TAKAO:{ARP_HE:(3347038928,'PJPA904_Takao_HE'),ARP_AP:(3345990352,'PJPA905_Takao_AP'),
           ARP_TORP:(0xf7c642d0,'PJPT131_Takao_Torpedo')},
    MAYA:{ARP_HE:(3344941776,'PJPA906_Maya_HE'),ARP_AP:(3343893200,'PJPA907_Maya_AP'),
          ARP_SEC:(3342844624,'PJPA908_Maya_Secondary'),ARP_TORP:(0xf7b642d0,'PJPT132_Maya_Torpedo')}}
ARP_AA = {TAKAO:1.35,MAYA:1.15*1.30}
MAYA_AA_RANGE = 1.35
MAYA_DEFENSE = REBUILD_PREMIUM-1048576
HIEI_ABILITIES[MAYA_DEFENSE] = (4290944944,'PXY328_Maya_AA',
    dict(consumableType='airDefenseDisp',workTime=40.,auraCoeff=3.,reloadTime=60.,numConsumables=3))

STEALTH_TORP = 0xf7a642d0
TAKAO_CAPTAIN, MAYA_CAPTAIN = 4278363856,3857884880
YAMATO_CAPTAIN = 3855787728
CAPTAIN_BONUSES = {
    YAMATO_CAPTAIN:{
        3:dict(bigGunBonus=.7*1.5*1.3,smallGunBonus=2.5*1.5*1.3),
        5:dict(reloadCoefficient=.6,controlDuration=1.35),
        17:dict(additionalConsumables=4,hieiCooldown=.7)},
    TAKAO_CAPTAIN:{
        4:dict(launcherCoefficient=.6,torpDamage=1.15,torpVisibility=.8,torpTraverse=1.5),
        7:dict(rangeCoefficient=1.6),12:dict(cruiserCoefficient=.70),
        13:dict(reloadCoefficient=.85),17:dict(additionalConsumables=3,hieiCooldown=.8),
        18:dict(critProbCoefficient=.35),23:dict(timeStep=.4),
        24:dict(torpedoRangeCoefficient=1.25,torpedoSpeedBonus=15.)},
    MAYA_CAPTAIN:{
        1:dict(smallGunReloadCoefficient=.80,airDefenceEfficiencyCoefficient=1.4),
        9:dict(smallGunRangeCoefficient=1.30,airDefenceRangeCoefficient=1.30,
               secondarySigma=1.2,secondarySpread=.75),
        17:dict(additionalConsumables=3,hieiCooldown=.7)}
}



# Base hull values shared by the dock overlay and the battle loadout.
KONGO_HP, CRUISER_HP, MYOKO_HP, YAMATO_HP = 85000, 72000, 62000, 146220
MYOKO_BELT = .60
SEKIRYU_CONTROL = .80


def sekiryu_hp(base):
    return int(round(base * 1.15))


CRUISER_AP_SPEED = 4000.
CRUISER_HE_SPEED = {TAKAO:900.,MAYA:940.}
CRUISER_TORP_RANGE = {TAKAO:450.,MAYA:399.6}
CRUISER_TORP_SPEED = {TAKAO:83.5,MAYA:77.5}


def cruiser_shell(sid, item, src):
    maya = sid == MAYA
    if item == ARP_HE:
        return dict(bulletSpeed=CRUISER_HE_SPEED[sid],alphaDamage=4000. if maya else 3300.,alphaPiercingHE=42. if maya else 38.,burnProb=.21)
    if item == ARP_SEC:
        return dict(alphaPiercingHE=50.,burnProb=.11)
    if item == ARP_AP:
        # Preserve muzzle penetration and approximately 16.8 m of fuse travel.
        return dict(alphaDamage=6000. if maya else 4700.,bulletSpeed=CRUISER_AP_SPEED,
                    bulletKrupp=src['bulletKrupp']*(2.6 if maya else 2.2)/(CRUISER_AP_SPEED/840.)**1.38,
                    bulletDetonator=16.8/CRUISER_AP_SPEED,bulletRicochetAt=65. if maya else 60.,bulletAlwaysRicochetAt=82. if maya else 78.)
    return dict(speed=CRUISER_TORP_SPEED[sid],maxDist=CRUISER_TORP_RANGE[sid],visibilityFactor=1.6 if maya else 1.,alphaDamage=47800. if maya else 53800.)


def cruiser_plates(plates,sid):
    maya = sid==MAYA
    def plate(k,v):
        mat = int(k)&65535
        if v<=0: return v
        if mat in (61,77): return max(v,350. if maya else 320.)
        if mat in (59,62,63,64,65,66,67,76,78,79): return max(v,300. if maya else 260.)
        if mat in (89,90): return max(v,32.)
        if mat in (49,57,64,78,87,94,103): return max(v,72.)
        if mat in (46,48,56,67,69,86,91,93,101,104):
            return 36. if v==32 else max(v,32.)
        return v
    return {k:plate(k,v) for k,v in plates.items()}


def cruiser_stats(sid, stats, motion):
    maya = sid==MAYA
    aliases = ARP_AMMO[sid]
    guns = stats['guns']
    ammo = [[aliases[item][0],CRUISER_AP_SPEED if item==ARP_AP else CRUISER_HE_SPEED[sid],a,b]
            for item,speed,a,b in guns['ammo']]
    stats['guns'] = dict(guns,ammo=ammo,distance=guns['distance']+100.,delay=7.2 if maya else 10.5,apReloadRatio=2. if maya else 19.5/10.5,ammoSpread={'AP':.4},apHorizontalFactor=.5)
    armor = stats['armor']
    sections = armor['sections']
    healed = {k:dict(v,heal=.5 if k=='Cit' else .75) for k,v in sections['parts'].items()}
    stats['armor'] = dict(armor,plates=cruiser_plates(armor['plates'],sid),sections=dict(sections,parts=healed))
    reach = MAYA_AA_RANGE if maya else 1.
    stats['aa'] = [dict(z,strength=z['strength']*ARP_AA[sid],range=z['range']*reach) for z in stats['aa']]
    stats['auras'] = [v*reach for v in stats['auras']]
    tubes = stats['tubes']
    delay = tubes['delay']*(1. if maya else .65)
    torp = aliases[ARP_TORP][0]
    speed = CRUISER_TORP_SPEED[sid]
    launchers = []
    for mount in tubes['launchers']:
        old = mount['ammo']
        new = dict(old,id=torp,speed=speed,range=CRUISER_TORP_RANGE[sid],damage=old['damage']+(0 if maya else 2000))
        launchers.append(dict(mount,ammo=new,delay=delay))
    stats['tubes'] = dict(tubes,delay=delay,ammo=[[torp,speed,CRUISER_TORP_RANGE[sid],tubes['ammo'][0][3]]],launchers=launchers)
    if maya:
        stats['secondaries'] = [dict(g,delay=g['delay']*.5,distance=g['distance']*1.4,
            ammo=[[aliases[ARP_SEC][0]]+list(g['ammo'][0][1:])],
            dispersion=[dict(p,sigma=p['sigma']*1.75) for p in g['dispersion']]) for g in stats['secondaries']]
    return [42.,motion[1],motion[2]*.8]


MUSASHI, MUSASHI_CAPTAIN, RED_TAKAO = 3559864016, 3856836304, 3793153744
MUSASHI_NAME = 'PJSB701_ARP_Musashi'
RED_NAME = 'PJES478_RED_TAKAO'
KONGO = {3555669712:'PJSB705_Kongou',3554621136:'PJSB706_Kirishima',3553572560:'PJSB707_Haruna'}
KONGO_FLAGSHIP = 3555669712


def kongo_gold(sid):
    return 65000 if sid==KONGO_FLAGSHIP else 50000


# The ship catalog contains the shared group. On the NA realm the client
# applies groupCustom.NA='premium' to these 1219756 entries before creating
# the research tree (ShipCategories.AUTO_EXPLORE and CAN_BUY).
NATIVE_COAL = frozenset(('PRSB505', 'PWSD501', 'PZSD506'))
NA_PREMIUM = frozenset("""
    PASB508 PASB705 PASC507 PASD029 PASD508 PBSB002 PBSB507 PFSB506
    PFSB508 PFSC506 PGSB002 PGSB507 PGSC506 PGSD508 PISB508 PISC506
    PISC507 PJSB008 PJSB506 PJSB507 PJSC038 PJSD518 PRSB505 PRSC001
    PRSC506 PRSD505 PRSD507 PUSC506 PWSD501 PZSC506 PZSD506 PZSD508
""".split())


# Same rules in the local store and the native premium column. The tier VIII
# anchors are the ordinary Kongo sisters and the already tuned Myoko sisters.
def premium_gold(level, species):
    base = {2:2000, 3:4000, 4:7500, 5:12500, 6:20000, 7:32500,
            8:kongo_gold(3552523984), 9:65000, 10:85000}[level]
    percent = {'Battleship':100, 'AirCarrier':100, 'Cruiser':70, 'Destroyer':60}
    return base * percent[species] // 100


def kongo_ap(sid,shell):
    # Snapshot per volley: all four ships share the Hiei projectile IDs.
    if sid not in KONGO and sid!=3552523984:
        return shell
    flagship=sid==KONGO_FLAGSHIP
    shot=dict(shell,bulletKrupp=shell['bulletKrupp']*(1.58 if flagship else 1.38))
    if flagship:
        shot['alphaDamage']+=1000
    if sid==3552523984:
        # Hiei keeps the base high-speed fuse and follows the real impact axis.
        shot['apPath']='straight'
    else:
        shot.update(bulletDetonator=.006,citadelDelayMetres=2.5,apPath='kongo')
    return shot


KONGO_CREWS = (4288849616,4287801040,4286752464)
MYOKO = {3555636944:'PJSC705_Myoko',3553539792:'PJSC707_Ashigara',
         3551442640:'PJSC709_Haguro',3522082512:'PJSC737_Nachi'}
ARP_VISUAL_SHIPS += tuple(KONGO)+tuple(MYOKO)+(MUSASHI,)
CAPTAIN_BONUSES[MUSASHI_CAPTAIN] = CAPTAIN_BONUSES[YAMATO_CAPTAIN]


HARUNA = 3553572560
FIELD_ID, FIELD_NAME = MAYA_DEFENSE-1048576, 'PXY329_Haruna_Field'
FIELD = dict(consumableType='trigger6',workTime=20.,reloadTime=90.,numConsumables=3)
FULL_REPAIRS = (FIELD_ID-1048576,FIELD_ID-2097152)
FULL_NAMES = ('PXY330_Full_Rebuild','PXY331_Full_RebuildPremium')
MYOKO_CONTROL = TAKAO_LOOKOUT-5*1048576
ARP_MODS[MYOKO_CONTROL] = ('PCM089_Myoko_Control',5,'PCM033_Guidance_Mod_I',
                          ARP_SLOT_COST[5],dict(GMMaxDist=1.10,GTRotationSpeed=1.20))
SIGNATURES = {}
for number, owner, code, slot, source, factors in (
        (85,KONGO[3555669712],'Kongou_Overdrive',3,4228042672,
         dict(GMRotationSpeed=1.75,GMShotDelay=.70)),
        (86,KONGO[3554621136],'Kirishima_Battery',2,4222799792,
         dict(AAAura=1.5,AAMaxDist=1.25,GSShotDelay=.60,GSMaxDist=1.2,GSIdealRadius=.8)),
        (87,KONGO[HARUNA],'Haruna_Seal',1,4223848368,
         dict(burnProb=.45,floodProb=.45,burnTime=.5,floodTime=.5)),
        (88,'PJSB708_Hiei_Arpeggio','Hiei_Rangefinder',4,4226994096,
         dict(GMIdealRadius=.68,GSIdealRadius=.7,GMMaxDist=1.22,GSMaxDist=1.3))):
    ident = TAKAO_LOOKOUT-(number-84)*1048576
    SIGNATURES[ident] = owner
    ARP_MODS[ident] = ('PCM%03d_%s'%(number,code),slot,HIEI_MODS[source][2],ARP_SLOT_COST[slot],factors)


# Both commanders already have their own 0.7.12 personalities and voice banks.
SEKIRYU_CREWS = (4277315280,4282558160)
for captain_id in SEKIRYU_CREWS:
    CAPTAIN_BONUSES[captain_id] = {
        10:dict(fightersPrepareCoefficient=.80,torpedoBombersPrepareCoefficient=.80,
                diveBombersPrepareCoefficient=.80,vitalityCoefficient=1.10),
        15:dict(fighter=1,diveBomber=1,torpedoBomber=2),
        9:dict(smallGunRangeCoefficient=1.35,airDefenceRangeCoefficient=1.35),
        4:dict(bomberCoefficient=.60)}

SEKIRYU_PLANES = (
    ('PJUI006_Mitsubishi_A7M1','PJAF006_Mitsubishi_A7M1',3549265616,'PJAF711_Solar_Fighter','fighter','JAF007_Mitsubishi_A7M2'),
    ('PJUD009_Aichi_B7A','PJAD009_Aichi_B7A',3549331152,'PJAD711_Solar_Dive','bomber','JAB003_Aichi_B7A'),
    ('PJUB003_Aichi_B7A','PJAB003_Aichi_B7A',3549396688,'PJAB711_Solar_Torpedo','bomber','JAB003_Aichi_B7A'))
SEKIRYU_STRIKE_HEALTH = 1.15
# Dedicated aircraft ordnance. The last value is the extra damage per weapon.
SEKIRYU_ORDNANCE = {
    'PJUB':(0xd38642d0,'PJPT711_Solar_Torpedo',800),
    'PJUD':(0xd38f42d0,'PJPB711_Solar_Bomb',1000)}
SEKIRYU_CAPACITY = 120
SEKIRYU_DECK = 38
SEKIRYU_AA_DAMAGE, SEKIRYU_AA_RANGE = 1.25,1.15
SEKIRYU_GUN_RANGE, SEKIRYU_RADIUS, SEKIRYU_SIGMA = 1.2,.75,1.6
SEKIRYU_MODS = {}
for slot,(label,template,effects) in enumerate((
        ('Armor','PCM031_SecondaryWeapon_Mod_I',dict(ADMaxHP=1.35,GSMaxHP=1.35)),
        ('Bulkhead','PCM020_DamageControl_Mod_I',dict(burnProb=.85,floodProb=.85)),
        ('Service','PCM009_FlightControl_Mod_I',dict(airplanesPrepareTime=.70)),
        ('Drive','PCM024_Engine_Mod_II',dict(engineForwardUpTime=.70,engineBackwardUpTime=.70,SGRepairTime=.8)),
        ('Stealth','PCM027_ConcealmentMeasures_Mod_I',dict(visibilityDistCoeff=.80,shootShift=1.20)),
        ('Airframe','PCM017_Airplanes_Mod_III',dict(airplanesFighterVitalityTime=1.30,airplanesBomberVitalityTime=1.30)),
        ('Boost','PCM016_FlightControl_Mod_II',dict(airplanesSpeed=1.20)),
        ('Escort','PCM018_AirDefense_Mod_III',dict(AAAura=1.15,GSShotDelay=.90)))):
    ident = MYOKO_CONTROL-(slot+1)*1048576
    SEKIRYU_MODS[ident] = ('PCM%03d_Sekiryu_%s'%(90+slot,label),slot,template,
                           ARP_SLOT_COST[min(slot,5)],effects)
ARP_MODS.update(SEKIRYU_MODS)


def arp_mod_owners(item):
    if item in SEKIRYU_MODS:
        return ['PJSA711_ARP_Sekiryu']
    if item==MYOKO_CONTROL:
        return sorted(MYOKO.values())
    if item in SIGNATURES:
        return [SIGNATURES[item]]
    owners = [arp_mod_owner(item)]
    if item in YAMATO_MODS:
        owners.append(MUSASHI_NAME)
    elif item in HIEI_MODS:
        owners.extend(sorted(KONGO.values()))
    elif item == MAYA_DRIVE or (CRUISER_UPGRADES.get(item)==TAKAO and item!=TAKAO_LOOKOUT):
        owners.extend(sorted(MYOKO.values()))
    return owners


MYOKO_LEAD, ASHIGARA, HAGURO, NACHI = 3555636944,3553539792,3551442640,3522082512
# Distinct projectiles keep the shared Takao definitions immutable.
MYOKO_AMMO = {
    MYOKO_LEAD:{ARP_AP:(3334456016,'PJPA916_Myoko_AP')},
    HAGURO:{ARP_HE:(3333407440,'PJPA917_Haguro_HE')},
    NACHI:{ARP_HE:(3332358864,'PJPA918_Nachi_HE'),ARP_TORP:(0xf78642d0,'PJPT135_Nachi_Torpedo')},
    ASHIGARA:{ARP_TORP:(0xf79642d0,'PJPT134_Ashigara_Torpedo')}}
# Reload, speed, distance, extra damage. Keep below Takao's torpedo performance.
MYOKO_TUBES = {ASHIGARA:(68.,74.,416.67,1500),NACHI:(72.,69.,383.33,750)}
MYOKO_HE_SPEED = {HAGURO:970.,NACHI:930.}


def arp_salvos(guns,kind):
    if kind=='HE':
        return guns.get('heBurstCount',3)
    return 3 if kind=='AP' and guns.get('apBurst') else 1


def myoko_projectile(sid,item):
    if item==ARP_AP:
        return dict(bulletRicochetAt=65.,bulletAlwaysRicochetAt=82.)
    if item==ARP_HE:
        return dict(bulletSpeed=MYOKO_HE_SPEED[sid],alphaDamage=3650. if sid==HAGURO else 3450.,
                    alphaPiercingHE=41. if sid==HAGURO else 39.)
    delay,speed,reach,extra=MYOKO_TUBES[sid]
    return dict(speed=speed,maxDist=reach,alphaDamage=47800.+3*extra)


def forward_dead_zone(zones):
    return tuple(tuple((max(0.,x-15.) if x>0 else min(0.,x+15.)) for x in pair)
                 if 0. in pair else tuple(pair) for pair in zones)


def myoko_plates(plates,sid=None):
    result={k:max(32.,v-45.) if v>=72 else v for k,v in cruiser_plates(plates,TAKAO).items()}
    if sid==MYOKO_LEAD:
        for key,value in result.items():
            if value>0 and (int(key)&65535) not in (46,48,56,69,86,91,93,101,104):
                result[key]+=20.
    return result


def myoko_stats(stats,motion,sid):
    armor = stats['armor']
    tubes = stats['tubes']
    cruiser_stats(TAKAO,stats,motion)
    guns=stats['guns']
    guns.update(delay=16.2 if sid==MYOKO_LEAD else 12.,apReloadRatio=21./12.)
    if sid in (MYOKO_LEAD,ASHIGARA):
        guns['heBurstCount']=2
    if sid==MYOKO_LEAD:
        guns.update(ammoSpread={'AP':.38,'HE':.95},apBurst=True)
    for ammo,kind in zip(guns['ammo'],guns['ammoTypes']):
        source=ARP_AP if kind=='AP' else ARP_HE
        if source in MYOKO_AMMO[sid]:
            ammo[0]=MYOKO_AMMO[sid][source][0]
            if source==ARP_HE:
                ammo[1]=MYOKO_HE_SPEED[sid]
    tubes=dict(tubes,launchers=[dict(g,closed=forward_dead_zone(g['closed'])) for g in tubes['launchers']])
    if sid in MYOKO_TUBES:
        delay,speed,reach,extra=MYOKO_TUBES[sid]
        item=MYOKO_AMMO[sid][ARP_TORP][0]
        tubes.update(delay=delay,ammo=[[item,speed,reach,tubes['ammo'][0][3]]])
        for mount in tubes['launchers']:
            old=mount['ammo']
            mount.update(delay=delay,ammo=dict(old,id=item,speed=speed,range=reach,damage=old['damage']+extra))
    stats['tubes']=tubes
    stats['armor'].update(plates=myoko_plates(armor['plates'],sid),torpedoReduction=MYOKO_BELT)
    return [38.,motion[1],motion[2]*.8]
