#!/usr/bin/env python3
"""Builds the "Channel 1974" frameset (site/tv.htm) and its art."""
import os,math,struct,wave,random,shutil,subprocess
from PIL import Image,ImageDraw,ImageFont
S=os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','site')+'/'
URL='https://pierrelouys.github.io/kirk-lava-lamp/'
def font(n): return ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',n)
COL=[(255,47,134),(255,140,30),(255,205,30),(47,243,224)]
# neon bulb letters
for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ ':
    m=Image.new('L',(40,56),0);ImageDraw.Draw(m).text((20,28),c,255,font(44),anchor='mm')
    pts=[(x,y) for y in range(3,56,5) for x in range(3,40,5) if m.getpixel((x,y))>100]
    fr=[]
    for k in range(3):
        im=Image.new('RGB',(40,56),(20,6,30));d=ImageDraw.Draw(im)
        for x,y in pts:
            on=(x//5+y//5+k)%3==0;d.ellipse((x-2,y-2,x+2,y+2),fill=(255,255,220) if on else COL[(y//14)%4])
        fr.append(im)
    fr[0].save(S+'n_%s.gif'%('_' if c==' ' else c),save_all=True,append_images=fr[1:],duration=130,loop=0)
# tiled psychedelic background: seamless, animated
fr=[]
for k in range(8):
    im=Image.new('RGB',(96,96));p=im.load()
    for y in range(96):
        for x in range(96):
            v=math.sin(x*math.pi/48)+math.sin(y*math.pi/48)+math.sin((x+y)*math.pi/48)
            p[x,y]=[(42,8,56),(122,26,88),(214,60,100),(255,140,30)][int((v*1.6+k/2)%4)%4]
    fr.append(im)
fr[0].save(S+'trip.gif',save_all=True,append_images=fr[1:],duration=120,loop=0)
g=Image.new('RGBA',(420,150),(20,6,30,150));d=ImageDraw.Draw(g)
d.polygon([(20,0),(110,0),(40,150),(0,150),(0,60)],fill=(255,255,255,45))
d.rectangle((0,0,419,149),outline=(255,255,255,200),width=3)
d.text((210,55),'CHANNEL 1974',(255,233,201,255),font(40),anchor='mm')
d.text((210,105),'real glass: you can see through it',(47,243,224,255),font(17),anchor='mm')
g.save(S+'glass.png')
# remote control buttons, two states
for n,t,c in zip(('name','trip','wax','home'),('LIGHTS','TRIP','WAX','TAKE HOME'),COL):
    for suf,bg,fg in (('',(40,16,56),c),('_on',c,(20,6,30))):
        im=Image.new('RGB',(112,40),(10,3,16));d=ImageDraw.Draw(im)
        d.rounded_rectangle((3,3,108,36),12,fill=bg,outline=c,width=2);d.text((56,20),t,fg,font(14),anchor='mm');im.save(S+'b_%s%s.png'%(n,suf))
# an original eight-bar groove
pcm=b''
for i,n in enumerate([57,60,64,67,55,59,62,66]*4):
    for j in range(2756):
        e=1-j/2756;f=440*2**((n-69)/12)
        v=math.sin(2*math.pi*f*j/11025)*.5+math.sin(2*math.pi*f/2*j/11025)*.3+(random.random()-.5)*(.4 if j<250 and i%2 else 0)
        pcm+=struct.pack('<h',int(20000*e*v))
w=wave.open(S+'groove.wav','wb');w.setparams((1,2,11025,0,'NONE',''));w.writeframes(pcm);w.close()
tune='groove.wav'
if shutil.which('ffmpeg'):
    subprocess.run(['ffmpeg','-y','-loglevel','error','-i',S+tune,'-b:a','64k',S+'groove.mp3'],check=True);tune='groove.mp3'
open(S+'lamp.rss','w').write('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>KIRK Lava Lamp</title><link>%s</link><description>From her room</description><item><title>Her groove</title><enclosure url="%s%s" length="%d" type="%s"/></item></channel></rss>'%(URL,URL,tune,os.path.getsize(S+tune),'audio/mpeg' if tune.endswith('mp3') else 'audio/wav'))
HEAD='<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01 %s//EN"><html><head><meta http-equiv="Content-Type" content="text/html; charset=utf-8"><title>Channel 1974</title>'
def page(n,body,css='',attr=''):
    open(S+n,'w').write(HEAD%'Transitional'+'<style type="text/css">body{margin:0;color:#ffe9c9;font-family:sans-serif;background-color:#14061e}a{color:#2ff3e0;font-weight:bold}%s</style></head><body bgcolor="#14061e" text="#ffe9c9" %s>%s</body></html>'%(css,attr,body))
open(S+'tv.htm','w').write(HEAD%'Frameset'+'</head><frameset rows="*,48" frameborder="0" border="0"><frame name="screen" src="ch_name.htm"><frame name="remote" src="remote.htm" scrolling="no" noresize></frameset></html>')
page('remote.htm','<center>'+''.join('<a href="ch_%s.htm" target="screen" onmouseover="document.%s.src=\'b_%s_on.png\'" onmouseout="document.%s.src=\'b_%s.png\'"><img name="%s" src="b_%s.png" width="112" height="40" border="0" alt="%s"></a>'%((n,)*8) for n in ('name','trip','wax','home'))+'</center>')
page('ch_name.htm','<center><p><font size="4" color="#ffcd1e" id="hi">Your name in lights</font></p>'+''.join('<img name="l%d" src="n__.gif" width="40" height="56" alt="">'%i for i in range(10))+
'''<p><input type="text" id="t" maxlength="10" size="12"> <input type="button" value="Light it up" onclick="lit(document.getElementById('t').value)"></p><p><a href="index.html" target="_top">Leave the channel</a></p></center>
<script type="text/javascript">function lit(s){s=String(s).toUpperCase().replace(/[^A-Z ]/g,'').slice(0,10);var pad=Math.floor((10-s.length)/2);
for(var i=0;i<10;i++){var c=s.charAt(i-pad);if(i<pad||!c||c==' ')c='_';document['l'+i].src='n_'+c+'.gif'}}
var hello={es:'Hola',fr:'Salut',it:'Ciao',de:'Hallo',pt:'Ola',nl:'Hoi',ru:'Privet',ja:'Konnichiwa'}[String(navigator.language).slice(0,2)];
if(hello)document.getElementById('hi').firstChild.nodeValue=hello+'!';lit('HELLO')</script>''')
page('ch_trip.htm','<bgsound src="groove.wav" loop="infinite"><div style="position:absolute;left:30px;top:30px;z-index:2"><img src="glass.png" width="420" height="150" alt="Channel 1974"></div><div style="position:absolute;left:0px;top:92px;width:480px;z-index:1"><marquee scrollamount="6"><font size="7" color="#ffffff"><b>TURN ON * TUNE IN * WAX OUT</b></font></marquee></div>',
     'body{background-image:url(trip.gif)}')
page('ch_wax.htm','''<center><p><font color="#ffcd1e">No picture file. This wax is new on every visit.</font></p><script type="text/javascript">
var C=['#14061e','#3a0c50','#7a1a58','#d63c64','#ff8c1e','#ffcd1e'],b=[],h='<table cellpadding="0" cellspacing="1">';
for(var i=0;i<6;i++)b[i]=[Math.random()*30,Math.random()*11,5+Math.random()*14];
for(var y=0;y<11;y++){h+='<tr>';for(var x=0;x<30;x++){var v=0;for(i=0;i<6;i++){var dx=x-b[i][0],dy=y-b[i][1];v+=Math.exp(-(dx*dx+dy*dy)/b[i][2])}h+='<td width="14" bgcolor="'+C[Math.min(5,Math.floor(v*5))]+'"><font size="1">&nbsp;</font></td>'}h+='</tr>'}
document.write(h+'</table>')</script><p><a href="ch_wax.htm">Pour again</a></p></center>''')
page('ch_home.htm','<center><h2><font color="#ffcd1e">Take her room home</font></h2><p><a href="%s">Save her groove to your Music folder</a></p><p><a href="lamp.rss">Subscribe in RSS Channel</a></p><p><a href="room.jpg">Open her room, then save it as a picture</a></p></center>'%tune)
