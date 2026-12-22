const { createApp, toRaw, markRaw } = Vue

// Короткая подпись кнопки и полный вопрос, который попадёт в переписку.
const prompts = [
  ['trending-up','Выручка за квартал','Какая выручка за 2 квартал 2026 года?'],
  ['users','Топ-5 клиентов','Топ-5 клиентов по выручке за 2025 год'],
  ['file-check-2','Сертификаты','Какие клиенты запрашивали сертификаты соответствия на всю партию?'],
  ['undo-2','Возвраты чайников','Почему возвращают чайник ЧЭ-200?'],
  ['percent','Скидки дилерам','Какие скидки положены дилерам?'],
  ['chart-column','По месяцам','Как продавались кондиционеры по месяцам?'],
  ['calendar-days','Сравнить полугодия','Сравни выручку за 1 полугодие 2025 и 1 полугодие 2026'],
  ['users','Потерянные клиенты','Какие клиенты перестали у нас покупать?'],
  ['receipt-text','Продажи Петровой','Как работает менеджер Петрова?']
]
const labels = {sales:'Продажи',sales_docs:'Реализации',returns:'Возвраты',clients:'Клиенты',products:'Товары',books:'Документы'}
const names = {date:'Дата',number:'№ документа',client:'Клиент',product:'Товар',qty:'Штук',price:'Цена, ₽',discount:'Скидка, %',amount:'Сумма, ₽',vat:'НДС, ₽',region:'Регион',manager:'Менеджер',warehouse:'Склад',doc_sum:'Итого, ₽',comment:'Комментарий',reason:'Причина',segment:'Сегмент',article:'Артикул',category:'Категория',inn:'ИНН',Code:'Код',main_manager:'Основной менеджер',base_price:'Базовая цена, ₽'}
const columns = {
  sales:'date number client product qty amount price discount vat region manager warehouse segment article category',
  sales_docs:'date number client comment doc_sum region manager warehouse segment',
  returns:'date number client product qty amount reason manager region category article segment',
  clients:'Code client inn region segment main_manager',products:'article product category base_price Code'
}
const rub = new Intl.NumberFormat('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2})
const titles = {settings:'Настройки',rename:'Название чата',remove:'Удаление чата',data:'Данные 1С'}
const mobile = () => matchMedia('(max-width: 760px)').matches
const download = (name,content,type='text/plain') => {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob(['\ufeff',content],{type}))
  a.download = name
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}

// IndexedDB хранит переписку именно в этом браузере, отдельно от исходной базы 1С.
let db
function historyDB() {
  return new Promise((resolve,reject)=>{
    const req = indexedDB.open('technoopt-1c',1)
    req.onupgradeneeded = () => req.result.createObjectStore('chats',{keyPath:'id'})
    req.onerror = () => reject(req.error)
    req.onsuccess = () => {
      db = req.result
      const all = db.transaction('chats').objectStore('chats').getAll()
      all.onerror = () => reject(all.error)
      all.onsuccess = () => resolve(all.result.sort((a,b)=>b.time-a.time))
    }
  })
}
function transcript(m) {
  const a=m.answer
  if(!a) return m.question
  return [m.question,a.ai?'Ответ '+(a.model||'GigaChat')+'\n'+a.ai:'Локальный ответ',a.warning,a.scope,a.text,
    a.columns.join('\t'),...a.rows.map(r=>r.join('\t')),a.note,
    ...a.sources.map(s=>labels[s.table]+' · строк '+s.ids.length),...a.books.map(k=>k+'.md')
  ].filter(Boolean).join('\n')
}

