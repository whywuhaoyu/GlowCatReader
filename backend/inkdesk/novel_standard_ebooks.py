"""Standard Ebooks 编辑部公开源码中的英语文学名著。只读已核对版本的目录和正文 XHTML。"""
import re
from urllib.parse import urljoin

from . import comic_net_sources as net, source_rules as rules
from .novel_index import key, page_of

_BASE = 'https://raw.githubusercontent.com/standardebooks/'
SOURCES = [
    dict(id='standard-ebooks', kind='standard-ebooks', name='Standard Ebooks 英文经典', url=_BASE,
         note='英文原著 · 中英文书名、作者检索 · 美国公版，编辑贡献采用 CC0 · 请核对所在地区版权',
         allow_download=True)
]
# 独立校订的英文版本。目录、正文均限定在下列作品仓库的 src/epub 子目录。
_EDITIONS = [
    ('jane-austen_pride-and-prejudice', '傲慢与偏见 · Pride and Prejudice', '简·奥斯汀 · Jane Austen'),
    ('jane-austen_emma', '爱玛 · Emma', '简·奥斯汀 · Jane Austen'),
    ('jane-austen_sense-and-sensibility', '理智与情感 · Sense and Sensibility', '简·奥斯汀 · Jane Austen'),
    ('jane-austen_mansfield-park', '曼斯菲尔德庄园 · Mansfield Park', '简·奥斯汀 · Jane Austen'),
    ('jane-austen_northanger-abbey', '诺桑觉寺 · Northanger Abbey', '简·奥斯汀 · Jane Austen'),
    ('jane-austen_persuasion', '劝导 · Persuasion', '简·奥斯汀 · Jane Austen'),
    ('charlotte-bronte_jane-eyre', '简·爱 · Jane Eyre', '夏洛蒂·勃朗特 · Charlotte Brontë'),
    ('emily-bronte_wuthering-heights', '呼啸山庄 · Wuthering Heights', '艾米莉·勃朗特 · Emily Brontë'),
    ('anne-bronte_agnes-grey', '艾格妮丝·格雷 · Agnes Grey', '安妮·勃朗特 · Anne Brontë'),
    ('anne-bronte_the-tenant-of-wildfell-hall', '荒野庄园的房客 · The Tenant of Wildfell Hall', '安妮·勃朗特 · Anne Brontë'),
    ('charles-dickens_a-tale-of-two-cities', '双城记 · A Tale of Two Cities', '查尔斯·狄更斯 · Charles Dickens'),
    ('charles-dickens_great-expectations', '远大前程 · Great Expectations', '查尔斯·狄更斯 · Charles Dickens'),
    ('charles-dickens_oliver-twist', '雾都孤儿 · Oliver Twist', '查尔斯·狄更斯 · Charles Dickens'),
    ('charles-dickens_david-copperfield', '大卫·科波菲尔 · David Copperfield', '查尔斯·狄更斯 · Charles Dickens'),
    ('charles-dickens_a-christmas-carol', '圣诞颂歌 · A Christmas Carol', '查尔斯·狄更斯 · Charles Dickens'),
    ('arthur-conan-doyle_a-study-in-scarlet', '血字的研究 · A Study in Scarlet', '阿瑟·柯南·道尔 · Arthur Conan Doyle'),
    ('arthur-conan-doyle_the-sign-of-the-four', '四签名 · The Sign of the Four', '阿瑟·柯南·道尔 · Arthur Conan Doyle'),
    ('arthur-conan-doyle_the-hound-of-the-baskervilles', '巴斯克维尔的猎犬 · The Hound of the Baskervilles', '阿瑟·柯南·道尔 · Arthur Conan Doyle'),
    ('arthur-conan-doyle_the-valley-of-fear', '恐怖谷 · The Valley of Fear', '阿瑟·柯南·道尔 · Arthur Conan Doyle'),
    ('arthur-conan-doyle_the-adventures-of-sherlock-holmes', '福尔摩斯探案集 · The Adventures of Sherlock Holmes', '阿瑟·柯南·道尔 · Arthur Conan Doyle'),
    ('arthur-conan-doyle_the-memoirs-of-sherlock-holmes', '福尔摩斯回忆录 · The Memoirs of Sherlock Holmes', '阿瑟·柯南·道尔 · Arthur Conan Doyle'),
    ('arthur-conan-doyle_the-lost-world', '失落的世界 · The Lost World', '阿瑟·柯南·道尔 · Arthur Conan Doyle'),
    ('h-g-wells_the-time-machine', '时间机器 · The Time Machine', '赫伯特·乔治·威尔斯 · H. G. Wells'),
    ('h-g-wells_the-war-of-the-worlds', '世界大战 · The War of the Worlds', '赫伯特·乔治·威尔斯 · H. G. Wells'),
    ('h-g-wells_the-invisible-man', '隐形人 · The Invisible Man', '赫伯特·乔治·威尔斯 · H. G. Wells'),
    ('h-g-wells_the-first-men-in-the-moon', '月球上的第一批人 · The First Men in the Moon', '赫伯特·乔治·威尔斯 · H. G. Wells'),
    ('robert-louis-stevenson_treasure-island', '金银岛 · Treasure Island', '罗伯特·路易斯·史蒂文森 · Robert Louis Stevenson'),
    ('robert-louis-stevenson_kidnapped', '诱拐 · Kidnapped', '罗伯特·路易斯·史蒂文森 · Robert Louis Stevenson'),
    ('herman-melville_moby-dick', '白鲸 · Moby-Dick', '赫尔曼·梅尔维尔 · Herman Melville'),
    ('mary-shelley_frankenstein', '弗兰肯斯坦 · Frankenstein', '玛丽·雪莱 · Mary Shelley'),
    ('bram-stoker_dracula', '德古拉 · Dracula', '布拉姆·斯托克 · Bram Stoker'),
    ('lewis-carroll_alices-adventures-in-wonderland', '爱丽丝梦游仙境 · Alice’s Adventures in Wonderland', '刘易斯·卡罗尔 · Lewis Carroll'),
    ('lewis-carroll_through-the-looking-glass', '爱丽丝镜中奇遇 · Through the Looking-Glass', '刘易斯·卡罗尔 · Lewis Carroll'),
    ('frances-hodgson-burnett_the-secret-garden', '秘密花园 · The Secret Garden', '弗朗西丝·霍奇森·伯内特 · Frances Hodgson Burnett'),
    ('frances-hodgson-burnett_a-little-princess', '小公主 · A Little Princess', '弗朗西丝·霍奇森·伯内特 · Frances Hodgson Burnett'),
    ('l-m-montgomery_anne-of-green-gables', '绿山墙的安妮 · Anne of Green Gables', '露西·莫德·蒙哥马利 · L. M. Montgomery'),
    ('louisa-may-alcott_little-women', '小妇人 · Little Women', '路易莎·梅·奥尔科特 · Louisa May Alcott'),
    ('mark-twain_the-adventures-of-tom-sawyer', '汤姆·索亚历险记 · The Adventures of Tom Sawyer', '马克·吐温 · Mark Twain'),
    ('jack-london_the-call-of-the-wild', '野性的呼唤 · The Call of the Wild', '杰克·伦敦 · Jack London'),
    ('jack-london_white-fang', '白牙 · White Fang', '杰克·伦敦 · Jack London'),
    ('oscar-wilde_the-picture-of-dorian-gray', '道林·格雷的画像 · The Picture of Dorian Gray', '奥斯卡·王尔德 · Oscar Wilde'),
    ('kate-chopin_the-awakening', '觉醒 · The Awakening', '凯特·肖邦 · Kate Chopin'),
    ('anna-sewell_black-beauty', '黑骏马 · Black Beauty', '安娜·休厄尔 · Anna Sewell'),
    ('kenneth-grahame_the-wind-in-the-willows', '柳林风声 · The Wind in the Willows', '肯尼斯·格雷厄姆 · Kenneth Grahame'),
    ('rudyard-kipling_the-jungle-book', '丛林之书 · The Jungle Book', '拉迪亚德·吉卜林 · Rudyard Kipling'),
    ('l-frank-baum_the-wonderful-wizard-of-oz', '绿野仙踪 · The Wonderful Wizard of Oz', '莱曼·弗兰克·鲍姆 · L. Frank Baum'),
    ('jonathan-swift_gullivers-travels', '格列佛游记 · Gulliver’s Travels', '乔纳森·斯威夫特 · Jonathan Swift'),
    ('wilkie-collins_the-moonstone', '月亮宝石 · The Moonstone', '威尔基·柯林斯 · Wilkie Collins'),
    ('wilkie-collins_the-woman-in-white', '白衣女人 · The Woman in White', '威尔基·柯林斯 · Wilkie Collins'),
    ('edith-wharton_the-age-of-innocence', '纯真年代 · The Age of Innocence', '伊迪丝·华顿 · Edith Wharton'),
    ('thomas-hardy_tess-of-the-durbervilles', '德伯家的苔丝 · Tess of the d’Urbervilles', '托马斯·哈代 · Thomas Hardy'),
    ('george-eliot_middlemarch', '米德尔马契 · Middlemarch', '乔治·艾略特 · George Eliot'),
    ('edgar-rice-burroughs_a-princess-of-mars', '火星公主 · A Princess of Mars', '埃德加·赖斯·巴勒斯 · Edgar Rice Burroughs'),
    ('edgar-rice-burroughs_tarzan-of-the-apes', '人猿泰山 · Tarzan of the Apes', '埃德加·赖斯·巴勒斯 · Edgar Rice Burroughs'),
    ('edward-bellamy_looking-backward', '回顾 · Looking Backward', '爱德华·贝拉米 · Edward Bellamy'),
    ('william-morris_news-from-nowhere', '乌有乡消息 · News from Nowhere', '威廉·莫里斯 · William Morris'),
    ('charlotte-perkins-gilman_herland', '她乡 · Herland', '夏洛特·珀金斯·吉尔曼 · Charlotte Perkins Gilman'),
    ('h-g-wells_the-island-of-doctor-moreau', '莫罗博士岛 · The Island of Doctor Moreau', '赫伯特·乔治·威尔斯 · H. G. Wells'),
    ('robert-louis-stevenson_the-strange-case-of-dr-jekyll-and-mr-hyde', '化身博士 · The Strange Case of Dr. Jekyll and Mr. Hyde', '罗伯特·路易斯·史蒂文森 · Robert Louis Stevenson'),
    ('mark-twain_the-adventures-of-huckleberry-finn', '哈克贝利·费恩历险记 · The Adventures of Huckleberry Finn', '马克·吐温 · Mark Twain'),
    ('daniel-defoe_the-life-and-adventures-of-robinson-crusoe', '鲁滨逊漂流记 · The Life and Adventures of Robinson Crusoe', '丹尼尔·笛福 · Daniel Defoe'),
    ('o-henry_short-fiction', '欧·亨利短篇小说集 · Short Fiction', '欧·亨利 · O. Henry'),
    ('edgar-allan-poe_short-fiction', '爱伦·坡短篇小说集 · Short Fiction', '埃德加·爱伦·坡 · Edgar Allan Poe'),
    ('jack-london_martin-eden', '马丁·伊登 · Martin Eden', '杰克·伦敦 · Jack London'),
    ('edith-wharton_ethan-frome', '伊坦·弗洛美 · Ethan Frome', '伊迪丝·华顿 · Edith Wharton'),
    ('henry-james_the-turn-of-the-screw', '螺丝在拧紧 · The Turn of the Screw', '亨利·詹姆斯 · Henry James'),
    ('henry-james_the-portrait-of-a-lady', '贵妇画像 · The Portrait of a Lady', '亨利·詹姆斯 · Henry James'),
    ('nathaniel-hawthorne_the-scarlet-letter', '红字 · The Scarlet Letter', '纳撒尼尔·霍桑 · Nathaniel Hawthorne'),
    ('george-eliot_silas-marner', '织工马南 · Silas Marner', '乔治·艾略特 · George Eliot'),
    ('jerome-k-jerome_three-men-in-a-boat', '三人同舟 · Three Men in a Boat', '杰罗姆·K·杰罗姆 · Jerome K. Jerome'),
    ('thomas-hardy_far-from-the-madding-crowd', '远离尘嚣 · Far from the Madding Crowd', '托马斯·哈代 · Thomas Hardy'),
    ('elizabeth-gaskell_north-and-south', '南方与北方 · North and South', '伊丽莎白·盖斯凯尔 · Elizabeth Gaskell'),
    ('elizabeth-gaskell_cranford', '克兰福德镇 · Cranford', '伊丽莎白·盖斯凯尔 · Elizabeth Gaskell'),
    ('anthony-trollope_the-warden', '养老院院长 · The Warden', '安东尼·特罗洛普 · Anthony Trollope'),
    ('anthony-trollope_barchester-towers', '巴彻斯特教堂尖塔 · Barchester Towers', '安东尼·特罗洛普 · Anthony Trollope'),
    ('h-rider-haggard_king-solomons-mines', '所罗门王的宝藏 · King Solomon’s Mines', '亨利·赖德·哈格德 · H. Rider Haggard'),
    ('e-nesbit_the-railway-children', '铁路边的孩子们 · The Railway Children', '伊迪丝·内斯比特 · E. Nesbit'),
    ('e-nesbit_five-children-and-it', '五个孩子和沙地精 · Five Children and It', '伊迪丝·内斯比特 · E. Nesbit'),
    ('j-m-barrie_peter-and-wendy', '彼得·潘 · Peter and Wendy', '詹姆斯·马修·巴里 · J. M. Barrie'),
    ('g-k-chesterton_the-innocence-of-father-brown', '布朗神父的天真 · The Innocence of Father Brown', '吉尔伯特·切斯特顿 · G. K. Chesterton'),
    ('g-k-chesterton_the-man-who-was-thursday', '名为星期四的人 · The Man Who Was Thursday', '吉尔伯特·切斯特顿 · G. K. Chesterton'),
    ('wilkie-collins_no-name', '无名氏 · No Name', '威尔基·柯林斯 · Wilkie Collins'),
    ('frances-hodgson-burnett_little-lord-fauntleroy', '小少爷方特罗伊 · Little Lord Fauntleroy', '弗朗西丝·霍奇森·伯内特 · Frances Hodgson Burnett'),
    ('l-m-montgomery_anne-of-avonlea', '安维利镇的安妮 · Anne of Avonlea', '露西·莫德·蒙哥马利 · L. M. Montgomery'),
    ('l-m-montgomery_anne-of-the-island', '小岛上的安妮 · Anne of the Island', '露西·莫德·蒙哥马利 · L. M. Montgomery'),
    ('joseph-conrad_lord-jim', '吉姆爷 · Lord Jim', '约瑟夫·康拉德 · Joseph Conrad'),
    ('joseph-conrad_the-secret-agent', '密探 · The Secret Agent', '约瑟夫·康拉德 · Joseph Conrad'),
    ('john-buchan_the-thirty-nine-steps', '三十九级台阶 · The Thirty-Nine Steps', '约翰·巴肯 · John Buchan'),
    ('israel-zangwill_the-big-bow-mystery', '弓区大谜案 · The Big Bow Mystery', '伊斯雷尔·赞格威尔 · Israel Zangwill'),
]
_PROJECTS = {_BASE + slug + '/master/src/epub/': (title, author) for slug, title, author in _EDITIONS}
AUTHORS = tuple(dict.fromkeys(author.split(' · ')[0] for _, _, author in _EDITIONS))
_SUPPLEMENTS = re.compile(r'(?:titlepage|halftitlepage|imprint|epigraph|endnotes|loi|frontispiece|colophon|'
                          r'uncopyright|dedication|notice|editorial-note|authors-note|part-[0-9]+|book-[0-9]+)\.xhtml')


