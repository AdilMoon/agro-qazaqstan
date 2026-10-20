import {test} from 'node:test';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {join} from 'node:path';
const {observations,laterObservations,comparisonQuery}=await import(pathToFileURL(join(process.env.AGRO_TEST_BUILD_DIR,'comparison.mjs')));
const job=(id,index='NDVI',status='completed',mean=.3,date='2026-06-01')=>({id,code:id,layer_id:id,index,status,statistics:{mean,acquired_at:date}});
test('only completed finite observations of selected index, sorted by acquisition date',()=>{
 const jobs=[job('late','NDVI','completed',.4,'2026-08-01'),job('early'),job('queued','NDVI','queued'),job('wrong','EVI'),job('bad','NDVI','completed',Infinity),job('no-date','NDVI','completed',.5,'')];
 assert.deepEqual(observations(jobs,[],'NDVI').map(j=>j.id),['early','late']);
 assert.equal(jobs[0].id,'late');
});
test('source acquisition metadata takes precedence over result metadata',()=>{
 const choices=observations([job('x')],[{id:'x',metadata:{acquired_at:'2026-04-01'}}],'NDVI');
 assert.equal(choices[0].date,'2026-04-01');
});
test('later choices exclude self and earlier dates; same date remains valid for diagnostics',()=>{
 const choices=observations([job('first'),job('same'),job('later','NDVI','completed',.3,'2026-07-01')],[],'NDVI');
 assert.deepEqual(laterObservations(choices,'first').map(j=>j.id),['same','later']);
 assert.deepEqual(laterObservations(choices,'later'),[]);
 assert.deepEqual(laterObservations(choices,'missing'),[]);
});
test('comparison query preserves separate encoded identifiers',()=>{
 const params=new URLSearchParams(comparisonQuery('a&second_id=wrong','b/c'));
 assert.equal(params.get('first_id'),'a&second_id=wrong');
 assert.equal(params.get('second_id'),'b/c');
 assert.equal([...params].length,2);
});
