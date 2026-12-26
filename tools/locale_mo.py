"""Read and write the legacy client UTF-8 message catalogs."""
import struct


def mo_read(mo):
    b=mo.read_bytes()
    magic,version,n,keys,vals,_,_=struct.unpack_from('<7I',b,0)
    if magic!=0x950412de or version!=0:
        raise ValueError('Invalid locale')
    def item(tab,i):
        ln,at=struct.unpack_from('<II',b,tab+8*i)
        return b[at:at+ln]
    return {item(keys,i).decode('utf8'):item(vals,i).decode('utf8') for i in range(n)}


def mo_write(entries):
    names=sorted(entries)
    head=struct.pack('<7I',0x950412de,0,len(names),28,28+8*len(names),0,0)
    table=bytearray()
    payload=bytearray()
    start=len(head)+16*len(names)
    for values in (names,[entries[k] for k in names]):
        for text in values:
            raw=text.encode('utf8')
            table.extend(struct.pack('<II',len(raw),start+len(payload)))
            payload.extend(raw+b'\0')
    return head+table+payload
