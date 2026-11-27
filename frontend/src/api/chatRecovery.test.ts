import { describe, expect, it } from 'vitest';
import { discardRejectedTurn } from './chatRecovery';
import type { SavedMessage } from './types';
describe('rejected chat recovery',()=>{
  it('removes only unsaved optimistic messages and keeps prior history',()=>{
    const old:SavedMessage={id:1,role:'assistant',content:'saved',status:'complete'};
    const pending:SavedMessage[]=[old,{id:-1,role:'user',content:'retry me',status:'complete'},{id:-2,role:'assistant',content:'',status:'error'}];
    expect(discardRejectedTurn(pending,-1,-2)).toEqual([old]);
  });
  it('does not delete another request or mutate source history',()=>{
    const history:SavedMessage[]=[{id:7,role:'user',content:'other',status:'complete'}];
    expect(discardRejectedTurn(history,-1,-2)).toEqual(history);
    expect(history).toHaveLength(1);
  });
});
