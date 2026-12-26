#!/usr/bin/env python3
"""Makes site/bench.htm ... bench-results.htm. Open bench.htm: it runs every test by itself
and ends on one table. Each page is the front page with one suspect removed."""
import os, re
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'site'))
page = open('index.html', encoding='latin-1').read()

def still(s):  # animated GIFs replaced by a still screenshot of the same size
    return re.sub(r'src="(lamp|title|sign)\.gif"', 'src="s0.jpg"', s)
def no_marquee(s):
    return re.sub(r'</?marquee[^>]*>', '', s)
def no_flash(s):
    return re.sub(r'<object type="application/x-shockwave-flash".*?</object>', '', s, flags=re.S)

cases = [('everything', lambda s: s), ('no marquees', no_marquee), ('no animated GIFs', still),
         ('no Flash', no_flash), ('none of the three', lambda s: no_flash(still(no_marquee(s))))]
timer = '''<script type="text/javascript">
on = false; // the bench drives the bubbles itself
// still, 1 moving, 6 moving, 6 moving on both axes, 6 blinking in place
var test = 0, out = [], n, began, last, worst;
function now() { return new Date().getTime(); }
function frame() {
  var t = now(), i, s;
  if (t - last > worst) worst = t - last;
  last = t;
  for (i = 0; i < 6; i++) {
    s = b[i].style;
    if ((test == 1 && i == 0) || test == 2 || test == 3) s.top = (20 + (n * 8 + i * 40) % 230) + 'px';
    if (test == 3) s.left = (2 + i * 80 + n % 20) + 'px';
    if (test == 4) s.visibility = (n + i) % 2 ? 'visible' : 'hidden';
  }
  n++;
  if (t - began < 3000) { setTimeout(frame, 10); return; }
  out[test] = Math.round((t - began) / n) + '.' + worst;
  if (++test < 5) { setTimeout(nextTest, 500); return; }
  var q = location.search.substring(1);
  location.href = 'NEXT?' + (q ? q + '_' : '') + out.join('-');
}
function nextTest() {
  for (var i = 0; i < 6; i++) {
    b[i].style.visibility = 'visible';
    b[i].style.left = (2 + i * 80) + 'px';
    b[i].style.top = (40 + i * 30) + 'px';
  }
  n = 0; worst = 0; began = last = now(); frame();
}
setTimeout(nextTest, 4000);
</script>
</body>'''
files = ['bench.htm'] + [f'bench{i}.htm' for i in range(1, len(cases))] + ['bench-results.htm']
for i, (name, change) in enumerate(cases):
    bar = f'<center><b>Benchmark {i + 1} of {len(cases)}: {name}. Hands off.</b></center>\n'
    s = re.sub(r'(<body[^>]*>\n?)', lambda m: m[1] + bar, change(page), count=1)
    open(files[i], 'w', encoding='latin-1').write(s.replace('</body>', timer.replace('NEXT', files[i + 1])))

names = ','.join(f"'{name}'" for name, _ in cases)
open(files[-1], 'w').write('''<html><head><title>Results</title></head>
<body bgcolor="#000000" text="#ffffff"><font size="2"><b>ms per update: average (worst)</b>
<script type="text/javascript">
var names = [NAMES], rows = location.search.substring(1).split('_');
var h = '<table border="1" cellpadding="2"><tr><td>removed</td><td>still</td><td>1 move</td><td>6 move</td><td>6 both</td><td>6 blink</td></tr>';
for (var r = 0; r < rows.length; r++) {
  var c = rows[r].split('-');
  h += '<tr><td>' + names[r] + '</td>';
  for (var i = 0; i < c.length; i++) { var v = c[i].split('.'); h += '<td>' + v[0] + ' (' + v[1] + ')</td>'; }
  h += '</tr>';
}
document.write(h + '</table>');
</script>
<p><a href="bench.htm">Run again</a></p></font></body></html>
'''.replace('NAMES', names).replace("'everything'", "'nothing'"))
