"""Offline resource offers. IDs are permanent keys in arsenalRedeemed.

Source: https://armory.worldofwarships.eu/en/category/ships/ (15.11)
https://wiki.worldofwarships.com/Ship:Research_Bureau
Use full local identities: aliases, event variants and research ships can
share a short index. Keep the original PCOB IDs and never reuse retired 207.
"""
TAKAO_COAL = 125000
MAYA_STEEL = 12500
FREE_XP = {9: 500000, 10: 750000}
# Percent of the tier IX ARP price. Research Bureau uses the existing XP wallet.
PERCENT = {3: 12, 4: 16, 5: 20, 6: 28, 7: 44, 8: 64, 9: 100, 10: 144}


def price(currency, level):
    if currency == 'freeXP':
        return currency, FREE_XP[level]
    anchor = {'coal': TAKAO_COAL, 'steel': MAYA_STEEL}[currency]
    return currency, anchor * PERCENT[level] // 100


OFFERS = {
    201: ('PASC707_Flint', 'coal'),
    202: ('PASD709_Black', 'coal'),
    203: ('PASC710_Salem', 'coal'),
    204: ('PRSB505_Oktyabrskaya_Revolutsiya', 'coal'),
    205: ('PFSD506_Aigle', 'coal'),
    206: ('PJSC004_Yubari_1944', 'coal'),
    208: ('PBSD503_Campbeltown_1941', 'coal'),
    209: ('PRSC510_Stalingrad', 'steel'),
    210: ('PFSB518_Jean_Bart', 'coal'),
    211: ('PFSB510_Bourgogne', 'steel'),
    212: ('PASC503_Charleston', 'coal'),
    601: ('PZSC730_Taejong', 'steel'),
    602: ('PUSC710_Pioneer', 'steel'),
    603: ('PFSC730_Amiral_Lartigue', 'steel'),
    604: ('PJSB510_Shikishima', 'steel'),
    605: ('PGSB710_Willem_de_Eerste', 'steel'),
    606: ('PISB510_Ruggiero_di_Lauria', 'steel'),
    607: ('PGSB610_Mecklenburg', 'steel'),
    608: ('PBSB610_Incomparable', 'steel'),
    609: ('PISD710_Alberico_da_Barbiano', 'steel'),
    610: ('PGSC710_Svea', 'steel'),
    611: ('PRSC810_Komissar', 'steel'),
    612: ('PASC810_Austin', 'steel'),
    613: ('PGSD001_Z_42', 'steel'),
    614: ('PWSD710_Ragnar', 'steel'),
    615: ('PBSC510_Plymouth', 'steel'),
    616: ('PASC509_Vallejo', 'steel'),
    631: ('PFSC508_Bayard', 'coal'),
    632: ('PBSC810_Defence', 'coal'),
    633: ('PGSA610_Max_Immelmann', 'coal'),
    634: ('PUSC510_Brisbane', 'coal'),
    635: ('PISC510_Napoli', 'coal'),
    636: ('PJSC520_Yoshino', 'coal'),
    637: ('PJSD510_Hayate', 'coal'),
    638: ('PGSD610_Tromp', 'coal'),
    639: ('PISD510_Alvaro_de_Bazan', 'coal'),
    640: ('PFSD210_Marceau', 'coal'),
    641: ('PASD610_Forrest_Sherman', 'coal'),
    642: ('PASD519_Halford', 'coal'),
    643: ('PGSD509_Groningen', 'coal'),
    644: ('PGSC519_Aegir', 'coal'),
    645: ('PJSB009_Iwami', 'coal'),
    646: ('PASB519_Kearsarge', 'coal'),
    647: ('PASC519_Tulsa', 'coal'),
    648: ('PFSC509_Carnot', 'coal'),
    649: ('PISB509_Marco_Polo', 'coal'),
    650: ('PGSD519_Z_44', 'coal'),
    651: ('PGSB003_Pommern', 'coal'),
    652: ('PWSD519_Jager', 'coal'),
    653: ('PJSB508_Kii', 'coal'),
    654: ('PGSB528_Anhalt', 'coal'),
    655: ('PRSC558_Dmitry_Pozharsky', 'coal'),
    656: ('PBSC548_Nottingham', 'coal'),
    657: ('PBSB527_Duke_of_York', 'coal'),
    658: ('PGSB717_Scharnhorst_1943', 'coal'),
    659: ('PWSD717_Stord_1943', 'coal'),
    660: ('PASB505_Rio_de_Janeiro', 'coal'),
    661: ('PWSD501_Blyskawica', 'coal'),
    662: ('PBSD506_Gallant', 'coal'),
    663: ('PZSD506_Anshan', 'coal'),
    664: ('PASD505_Hill', 'coal'),
    665: ('PASC044_Marblehead_1924', 'coal'),
    681: ('PBSB710_Irresistible', 'freeXP'),
    682: ('PRSB510_Slava', 'freeXP'),
    683: ('PASB510_Ohio', 'freeXP'),
    684: ('PISB710_Sicilia', 'freeXP'),
    685: ('PASB710_Sete_de_Setembro', 'freeXP'),
    686: ('PFSC710_Brennus', 'freeXP'),
    687: ('PBSC610_Gibraltar', 'freeXP'),
    688: ('PRSC710_Sevastopol', 'freeXP'),
    689: ('PFSC510_Colbert', 'freeXP'),
    690: ('PBSD510_Druid', 'freeXP'),
    691: ('PUSD510_Vampire_2', 'freeXP'),
    692: ('PASD720_Hull', 'freeXP'),
    693: ('PFSD710_Chateaurenault', 'freeXP'),
    694: ('PASB539_Illinois', 'freeXP'),
    695: ('PGSC007_Siegfried', 'freeXP'),
    696: ('PGSC509_Van_Speijk', 'freeXP'),
    697: ('PUSC509_Hector', 'freeXP'),
    698: ('PISD509_Paolo_Emilio', 'freeXP'),
}


def resolve(ships):
    by_name = {s['name']: sid for sid, s in ships.items()}
    result = {}
    for number, (name, currency) in OFFERS.items():
        sid = by_name.get(name)
        if sid is None and number >= 600:
            continue  # Optional ship extension pack.
        ship = ships[sid]
        if ship['group'] not in ('special', 'specialUnsellable') or not ship['permoflages']:
            raise ValueError('Invalid armory ship %s' % name)
        result[number] = sid, currency
    return result
