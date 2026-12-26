const simplePairs='冊册 書书 讀读 圖图 龍龙 後后 風风 萬万 東东 門门 學学 劍剑 遊游 戰战 樓楼 說说 傳传 記记 兒儿 見见 夢梦 鄉乡 國国 論论 漢汉 體体 畫画 貓猫 異异 紅红 葉叶 連连 載载 開开 臺台 時时 沒没 歸归 與与 愛爱 鄰邻 麼么 讓让 陽阳 陰阴 閱阅 觀观 號号 間间 無无 俠侠 長长 樹树 雲云 獨独 華华 來来 語语 裡里 寶宝 孫孙 數数 遠远 鐵铁 軍军 詩诗 資资 設设 動动 實实 飛飞 兩两 總总 廣广 會会 驚惊 結结 義义 簡简 鄭郑 轉转 邊边 園园 經经 雜杂 臨临 響响 線线 隱隐 藝艺 優优 眾众 題题 過过 聲声 錄录 靈灵 惡恶 點点 滿满 斷断 變变 羅罗 戲戏 餘余 雙双 緒绪 於于 寫写 劉刘 蘇苏 馬马 魚鱼 吳吴 魯鲁 歲岁 靜静 歡欢 許许 話话 歷历 這这 頭头 機机 戶户 張张 幾几 託托 種种 願愿 選选 傷伤 陳陈 貴贵 從从 誰谁 進进 處处 盡尽 漸渐 網网 鏡镜 牆墙 離离 終终 們们 倫伦'.split(' ')
const folding=new Map(simplePairs.map(w=>[w[0],w[1]]))
export const compactText=(text='')=>text.normalize('NFKC').toLowerCase().replace(/[\s《》〈〉]/g,'')
// 仅用于召回候选，不能据此判断两部作品或两个章节相同。
export const searchText=(text='')=>compactText(text).replace(/[\u3400-\u9fff]/gu,c=>folding.get(c)||c)
  .replace(/(?:第)?0*(\d+)([卷册冊話话部集])/gu,'$1$2')
  .replace(/第?([一二三四五六七八九十百零〇两]+)([卷册话部集])/gu,(raw,n:string,unit:string)=>{
    const digits='零一二三四五六七八九'
    let total=0,part=0
    for(const char of n){
      if(char==='十'||char==='百'){total+=(part||1)*(char==='百'?100:10);part=0}
      else part=part*10+(char==='两'?2:char==='〇'?0:digits.indexOf(char))
    }
    return total+part>9999?raw:(total+part)+unit
  })
