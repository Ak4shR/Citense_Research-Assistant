// Local design study only. Fixed public records, no application APIs or live actions.
const {demo,refs,proof}=records
const papers=Object.values(demo)
const extras=[
 {title:'Beyond the benchmark: a longitudinal investigation of reproducibility, missing evidence and uncertainty in multilingual scientific question answering across low-resource research collections',status:'Processing'},
 {title:'臨床研究における多言語文献検索とエビデンスの検証',status:'Import failed'},
 {title:'التلخيص القائم على الأدلة في المكتبات الرقمية',status:'Processing'},
 {title:'Évaluer les sources dans les archives numérisées',status:'Import failed'},
]
const scenes={
 demo:['Retrieval-augmented generation',papers,'Demo project · Read only'],
 large:['Language models & retrieval',[...papers,...refs],'Collection preview · Bibliography imports'],
 single:['Reading Self-RAG',[demo.selfrag],'Personal project'],
 empty:['My first project',[],'Personal project'],
 edges:['Multilingual evidence review',[...extras,demo.dpr,demo.colbert],'Import preview · Example file names'],
 notes:['Retrieval-augmented generation',papers,'Demo project · Read only'],
}
const options={map:'Citation map',methods:'Method families',ask:'Ask this project',years:'Timeline',activity:'Reading activity'}
const $=id=>document.getElementById(id)
const ico=name=>'<svg class="icon" aria-hidden="true"><use href="#'+name+'"/></svg>'
const button=(what,label,style='plain')=>'<button data-action="'+what+'" class="'+style+'">'+label+'</button>'
const link=(what,label,style='plain')=>'<a href="#'+what+'" class="'+style+'">'+label+'</a>'
const names={demo:'Demo library',large:'Large collection',single:'Single paper',empty:'New project',edges:'Imports',notes:'No saved review'}
const panel=$('panel')
let current,source,ready,reported,lastFocus
function openPanel(title,html){
 if(panel.hidden) lastFocus=document.activeElement
 document.body.classList.toggle("evidence-mode",title==="Evidence" && !lastFocus?.closest(".maincol"))
 $('paneltitle').textContent=title
 $('content').innerHTML=html
 panel.hidden=false
 document.body.classList.add('show')
 panel.scrollTop=0
 $('close').focus({preventScroll:true})
}
function closePanel(){
 panel.hidden=true
 document.body.classList.remove('show','evidence-mode')
 lastFocus?.focus({preventScroll:true})
}
$('close').onclick=closePanel
function pdf(k,page){
 return '<a class="primary" target="_blank" rel="noopener" href="../../../evals/corpus/'+k+'.pdf#page='+page+'">'+ico('FileText')+'Open in PDF '+ico('ArrowUpRight')+'</a>'
}
const cite=id=>button('proof:'+id,ico('BookOpen')+demo[proof[id].k].name+' · p. '+proof[id].page,'cite')
const proofFor={selfrag:'generate',colbert:'late',rag:'condition',attention:'architecture',dpr:'independent'}
function row(p){
 const meta=p.authors?[p.authors[0]+(p.authors.length===2?' & '+p.authors[1]:' et al.'),p.year,p.venue]:[p.year]
 const details=meta.filter(Boolean).concat(p.page?['Reference only']:[]).join(' · ')
 return button('paper:'+p.key,'<span class="papericon">'+ico('FileText')+'</span><span class="grow"><bdi>'+p.title+'</bdi>'+
  (details?'<span class="meta">'+details+'</span>':'')+
  (p.status?'<span class="flag '+(p.status==='Processing'?'wait':'fail')+'">'+ico(p.status==='Processing'?'Clock3':'CircleAlert')+p.status+(p.status==='Processing'?'':' · Retry')+'</span>':'')+
  '</span>'+(p.report?'<span class="hasreport">'+ico('NotebookText')+'Report</span>':'')+ico('ChevronRight'),'row')
}
function rowList(list){return list.map(row).join('')}
function bar(){
 const left=ready.length-reported.length
 if(!ready.length)return ''
 if(ready.length===1&&reported.length===1)return '<div class="coverage">'+ico('NotebookText')+'Report available '+button('reports','View report '+ico('ArrowRight'),'inline')+'<span class="grow"></span>'+button('asked',ready.filter(p=>p.question).length+' answered question '+ico('ChevronRight'),'answered')+'</div>'
 return '<div class="coverage">'+ico('Files')+'<div>'+button('reports',String(reported.length),'number')+' of '+button('ready',String(ready.length),'number')+
 (ready.length===1?' paper has a report':ready.length!==source.length?' ready papers have reports':' papers have reports')+'</div>'+
 (left?button('remaining','Generate the rest '+ico('ArrowRight'),'inline'):button('reports','View report '+ico('ArrowRight'),'inline'))+
 '<span class="grow"></span>'+button('asked',ready.filter(p=>p.question).length+' answered '+(ready.filter(p=>p.question).length===1?'question':'questions')+' '+ico('ChevronRight'),'answered')+'</div>'
}
function notes(){
 const one=current==='single'
 const no=['edges','notes','large'].includes(current)
 return '<section class="research"><div class="line heading"><h2>Research notes</h2>'+button('about',ico('Info')+'About','subtle')+'</div><div class="notes sheet">'+
 (no?'<div class="blank"><span class="tile">'+ico('NotebookPen')+'</span><h3>No saved review yet</h3><p>Find shared themes and open problems across your ready papers. Each finding links to its source.</p>'+button('generate','Generate research notes','primary')+'<p class="fine">One review job · No automatic runs</p></div>':
 one?'<div class="label">'+ico('BookOpen')+'From this paper</div><h3>Retrieval on demand</h3><p>Self-RAG learns when to retrieve passages and uses special tokens to reflect on its output.</p><div class="refs">'+cite('generate')+'</div><hr><div class="label">Open problem</div><h3>Can citations support every claim?</h3><div class="refs">'+cite('faith')+'</div><hr><p>Add a second paper to see shared themes.</p>':
 '<div class="label">'+ico('Layers')+'Shared themes</div><h3>Retrieval during generation</h3><p>RAG and Self-RAG both use retrieved passages during generation. Self-RAG retrieves them on demand.</p><div class="refs">'+cite('condition')+cite('generate')+'</div>'+
 '<details class="expand"><summary>More themes and open problems '+ico('ChevronDown')+'</summary>'+
 '<h3>Separate encoders</h3><p>DPR and ColBERT encode the query separately from the text being searched.</p><div class="refs">'+cite('independent')+cite('late')+'</div>'+
 '<hr><div class="label">'+ico('ScanSearch')+'Open problems</div><h3>Where do citations fall short?</h3><p>Self-RAG can still produce claims its citations do not fully support.</p><div class="refs">'+cite('faith')+'</div>'+
 '<h3>Could both RAG components be pretrained together?</h3><div class="refs">'+cite('future')+'</div></details>')+'</div></section>'
}
const prompts=['When does Self-RAG retrieve passages?','How do DPR and ColBERT encode queries?']
function composer(){
 const small=current==='single'
 const promptsHere=small?[prompts[0],'What limitations do the authors report?']:current==='edges'?[prompts[1]]:prompts
 return '<section class="sheet askbox"><div class="line">'+ico('MessagesSquare')+'<input aria-label="Ask a question" id="ask" placeholder="'+(small?'Ask about this paper':'Ask across this project')+'">'+button('send',ico('ArrowUp')+'<span class="sr">Ask</span>','primary')+'</div><div class="suggest">'+promptsHere.map((q,i)=>button('suggest:'+i,q,'suggestion')).join('')+'</div></section>'
}
function library(){
 if(current==='empty')return '<section class="sheet empty"><span class="tile">'+ico('FolderOpen')+'</span><h2>Start with a paper</h2><p>Upload a PDF or find a paper by title. Then ask a question and check the exact passage behind each answer.</p><div class="refs">'+button('add',ico('Upload')+'Upload a PDF','primary')+button('find',ico('Search')+'Find papers','secondary')+'</div>'+link('demo','Explore the demo library '+ico('ArrowRight'),'inline')+'</section>'
 return bar()+'<div class="grid"><div class="maincol">'+composer()+
 '<div class="line heading"><h2>Papers</h2><div class="grow"></div>'+
 (source.length>1?'<label>'+ico('Search')+'<input id="filter" aria-label="Filter papers" placeholder="Filter"></label>'+button('select',ico('ListChecks')+'Select','secondary'):'')+'</div>'+
 (current==='large'?'<div class="filters">'+link('methods',ico('Layers')+'Group by method','secondary')+link('years',ico('CalendarDays')+'By year','secondary')+'</div>':'')+
 '<section class="sheet list" id="list">'+rowList(source.slice(0,8))+'</section>'+
 (source.length>8?button('all','Show all '+source.length+' titles '+ico('ChevronDown'),'all'):'')+
 '</div>'+notes()+'</div>'
}
const groups=[
 ['Retrieval-augmented generation',['generate','condition']],
 ['Passage retrieval',['independent','late']],
 ['Attention architecture',['architecture']]
]
function idea(){
 const category=options[current]
 let body=''
 if(current==='map'){
  const pairs=[['sr','rag'],['rd','dpr'],['ra','attention'],['dc','colbert'],['dr','rag']]
  const route=['selfrag','rag','dpr','colbert']
  const chain='<div class="path">'+route.map((k,i)=>'<div>'+button('paper:'+k,ico('FileText')+demo[k].name,'node')+'</div>'+(i<3?button('proof:'+['sr','rd','dc'][i],'cites '+ico('ArrowRight'),'edge'):'')).join('')+'</div>'
  body=chain+'<p>Selected links confirmed in these PDFs. A missing link does not mean a paper was never cited.</p><div class="sheet chain">'+
  pairs.map(([key,target])=>'<div class="flow">'+button('paper:'+proof[key].k,demo[proof[key].k].name)+
  '<span class="arrow">cites '+ico('ArrowRight')+'</span>'+button('paper:'+target,demo[target].name)+cite(key)+'</div>').join('')+'</div>'
 }else if(current==='years'){
  body='<p>Publication years from paper metadata. Open a title to inspect its source.</p><div class="sheet">'+[2017,2020,2023].map(y=>'<section class="year"><h3>'+button('year:'+y,String(y),'inline')+'</h3><div>'+rowList(papers.filter(r=>r.year===y))+'</div></section>').join('')+'</div>'
 }else if(current==='methods'){
  body='<p>Group only when a passage supports the method. Papers can appear in more than one group.</p><div class="sheet">'+groups.map(([name,ids])=>'<section class="group"><h3>'+name+'</h3><div class="refs">'+ids.map(cite).join('')+'</div></section>').join('')+
  '<section class="group">'+button('unclassified','Needs evidence · '+refs.length+' titles '+ico('ChevronRight'),'inline')+'<p>Bibliography entries have no indexed full text in this preview.</p></section></div>'
 }else if(current==='activity'){
  body='<p>Activity in this project. Opening a paper does not imply it has been read.</p><div class="sheet">'+papers.map((p,i)=>'<div class="line activity">'+button('paper:'+p.key,p.name,'inline')+'<div class="refs">'+
   (i!==4?button('paper:'+p.key,ico('BookOpen')+'Opened','cite'):'No activity')+(p.report?button('paper:'+p.key,ico('NotebookText')+'Report','cite'):'')+(p.question?button('asked',ico('MessagesSquare')+'Asked','cite'):'')+'</div></div>').join('')+'</div><p>Illustrative opened states. Report and question counts come from the local test run.</p>'
 }else{
  body=composer()+'<h3>Recent questions</h3><div class="sheet">'+papers.filter(p=>p.question).map(p=>button('proof:'+proofFor[p.key],p.question+ico('ChevronRight'),'row')).join('')+'</div>'
 }
 return '<section class="idea"><div class="line heading"><h2>'+category+'</h2>'+link('demo','Back to overview','inline')+'</div>'+body+'</section>'
}
function render(){
 closePanel()
 current=location.hash.slice(1)||'demo'
 if(!Object.hasOwn(scenes,current)&&!Object.hasOwn(options,current))current='demo'
 const key=current==='methods'?'large':current in scenes?current:'demo'
 const [title,items,scope]=scenes[key]
 source=items
 ready=source.filter(p=>p.id)
 reported=ready.filter(p=>p.report)
 const sw=Object.entries(names).map(([id,name])=>link(id,name+ico(id===key?'Check':'ChevronRight'))).join('')
 const tabs=[['overview','Overview','PanelsTopLeft'],['ask','Ask','MessagesSquare'],['review','Literature review','NotebookPen'],['find','Find papers','Search']]
 $('preview').innerHTML='<header><div class="wrap line"><a href="#demo" class="brand">'+logo+'Citense</a><span class="divide"></span>'+
 '<details class="switch"><summary>'+ico('Folders')+'Projects '+ico('ChevronDown')+'</summary><div class="pop">'+sw+'</div></details>'+
 '<span class="crumb">'+ico('ChevronRight')+' '+title+'</span><span class="grow"></span>'+
 '<details class="profile"><summary aria-label="Guest profile">'+ico('CircleUserRound')+'<span>Guest</span>'+ico('ChevronDown')+'</summary><div class="pop">'+button('profile',ico('Settings')+'Account and usage')+button('signout',ico('LogOut')+'Sign out')+'</div></details></div></header>'+
 '<main class="wrap"><div class="hero"><div><div class="label">'+ico(key==='demo'||key==='notes'?'FlaskConical':'FolderOpen')+scope+'</div><h1>'+title+'</h1>'+
 (key==='large'?'<p>Five indexed papers and 32 reference titles from the RAG bibliography.</p>':'')+'</div>'+book+
 (['large','single','edges'].includes(key)?button('add',ico('Plus')+'Add papers','primary add'):'')+'</div>'+
 '<nav aria-label="Project">'+tabs.map(([id,t,i])=>button(id,ico(i)+t,id===(current==='ask'?'ask':'overview')?'active':'')).join('')+'</nav>'+
 (current in options?idea():library())+
 '<footer><div class="label">Design preview</div><div class="refs">'+sw+'</div><div class="label">Explore options</div><div class="refs">'+Object.entries(options).map(([id,v])=>link(id,v)).join('')+'</div></footer></main>'
 const exp=document.querySelector('.expand')
 if(exp)exp.open=innerWidth>700
 document.querySelectorAll('details:not(.expand)').forEach(d=>d.ontoggle=()=>{if(d.open)document.querySelectorAll('header details').forEach(e=>{if(e!==d)e.open=false})})
 if($('filter'))$('filter').oninput=e=>{
  const matches=source.filter(p=>[p.title,p.year,p.venue,...(p.authors||[])].join(' ').toLowerCase().includes(e.target.value.toLowerCase()))
  $('list').innerHTML=rowList(matches)||'<p>No matching titles</p>'
 }
 window.scrollTo(0,0)
}
function action(key,el){
 const [cmd,id]=key.split(':')
 if(cmd==='remaining'){
  const missing=ready.filter(p=>!p.report)
  openPanel('Generate missing reports','<h2>Choose papers</h2><p>Only ready papers without a saved report are eligible.</p>'+
    missing.map(p=>'<label class="choice"><input type="checkbox" checked>'+p.title+'</label>').join('')+
    '<div class="estimate" aria-live="polite"></div><p>Estimates assume every section has evidence. Provider retries can add requests. Check your allowance before starting.</p>'+button('confirm','Continue to quota check','primary'))
  function estimate(){
   const n=panel.querySelectorAll('input:checked').length
   panel.querySelector('.estimate').textContent=n+' selected · '+n+' report '+(n===1?'job':'jobs')+' · '+(n*29)+' model calls on a full first pass, up to '+(n*57)+' with section retries.'
   panel.querySelector('.primary').disabled=!n
  }
  panel.querySelectorAll('input').forEach(c=>c.onchange=estimate)
  estimate()
  return
 }
 const p=demo[id]||refs.find(x=>x.key===id)
 const set={reports:['Saved reports',reported],ready:['Ready papers',ready],unclassified:['Needs evidence',refs],year:['Papers from '+id,papers.filter(p=>p.year===Number(id))],select:['Select papers',ready]}
 if(cmd==='proof'){
  const {k,page,section,text}=proof[id]
  openPanel('Evidence','<div class="label">'+ico('BookOpen')+section+' · Page '+page+'</div><h2>'+demo[k].title+'</h2><p>'+demo[k].authors[0]+' et al. · '+demo[k].year+'</p><blockquote><mark>'+text+'</mark></blockquote>'+pdf(k,page))
 }else if(cmd==='paper'&&p){
  if(p.page)return openPanel('Bibliography entry','<div class="label">RAG · References · Page '+p.page+'</div><blockquote><mark>'+p.title+'</mark></blockquote>'+pdf('rag',p.page))
  openPanel('Paper details','<h2>'+p.title+'</h2><p>'+p.authors.join(', ')+'</p><p>'+p.year+(p.venue?' · '+p.venue:'')+' · arXiv '+p.id+'</p>'+pdf(id,1)+'<hr><h3>Method passage</h3>'+cite(proofFor[id]))
 }else if(set[cmd]){
  const [title,rows]=set[cmd]
  openPanel(title,rowList(rows))
 }else if(cmd==='asked'){
  openPanel('Answered questions',ready.filter(p=>p.question).map(p=>'<h3>'+p.name+'</h3><p>'+p.question+'</p>').join('')||'<p>Ask a question to start your history.</p>')
 }else if(cmd==='generate'){
  openPanel('Generate research notes','<h2>Shared themes and open problems</h2><p>Use one literature review job across the ready papers. Only claims with evidence will appear.</p><p>Estimated 13 model calls on a full first pass, up to 25 with a second pass. Provider retries may add requests.</p>'+button('confirm','Generate notes','primary'))
 }else if(cmd==='all'){
  $('list').innerHTML=rowList(source);el.hidden=true
 }else if(cmd==='suggest'){
  $('ask').value=el.textContent;$('ask').focus()
 }else if(cmd==='overview'){location.hash=current in scenes?current:'demo'}
 else if(cmd==='ask'&&$('ask')){$('ask').focus()}
 else if(cmd==='about')openPanel('About research notes','<p>Shared themes need support from at least two papers. Open problems must be grounded in explicit limitations or future work. Select a source to inspect the passage.</p>')
 else openPanel(({profile:'Account and usage',find:'Find papers',add:'Add papers',review:'Literature review',send:'Ask this project',confirm:'Generation preview'})[cmd]||'Preview','<p>This action is a design preview. No data is sent or changed.</p>')
}
document.addEventListener('click',e=>{
 const el=e.target.closest('[data-action]')
 if(el)action(el.dataset.action,el)
 document.querySelectorAll('header details').forEach(d=>{if(!d.contains(e.target)||e.target.closest('button'))d.open=false})
})
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'){
  if(!panel.hidden)closePanel()
  document.querySelectorAll('header details[open]').forEach(d=>{d.open=false;d.querySelector('summary').focus()})
 }
})
window.onhashchange=render
render()
