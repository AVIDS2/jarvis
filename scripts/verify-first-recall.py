"""Offline integration check. Never reads the personal database or calls a chat API."""
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
seed = """
import os,sys
from pathlib import Path
root=Path.cwd()
os.environ.update(MEM0_DIR=str(Path(sys.argv[1])/'mem0'),MEM0_TELEMETRY='false',
                  FASTEMBED_CACHE_PATH=str(root/'runtime/embeddings'), HF_HUB_OFFLINE='1')
from mem0 import Memory
m=Memory.from_config({
    'llm': {'provider':'openai','config':{'api_key':'offline-only'}},
    'embedder': {'provider':'fastembed','config':{'model':'BAAI/bge-small-zh-v1.5'}},
    'vector_store': {'provider':'qdrant','config':{'collection_name':'jarvis_v1','embedding_model_dims':512,
        'path':str(Path(sys.argv[1])/'mem0/vectors')}},
    'history_db_path': str(Path(sys.argv[1])/'mem0/history.sqlite')
})
m.add('我最喜欢的茶是白桃乌龙茶。',user_id='demo',infer=False)
m.close()
m.vector_store.client.close()
"""
probe = """
import {localMemory} from './agent-bridge/local-memory.mjs'
import {readFileSync} from 'node:fs'
import assert from 'node:assert/strict'
const src=readFileSync('agent-bridge/bridge.mjs','utf8')
const logic=src.slice(src.indexOf('const recallStats ='),src.indexOf('// Long-term storage is best-effort'))
const db=localMemory(process.cwd(),process.argv[1],{idleMs:300})
const {recall,recallStats}=new Function('memory','MEMORY_RECALL_TIMEOUT_MS',logic+';return {recall,recallStats}')(db,90)
try {
  for(const prepare of [false,true]) {
    assert.equal(db.status.state,'idle')
    if(prepare) assert.ok(await db.whenReady())
    const before=performance.now()
    const answer=await recall("我喜欢喝什么茶？","demo")
    const elapsed=performance.now()-before
    assert.match(answer,/白桃乌龙/)
    assert.equal(await recall("我喜欢喝什么茶？","other"),"")
    console.log(prepare?'prewarmed':'cold','first turn hit',Math.round(elapsed),'ms','account isolation OK')
    for(let i=0;i<100 && db.status.state!=='idle';i++)await new Promise(done=>setTimeout(done,100))
  }
  assert.equal(recallStats.hits,2)
  assert.equal(recallStats.timeouts,0)
} finally {await db.close()}
"""
if __name__ == "__main__":
    env = dict(os.environ, JARVIS_MOBILE_SYNC="0", JARVIS_MEMORY_PREWARM="0",
               DEEPSEEK_API_KEY="offline-only", PYTHONUTF8="1", OPENBLAS_NUM_THREADS="1",
               MKL_NUM_THREADS="1", HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    env.pop("QILO_STORAGE", None)
    with tempfile.TemporaryDirectory(prefix="qilo-first-") as tmp:
        (Path(tmp)/"mem0").mkdir()
        subprocess.run([ROOT/"runtime/memory-env/Scripts/python.exe","-B","-c",seed,tmp],
                       cwd=ROOT, env=env, check=True, timeout=45)
        subprocess.run(["node","--input-type=module","-e",probe,tmp],
                       cwd=ROOT, env=env, check=True, timeout=45)
