"""No-network regression checks. Run with python3 -I -B tests/offline.py."""
import json,os,pathlib,subprocess,sys
from unittest.mock import patch
root=pathlib.Path(__file__).resolve().parents[1]
sys.dont_write_bytecode=True
for p in sorted(root.glob('skills/*/scripts')):sys.path.append(str(p))
import monitor,identity,archive,notion_store,send
fake={'NINJATELEGRAM_BOT_USERNAME':'ExampleOnlyBot','NINJATELEGRAM_BOT_ID':'12345','NINJATELEGRAM_BOT_TOKEN':'fake-offline-reference','NINJATELEGRAM_ARCHIVE_ROOM_IDS':'-2'}
def expect(code,fn):
 try:fn()
 except identity.SafeError as e:assert e.result['error']==code,e.result
 else:raise AssertionError(code)
with patch.dict(os.environ,{},clear=True):
 assert monitor.demo()['demo']
 assert send.run(-2,'test')['error']=='configured_bot_id_required'
 with patch.object(notion_store,'call',side_effect=AssertionError):
  expect('notion_destination_configuration_required',notion_store.check_destination)
 with patch.object(archive,'verified_secret',side_effect=AssertionError):
  expect('archive_room_allowlist_required',lambda:archive.collect(start_at='2026-12-20T00:00:00Z'))
with patch.dict(os.environ,fake,clear=True):
 with patch.object(identity,'_request',return_value={'id':12345,'username':'ExampleOnlyBot','is_bot':True}) as req:
  assert identity.identity(12345)['authenticated']
  expect('unexpected_configured_bot_id',lambda:identity.identity(54321))
  assert req.call_count==1
 with patch.object(identity,'_request',return_value={'id':12345,'username':'DifferentBot','is_bot':True}):
  expect('unexpected_identity',lambda:identity.identity(12345))
 assert archive.prefix()=='https://t.me/exampleonlybot#nt7-'
 with patch.object(archive,'first_page',side_effect=AssertionError):expect('start_at_required',archive.collect)
 from datetime import datetime,timezone
 ts=int(datetime(2026,12,20,tzinfo=timezone.utc).timestamp())
 def upd(i,r):return {'update_id':i,'message':{'chat':{'type':'group','id':r},'date':ts,'text':'test','from':{'first_name':'Example'},'message_id':i}}
 with patch.object(archive,'checked_room',return_value={'id':-2,'type':'group','title':'Example'}) as ck:
  b=archive._batch('mock',[upd(1,-4),upd(2,-2)],archive.parse_start('2026-12-20T00:00:00Z'))
  assert len(b['rows'])==1 and ck.call_count==1
  row=b['rows'][0];assert archive.plan_ordered([row],[(row['link'],archive.line(row))])==[]
 with patch.object(send,'deliver',side_effect=AssertionError):
  assert send.run(-2,'test')['preview']
  assert send.run(-2,'test',send=True,confirm='bad')['error']=='confirmation_mismatch'
 p=subprocess.run([sys.executable,'-I','-B',str(root/'skills/telegram-archive/scripts/notion_store.py'),'--save-once','--start-at','2026-12-20T00:00:00Z'],env=fake,capture_output=True)
 assert p.returncode==1 and json.loads(p.stdout)['error']=='notion_sharing_confirmation_required'
