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
