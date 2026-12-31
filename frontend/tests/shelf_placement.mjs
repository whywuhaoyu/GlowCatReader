import assert from 'node:assert/strict'
import {test} from 'node:test'
import {emptyPlacement,planPlacement} from '../src/placement.ts'

const novels=Array.from({length:64},(_,i)=>'book-'+(i+1))
const comics=Array.from({length:6},(_,i)=>'comic-'+(i+1))
const pinned=planPlacement(emptyPlacement(),novels,['book-48'],{fixed:true}).next

test('第 48 位固定时，64 → 48 预告和实际都落在第 49 位',()=>{
 const before=structuredClone(pinned)
 const {slots,next,reason}=planPlacement(pinned,novels,['book-64'],{at:48})
 assert.equal(reason,'')
 assert.deepEqual(slots,[49])
 assert.deepEqual(next.order.slice(47,50),['book-48','book-64','book-49'])
 assert.deepEqual(next.fixed,['book-48'])
 assert.equal(next.order[63],'book-63')
 assert.deepEqual(pinned,before)
})

test('跨页多选按原相对次序移入，跳过固定和隐私隐藏槽位',()=>{
 const plan={...pinned,order:[...pinned.order],fixed:[...pinned.fixed,'hidden'],pose:{hidden:'stack'}}
 plan.order.splice(3,0,'hidden')
 const {next,slots,reason}=planPlacement(plan,novels,['book-64','book-1','book-49'],{at:47})
 assert.equal(reason,'')
 assert.deepEqual(slots,[47,49,50])
 assert.equal(next.order[3],'hidden')
 assert.deepEqual(next.order.slice(47,51),['book-1','book-48','book-49','book-64'])
 assert.deepEqual(new Set(next.order),new Set(plan.order))
 assert.deepEqual(next.fixed,plan.fixed)
 assert.deepEqual(next.pose,plan.pose)
})

test('非法目标、固定与可移动混选、重复落点、首尾溢出都不改变方案',()=>{
 for(const [keys,at] of [
   [[],1],[['book-1'],0],[['book-1'],-1],[['book-1'],1.5],[['book-1'],65],[['book-1'],NaN],
   [['book-1'],1],[['book-48','book-64'],49],[['book-1','book-64'],64],[['comic-2'],44],
 ]){
   const out=planPlacement(pinned,novels,keys,{at})
   assert.ok(out.reason)
   assert.equal(out.next,pinned)
 }
 const last=planPlacement(pinned,novels,['book-64'],{fixed:true}).next
 assert.match(planPlacement(last,novels,['book-1'],{at:64}).reason,/不足/)
})

test('切回自动排序、序列化和恢复保留顺序、固定与姿态，重置只改当前书架',()=>{
 const moved=planPlacement(pinned,novels,['book-64'],{at:1}).next
 const posed=planPlacement(moved,novels,['book-49','book-1'],{pose:'spine'}).next
 const comic=planPlacement(emptyPlacement(),comics,['comic-6'],{at:1}).next
 const auto=planPlacement(posed,novels,[],{mode:'auto'}).next
 assert.deepEqual(auto,{...posed,manual:false})
 const restored=planPlacement(JSON.parse(JSON.stringify(auto)),novels,[],{mode:'manual'}).next
 assert.deepEqual(restored,posed)
 assert.deepEqual(planPlacement(restored,novels,[],{mode:'reset'}).next,emptyPlacement())
 assert.equal(restored.order[0],'book-64')
 assert.equal(restored.pose['book-49'],'spine')
 assert.deepEqual(restored.fixed,['book-48'])
 assert.equal(comic.order[0],'comic-6')
})

test('重置只清除可见书目的姿态和固定，保留隐私槽位并恢复基础顺序',()=>{
 const plan={manual:true,order:['book-2','hidden','book-1'],fixed:['hidden','book-1'],pose:{hidden:'stack','book-2':'front'}}
 const {next}=planPlacement(plan,novels.slice(0,2),[],{mode:'reset'})
 assert.deepEqual(next,{manual:false,order:['book-1','hidden','book-2'],fixed:['hidden'],pose:{hidden:'stack'}})
})

test('第 1、48、49、64 位反复移动后，预告落点、固定位置、完整性保持一致',()=>{
 let plan=pinned
 for(const from of [1,48,49,64])for(const to of [1,48,49,64]){
   const key=plan.order[from-1]
   const out=planPlacement(plan,novels,[key],{at:to})
   if(from===48||from===(to===48?49:to)){assert.ok(out.reason);continue}
   assert.equal(out.reason,'')
   assert.equal(out.next.order[out.slots[0]-1],key)
   assert.equal(out.next.order[47],'book-48')
   assert.equal(new Set(out.next.order).size,64)
   plan=out.next
 }
})
