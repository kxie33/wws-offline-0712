"""Draw original test cruiser UI markers at the native 1219756 panel sizes."""
from pathlib import Path
from PIL import Image, ImageDraw


def render(root):
    def ship(path,w,h,color,preview=False):
        out=root/path
        out.parent.mkdir(parents=True,exist_ok=True)
        scale=4
        im=Image.new('RGBA',(w*scale,h*scale))
        pen=ImageDraw.Draw(im)
        def polygon(points,c=color):
            pen.polygon([(int(x*w*scale/200),int((y+(32 if preview else 0))*h*scale/(108 if preview else 44)))
                         for x,y in points],fill=c)
        polygon([(2,28),(46,28),(52,25),(150,25),(199,20),(188,39),(179,41),(14,41)])
        for x in (30,59,142,164):
            polygon([(x-7,30),(x-6,21),(x+4,20),(x+7,30)])
            side=-1 if x<100 else 1
            polygon([(x,21),(x+side*22,17),(x+side*22,19),(x,24)])
        polygon([(62,28),(66,17),(78,17),(78,13),(91,13),(91,25),(111,25),(111,12),(109,12),(109,9),(126,9),(124,14),(127,22),(136,22),(136,29)])
        for x in (94,104):
            polygon([(x-3,26),(x-5,10),(x+2,10),(x+4,26)])
        for x in (82,118):
            polygon([(x-2,17),(x-1,1),(x+1,1),(x+2,17)])
            polygon([(x-6,5),(x+6,5),(x+6,6),(x-6,6)])
        if preview:
            polygon([(4,29),(170,29),(196,23),(187,39),(16,41)],'#305676')
            polygon([(5,30),(77,30),(85,35),(101,35),(109,30),(172,30),(193,25),(172,33),(110,33),(102,38),(84,38),(76,33),(7,33)],'#5ef5f8')
            polygon([(16,39),(187,37),(181,42),(16,42)],'#112c47')
            polygon([(109,9),(126,9),(125,12),(110,12)],'#10e5ff')
        im.resize((w,h),Image.Resampling.LANCZOS).save(out)
    for folder,c in [('ship_icons','white'),('ship_own_icons','#86ffcf'),('ship_dead_icons','#86939b')]:
        ship(folder+'/PGSC999.png',122,22,c)
    for folder,w,h in [('ship_previews',214,126),('ship_previews_ds',214,126),('ship_previews/medium',435,256)]:
        ship(folder+'/PGSC999.png',w,h,'#afc9dc',True)
    ship('ships_silhouettes/PGSC999.png',404,155,'white')
    for suffix,color in [('', 'white'),('_bg','#344550'),('_bgdead','#53565c')]:
        ship('ship_bars/PGSC999_h'+suffix+'.png',186,48,color)
    cfg=root/'ship_bars/PGSC999/config.xml'
    cfg.parent.mkdir(exist_ok=True)
    cfg.write_text('<data><health bottom="3" left="3" right="4" top="8"/></data>',encoding='ascii')
