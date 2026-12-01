import requests
class Falcon:
 def __init__(self,api_key,base_url='http://localhost:8000'): self.s=requests.Session();self.s.headers['Authorization']=f'Bearer {api_key}';self.base=base_url.rstrip('/')
 def _r(self,p,m='GET',**k): r=self.s.request(m,self.base+p,timeout=120,**k);r.raise_for_status();return r.json()
 def chat(self,chat_id,message): return self._r('/chat','POST',json={'chat_id':chat_id,'message':message})
 def projects(self): return self._r('/projects')
 def tasks(self): return self._r('/tasks')
 def create_task(self,goal,project_id=None): return self._r('/tasks','POST',json={'goal':goal,'project_id':project_id})
