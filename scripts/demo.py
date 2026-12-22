"""在新建的空目录准备离线演示书架。所有样例与阅读时间均为虚构。"""
from hashlib import sha256
from pathlib import Path
import sys
import time
from uuid import uuid4

from fastapi.testclient import TestClient
from inkdesk.app import create_app
from inkdesk.store import now

STORIES = {
    '花影': ('柏舟', '母亲把最后一盆栀子花送给了楼下的理发师。', '从此每次经过那扇窗，我都能认出她打的结。'),
    '寄往南方的信笺': ('陈南', '我在旧货摊买了一沓写好地址的信封。', '每到一个地方，就有一家人等在门外。'),
    '松林深处': ('沈遥', '伐木人家的狗衔来一只小木船。', '可我们住的山上，连一条小溪也没有。'),
    '最后一趟南行列车': ('顾和', '我把旧车票夹在书里，墨迹慢慢洇到下一页。', '下一站的名字恰好压住了那句再见。'),
    '雪线': ('乔岁', '风吹开防雪帘，门外是一排邮差留下的脚印。', '来信只有两行字，说山下的梨花开了。'),
    '长夜未央': ('宋岑', '每年最长的那个晚上，海边的小店都不关门。', '今晚柜台上多了一把钥匙。'),
    '长日短笺': ('云灯', '我把今年最长的一天抄在车票背面。', '旧书店一关门，屋檐下的雨便变得很轻。'),
    '山林手记': ('青石', '雨后第一次上山，我在溪边认出了昨天的脚印。', '溪流改道了。放在树下的铅笔盒却还在。'),
    '潮痕': ('方白', '城南渡口有一排被潮水漫过的台阶。', '第十九级上蹲着一只很老的猫。'),
    '纸上山河': ('阿辞', '他从地图边沿进入北方，在折痕处停了下来。', '纸的另一面有座与故乡同名的山。'),
    '过了冬至': ('周岸', '冬至的清晨，父亲推着蓝色手推车去卖花。', '他推回来一车湿漉漉的雪，和一只花盆。'),
    '雾港来信': ('林屿', '船上有三封写给不同年份的信。', '船长花了半分钟，才想起今天应该拆哪一封。'),
}
LIGHTHOUSE = """十月的风从港口吹进来时，邮差刚把那封没有署名的信放进门缝。

信封是潮湿的牛皮纸，角上印着一枚模糊的灯塔邮戳。墨迹被海雾润开，像是一枚尚未干透的指纹。我蹲下身捡起它，指尖碰到纸背，一个细小的硬物滑到了另一边。

窗外的钟楼敲过四点。联系小岛的最后一班渡船已经离岸，桅杆在低垂的云下渐渐消失。十月份的这个时候，父亲总要找出那只生锈的手电筒，说第一场秋雨快到了。

我拆开信封，里面只有半张泛黄的航海图，和一行用钢笔写下的短句。

灯塔的灯还亮着。只是看守人换了名字。

我把航海图摊在桌上，压在玻璃镇纸底下。隔着玻璃，我认出了图上褪色的三角标记。十五年前的夏天，我们坐着一条吃水很浅的木船，去那里捡过海鸟的羽毛。

信封里那件硬物终于落在桌面，是一枚钥匙。钥匙柄上刻着一只朝左飞的燕子。"""
CHAPTERS = ['潮汐表', '候船室', '三封信', '风向', '旧地图', '失物招领', '灯塔', '返航']
DRAFT = """码头尽头，两米长的木板一直伸到潮线下。木板上有两行湿脚印，只有去的，没有回来的。

林澄把明信片翻过来，借着汽灯辨认邮戳。邮戳上的日期是明天。她已经在这座小镇住了六年，知道最后一班夜车开过以后，车站的钟就再也走不准了。

卖报的老人弯下腰收拾木箱。一张作废的时刻表从箱底滑落，正好盖住她刚才写下的地址。

她把纸翻了个面，在背后重新写了一遍。笔尖磨过潮湿的纸，发出沙沙的声响。"""


