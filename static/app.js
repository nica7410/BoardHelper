const $ = selector => document.querySelector(selector)
const main = $('#main')
const esc = value => String(value ?? '').replace(/[&<>"']/g, c =>
  ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]))
const icon = name => `<svg class="icon" aria-hidden="true"><use href="#${name}"/></svg>`
const tag = name => `<span class="tag">${esc(name)}</span>`
const listLink = `<a href="#/" class="back">${icon('back')} 게시판으로</a>`
const state = {page: 1, query: '', tag: '', order: 'latest', posts: []}
let mode = 'local'
let routeId = 0
let timer

function notify(message) {
  $('#notice').textContent = message
  $('#notice').hidden = false
  clearTimeout(timer)
  timer = setTimeout(() => $('#notice').hidden = true, 4200)
}

async function api(url, data) {
  const response = await fetch('/api/' + url, data ? {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)
  } : {})
  const value = await response.json()
  if (!response.ok) throw Error(value.error || '요청을 처리하지 못했습니다.')
  return value
}

function date(value) {
  const d = new Date(value.replace(' ', 'T') + 'Z')
  return d.toLocaleDateString('sv-SE', {timeZone:'Asia/Seoul'}).replaceAll('-', '.')
}

function author(name) {
  return `<span class="author"><i class="tone${name.charCodeAt(0)%5}">${esc(name[0])}</i>${esc(name)}</span>`
}

function postRow(p) {
  return `<a class="post" href="#/post/${p.id}">
    <div><h3>${esc(p.title)} <small>${icon('chat')}${p.comment_count}</small></h3>
    <div class="tags">${p.tags.map(tag).join('')}</div></div>
    ${author(p.author)}<time>${date(p.created_at)}</time></a>`
}

function renderList() {
  const q = state.query.trim().toLowerCase()
  const items = state.posts.filter(p => (!state.tag || p.tags.includes(state.tag)) &&
    [p.title,p.author,...p.tags].some(x => x.toLowerCase().includes(q)))
  if (state.order === 'comments') items.sort((a,b) => b.comment_count - a.comment_count)
  $('#count').textContent = items.length
  const pages = Math.ceil(items.length/8)
  state.page = Math.min(state.page, pages || 1)
  $('#rows').innerHTML = items.slice((state.page-1)*8,state.page*8).map(postRow).join('') ||
    '<p class="empty">표시할 게시글이 없습니다.</p>'
  $('#pages').innerHTML = Array.from({length: pages}, (_, i) =>
    `<button class="${state.page===i+1?'active':''}">${i+1}</button>`).join('')
  $('#activeTag').innerHTML = state.tag ? `<button class="tag"># ${esc(state.tag)} ×</button>` : ''
  document.querySelectorAll('[data-tag]').forEach(btn => btn.classList.toggle('chosen', btn.dataset.tag === state.tag))
}

function board() {
  const tags = new Map()
  state.posts.forEach(p => p.tags.forEach(t => tags.set(t, (tags.get(t)||0)+1)))
  main.innerHTML = `<div class="layout"><section>
    <div class="heading"><h1>학습 게시판 <span id="count"></span></h1><span id="activeTag"></span></div>
    <div class="filters"><label class="search">${icon('search')}<input type="search" aria-label="게시글 검색" placeholder="제목, 작성자, 태그 검색" value="${esc(state.query)}"></label>
    <select aria-label="정렬 방식"><option value="latest">최신순</option><option value="comments">댓글 많은 순</option></select></div>
    <div class="card"><div class="columns"><span>게시글</span><span>작성자</span><span>작성일</span></div><div id="rows"></div></div>
    <div id="pages"></div></section>
    <aside><div class="helper"><img src="/static/bot.svg" alt=""><h2>AI 도우미</h2>
    <p>궁금한 내용을 물어보세요.<br>관련 글을 찾아드릴게요.</p>
    <form id="quick"><input required aria-label="빠른 질문" maxlength="1000" placeholder="게시판에 질문하기"><button aria-label="질문 보내기">${icon('arrow')}</button></form></div>
    <section class="card topics"><h2><b>#</b> 인기 태그</h2>${[...tags].sort((a,b)=>b[1]-a[1]).slice(0,7).map(([t,n])=>
      `<button data-tag="${esc(t)}"><span>${esc(t)}</span><small>${n}</small></button>`).join('')}</section></aside></div>`
  const reset = () => { state.page=1; renderList() }
  $('.search input').oninput = e => {state.query=e.target.value; reset()}
  $('select').value = state.order
  $('select').onchange = e => {state.order=e.target.value; reset()}
  $('#pages').onclick = e => {
    if (e.target.matches('button')) {state.page=Number(e.target.textContent); renderList(); window.scrollTo(0,0)}
  }
  $('#activeTag').onclick = () => {state.tag=''; reset()}
  document.querySelectorAll('[data-tag]').forEach(btn => btn.onclick = () => {
    state.tag = btn.dataset.tag===state.tag?'':btn.dataset.tag
    reset()
    window.scrollTo(0,0)
  })
  $('#quick').onsubmit = e => {
    e.preventDefault()
    initialQuestion = $('#quick input').value
    location.hash = '/ask'
  }
  renderList()
}

