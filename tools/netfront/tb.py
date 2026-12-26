from an import *
import re,pickle
m=M('/tmp/LIBWWW.rel'); U=m.p.u32
def ident(a):
    s=m.cstr(U(a))
    if s and re.match(r'^[-_$A-Za-z][-_$A-Za-z0-9]*$',s) and U(a+8)>>16==len(s): return s
def walk(a,st):
    while ident(a-st): a-=st
    r=[]
    while ident(a): r.append((a,ident(a),[U(a+4*i) for i in range(st//4)])); a+=st
    return r
def chase(f):
    # follow tiny thunks
    for _ in range(3):
        w=U(f)
        if w>>26==2: f=(w&0x3ffffff)<<2
        else: break
    return f
def kind(f):
    w=U(f)
    if w>>26==2:
        t=(w&0x3ffffff)<<2
        nm=m.names.get(t,'')
        return 'RAISE' if nm.endswith('EDDF1A9E') else 'j %s %x'%(nm,t)
    if w==0x03e00008: return 'RET(%s)'%m.lines.get(f+4,'')
    return 'code %x'%f
methods=walk(0xcb2d0,32); props=walk(0xc9c94,36)
print('METHODS',len(methods),hex(methods[0][0]),hex(methods[-1][0]))
g={}
for a,n,w in methods: g.setdefault(kind(w[4]) if not kind(w[4]).startswith('code') else 'code',[]).append(n)
for k,v in g.items(): print(k,':',' '.join(v))
print('PROPS',len(props),hex(props[0][0]),hex(props[-1][0]))
g={}
for a,n,w in props: k=kind(w[5]); g.setdefault('code' if k.startswith('code') else k,[]).append(n)
for k,v in g.items(): print(k,':',' '.join(v))

print('=== other tables')
done={a for a,_,_ in methods+props}
heads=[]
a=0xa0000
while a<0xd4600:
    hit=None
    if a not in done:
        for st in (32,36,28,24,20,16,40,12):
            if ident(a) and ident(a+st) and ident(a+2*st): hit=st;break
    if hit:
        t=walk(a,hit)
        for x,_,_ in t: done.add(x)
        col={}
        for off in range(3,hit//4):
            if all(0x1000<w[off]<0xc0000 and w[off]%4==0 for _,_,w in t): col=off;break
        else: col=None
        g={}
        for x,n,w in t:
            k=kind(w[col]) if col is not None else 'nofn'; g.setdefault('code' if k.startswith('code') else k,[]).append(n)
        print('TABLE',hex(t[0][0]),'stride',hit,len(t))
        for k,v in g.items(): print('  ',k,':',' '.join(v))
    a+=4
