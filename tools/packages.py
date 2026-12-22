from pathlib import Path
import zlib, struct
def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def package_files(root, build, package, wanted, directory=None):
    index = (root/'bin'/build/'idx'/(package+'.idx')).read_bytes()
    require(index[:4]==b'ISFP','Unexpected package index')
    names, count, volumes, _, names_at, files_at, volumes_at = struct.unpack_from('<4I3Q',index,16)
    require(volumes==1,'Unexpected volume count')
    length, offset, volume = struct.unpack_from('<3Q',index,16+volumes_at)
    start = 16+volumes_at+offset
    filename = index[start:start+length-1].decode().split('/')[-1]
    require(filename==package+'_0001.pkg','Unexpected volume name')
    table = {}
    for i in range(names):
        p = 16+names_at+32*i
        n, rel, key, parent = struct.unpack_from('<4Q',index,p)
        table[key] = index[p+rel:p+rel+n-1].decode(), parent
    result = {}
    with (root/'res_packages'/filename).open('rb') as source:
        for i in range(count):
            key, vol, offset, compression, _, size, crc, length = struct.unpack_from(
                '<3Q4IQ',index,16+files_at+i*48)
            name, parent = table[key]
            if name not in wanted:
                continue
            path = name
            while parent in table:
                folder, parent = table[parent]
                path = folder+'/'+path
            if directory is not None and path != directory+'/'+name:
                continue
            require(vol==volume and compression in (0,5),'Unexpected compression or volume')
            source.seek(offset)
            raw = source.read(size)
            raw = zlib.decompress(raw,-15) if compression else raw
            require(len(raw)==length and zlib.crc32(raw)==crc,'Resource CRC mismatch: '+path)
            result[name]=(key,path,raw)
    require(set(result)==set(wanted),'Missing entries in '+package)
    return result
