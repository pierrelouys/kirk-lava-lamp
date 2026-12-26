#!/usr/bin/env python3
"""Builds site/swarm.swf (Flash 6): wax that chases the analog-stick pointer; d-pad makes a spinning ring with a bloop."""
import struct,math,os
u16=lambda v:struct.pack('<H',v); u32=lambda v:struct.pack('<I',v)
def tag(c,d=b''): return (u16(c<<6|len(d)) if len(d)<63 else u16(c<<6|63)+u32(len(d)))+d
class Bits:
    def __init__(s): s.b=''
    def u(s,v,n): s.b+=format(v&((1<<n)-1),'0%db'%n) if n else ''
    def out(s): b=s.b+'0'*(-len(s.b)%8); return int(b,2).to_bytes(len(b)//8,'big')
def rect(w,h): b=Bits(); b.u(16,5); [b.u(v,16) for v in (0,w*20,0,h*20)]; return b.out()
def circle(cid,r,rgb,a):
    b=Bits(); R=r*20; head=u16(cid)+b'\x0f'+b'\x78'+b'\0'*0
    bb=Bits(); bb.u(15,5); [bb.u(v,15) for v in (-R,R,-R,R)]
    st=b'\x01\x00'+bytes(rgb)+bytes([a])+b'\x00'   # one solid RGBA fill, no lines
    b.u(1,4); b.u(0,4)
    b.u(0,1); b.u(0b00101,5); b.u(15,5); b.u(R,15); b.u(0,15); b.u(1,1)   # moveTo + fill 1
    p=(R,0)
    for i in range(1,9):
        t=i*math.pi/4; m=t-math.pi/8; k=R/math.cos(math.pi/8)
        c=(round(k*math.cos(m)),round(k*math.sin(m))); e=(round(R*math.cos(t)),round(R*math.sin(t)))
        b.u(0b10,2); b.u(13,4)
        for v in (c[0]-p[0],c[1]-p[1],e[0]-c[0],e[1]-c[1]): b.u(v,15)
        p=e
    b.u(0,6)
    return tag(32,u16(cid)+bb.out()+st+b.out())
def push(*v):
    d=b''
    for x in v:
        if isinstance(x,str): d+=b'\0'+x.encode()+b'\0'
        elif isinstance(x,int): d+=b'\x07'+struct.pack('<i',x)
        else: q=struct.pack('<d',x); d+=b'\x06'+q[4:]+q[:4]
    return b'\x96'+u16(len(d))+d
ADD,SUB,MUL,DIV,GET,SET,POP,OR=b'\x47',b'\x0b',b'\x0c',b'\x0d',b'\x1c',b'\x1d',b'\x17',b'\x11'
NOT,GP,SP,CALL,NEW=b'\x12',b'\x22',b'\x23',b'\x52',b'\x40'
def var(n): return push(n)+GET
def let(n,e): return push(n)+e+SET
def method(obj,name,*args): return b''.join(push(a) for a in reversed(args))+push(len(args))+var(obj)+push(name)+CALL
def if_(cond,body): return cond+NOT+b'\x9d\x02\0'+struct.pack('<h',len(body))+body
N=16; W,H=480,272
init=b''.join(let('x%d'%i,push(240))+let('y%d'%i,push(136)) for i in range(N))
init+=let('t',push(0))+let('was',push(0))+let('s',push(0,'Sound')+NEW)+method('s','attachSound','bloop')+POP
f=let('t',var('t')+push(1)+ADD)
f+=let('mx',push('',20)+GP)+let('my',push('',21)+GP)
f+=let('k',method('Key','isDown',37)+method('Key','isDown',38)+OR+method('Key','isDown',39)+OR+method('Key','isDown',40)+OR)
f+=if_(var('k')+var('was')+NOT+b'\x10',method('s','start')+POP)+let('was',var('k'))
for i in range(N):
    for ax,m,fn in (('x','mx','cos'),('y','my','sin')):
        n=ax+str(i); ease=0.34-i*0.018
        def step(target): return let(n,var(n)+target+var(n)+SUB+push(ease)+MUL+ADD)
        ang=var('t')+push(0.12)+MUL+push(i*2*math.pi/N)+ADD+push(1)+var('Math')+push(fn)+CALL
        f+=if_(var('k')+NOT,step(var(m)))
        f+=if_(var('k'),step(var(m)+ang+push(95)+MUL+ADD))
        f+=push('b%d'%i,0 if ax=='x' else 1)+var(n)+SP
cols=[(255,47,134),(255,110,40),(255,205,30),(47,243,224)]
out=tag(9,bytes((26,8,38)))
# stars, then a chirp exported as "bloop"
out+=circle(1,2,(255,233,201),255)
def place(cid,depth,x,y,name=None):
    b=Bits(); b.u(0,1); b.u(0,1); b.u(15,5); b.u(x*20,15); b.u(y*20,15)
    d=bytes([0x26 if name else 0x06])+u16(depth)+u16(cid)+b.out()
    return tag(26,d+(name.encode()+b'\0' if name else b''))
for i in range(30): out+=place(1,i+1,(i*137)%W,(i*71)%H)
pcm=b''; ph=0
for j in range(3300):
    ph+=2*math.pi*(180+j*0.22)/11025; pcm+=struct.pack('<h',int(14000*math.sin(ph)*(1-j/3300)))
out+=tag(14,u16(2)+bytes([0x36])+u32(3300)+pcm)+tag(56,u16(1)+u16(2)+b'bloop\0')
for i in range(N):
    r=30-i*3//2
    out+=circle(40+i,r,cols[i%4],170)
for i in range(N): out+=tag(39,u16(10+i)+u16(1)+place(40+i,1,0,0)+tag(1)+tag(0))   # only sprites can be scripted
for i in reversed(range(N)): out+=place(10+i,100+N-i,240,136,'b%d'%i)
out+=tag(12,init+b'\0')+tag(1)+tag(12,f+b'\0')+tag(1)
out+=tag(12,b'\x81\x02\0\x01\0\x06\0')+tag(1)+tag(0)   # goto frame 2, play
body=rect(W,H)+u16(30<<8)+u16(3)+out
open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','site','swarm.swf'),'wb').write(b'FWS\x06'+u32(len(body)+8)+body)
