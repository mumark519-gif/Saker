#!/usr/bin/env python3
from __future__ import annotations
import argparse,json,os,urllib.request,urllib.parse,urllib.error
CONFIG=os.path.expanduser("~/.falcon/config.json")
def cfg():
 try:return json.load(open(CONFIG))
 except Exception:return {}
def save(x): os.makedirs(os.path.dirname(CONFIG),exist_ok=True); json.dump(x,open(CONFIG,"w"),indent=2)
def call(base,path,method='GET',token=None,data=None,form=False):
 body=None; headers={}
 if data is not None:
  body=(urllib.parse.urlencode(data).encode() if form else json.dumps(data).encode()); headers['Content-Type']='application/x-www-form-urlencoded' if form else 'application/json'
 if token: headers['Authorization']=f'Bearer {token}'
 try:
  r=urllib.request.urlopen(urllib.request.Request(base.rstrip('/')+path,body=body,method=method,headers=headers),timeout=120); return json.loads(r.read().decode())
 except urllib.error.HTTPError as e: raise SystemExit(e.read().decode())
def main():
 p=argparse.ArgumentParser(prog='falcon'); p.add_argument('--base',default=os.getenv('FALCON_API_URL','http://localhost:8000')); s=p.add_subparsers(dest='cmd',required=True)
 l=s.add_parser('login'); l.add_argument('username'); l.add_argument('password')
 s.add_parser('projects'); s.add_parser('tasks'); s.add_parser('whoami'); s.add_parser('health')
 c=s.add_parser('chat'); c.add_argument('message')
 t=s.add_parser('task'); t.add_argument('goal'); t.add_argument('--project')
 pr=s.add_parser('project'); pr.add_argument('name'); pr.add_argument('--description',default='')
 a=p.parse_args(); conf=cfg()
 if a.cmd=='login':
  d=call(a.base,'/login','POST',data={'username':a.username,'password':a.password},form=True); conf.update(token=d['access_token'],base=a.base); save(conf); print('Logged in.'); return
 token=conf.get('token'); base=conf.get('base',a.base)
 if a.cmd=='health': print(json.dumps(call(base,'/system/health'),indent=2)); return
 if not token: raise SystemExit('Run: falcon login USERNAME PASSWORD')
 if a.cmd=='projects': out=call(base,'/projects',token=token)
 elif a.cmd=='tasks': out=call(base,'/tasks',token=token)
 elif a.cmd=='whoami': out=call(base,'/profile',token=token)
 elif a.cmd=='project': out=call(base,'/projects','POST',token,data={'name':a.name,'description':a.description})
 elif a.cmd=='task': out=call(base,'/tasks','POST',token,data={'goal':a.goal,'project_id':a.project})
 elif a.cmd=='chat':
  chats=call(base,'/chats',token=token); chat_id=chats[0]['id'] if chats else call(base,'/create_chat','POST',token,data={'title':a.message[:60]})['chat_id']; out=call(base,'/chat','POST',token,data={'chat_id':chat_id,'message':a.message})
 print(json.dumps(out,indent=2,default=str))
if __name__=='__main__': main()
