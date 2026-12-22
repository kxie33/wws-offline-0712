"""Blender background preview. Pass the installed and staging mod roots after --."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from sekiryu_livery import ROOT, BASE, NAME, meshes

client, stage = map(Path,sys.argv[sys.argv.index('--')+1:])
j = client/ROOT/BASE
out = stage/ROOT/'textures'
import bpy
import bmesh
from mathutils import Vector
bpy.ops.wm.read_factory_settings(use_empty=True)
sc=bpy.context.scene
sc.render.engine='CYCLES'
sc.cycles.samples=5
sc.cycles.use_denoising=True
sc.render.resolution_x=1600
sc.render.resolution_y=508
sc.render.resolution_percentage=100
sc.world=bpy.data.worlds.new('world')
sc.world.use_nodes=True
bg=sc.world.node_tree.nodes.get('Background');bg.inputs[0].default_value=(.035,.068,.12,1)
bg.inputs[1].default_value=.52
sc.view_settings.view_transform='AgX'
sc.view_settings.look='AgX - Medium High Contrast'
def look(obj,xyz,focus=(0,0,0)):
 obj.location=xyz
 obj.rotation_euler=(Vector(focus)-Vector(xyz)).to_track_quat('-Z','Y').to_euler()
for part,v,idx in meshes(j):
 if len(idx)<40:continue
 me=bpy.data.meshes.new(part)
 me.from_pydata(v[:,[2,0,1]].tolist(),[],idx.tolist())
 me.update()
 uv=me.uv_layers.new()
 coords=v[idx.ravel(),3:].copy()
 coords[:,1]=1-coords[:,1]
 uv.data.foreach_set('uv',coords.ravel())
 # Render the waterline silhouette, without the submerged rudder or keel.
 bm=bmesh.new()
 bm.from_mesh(me)
 bmesh.ops.bisect_plane(bm,geom=bm.verts[:]+bm.edges[:]+bm.faces[:],
                        plane_co=(0,0,0),plane_no=(0,0,1),clear_inner=True)
 bm.to_mesh(me)
 bm.free()
 mat=bpy.data.materials.new(part);mat.use_nodes=True
 me.materials.append(mat)
 ob=bpy.data.objects.new(part,me);sc.collection.objects.link(ob)
 nodes=mat.node_tree.nodes
 link=mat.node_tree.links.new
 shader=nodes.get('Principled BSDF')
 shader.inputs['Metallic'].default_value=.32
 shader.inputs['Roughness'].default_value=.39
 for suffix in ['a','mg']:
  img=nodes.new('ShaderNodeTexImage')
  img.image=bpy.data.images.load(str(out/(NAME+'_'+part+'_'+suffix+'.dds')))
  if suffix=='a':
   link(img.outputs[0],shader.inputs['Base Color'])
   link(img.outputs[0],shader.inputs['Emission Color'])
  else:
   img.image.colorspace_settings.name='Non-Color'
   sep=nodes.new('ShaderNodeSeparateColor')
   link(img.outputs[0],sep.inputs[0])
   mul=nodes.new('ShaderNodeMath');mul.operation='MULTIPLY';mul.inputs[1].default_value=1.7
   link(sep.outputs[2],mul.inputs[0]);link(mul.outputs[0],shader.inputs['Emission Strength'])
# The game normally attaches the small fittings separately. Add simple
# silhouettes at their sockets so the low camera still reads at 214 px.
def fittings():
    from xml.etree import ElementTree as ET
    from mathutils import Matrix
    bm=bmesh.new()
    def rod(a,b,radius):
        a,b=Vector(a),Vector(b)
        rot=(b-a).to_track_quat('Z','Y').to_matrix().to_4x4()
        bmesh.ops.create_cone(bm,cap_ends=True,segments=8,
            radius1=radius,radius2=radius,depth=(b-a).length,
            matrix=Matrix.Translation((a+b)/2)@rot)
    for file in j.glob('*ports.visual'):
        for node in ET.parse(file).iter('node'):
            key=node.findtext('identifier','')
            if not key.startswith(('HP_JGS_', 'HP_JGA_', 'HP_JF_', 'HP_JD_')):
                continue
            y,z,x=map(float,node.findtext('transform/row3').split())
            side=1 if y>0 else -1
            if key.startswith(('HP_JGA_', 'HP_JGS_')):
                size=.135 if key.startswith('HP_JGS_') else .065
                rod((x,y,z),(x,y,z+size*1.15),size)
                for shift in [-.31,.31]:
                    u=x+shift*size
                    rod((u,y,z+size),(u,y+side*size*1.95,z+size*1.57),size*.085)
            else:
                rod((x,y,z),(x,y,z+.12),.05)
                rod((x-.09,y,z+.12),(x+.09,y,z+.12),.035)
    for side in (-1,1):
        tip=(1.10,1.33+side*.43,2.74)
        rod((1.27,1.33,2.98),tip,.009)
        rod(tip,(1.37,1.33+side*.22,1.72),.008)
        rod((.17,1.26,2.6),(.17,1.26+side*.23,2.6),.022)
        rod((1.27,1.33,2.98),(-1.0,1.22+side*.08,1.1),.005)
    rod((1.27,1.33,2.98),(1.27,1.33,3.14),.017)
    me=bpy.data.meshes.new('Fittings')
    bm.to_mesh(me)
    bm.free()
    mat=bpy.data.materials.new('Steel')
    mat.use_nodes=True
    mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(.085,.115,.16,1.)
    me.materials.append(mat)
    sc.collection.objects.link(bpy.data.objects.new(me.name,me))

fittings()
for co,pw in [((-3,-6,12),1800),((1,5,11),670),((-8,0,4),380),((1,-10,1),940),((13,-6,3),880)]:
 bpy.ops.object.light_add(type='AREA')
 ob=bpy.context.object;ob.data.energy=pw;ob.data.shape='DISK';ob.data.size=8;look(ob,co)
bpy.ops.object.camera_add()
cam=bpy.context.object;sc.camera=cam;cam.data.type='ORTHO';cam.data.ortho_scale=21.5
look(cam,(12,-28,5.8),(0,0,.88))
sc.render.filepath=str(stage.parent/'Solar-Wake.png')
bpy.ops.render.render(write_still=True)

sc.render.film_transparent=True
sc.cycles.samples=9
cam.data.type='PERSP'
cam.data.lens=31.4
cam.data.shift_x=-.03
# Match the compressed horizontal framing of adjacent port cards.
sc.render.pixel_aspect_x=1.36
cam.data.shift_y=.074
look(cam,(13.15,-5.5,.46),(6.7,0,1.06))
for folder,width,height in [('ship_previews',214,126),('ship_previews/medium',435,256),('ship_previews_ds',214,126)]:
 sc.render.resolution_x=width
 sc.render.resolution_y=height
 sc.render.filepath=str(stage/'gui'/folder/'PJSA711.png')
 bpy.ops.render.render(write_still=True)
