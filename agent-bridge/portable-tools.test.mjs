import test from 'node:test';
import assert from 'node:assert/strict';
import {toolsFor, executePortable} from './portable-tools.mjs';

test('personal tools require server-provided device scope', () => {
  const call={name:'pending_reminders',arguments:{},id:'t1'};
  assert.deepEqual(toolsFor({}).map(x=>x.name),['local_time']);
  assert.equal(executePortable(call,{}).isError,true);
  const result=executePortable(call,{reminders:[{text:'预约',due:1800000000,internal:'private'}]});
  assert.match(result.content[0].text,/预约/);
  assert.doesNotMatch(result.content[0].text,/private/);
  assert.equal(result.toolCallId,'t1');
});
test('portable tool boundary rejects unexpected arguments and untrusted tools',()=>{
  for(const call of [{name:'bash'},{name:'__proto__'},{name:'local_time',arguments:{command:'unknown'}}])
    assert.equal(executePortable(call,{}).isError,true);
});

test('paired tools expose only enabled plugin schemas and run through the broker',()=>{
  const context={plugins:[{key:'note',name:'笔记',hint:'内容',confirm:true}]};
  const tools=toolsFor(context);
  assert.deepEqual(tools.map(t=>t.name),['kernel_note','kernel_progress']);
  assert.deepEqual(tools[0].parameters.required,['arg']);
  assert.match(tools[0].description,/确认/);
  assert.equal(executePortable({name:'kernel_progress'},context).isError,true);
});
