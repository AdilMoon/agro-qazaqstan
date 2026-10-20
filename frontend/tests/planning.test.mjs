import test from 'node:test';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {join} from 'node:path';
const {rescheduledDate}=await import(pathToFileURL(join(process.env.AGRO_TEST_BUILD_DIR,'planning.mjs')));

test('rescheduling preserves calendar days across leap day and DST boundaries',()=>{
  assert.equal(rescheduledDate('2024-02-28',1,2024),'2024-02-29');
  assert.equal(rescheduledDate('2024-02-28',2,2024),'2024-03-01');
  assert.equal(rescheduledDate('2025-03-30',1,2025),'2025-03-31');
  assert.equal(rescheduledDate('2025-10-26',-1,2025),'2025-10-25');
});
test('rescheduling accepts backward offsets but refuses dates outside the season window',()=>{
  assert.equal(rescheduledDate('2025-01-02',-3,2025),'2024-12-30');
  assert.equal(rescheduledDate('2026-12-31',1,2025),null);
  assert.equal(rescheduledDate('2024-01-01',-1,2025),null);
});
test('preview refuses invalid dates and non-integer or excessive offsets',()=>{
  for(const offset of [0,1.5,366,-366,NaN])assert.equal(rescheduledDate('2025-05-01',offset,2025),null);
  for(const date of ['2025-02-29','bad','2025-13-01','2025-05-01T00:00:00Z'])assert.equal(rescheduledDate(date,1,2025),null);
});
