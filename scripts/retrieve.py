"""Search a user-selected offline bibliographic snapshot with auditable screening."""
import argparse,re,sys,math,unicodedata,collections,json
from pathlib import Path
sys.dont_write_bytecode=True
from paperio import load,require,folder,save_text
def norm(x):return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',str(x))).strip().casefold()
def identifier(v):
    return re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)','',norm(v))
def flatten(v):
    if isinstance(v,list):return ' '.join(flatten(x)for x in v)
    if isinstance(v,dict):return ' '.join(flatten(i)for i in v.values())
    return str(v or '')
def rows(obj):
    if isinstance(obj,list):return obj
    if isinstance(obj.get('message'),dict):
        msg=obj['message'];return msg.get('items',[msg])
    if isinstance(obj.get('resultList'),dict):return obj['resultList'].get('result',[])
    for k in ('records','items','results','documents','data'):
        if isinstance(obj.get(k),list):return obj[k]
    if 'title'in obj:return [obj]
    raise ValueError('未知记录格式，请先核对结构并整理为数组')
def first(record,*keys):
    return next((record[k]for k in keys if record.get(k)not in (None,'',[])),'')
def yearof(row):
    for k in ('year','pubYear','publication_year','firstPublicationDate','published-print','published-online','published','issued'):
        m=re.search(r'\b(?:18|19|20)\d{2}\b',flatten(row.get(k)))
        if m:return int(m[0])
    return None
def author_text(v):
    if isinstance(v,list):return '; '.join(s for s in map(author_text,v)if s)
    if not isinstance(v,dict):return flatten(v)
    if 'author'in v:return author_text(v['author'])
    label=first(v,'fullName','name','display_name','literal','collectiveName')
    if label:return flatten(label)
    return ' '.join(flatten(s)for s in (first(v,'given','firstName','initials'),first(v,'family','lastName'),v.get('suffix'))if s)
def venue_text(row):
    v=first(row,'journalTitle','container-title','venue','journal')
    if not v and isinstance(row.get('journalInfo'),dict):v=row['journalInfo'].get('journal')
    if isinstance(v,dict):v=first(v,'title','name','medlineAbbreviation','ISOAbbreviation')
    return flatten(v)
def build(data,cfg):
    groups=cfg.get('concepts',[])
    require(isinstance(groups,list)and groups and all(type(g)is list and g and all(type(x)is str and x.strip()for x in g)for g in groups),'concepts 是非空同义词分组')
    require(type(cfg.get('exclude',[]))is list and all(type(s)is str for s in cfg.get('exclude',[])),'exclude 需要检索词数组')
    require(type(cfg.get('known_ids',[]))is list and all(type(s)in(str,int)for s in cfg.get('known_ids',[])),'known_ids 需要标识数组')
    minimum=cfg.get('min_groups',len(groups))
    require(type(minimum)is int and 1<=minimum<=len(groups),'min_groups 需在 1 与概念组数之间')
    forbid=[norm(s)for s in cfg.get('exclude',[])if s.strip()]
    yr=cfg.get('years');docs=[];freq=collections.Counter()
    require(yr is None or (type(yr)is list and len(yr)==2 and all(type(y)is int for y in yr) and yr[0]<=yr[1]),'years 需要起止年份数组，起始年份不晚于结束年份')
    for i,r in enumerate(data):
        require(type(r)is dict,'记录必须为对象')
        title=flatten(first(r,'title','name','articleTitle'))
        abstract=flatten(first(r,'abstract','abstractText','summary','description'))
        fields=(norm(title),norm(abstract),norm(flatten(first(r,'keywords','subject','keywordList','terms'))))
        found=[]
        for ix,group in enumerate(groups):
            hits=[(term,weight)for term in group for field,weight in zip(fields,[3,1,1.5])if norm(term)in field]
            if hits:
                freq[ix]+=1
                found.append(dict(concept=ix,terms=sorted(set(t for t,v in hits)),weight=max(v for t,v in hits)))
        source=first(r,'id','key','uid','paperId','pmid','pmcid')
        y=yearof(r);doi=identifier(first(r,'doi','DOI'))
        tags=[]
        if yr and y is None:tags.append('year_unknown')
        if yr and y is not None and not (yr[0]<=y<=yr[1]):tags.append('outside_years')
        if not title:tags.append('title_unknown')
        if not abstract:tags.append('abstract_missing')
        if len(found)<minimum:tags.append('concept_gap')
        excluded=[t for t in forbid if any(t in part for part in fields)]
        if excluded:tags.append('possible_exclusion')
        docs.append(dict(row=i,id=str(source),doi=doi,title=title,year=y,authors=author_text(first(r,'authorString','authors','author','creator','authorList')),venue=venue_text(r),hits=found,excluded_terms=excluded,flags=tags,location=r.get('location','')))
    grouped=collections.defaultdict(list)
    for d in docs:
        d['retrieval_score']=round(sum(hit['weight']*(1+math.log((len(docs)+1)/(freq[hit['concept']]+1)))for hit in d['hits']),6)
        if d['doi']:grouped['doi:'+d['doi']].append(d['row'])
        if d['title']:grouped['title:'+norm(d['title'])].append(d['row'])
    collisions={k:z for k,z in grouped.items()if len(z)>1}
    def order(d):
        review=any(x in d['flags']for x in ('concept_gap','possible_exclusion','year_unknown','outside_years'))
        return review,-d['retrieval_score'],d['row']
    docs.sort(key=order)
    previous=set(map(identifier,cfg.get('known_ids',[])))-{''}
    for x in docs:
        x['known_in_snapshot']=bool({x['doi'],identifier(x['id'])}&previous)
    return dict(count=len(docs),records=docs,duplicate_candidates=collisions,settings=cfg,
       caution='检索命中只用于初排。先回看原记录，人工确定纳排、身份、版本与最终相关度。')
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('spec',type=Path);ap.add_argument('destination',type=Path)
    a=ap.parse_args()
    cfg=json.loads(a.spec.read_text(encoding='utf-8-sig'))
    require(type(cfg)is dict and type(cfg.get('sources'))is list and cfg['sources']and all(type(s)is str and s.strip()for s in cfg['sources']),'sources 需要非空文件名数组')
    data=[]
    for path in cfg['sources']:
        f=a.spec.parent/path;require(not f.is_symlink()and f.is_file(),'需要本案可读的本地快照')
        for i,r in enumerate(rows(json.loads(f.read_text(encoding='utf-8-sig')))):
            data.append({**r,'location':str(path)+' #'+str(i)})
    result=build(data,cfg)
    dest=folder(a.destination,True)
    out=dest/'matches.json'
    save_text(out,json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n',replace=False)
    require(len(json.loads(out.read_text(encoding='utf8'))['records'])==len(data),'快照回读不完整')
    print('记录',len(data),'疑似重复组',len(result['duplicate_candidates']))
    print(result['caution'])
if __name__=='__main__':
    try:main()
    except (KeyError,TypeError,OSError,ValueError,AttributeError)as e:sys.exit('未完成 '+str(e))
