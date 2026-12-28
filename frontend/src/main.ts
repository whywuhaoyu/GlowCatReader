/** 挂载桌面窗口及离线样式。
 * @author why
 */
import {createApp} from 'vue';
import App from './App.vue';
import './tokens.css'
import './style.css'
import './tooldesk-theme.css'
import './tooldesk-pages.css'
import './appearance.css'
import './shell.css'
import './ink-reading.css'
import './online.css'
import './harbor.css'
import './study.css'
createApp(App).mount('#app');

/** 保留各页面自己的拖放处理，阻止浏览器把外部文件打开为新页面。
 * @param event 未被所在页面接收的拖放事件
 * @return 无返回值，只取消外部文件的浏览器默认操作
 * @author why
 * @date 2026/12/10
 */
function preventFileNavigation(event:DragEvent){
  if(event.dataTransfer?.types.includes('Files')&&!event.defaultPrevented){
    event.preventDefault()
    event.dataTransfer.dropEffect='none'
  }
}
window.addEventListener('dragover',preventFileNavigation)
window.addEventListener('drop',preventFileNavigation)
