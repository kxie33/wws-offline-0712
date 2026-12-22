import struct,zlib
from pathlib import Path
def read(p):
 raw=Path(p).read_bytes()
 body=zlib.decompress(raw[8:]) if raw[:3]==b'CWS' else raw[8:]
 i=((body[0]>>3)*4+12)//8+4
 header=body[:i]
 chunks=[]
 while i<len(body):
  tag=struct.unpack_from('<H',body,i)[0];i+=2
  size=tag&63
  if size==63:size=struct.unpack_from('<I',body,i)[0];i+=4
  chunks.append((tag>>6,body[i:i+size]))
  i+=size
 return raw,header,chunks

def finish(source,dest):
    import re
    raw,header,chunks=read(source)
    body=bytearray(header)
    replaced=0
    for kind,part in chunks:
        if kind==76:
            part,n=re.subn(rb'boot_[a-zA-Z0-9]+\x00',b'Main\x00',part)
            replaced+=n
        if len(part)<63:
            body.extend(struct.pack('<H',(kind<<6)|len(part)))
        else:
            body.extend(struct.pack('<HI',(kind<<6)|63,len(part)))
        body.extend(part)
    if replaced!=1 or b'trainer.state' not in body or b'ModBase' not in body:
        raise ValueError('Invalid Flash document class')
    Path(dest).write_bytes(b'CWS'+raw[3:4]+struct.pack('<I',len(body)+8)+zlib.compress(body))
    assert read(dest)[2][-1]==(0,b'')

if __name__=='__main__':
    import sys
    finish(*sys.argv[1:])