def populate(client, assets):
    def send(path, body):
        response = client.post('/api' + path, json=body)
        if not response.is_success:
            raise ValueError(response.text[:300])
        return response.json()

    generation = client.get('/api/bootstrap').json()['generation']
    # 未开始的书保留在“想读”，示例进度按书名绑定，调整排列不会改变续读章节。
    positions = {'长日短笺': 1, '山林手记': 0, '潮痕': 3, '纸上山河': 2, '过了冬至': 4, '雾港来信': 6}
    for name, (author, first, second) in STORIES.items():
        path = assets / (name + '.txt')
        pages = []
        for number, title in enumerate(CHAPTERS, 1):
            text = LIGHTHOUSE if name == '雾港来信' and number == 7 else first + '\n\n' + second + '\n\n' + title + '，这是她留在纸上的第一个词。'
            pages.append(f'第{number}章 {title}\n\n{text}\n\n')
        path.write_text(''.join(pages), encoding='utf-8')
        item = {'path': str(path), 'sha256': sha256(path.read_bytes()).hexdigest()}
        imported = send('/books/import', dict(generation=generation, items=[item]))['items'][0]
        if imported['status'] != 'imported':
            raise ValueError(imported.get('error', '导入失败'))
        book = imported['book']
        prefix = '/books/' + book['id']
        status = 'reading' if name in positions else 'want'
        send(prefix + '/update', dict(generation=generation, title=name, author=author, status=status))
        if status == 'want':
            continue
        send(prefix + '/open', dict(generation=generation))
        chapter = min(positions[name], book['chapter_count'] - 1)
        send(prefix + '/state', dict(generation=generation, base_revision=0, chapter=chapter, offset=0,
             session_id=str(uuid4()), request_id=str(uuid4()), duration_seconds=12))
    for title, goal in [('海边旧事', '一间只在退潮时开门的裁缝铺。'), ('风走过的地方', '一张寄自明天的明信片。')]:
        endpoint = '/workbench/writing/projects'
        project = send(endpoint, dict(generation=generation, request_id=str(uuid4()), title=title, goal=goal,
                       characters='林澄，镇上图书馆的管理员。', outline='收到明信片，调查旧车站，沿海岸线回到灯塔。'))
        for number, subtitle in enumerate(['回声', '候车室', '归途'], 1):
            # 续写用例从最后更新的一章开始。低精度系统时钟可能让相邻两次创建共用时间戳。
            if number == 3:
                previous = max(c['updated_at'] for c in project['chapters'])
                deadline = time.monotonic() + 1
                while now() <= previous:
                    if time.monotonic() >= deadline:
                        raise RuntimeError('演示章节未能获得独立的更新时间')
                    time.sleep(.002)
            body = DRAFT if number == 3 else goal + '\n\n' + subtitle + '这个词，她反复读了几次。'
            result = send(endpoint + '/' + project['id'] + '/chapters', dict(generation=generation,
                          request_id=str(uuid4()), expected_revision=project['revision'],
                          title=f'第{number}章 {subtitle}', body=body))
            project = result.get('project', result)
        chapters = project['chapters']
        if chapters[-1]['updated_at'] <= max(c['updated_at'] for c in chapters[:-1]):
            raise RuntimeError('演示书库最后更新的章节不符合续写用例')
    image = Path(__file__).resolve().parents[1] / 'examples/media/storm.png'
    sheet = assets / '归岸'
    sheet.mkdir()
    (sheet / '01.png').write_bytes(image.read_bytes())
    scan = send('/comics/import/preview', {'paths': [str(sheet)]})
    chapters = scan['items'][0]['chapters']
    send('/comics/import/confirm', {'token': scan['token'], 'mode': 'copy', 'items': [{
        'title': '归岸', 'author': '光猫阅读', 'chapters': [{'key': x['key'], 'title': '风暴'} for x in chapters]}]})
    assert len(client.get('/api/books').json()['items']) == len(STORIES)
    assert len(client.get('/api/comics').json()['items']) == 1


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('需要一个尚不存在的演示目录')
    root = Path(sys.argv[1]).resolve()
    root.mkdir(parents=True, exist_ok=False)
    source = root / 'examples'
    source.mkdir()
    with TestClient(create_app(root)) as client:
        populate(client, source)
    print('已建立独立演示书架', root)
