import sys,struct,re,glob,os
class P:
    def __init__(s,path):
        d=s.d=open(path,'rb').read()
        assert d[:4]==b'\x7fELF',path
        phoff=struct.unpack_from('<I',d,28)[0]; phnum=struct.unpack_from('<H',d,44)[0]
        s.seg=[struct.unpack_from('<8I',d,phoff+32*i) for i in range(phnum)]
        s.load=[x for x in s.seg if x[0]==1]
        mi=(s.load[0][3]&0x7fffffff)
        attr,ver,name,gp,et,ee,st,se=struct.unpack_from('<HH28s5I',d,mi)
        s.name=name.split(b'\0')[0].decode()
        s.imp=[];s.exp=[]
        a=st
        while a<se:
            o=s.off(a); n,v,f,sz,vc,fc,nid,stub=struct.unpack_from('<IHHBBHII',d,o)
            nids=[s.u32(nid+4*i) for i in range(fc)]
            s.imp.append((s.cstr(n),nids,[stub+8*i for i in range(fc)],v,f));a+=sz*4
        a=et
        while a<ee:
            n,v,f,sz,vc,fc,t=struct.unpack_from('<IHHBBHI',d,s.off(a))
            nids=[s.u32(t+4*i) for i in range(fc)]
            vals=[s.u32(t+4*(fc+vc)+4*i) for i in range(fc)]
            s.exp.append((s.cstr(n) if n else 'syslib',nids,vals,vc));a+=sz*4
    def off(s,v):
        for t,o,va,pa,fs,ms,fl,al in s.load:
            if va<=v<va+fs: return o+v-va
        raise ValueError(hex(v))
    def u32(s,v): return struct.unpack_from('<I',s.d,s.off(v))[0]
    def cstr(s,v):
        o=s.off(v); return s.d[o:s.d.index(b'\0',o)].decode('latin1')
def nidmap(path=None):
    """(library, nid) -> name, from tools/nids.tsv"""
    path=path or os.path.join(os.path.dirname(os.path.abspath(__file__)),'nids.tsv')
    m={}
    for l in open(path):
        if l.startswith('#'): continue
        lib,nid,name=l.rstrip('\n').split('\t')
        m[(lib,int(nid,16))]=name
    return m
