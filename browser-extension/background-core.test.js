import {test} from 'node:test';
import assert from 'node:assert/strict';
import {localBase,WorkGate} from './background-core.js';
import {readFileSync} from 'node:fs';
test('saved connection accepts only loopback without credentials',()=>{assert.equal(localBase(),'http://127.0.0.1:8000');assert.throws(()=>localBase('https://example.com'));assert.throws(()=>localBase('http://user:secret@localhost'));});
test('duplicate push and active work cannot open twice',async()=>{const gate=new WorkGate();let count=0;await gate.run('a',async()=>{count++;assert.equal(await gate.run('a',async()=>count++),false);assert.equal(await gate.run('b',async()=>count++),false);});assert.equal(await gate.run('a',async()=>count++),false);assert.equal(await gate.run('b',async()=>count++),true);assert.equal(count,2);});
test('unknown execution is not replayed on failure',async()=>{const gate=new WorkGate();await assert.rejects(gate.run('one',async()=>{throw Error('uncertain');}));assert.equal(await gate.run('one',async()=>{}),false);});
test('background never reads site credential stores or sends token in URL',()=>{const src=readFileSync(new URL('background.js',import.meta.url),'utf8');assert.ok(!/document\.cookie|localStorage|sessionStorage|\?token/.test(src));assert.ok(src.includes("setAccessLevel({accessLevel:'TRUSTED_CONTEXTS'})"));assert.ok(src.includes("setInterval"));assert.ok(src.includes('20000'));});
