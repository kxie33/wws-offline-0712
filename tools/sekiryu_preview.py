"""Blender background preview. Pass the installed and staging mod roots after --."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from sekiryu_livery import ROOT, BASE, NAME, meshes

client, stage = map(Path,sys.argv[sys.argv.index('--')+1:])
j = client/ROOT/BASE
out = stage/ROOT/'textures'
import bpy
from mathutils import Vector
bpy.ops.wm.read_factory_settings(use_empty=True)
sc=bpy.context.scene
sc.render.engine='CYCLES'
sc.cycles.samples=5
sc.cycles.use_denoising=True
sc.render.resolution_x=1600
sc.render.resolution_y=880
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
for co,pw in [((-3,-6,12),1800),((1,5,11),670),((-8,0,4),380),((1,-10,1),940)]:
 bpy.ops.object.light_add(type='AREA')
 ob=bpy.context.object;ob.data.energy=pw;ob.data.shape='DISK';ob.data.size=8;look(ob,co)
bpy.ops.object.camera_add()
cam=bpy.context.object;sc.camera=cam;cam.data.type='ORTHO';cam.data.ortho_scale=20.4
look(cam,(17,-26,14),(0,0,.57))
sc.render.filepath=str(stage.parent/'Solar-Wake.png')
bpy.ops.render.render(write_still=True)

sc.render.film_transparent=True
sc.cycles.samples=9
look(cam,(26,-20,10),(0,0,.56))
cam.data.ortho_scale=17.4
for folder,width,height in [('ship_previews',214,126),('ship_previews/medium',435,256),('ship_previews_ds',214,126)]:
 sc.render.resolution_x=width
 sc.render.resolution_y=height
 sc.render.filepath=str(stage/'gui'/folder/'PJSA711.png')
 bpy.ops.render.render(write_still=True)
