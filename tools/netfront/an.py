import sys,re,struct,subprocess,pickle
sys.path.insert(0,'/home/claude/w/psp_netfront_tls/tools'); sys.dont_write_bytecode=True
from prxlib import P,nidmap
class M:
    def __init__(s,path):
        s.p=p=P(path); d=p.d
        t,off,va,pa,fs,ms,fl,al=p.load[0]
        mi=pa&0x7fffffff
        stubtop=min([x for l,n,st,*_ in p.imp for x in st] or [fs])
        s.names={}
        for l,n,st,*_ in p.imp:
            for i,a in zip(n,st): s.names[a]='%s_%08X'%(l,i)
        for l,n,v,vc in p.exp:
            for i,a in zip(n[:len(n)-vc],v): s.names.setdefault(a,'EXP_%s_%08X'%(l,i))
        out=subprocess.run(['/home/claude/w/nt/dis',path,str(off+0),str(va),str(fs)],capture_output=True,text=True).stdout.splitlines()
        s.lines={int(l.split()[0],16):l.split(' ',1)[1] for l in out}
    def cstr(s,a):
        try: o=s.p.off(a)
        except ValueError: return None
        e=s.p.d.find(b'\0',o); b=s.p.d[o:e]
        if 1<=len(b)<=80 and all(32<=c<127 for c in b): return b.decode()
    def show(s,a,b):
        hi={}
        for x in range(a,b,4):
            t=s.lines.get(x,''); c=''
            w=s.p.u32(x); op=w>>26; rs=(w>>21)&31; rt=(w>>16)&31; imm=w&0xffff
            if imm>=0x8000: simm=imm-0x10000
            else: simm=imm
            if op==15: hi[rt]=imm<<16
            elif op in(9,13,35,43,36,40,33,37,41) and rs in hi:
                v=(hi[rs]+(imm if op==13 else simm))&0xffffffff
                st=s.cstr(v); c=' ; %x %s'%(v,repr(st) if st and op in(9,13) else '')
                if op in(9,13): hi[rt]=v
            if op in(2,3):
                tg=(w&0x3ffffff)<<2
                if tg in s.names: c=' ; '+s.names[tg]
            print('%x %s%s'%(x,t,c))
    def refs(s,addr):
        r=[]; hi={}
        for x in sorted(s.lines):
            try: w=s.p.u32(x)
            except: break
            op=w>>26; rs=(w>>21)&31; rt=(w>>16)&31; imm=w&0xffff
            if op==15: hi[rt]=imm<<16
            elif op in(9,35,43,13) and rs in hi:
                v=(hi[rs]+(imm if op==13 or imm<0x8000 else imm-0x10000))&0xffffffff
                if v==addr: r.append(x)
        return r
    def words(s,v):
        d=s.p.d; k=struct.pack('<I',v); r=[];i=d.find(k)
        t,off,va,pa,fs,ms,fl,al=s.p.load[0]
        while i>=0:
            if i%4==0 and off<=i<off+fs: r.append(i-off+va)
            i=d.find(k,i+1)
        return r