function result(data) {
  const suggestion = data.suggestion
  return `<div class="result"><strong>${icon('spark')} ${data.mode==='local'?'로컬 분석':'Flash-Lite'}</strong>
    <p>${esc(data.answer)}</p>
    ${data.warning ? `<p>${esc(data.warning)}</p>` : ''}
    ${data.sources?.length ? '<h3>참고 게시글</h3>' + data.sources.map(s =>
      `<a href="#/post/${s.id}">#${s.id} · ${esc(s.title)} ${s.score ? '<small>유사도 '+s.score.toFixed(3)+'</small>':''}</a>`).join('') : ''}
    ${data.related_excerpt ? `<blockquote>#${data.read_ids[0]} · ${esc(data.related_excerpt)}</blockquote>`:''}
    ${suggestion ? `<h3>추천 제목과 태그</h3><p>${esc(suggestion.title)}</p><div class="tags">${suggestion.tags.map(tag).join('')}</div>`:''}
    ${data.tools ? `<footer>사용 도구 · ${data.tools.map(esc).join(' → ')}</footer>`:''}</div>`
}

async function busy(button, fn) {
  const old = button.innerHTML
  button.disabled = true
  button.textContent = '처리 중…'
  try { await fn() } catch (err) { notify(err.message) }
  finally { button.disabled=false; button.innerHTML=old }
  await updateMode().catch(() => notify('남은 호출 수를 확인할 수 없습니다.'))
}

function detail(p) {
  main.innerHTML = `<div class="narrow">${listLink}<article class="card pad">
    <div class="tags">${p.tags.map(tag).join('')}</div><h1>${esc(p.title)}</h1>
    <div class="meta">${author(p.author)}<time>${date(p.created_at)}</time>
    <button class="soft" id="summary">${icon('spark')} AI 요약</button></div>
    <div id="summaryResult" aria-live="polite"></div><p class="body">${esc(p.body)}</p>
    <h2>댓글 ${p.comments.length}</h2>
    ${p.comments.map(c => `<div class="comment"><div class="meta">${author(c.author)}<time>${date(c.created_at)}</time></div><p>${esc(c.body)}</p></div>`).join('')}
    <form id="comment"><textarea required maxlength="2000" name="body" placeholder="댓글을 남겨 주세요" aria-label="댓글"></textarea>
    <div class="actions"><input name="author" aria-label="댓글 작성자" maxlength="30" placeholder="작성자 (기본 익명)"><button class="primary">댓글 등록</button></div></form></article></div>`
  $('#summary').onclick = e => busy(e.currentTarget, async () => {
    const target = $('#summaryResult')
    target.innerHTML = result(await api('agent/run',{action:'summarize_thread', post_id:p.id, message:'본문과 댓글 요약'}))
  })
  $('#comment').onsubmit = e => {
    e.preventDefault()
    const form = e.target
    busy(form.querySelector('button'), async () => {
      await api('posts/'+p.id+'/comments', fields(form))
      const updated = await api('posts/'+p.id)
      if (form.isConnected) {detail(updated); $('#comment').scrollIntoView({block:'end'})}
    })
  }
}

function fields(form) {
  const data = Object.fromEntries(new FormData(form))
  if (!data.author.trim()) delete data.author
  if ('tags' in data) data.tags = data.tags.split(',').map(s=>s.trim()).filter(Boolean)
  return data
}

let draft = {}
function write() {
  main.innerHTML = `<div class="narrow">${listLink}<form id="compose" class="card pad">
    <h1>새 글 작성</h1>
    <label>제목<input name="title" required maxlength="120" placeholder="질문의 핵심을 한 줄로 써 주세요"></label>
    <label>내용<textarea name="body" required maxlength="4800" placeholder="공부한 내용과 궁금한 점을 적어 주세요"></textarea></label>
    <label>태그<input name="tags" maxlength="200" placeholder="쉼표로 구분해 주세요 (예: RAG, 검색)"></label>
    <label>작성자<input name="author" maxlength="30" placeholder="익명"></label>
    <div id="review" aria-live="polite"></div><div class="actions">
    <button type="button" id="inspect" class="soft">${icon('spark')} AI로 점검</button>
    <button class="primary">게시글 등록</button></div></form></div>`
  const form = $('#compose')
  for (const [key,value] of Object.entries(draft)) form.elements[key].value = value
  const remember = () => {draft=Object.fromEntries(new FormData(form))}
  form.oninput = remember
  $('#inspect').onclick = e => busy(e.currentTarget, async () => {
    const target = $('#review')
    const content = [form.elements.title.value,form.elements.body.value].join('\n').trim()
    if (!content) throw Error('먼저 제목이나 내용을 입력해 주세요.')
    const data = await api('agent/run',{action:'detect_duplicate',message:'이 초안을 올려도 될까?',draft:content})
    target.innerHTML = result(data)
    if (data.suggestion) {
      const btn = document.createElement('button')
      btn.type = 'button'
      btn.textContent = '제목과 태그 적용'
      btn.className = 'soft'
      btn.onclick = () => {
        form.elements.title.value = data.suggestion.title
        form.elements.tags.value = data.suggestion.tags.join(', ')
        remember()
        form.elements.title.focus()
      }
      target.firstElementChild.append(btn)
    }
    target.scrollIntoView({block:'nearest'})
  })
  form.onsubmit = e => {
    e.preventDefault()
    busy(form.querySelector('.primary'), async () => {
      const p = await api('posts',fields(form))
      draft = {}
      Object.assign(state, {query:'', tag:'', page:1, order:'latest'})
      location.hash='/post/'+p.id
    })
  }
}

function modeHint() {
  return mode==='local'?'로컬 검색과 원문 발췌로 답합니다. 외부 API를 호출하지 않습니다.':'Flash-Lite 사용 중입니다. 질문과 관련 글이 Google로 전송될 수 있습니다.'
}

let initialQuestion = ''
function assistant() {
  main.innerHTML = `<div class="narrow">${listLink}<div class="card pad">
   <h1>AI 도우미</h1><p id="modeHint">${modeHint()}</p>
   <form id="ask"><textarea required maxlength="1000" aria-label="질문" placeholder="질문이나 글쓰기 요청을 입력해 주세요"></textarea>
   <div class="actions"><select aria-label="답변 방식"><option value="agent">자동 판단</option><option value="rag">게시글 근거 검색</option></select>
   <button class="primary">${icon('spark')} 질문하기</button></div></form>
   <div class="examples">${['프로세스와 스레드의 차이는?', '6번 댓글 요약', 'RAG chunk 크기는 어떻게 정해?'].map(q=>`<button>${q}</button>`).join('')}</div>
   <div id="answer" aria-live="polite"></div></div></div>`
  const form = $('#ask'), input = $('#ask textarea'), target = $('#answer')
  form.onsubmit = e => {
    e.preventDefault()
    const message = input.value.trim()
    busy(form.querySelector('button'), async () => {
      target.innerHTML = ''
      const reply = form.querySelector('select').value==='agent'
        ? await api('agent/run',{message}) : await api('rag/ask',{question:message})
      target.innerHTML = result(reply)
    })
  }
  document.querySelectorAll('.examples button').forEach(b=>b.onclick=()=>{input.value=b.textContent; input.focus()})
  if (initialQuestion) {input.value=initialQuestion; initialQuestion=''; form.requestSubmit()}
}

async function route() {
  const id = ++routeId
  const path = location.hash.slice(1) || '/'
  window.scrollTo(0,0)
  $('#boardNav').classList.toggle('active',path!='/ask')
  $('#askNav').classList.toggle('active',path==='/ask')
  main.innerHTML = '<p class="empty">불러오는 중…</p>'
  try {
    if (path==='/write') return write()
    if (path==='/ask') return assistant()
    if (/^\/post\/\d+$/.test(path)) {
      const post = await api('posts/'+path.split('/')[2])
      if (id===routeId) detail(post)
    } else {
      state.posts = await api('posts')
      if (id===routeId) board()
    }
  } catch (error) {
    if (id===routeId) main.innerHTML = listLink + '<p>'+esc(error.message)+'</p>'
  }
}

async function updateMode() {
  const status = await api('status')
  mode = status.mode
  if ($('#modeHint')) $('#modeHint').textContent = modeHint()
  $('#mode').textContent = mode==='local'?'로컬 모드':`Flash-Lite · ${status.remaining}회 남음`
  $('#mode').title = '이 앱의 UTC 일일 호출 제한 기준'
}
updateMode().catch(()=>notify('서버 연결을 확인해 주세요.')).finally(()=>{
  window.onhashchange = route
  route()
})
