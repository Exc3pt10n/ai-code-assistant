import sys,time,tempfile,pathlib
sys.path.insert(0,'.')
from kern import linux
print(linux.einrichten(print))
d=pathlib.Path(tempfile.mkdtemp()); (d/'package.json').write_text('{"name":"x","version":"1.0.0"}')
l=linux.Linux(d,linux.motor())
t=time.time(); r=l.befehl('npm install --no-audit --no-fund iobroker.js-controller @iobroker/testing 2>&1 | tail -15; du -sm /projekt ~',600,netz=True); print(time.time()-t,r[:2],r[2].encode('ascii','replace').decode())
t=time.time(); r=l.befehl('ls node_modules | wc -l; node -p "require(\'./node_modules/iobroker.js-controller/package.json\').version"; ls -la node_modules/.bin | head -5'); print(time.time()-t,r)
t=time.time(); r=l.befehl('curl -sI --max-time 15 https://registry.npmjs.org/ | head -3',60,netz=True); print(time.time()-t,r)
l.weg()
