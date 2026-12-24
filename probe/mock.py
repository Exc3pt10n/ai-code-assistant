import json,sys,time
sys.path.insert(0,__import__('os').getcwd())
from http.server import *
from kern import compare
OK=compare.project_files('korrekt'); FAL=compare.project_files('fehlerhaft')
DIFF=[k for k in OK if OK[k]!=FAL.get(k)]
N=['muse-glimmer-1.5:latest','anderes:14b','embed:1']
class H(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def log_message(s,*a): pass
    def js(s,d,c=200):
        b=json.dumps(d).encode(); s.send_response(c); s.send_header('Content-Length',str(len(b))); s.end_headers(); s.wfile.write(b)
    def do_GET(s):
        if s.path=='/api/version': s.js({'version':'0.30.0'})
        elif s.path=='/api/tags': s.js({'models':[{'name':n,'model':n,'size':(14 if n!='embed:1' else 4)*10**9,'digest':'x'} for n in N]})
        elif s.path=='/api/ps': s.js({'models':[{'name':n,'model':n,'size':18*10**9,'size_vram':18*10**9,'context_length':32768} for n in N[:1]]})
        else: s.js({},404)
    def do_POST(s):
        n=int(s.headers.get('Content-Length') or 0); d=json.loads(s.rfile.read(n) or b'{}')
        if s.path=='/api/show': return s.js({'capabilities':['embedding'] if d['model']=='embed:1' else ['completion','tools'],'model_info':{'general.architecture':'g','g.context_length':131072},'details':{}})
        if s.path=='/api/generate': return s.js({'response':'','done':True})
        ms=d['messages']; tools=d.get('tools'); done=sum(m.get('role')=='tool' for m in ms); t=json.dumps(ms,ensure_ascii=False)
        def w(p,c): return {'role':'assistant','content':'','tool_calls':[{'function':{'name':'write_file','arguments':{'path':p,'content':c}}}]}
        if not tools: msg={'role':'assistant','content':'Bitte behebe in dieser Bibliothek den beschriebenen Fehler, damit die Tests bestehen.'}
        elif 'Die Tests schlagen fehl' in t and done<2*len(DIFF):
            f=DIFF[done//2]
            msg={'role':'assistant','content':'','tool_calls':[{'function':{'name':'read_file','arguments':{'path':f}}}]} if done%2==0 else w(f,OK[f])
        elif 'Die Tests schlagen fehl' not in t and done<2: msg=w(['neu_x.py','tests/test_neu_x.py'][done],['def f(a):\n    return a + 1\n','import unittest\nimport neu_x\n\n\nclass T(unittest.TestCase):\n    def test_f(self):\n        self.assertEqual(neu_x.f(1), 2)\n'][done])
        else: msg={'role':'assistant','content':'Fertig.'}
        b=b''.join(json.dumps(x).encode()+b'\n' for x in [{'message':msg,'done':False},{'message':{'role':'assistant','content':''},'done':True,'prompt_eval_count':1000,'eval_count':10,'eval_duration':10**8,'prompt_eval_duration':10**8}])
        s.send_response(200); s.send_header('Content-Length',str(len(b))); s.end_headers(); s.wfile.write(b)
ThreadingHTTPServer(('127.0.0.1',21435),H).serve_forever()
