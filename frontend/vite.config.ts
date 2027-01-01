import {defineConfig,type Plugin} from 'vite';
import vue from '@vitejs/plugin-vue';
import {readdirSync,readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const editorFiles=['js/lute/lute.min.js','js/i18n/zh_CN.js','js/icons/ant.js','css/content-theme/light.css','css/content-theme/dark.css'];
function localEditorAssets():Plugin{
  const path=(name:string)=>fileURLToPath(new URL('./node_modules/vditor/dist/'+name,import.meta.url));
  return {name:'local-markdown-editor-assets',configureServer(server){server.middlewares.use((req,res,next)=>{const name=req.url?.split('?')[0].replace(/^\/editor-assets\/vditor\/dist\//,'');if(!name||!editorFiles.includes(name))return next();res.setHeader('Content-Type',name.endsWith('.css')?'text/css':'text/javascript');res.end(readFileSync(path(name)))})},generateBundle(){for(const name of editorFiles)this.emitFile({type:'asset',fileName:'editor-assets/vditor/dist/'+name,source:readFileSync(path(name))})}};
}
// 仅把可展示的更新条目打进离线页面。旧版发布说明中的安装链接和校验表不进入应用。
function releaseData(){
  const read=(path:string)=>readFileSync(new URL('../'+path,import.meta.url),'utf8')
  const version=JSON.parse(read('desktop/tauri.conf.json')).version as string
  if(version!==JSON.parse(read('frontend/package.json')).version)throw Error('桌面端和前端版本不一致')
  const docs=new Set(readdirSync(new URL('../docs/releases/',import.meta.url)).filter(name=>/^v\d+\.\d+\.\d+\.md$/.test(name)))
  const rows=read('CHANGELOG.md').split(/^## /m).slice(1).flatMap(section=>{
    const [title,...body]=section.split(/\r?\n/)
    const id=title.match(/^\[?v(\d+\.\d+\.\d+)\b/)?.[1]
    if(!id)return []
    const file='v'+id+'.md'
    if(!docs.delete(file))throw Error('更新记录重复或缺少版本说明 '+file)
    const note=read('docs/releases/'+file)
    if(!note.split(/\r?\n/)[0].endsWith('v'+id)&&!note.startsWith('# 闲卷 InkDesk v'+id+' ·'))throw Error('发布说明版本冲突 '+file)
    const date=title.match(/\b\d{4}-\d{2}-\d{2}\b/)?.[0]||''
    // 直接沿用更新日志的主题与顺序。早期版本只有列表，或先有列表再有主题。
    const sections:{title:string;lines:string[]}[]=[]
    let heading='本版更新'
    for(const line of body){
      if(line.startsWith('### ')){heading=line.slice(4).trim();continue}
      if(!line.startsWith('- '))continue
      const text=line.slice(2).replace(/\[([^\]]+)\]\([^)]+\)/g,'$1').replace(/[*\x60]/g,'')
      if(sections.at(-1)?.title!==heading)sections.push({title:heading,lines:[]})
      sections.at(-1)!.lines.push(text)
    }
    if(!sections.length)throw Error('缺少变更内容 '+file)
    return [{version:id,date,sections}]
  }).sort((a,b)=>b.version.localeCompare(a.version,'en',{numeric:true}))
  if(docs.size||!rows.some(row=>row.version===version))throw Error('请核对 CHANGELOG.md 和 docs/releases 的版本覆盖')
  return {version,rows}
}
export default defineConfig({
  define:{__RELEASES__:JSON.stringify(releaseData())},
  plugins:[vue(),localEditorAssets()],
  build:{
    rollupOptions:{
      input:{main:fileURLToPath(new URL('./index.html',import.meta.url)),noteEditor:fileURLToPath(new URL('./note-editor.html',import.meta.url))},
      output:{
        manualChunks(id){
          if(id.includes('node_modules/pdfjs-dist'))return 'vendor-pdfjs'
          if(id.includes('node_modules/vditor'))return 'vendor-vditor'
          if(id.includes('node_modules/markdown-it'))return 'vendor-markdown'
          if(id.includes('node_modules/lucide-vue-next'))return 'vendor-icons'
          if(id.includes('node_modules/vue'))return 'vendor-vue'
        }
      }
    }
  },
  server:{proxy:{'/api':'http://127.0.0.1:18772'}}
});
