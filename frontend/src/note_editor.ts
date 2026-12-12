/** 笔记编辑器独立文档：Markdown 通过同源消息同步，正文不获得应用权限。 */
import Vditor from 'vditor'
import 'vditor/dist/index.css'
import './note_editor.css'

const channel=new URL(location.href).searchParams.get('channel')||''
const host=document.getElementById('editor')!
let editor:Vditor|undefined,ready=false,edited=false,composing=false,programmatic=false,initializing=false,lastValue='',readOnly=false,contentEpoch=0,baselineRaw='',baselineCanonical=''
let savedRange:Range|null=null,themeVars:Record<string,string>={},fontFamily='sans-serif'
const menu=document.createElement('div');menu.className='note-context-menu';menu.setAttribute('role','menu');menu.setAttribute('aria-label','笔记格式');menu.hidden=true;document.body.append(menu)
const actions=[['bold','粗体','Ctrl+B'],['italic','斜体','Ctrl+I'],['inline-code','行内代码','Ctrl+`'],['link','链接','Ctrl+K'],['quote','引用',''],['list','无序列表',''],['ordered-list','有序列表',''],['check','任务列表',''],['code','代码块',''],['table','表格',''],...Array.from({length:6},(_,i)=>['heading-'+(i+1),(i+1)+' 级标题','Ctrl+'+(i+1)])]
for(const [action,label,key] of actions){const button=document.createElement('button');button.type='button';button.setAttribute('role','menuitem');button.dataset.action=action;const name=document.createElement('span');name.textContent=label;const shortcut=document.createElement('small');shortcut.textContent=key;button.append(name,shortcut);button.addEventListener('click',()=>command(action));menu.append(button)}
function send(data:Record<string,unknown>){parent.postMessage({channel,...data},location.origin)}
function change(){if(!ready||!editor||programmatic||composing||!edited)return;const current=editor.getValue(),value=current===baselineCanonical?baselineRaw:current;if(value!==lastValue){lastValue=value;send({type:'change',value})}}
function closeMenu(restore=false){menu.hidden=true;if(restore)restoreRange()}
function restoreRange(){if(savedRange){const selection=getSelection();selection?.removeAllRanges();selection?.addRange(savedRange)}editor?.focus()}
function editorTarget(){return host.querySelector<HTMLElement>('.vditor-ir:not([style*="display: none"]) [contenteditable=true],textarea.vditor-sv:not([style*="display: none"]),.vditor-wysiwyg:not([style*="display: none"]) [contenteditable=true]')}
function command(action:string){
  closeMenu();if(readOnly||!editor)return;restoreRange();edited=true
  if(action.startsWith('heading-')){const digit=action.slice(-1);editorTarget()?.dispatchEvent(new KeyboardEvent('keydown',{key:digit,code:'Digit'+digit,ctrlKey:true,altKey:true,bubbles:true,cancelable:true}))}
  else host.querySelector<HTMLElement>('.vditor-toolbar [data-type="'+action+'"]')?.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}))
  setTimeout(change,0)
}
function applyTheme(){
  for(const [key,value] of Object.entries(themeVars))document.documentElement.style.setProperty(key,value)
  document.documentElement.style.setProperty('--note-font',fontFamily)
  try{parent.document.fonts.forEach(face=>(document.fonts as FontFaceSet&{add:(face:FontFace)=>void}).add(face))}catch{ /* 保留本地字体回退。 */ }
  const rgb=getComputedStyle(document.body).backgroundColor.match(/[\d.]+/g)
  const dark=rgb&&rgb.length>=3?Number(rgb[0])*.2126+Number(rgb[1])*.7152+Number(rgb[2])*.0722<128:false
  document.documentElement.dataset.theme=dark?'dark':'light'
  if(editor&&ready)editor.setTheme(dark?'dark':'classic',dark?'dark':'light',undefined,'/editor-assets/vditor/dist/css/content-theme')
}
function initialize(data:{value:string;disabled:boolean;label:string;compact:boolean}){
  if(initializing||editor)return;initializing=true;++contentEpoch;lastValue=baselineRaw=data.value;readOnly=data.disabled
  try{
    editor=new Vditor(host,{value:data.value,mode:'ir',height:'100%',minHeight:280,lang:'zh_CN',cdn:'/editor-assets/vditor',cache:{enable:false},toolbar:['headings','bold','italic','strike','link','|','list','ordered-list','check','quote','code','inline-code','table','|','undo','redo','|','edit-mode','outline'],toolbarConfig:{pin:true},outline:{enable:!data.compact,position:'left'},placeholder:'从这里记录你的学习笔记…',undoDelay:180,resize:{enable:false},counter:{enable:true},hint:{emoji:{},parse:false},preview:{mode:'editor',hljs:{enable:false},markdown:{sanitize:true,codeBlockPreview:false,mathBlockPreview:false,inlineMath:false,gfmAutoLink:false},render:{media:{enable:false}},theme:{current:'light',path:'/editor-assets/vditor/dist/css/content-theme',list:{light:'浅色',dark:'深色'}}},link:{isOpen:false},image:{isPreview:false},upload:{url:'',linkToImgUrl:'',handler:()=>{editor?.tip('图片上传未启用；图片标记保留在 Markdown 中。');return null}},after:()=>{baselineCanonical=editor?.getValue()||'';ready=true;initializing=false;host.querySelectorAll('[contenteditable=true],textarea').forEach(el=>el.setAttribute('aria-label',data.label));if(readOnly)editor?.disabled();applyTheme();send({type:'ready'})},input:()=>change()})
  }catch{send({type:'error',message:'笔记编辑器未能加载，正文仍保留，请重新打开后重试。'})}
}
host.addEventListener('compositionstart',()=>{composing=true})
host.addEventListener('compositionend',()=>{composing=false;edited=true;setTimeout(change,0)})
host.addEventListener('input',event=>{if(event.isTrusted&&!programmatic){edited=true;setTimeout(change,0)}})
host.addEventListener('paste',()=>{edited=true})
host.addEventListener('cut',()=>{edited=true})
host.addEventListener('drop',event=>{event.preventDefault();editor?.tip('请使用粘贴文字；此处不上传或打开文件。')},true)
host.addEventListener('pointerdown',event=>{const target=(event.target as Element).closest('[data-type]');if(target&&host.querySelector('.vditor-toolbar')?.contains(target)&&!['edit-mode','outline'].includes(target.getAttribute('data-type')||''))edited=true})
host.addEventListener('contextmenu',event=>{
  if(readOnly||!(event.target as Element).closest('[contenteditable=true],textarea'))return
  event.preventDefault();const selection=getSelection();savedRange=selection?.rangeCount?selection.getRangeAt(0).cloneRange():null
  menu.hidden=false;menu.style.left=Math.max(6,Math.min(event.clientX,innerWidth-menu.offsetWidth-6))+'px';menu.style.top=Math.max(6,Math.min(event.clientY,innerHeight-menu.offsetHeight-6))+'px';menu.querySelector<HTMLButtonElement>('button')?.focus({preventScroll:true})
})
document.addEventListener('pointerdown',event=>{if(!menu.contains(event.target as Node))closeMenu()})
document.addEventListener('keydown',event=>{
  if(!menu.hidden){if(event.key==='Escape'){event.preventDefault();closeMenu(true)}else if(['ArrowDown','ArrowUp','Home','End'].includes(event.key)){event.preventDefault();const items=Array.from(menu.querySelectorAll('button')),i=items.indexOf(document.activeElement as HTMLButtonElement),n=event.key==='Home'?0:event.key==='End'?items.length-1:(i+(event.key==='ArrowDown'?1:-1)+items.length)%items.length;items[n]?.focus()}else if(event.key==='Tab')closeMenu(true);return}
  if(event.isComposing||composing)return
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='s'){event.preventDefault();change();send({type:'save'});return}
  if((event.ctrlKey||event.metaKey)&&!event.altKey&&!event.shiftKey&&/^[1-6]$/.test(event.key)){event.preventDefault();event.stopImmediatePropagation();command('heading-'+event.key);return}
  if((event.ctrlKey||event.metaKey)&&['b','i','k','`'].includes(event.key.toLowerCase()))edited=true
},true)
window.addEventListener('blur',()=>closeMenu())
window.addEventListener('message',async event=>{
  if(event.origin!==location.origin||event.source!==parent||event.data?.channel!==channel)return
  const data=event.data
  if(data.type==='init')initialize(data)
  else if(data.type==='theme'){themeVars=data.vars||{};fontFamily=String(data.fontFamily||'sans-serif');applyTheme()}
  else if(data.type==='disabled'){readOnly=!!data.value;if(ready){if(readOnly)editor?.disabled();else editor?.enable()}}
  else if(data.type==='value'&&typeof data.value==='string'&&data.value!==lastValue&&ready){programmatic=true;++contentEpoch;lastValue=baselineRaw=data.value;edited=false;try{editor?.setValue(data.value,true);baselineCanonical=editor?.getValue()||''}finally{programmatic=false}}
  else if(data.type==='flush'){
    if(!ready||!editor){send({type:'flushed',id:data.id,error:'笔记编辑器尚未准备好，请稍候再保存。'});return}
    if(composing){send({type:'flushed',id:data.id,error:'请先完成当前输入法选字，再保存或离开笔记。'});return}
    const currentEditor=editor,epoch=contentEpoch
    await new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())))
    if(composing){send({type:'flushed',id:data.id,error:'请先完成当前输入法选字，再保存或离开笔记。'});return}
    if(!ready||editor!==currentEditor||contentEpoch!==epoch){send({type:'flushed',id:data.id,error:'笔记内容已切换，请重新核对后保存。'});return}
    change();send({type:'flushed',id:data.id,value:lastValue,epoch})
  }
})
send({type:'loaded'})