def _item(src, base):
    title, author = _PROJECTS[base]
    return dict(title=title, author=author, url=base + 'toc.xhtml', description=src['note'])


def search(src, query='', page=1):
    term = key(src.get('_category') or query)
    if len(term) > 1 and term in key(src['name']):
        term = ''
    found = [_item(src, base) for base, (title, author) in _PROJECTS.items()
             if not term or term in key(title + author)]
    return page_of(found, page)


def _xhtml(src, url):
    raw = net.request(src, url)
    root = rules.document(re.sub(br'^\s*<\?xml[^>]*\?>', b'', raw))
    if not hasattr(root, 'cssselect'):
        raise ValueError('未读到原版 XHTML 文档')
    return root


def book_info(src, item):
    url = rules.public_url(item['url'], src['url'])
    base = url.removesuffix('toc.xhtml')
    if base not in _PROJECTS or url != base + 'toc.xhtml':
        raise ValueError('未收录这个英文版本')
    return _item(src, base), url, _xhtml(src, url)


def _chapter(url):
    base, _, name = url.rpartition('text/')
    return (base in _PROJECTS and re.fullmatch(r'[a-z0-9][a-z0-9-]*\.xhtml', name)
            and not _SUPPLEMENTS.fullmatch(name))


def chapters(src, toc, root):
    base = toc.removesuffix('toc.xhtml')
    if base not in _PROJECTS or toc != base + 'toc.xhtml':
        raise ValueError('作品目录地址已变化')
    rows = {}
    for link in root.cssselect('#toc a[href]'):
        # 分节锚点与全文共用同一个文件，按首次出现的位置收录，防止同一章反复入架。
        url = urljoin(toc, link.get('href')).partition('#')[0]
        if not url.startswith(base) or not _chapter(url):
            continue
        name = ' '.join(link.text_content().split())
        if name:
            rows.setdefault(url, dict(title=name[:256], url=url))
    if not 0 < len(rows) <= rules.MAX_CHAPTERS:
        raise ValueError('本版目录未列出可读取的正文文件')
    return list(rows.values())


def content(src, url):
    url = rules.public_url(url, src['url'])
    if not _chapter(url):
        raise ValueError('此链接不是选集中的英文小说章节')
    page = _xhtml(src, url)
    for link in page.cssselect('[hidden], a[href*="endnotes.xhtml#"], nav, figure'):
        link.drop_tree()
    body = page.cssselect('body > section, body > article')
    text = '\n\n'.join(rules._plain(section) for section in body).strip()
    if not text or len(text) > rules.MAX_TEXT:
        raise ValueError('未取得可读的英文正文，或篇幅过长')
    return text
