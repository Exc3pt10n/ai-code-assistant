import subprocess,sys,io,tarfile,os,time
sys.path.insert(0,'.')
from kern import linux
w=linux.motor(); print(w)
print(linux.einrichten(print))
def k(*a): return linux._kurz([w,*a])
for n in 'pa','pb': print(k('run','-d','--name',n,'--user','1000:1000',linux.ABBILD,'sleep','600'))
print(k('exec','pa','bash','-c','head -c 3000000 /dev/urandom > /projekt/gross; echo hi > /projekt/klein'))
for i in range(3):
    a=subprocess.Popen([w,'container','cp','pa:/projekt','-'],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    b=subprocess.Popen([w,'container','cp','-','pb:/'],stdin=a.stdout,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    a.stdout.close()
    o=b.communicate(timeout=60)[0]; e=a.stderr.read(); print('PIPE a',a.wait(30),e.decode('utf-8','replace')[-400:],'b',b.returncode,o.decode('utf-8','replace')[-400:])
    print(k('exec','pb','bash','-c','ls -la /projekt'))
for n in 'pa','pb': k('container','rm','-f',n)
