import {defineConfig,type Plugin} from 'vite';
import vue from '@vitejs/plugin-vue';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const editorFiles=['js/lute/lute.min.js','js/i18n/zh_CN.js','js/icons/ant.js','css/content-theme/light.css','css/content-theme/dark.css'];
function localEditorAssets():Plugin{
  const path=(name:string)=>fileURLToPath(new URL('./node_modules/vditor/dist/'+name,import.meta.url));
  return {name:'local-markdown-editor-assets',configureServer(server){server.middlewares.use((req,res,next)=>{const name=req.url?.split('?')[0].replace(/^\/editor-assets\/vditor\/dist\//,'');if(!name||!editorFiles.includes(name))return next();res.setHeader('Content-Type',name.endsWith('.css')?'text/css':'text/javascript');res.end(readFileSync(path(name)))})},generateBundle(){for(const name of editorFiles)this.emitFile({type:'asset',fileName:'editor-assets/vditor/dist/'+name,source:readFileSync(path(name))})}};
}
export default defineConfig({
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
