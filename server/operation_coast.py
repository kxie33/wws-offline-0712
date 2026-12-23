"""Short approaches on existing water. Client and server retain identical coastlines."""
from scenario_catalog import Scenario, wave

# start, objectives, (delay from battle start, x, z, maximum group size)
COAST={
    'trial':((-195,-215),[(65,105)],
             [(0,-120,85,3),(90,205,-50,3),(190,105,165,3)]),
    'swarm':((20,-305),[(7,30),(-195,210),(215,220)],
             [(0,7,30,3),(95,290,-25,3),(215,-245,245,3),(375,270,265,3)]),
    'hive':((-25,-310),[(-220,60),(230,85)],
            [(0,-180,205,3),(95,275,210,3),(200,-405,95,3),
             (320,430,120,3),(475,0,335,3)]),
    'tokyo':((-155,-225),[(120,-245),(225,145)],
             [(0,-200,245,3),(115,55,285,3),(245,255,225,3),(395,255,180,3)]),
    'aegis':((-340,-235),[(-145,105),(315,275)],
             [(0,-260,-5,3),(120,-175,220,2),(245,-385,325,2),
              (365,230,435,3),(490,415,15,2)]),
    'narai':((-355,260),[(-190,30),(194,-141)],
             [(0,-285,55,3),(120,-90,-195,3),(250,220,90,2),
              (375,355,-295,2),(475,-65,-335,3)]),
    'hermes':((310,-285),[(20,-40),(-240,250)],
              [(0,290,40,3),(130,-150,-250,2),(245,115,315,3),
               (380,-350,60,2),(510,-350,365,3)]),
    'arctic':((-305,-315),[(-290,-100),(-200,195),(310,195)],
              [(0,-50,-280,2),(125,-420,285,3),(255,40,375,3),
               (395,365,-90,2),(530,165,385,3)]),
    'pacific':((-310,-320),[(-225,-110),(85,0),(260,225)],
               [(0,-300,10,3),(125,-325,255,2),(245,165,-50,3),
                (375,385,-185,2),(495,350,330,3)]),
}


def layout(base):
    start,route,groups=COAST[base.mode]
    waves=[]
    for i,(at,x,z,count) in enumerate(groups):
        original=base.waves[i]
        ships=original.ships[:count]
        # Keep a battleship in the assault when shortening a mixed wave.
        if count>=3 and original.ships[-1][1]=='B' and not any(code[1]=='B' for code in ships):
            ships[-1]=original.ships[-1]
        waves.append(wave(at,x,z,original.role,' '.join(ships)))
    op=Scenario(*(base.brief+(base.KEY,start,route,waves)))
    op.coastal=True
    return op
