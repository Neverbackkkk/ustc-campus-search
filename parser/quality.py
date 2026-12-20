from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote,urlsplit
import re
from parser.extract import clean,published

SECTIONS=set('资料下载 通知公告 下载专区 教育培养 招生工作 教学信息 招生信息 新闻动态 新闻资讯 学工动态 党建工作 热点新闻 党建动态 办事指南 下载信息 文档下载 一、培养目标 图片新闻 通知通告 研究生招生 本科招生 学院新闻 文件下载 招生招聘 学院动态 研究生教育 公告通知 培养方案 下载中心 服务指南 规章制度 规章文件 科研动态 本科生教育'.split())
BUTTON=re.compile(r'^(?:下载打印|点击此处手动下载|立即下载|附件下载|点击下载|点击这里下载|下载|点击此处下载|附件[0-9一二三四五六七八九]*|下载附件|下载地址|查看详情|详细信息|更多|全文|原文|详情|[0-9.\-]+|[a-f\d-]{18,}(?:\.\w+)?)$',re.I)
def usable(t):
    return 4<=len(t)<=155 and t not in SECTIONS and not BUTTON.fullmatch(t) and '正在下载' not in t and '...' not in t and '…' not in t and '�' not in t

def sources(events):
    refs=defaultdict(list)
    for e in events.values():
        for url,label,*_ in e.get('links',[]):
            if usable(label.strip()):
                refs[url].append(label.strip())
    return refs

def polish(d,refs):
    old=d['title'].strip()
    text=d['content']
    html=d['file_type']=='html'
    url=d['file_url'] or d['page_url']
    path=urlsplit(url).path
    if (re.search('违规行为处罚通报|拟录取名单|获奖名单|名单公示|发展预备党员公示|预备党员转正公示|公示名单|拟推荐名单|拟接收名单|资助名单|通讯录|拟聘公示|拟录用|复试名单',old)
            or re.search(r'(?<!\d)[1-9]\d{5}(?:19|20)\d{2}[01]\d[0-3]\d\d{3}[\dX](?!\d)',text)
            or len(set(re.findall(r'(?<!\d)1[3-9]\d{9}(?!\d)',text)))>=4):
        return 'roster_or_personal_data'
    if html and ('如果下载没有自动开始' in text or '正在下载,请稍候' in old):
        return 'download_bridge'
    if html and re.search(r'/(?:list\d*|main|index)\.(?:htm[l]?|psp)$',path) and (
          len(re.findall(r'20\d{2}[-./]\d{1,2}[-./]\d{1,2}',text))>=3 or path.endswith('main.htm')):
        return 'navigation'
    if html and (re.search(r'(\.(?:mp4|avi|zip|rar|xls[x]?|pptx?)\b.*){2}',text[:1600],re.I) or
                 (len(text)<105 and re.search(r'\.(?:pdf|doc[x]?|xls[x]?|zip|rar|ppt[x]?)\s*$',text,re.I))):
        return 'file_listing'
    if html and len(text)<105 and (old in SECTIONS or len(text)<48) and not re.search('流程|网站|指南|办法|报名|申请|地址|咨询',text):
        return 'thin_page'
    if html and (re.match(r'^(?:中国科学技术大学|中国科大|中科大).{1,14}(?:学院|系|研究院|大学)$',old) or old in SECTIONS):
        candidates=refs.get(url,[])
        heading=re.split(r'\s+(?:\S{2,10}\s+)?20\d{2}[-./年]\d{1,2}[-./月]\d{1,2}',text[:175])[0]
        if usable(heading) and len(heading)<140 and heading!=text[:175]:
            candidates=[*candidates,heading]
        if candidates:
            old=max(candidates,key=lambda t:(t in text[:180],len(t)))
        elif old in SECTIONS:
            return 'unresolved_section'
    if not html and (BUTTON.fullmatch(old) or len(old)<3 or re.search(r'^[a-f\d-]{24,}',old,re.I)):
        filename=clean(unquote(Path(path).stem))
        titles=[*refs.get(url,[]),*refs.get(d['page_url'],[])]
        if usable(filename) and re.search('[\u4e00-\u9fff]',filename):
            titles.insert(0,filename)
        head=re.split(r'\s+(?:姓\s*名|学\s*号|填表|备\s*注|时间|单位|院系|附件|20\d\d|一、|申报人|项目负责人|各院|校教字|教材名称|说明|专业|盖章|申请人)',text[:120])[0]
        if usable(head) and len(head)<85:
            titles.append(head)
        if not titles:
            return 'unresolved_button'
        old=titles[0]
    if html and not d['publish_date']:
        stamp=published(text[:len(old)+40])
        if stamp and old in text[:len(old)+12] and re.search(r'20\d{2}-\d{2}-\d{2}\s+\d+\s+',text[:len(old)+40]):
            d['publish_date']=stamp
    d['title']=clean(old)
    return ''