const app = createApp({
  data:()=>({
    prompts, titles, labels, names, page:0, side:!mobile(), chats:[],activeId:null,menu:null,
    model:'',models:[],chosen:'',checking:false,checkError:'',checkId:0,
    draft:'',key:'',online:false,tempKey:'',modal:'',notice:'',target:null,newTitle:'',
    tab:'sales',selection:null,sourceLabel:'',search:'',sheet:0,cache:{},loading:false,books:{},book:''
  }),
  computed:{
    current(){ return this.chats.find(c=>c.id===this.activeId) },
    busy(){ return !!this.current?.messages.some(m=>!m.answer) },
    fields(){ return columns[this.tab]?.split(' ') || [] },
    paragraphs(){ return (this.books[this.book]||'').replace(/^(#+ .+)$/gm,'\n\n$1\n\n').split(/\n\n+/).map(x=>x.replaceAll('\n',' ').trim()).filter(Boolean) },
    filtered(){
      const rows = this.cache[this.tab]||[]
      const base = this.selection ? this.selection.ids.map(i=>rows[i]).filter(Boolean) : rows
      const term = this.search.toLowerCase().trim()
      return term ? base.filter(r=>this.fields.some(k=>String(this.format(k,r[k])).toLowerCase().includes(term))) : base
    },
    pages(){return Math.max(1,Math.ceil(this.filtered.length/50))},
    visible(){return this.filtered.slice(50*this.sheet,50*(this.sheet+1))},
    sum(){
      const k = this.fields.find(k=>k==='amount'||k==='doc_sum')
      return k ? rub.format(this.filtered.reduce((s,r)=>s+Math.round(r[k]*100),0)/100)+' ₽' : ''
    }
  },
  watch:{
    search(){ this.sheet=0; this.resetScroll() },
    sheet(){ this.resetScroll() }
  },
  async mounted(){
    this.readBooks()
    try {
      this.chats = await historyDB()
      this.activeId = this.chats[0]?.id
      this.scroll()
    } catch {this.toast('Браузер не разрешил сохранять историю.')}
    matchMedia('(max-width: 760px)').addEventListener('change',()=>this.side=!mobile())
  },
  methods:{
    store(c,remove=false){
      if(!db) return this.toast('Чаты доступны только до закрытия страницы.')
      const tx=db.transaction('chats','readwrite')
      tx.onabort=()=>this.toast('Не удалось сохранить историю в браузере.')
      const chats=tx.objectStore('chats')
      if(remove) chats.delete(c.id)
      else {
        const saved=structuredClone(toRaw(c))
        saved.messages=saved.messages.filter(m=>m.answer)
        if(saved.messages.length) chats.put(saved)
      }
    },
    toast(message){
      this.notice=message
      clearTimeout(this.timer)
      this.timer=setTimeout(()=>this.notice='',3500)
    },
    close(){this.menu=null; this.modal=''; this.tempKey='';this.resetCheck()},
    dialog(kind,c){
      this.modal=kind; this.target=c; this.newTitle=c.title
      this.$nextTick(()=>this.$refs.nameField?.select())
    },
    rename(){if(this.newTitle.trim()){this.target.title=this.newTitle.trim(); this.store(this.target); this.close()}},
    remove(){
      this.store(this.target,true)
      this.chats=this.chats.filter(c=>c.id!==this.target.id)
      if(this.activeId===this.target.id) this.selectChat(this.chats[0]?.id)
      this.close()
    },
    exportChat(c){download(c.title.slice(0,40).replace(/[\\/:?*"<>|]/g,'')+'.txt',c.messages.map(transcript).join('\n\n————\n\n'))},
    async copy(m){
      try{await navigator.clipboard.writeText(transcript(m)); this.toast('Ответ скопирован')}
      catch {this.toast('Браузер запретил копирование. Переписку можно скачать через меню чата.')}
    },
    resetCheck(){
      this.checkId++;this.checking=false;this.models=[];this.chosen='';this.checkError=''
    },
    settings(){
      this.modal='settings';this.online=!!this.key;this.tempKey=this.key
      this.resetCheck();this.chosen=this.model
    },
    async checkConnection(){
      const id=++this.checkId
      this.checking=true;this.checkError='';this.models=[]
      try {
        const res=await fetch('/api/gigachat/check',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({key:this.tempKey.trim()})})
        const data=await res.json()
        if(id!==this.checkId) return
        if(data.error) this.checkError=data.error
        else if(data.models?.length){
          this.models=data.models
          if(!this.models.includes(this.chosen)) this.chosen=''
        } else throw Error()
      } catch {
        if(id===this.checkId) this.checkError='Не удалось связаться с локальной программой. Проверьте запуск сервера.'
      } finally {if(id===this.checkId) this.checking=false}
    },
    saveSettings(){
      this.key=this.online?this.tempKey.trim():''
      this.model=this.online?this.chosen:''
      this.close()
    },
    newChat(){this.selectChat(null);this.$refs.field.focus()},
    selectChat(id){
      this.activeId=id; this.draft=''; this.resize()
      if(mobile()) this.side=false
      this.scroll()
    },
    resize(){
      this.$nextTick(()=>{
        const f=this.$refs.field
        f.style.height='auto'
        f.style.height=Math.min(144,f.scrollHeight)+'px'
      })
    },
    scroll(){this.$nextTick(()=>{this.$refs.feed.scrollTop=this.$refs.feed.scrollHeight})},
    async ask(text){
      const question=text.trim()
      if(!question||this.busy) return
      if(!this.current){
        this.activeId=crypto.randomUUID()
        this.chats.unshift({id:this.activeId,title:question.slice(0,80),messages:[]})
      }
      const c=this.current
      c.time=Date.now()
      this.chats.sort((a,b)=>b.time-a.time)
      const previous=c.messages.at(-1)?.answer?.context||''
      c.messages.push({question,answer:null})
      const m=c.messages.at(-1)
      if(text===this.draft){this.draft='';this.resize()}
      this.scroll()
      try {
        const res=await fetch('/api/ask',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({question,previous,key:this.key,model:this.model})})
        if(!res.ok) throw Error()
        m.answer=await res.json()
      } catch {
        m.answer={text:'Не удалось получить ответ от программы. Убедитесь, что локальный сервер запущен, и попробуйте ещё раз.',columns:[],rows:[],sources:[],books:[]}
      }
      if(this.chats.includes(c)) this.store(c)
      if(c.id===this.activeId) this.$nextTick(()=>{
        const articles=this.$refs.feed.querySelectorAll('article')
        articles[articles.length-1]?.scrollIntoView({block:'start'})
      })
    },
    async readBooks(){
      try {this.books=await (await fetch('/api/books')).json();this.book=Object.keys(this.books)[0]}
      catch {this.toast('Не удалось загрузить документы.')}
    },
    bookTitle(k){return this.books[k]?.split('\n')[0].replace(/^# /,'')||k},
    openBook(k){this.book=k;this.openData({table:'books'})},
    openData(s,scope='',index=0){
      this.modal='data'
      this.changeTab(s?.table||'sales',s?.ids?s:null)
      this.sourceLabel=scope
      const dates=scope.match(/\d\d\.\d\d\.\d{4} — \d\d\.\d\d\.\d{4}/g)
      if(dates?.length>1) this.sourceLabel=dates[index]
    },
    async changeTab(tab,selection=null){
      this.tab=tab;this.sheet=0;this.search='';this.selection=selection;this.resetScroll()
      if(tab==='books'||this.cache[tab]) return
      this.loading=true
      try {
        const res=await fetch('/api/data/'+tab)
        if(!res.ok) throw Error()
        this.cache[tab]=markRaw(await res.json())
      } catch {this.toast('Не удалось открыть таблицу.')}
      finally {this.loading=false}
    },
    resetScroll(){this.$nextTick(()=>this.$refs.scrollTable?.scrollTo(0,0))},
    format(k,v){
      if(k==='date') return v.slice(0,10).split('-').reverse().join('.')
      if(['amount','price','vat','base_price','doc_sum'].includes(k)) return rub.format(v)
      return v
    },
    csv(){
      const quote=v=>'"'+String(v??'').replaceAll('"','""')+'"'
      const rows=this.filtered.map(r=>this.fields.map(k=>typeof r[k]==='number'?String(r[k]).replace('.',','):this.format(k,r[k])))
      const output=[this.fields.map(k=>names[k]),...rows].map(row=>row.map(quote).join(';')).join('\r\n')
      download(labels[this.tab]+'.csv',output,'text/csv;charset=utf-8')
    }
  }
})
app.component('ico',{props:['n'],template:'<svg class="ico" aria-hidden="true"><use :href="\'icons.svg#\'+n"/></svg>'})
app.mount('#app')
