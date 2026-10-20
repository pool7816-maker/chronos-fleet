import test from 'node:test';
import assert from 'node:assert/strict';
import {actionNoteBody} from '../src/action-note-input.mjs';
test('execution is explicit and string false stays false',()=>{
  const f={date:'2026-10-20',suggested_action:' 확인 원문 ',executed:'false'};
  assert.equal(actionNoteBody(f).executed,false);
  assert.equal(actionNoteBody(f).suggested_action,'확인 원문');
  assert.throws(()=>actionNoteBody({...f,executed:''}));
  assert.throws(()=>actionNoteBody({...f,suggested_action:''}));
  assert.equal(actionNoteBody(f,true).executed,true);
});
