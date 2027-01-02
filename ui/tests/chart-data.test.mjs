import test from 'node:test';
import assert from 'node:assert/strict';
import { chartScale, tickIndices, validCount, validObservation, weeklySums, chartDay, chartShare } from '../src/components/charts/chart-data.ts';
const data = Array.from({length: 90}, (_, i) => ({key:new Date(Date.UTC(2026, 8, 24+i)).toISOString().slice(0,10),value:i,good:Math.floor(i/2), current:i===89}));
test('zero and unknown are distinct',()=>{assert.equal(validCount(0),true); for (const v of [null,undefined,-1,NaN,Infinity,'1']) assert.equal(validCount(v),false);});
test('subset cannot exceed total',()=>{assert.equal(validObservation(3,4),false);assert.equal(validObservation(3,3),true);});
test('scales preserve zero and cover the largest mark',()=>{for(const values of [[],[0],[1],[0,3,45],[1,10000],[NaN,Infinity],[Number.MAX_VALUE]]){const {ceiling,ticks}=chartScale(values);assert.equal(ticks[0],0);assert.ok(ceiling>=Math.max(0,...values.filter(validCount)));assert.ok(ticks.every(Number.isFinite));}});
test('responsive ticks include endpoints and no duplicates',()=>{for(const len of [1,14,30,90])for(const width of [0,320,480,900,1920]){const t=tickIndices(len,width);assert.equal(t[0],0);assert.equal(t.at(-1),len-1);assert.equal(new Set(t).size,t.length);}});
test('90 daily sums retain counts and good subsets',()=>{const w=weeklySums(data);assert.ok(w.length<90);assert.equal(w.reduce((s,x)=>s+x.value,0),data.reduce((s,x)=>s+x.value,0));assert.equal(w.reduce((s,x)=>s+x.good,0),data.reduce((s,x)=>s+x.good,0));assert.ok(w[0].partial);assert.ok(w.at(-1).partial);});
test('invalid dates, gaps and unsorted dates reject aggregation',()=>{assert.equal(weeklySums([{key:'2026-02-30',value:1}]),null);assert.equal(weeklySums([data[0],data[2]]),null);assert.equal(weeklySums([data[1],data[0]]),null);});
test('unknown value or invalid subset makes bucket unavailable',()=>{for(const bad of [{value:null},{good:500},{good:undefined}]){const rows=data.map((x,i)=>i===0?{...x,...bad}:x);assert.equal(weeklySums(rows)[0].value,null);}});
test('calendar date remains December 22 in local zone',()=>assert.equal(chartDay('2026-12-22'),new Date(2026,11,22,12).toLocaleDateString(undefined,{month:'short',day:'numeric'})));
test('percentages reject invalid denominators and subsets',()=>{assert.equal(chartShare(0,0),null);assert.equal(chartShare(3,2),null);assert.equal(chartShare(1,3),'33.3%');});

test('wide labels thin ticks without changing the series', () => {
  assert.deepEqual(tickIndices(90, 220, 100), [0, 89]);
  assert.deepEqual(tickIndices(90, 130, 100), [0]);
});
test('partial weeks spanning DST preserve decimals and missing values', () => {
  const rows = ['2026-03-07', '2026-03-08', '2026-03-09'].map(key => ({key, value: 0.25}));
  assert.deepEqual(weeklySums(rows).map(w => w.value), [0.5, 0.25]);
  assert.deepEqual(weeklySums(rows.map(x => ({...x, value: null}))).map(w => w.value), [null, null]);
});
