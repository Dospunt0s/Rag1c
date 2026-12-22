"""Поиск в учебной базе. Нейросеть получает уже проверяемые числа и выдержки."""
import re
import sqlite3
from collections import defaultdict
from pathlib import Path
from periods import FIRST, LAST, fmt, span, periods

DATA = Path(__file__).resolve().parent / 'data'
TABLES = ['sales','sales_docs','returns','clients','products']
# Открываем только для чтения. Номер строки нужен для перехода к источнику.
db = sqlite3.connect((DATA/'sales.db').as_uri()+'?mode=ro&immutable=1',uri=True)
db.row_factory = sqlite3.Row
tables = {}
for name in TABLES:
    rows = db.execute(f'SELECT * FROM "{name}" ORDER BY rowid')
    tables[name] = [dict(row, idx=i) for i,row in enumerate(rows)]
db.close()
books = {p.stem:p.read_text(encoding='utf-8-sig').strip() for p in sorted((DATA/'knowledge').glob('*.md'))}

def norm(s):
    return s.lower().replace('ё','е').replace('‑','-').replace('–','-').strip()

def money(cents):
    return f'{cents/100:,.2f}'.replace(',',' ').replace('.',',')+' ₽'

def total(rows):
    return sum(round(r['amount']*100) for r in rows)

def count(rows):
    return len({r.get('doc_id') or r['return_id'] for r in rows})

def units(rows):
    return sum(r['qty'] for r in rows)

def group(rows,key):
    result = defaultdict(list)
    for row in rows:
        result[row[key]].append(row)
    return result

def source(table,rows):
    return dict(table=table, ids=[r['idx'] for r in rows])

def result(text, *, note='', columns=None, rows=None, sources=None, books=None):
    return dict(text=text,note=note,columns=columns or [],rows=rows or [],
                sources=sources or [],books=books or [])

# Небольшие словари для поиска по началу слова, например «Москве» и «Москва».
def filters(q):
    found = {}
    for client in tables['clients']:
        title = client['client']
        name = title.split('«')[-1].strip('»') if '«' in title else title.split()[1]
        if re.search(r'\b'+re.escape(norm(name))+r'\b', q):
            found['client'] = title
    if re.search(r'\b(?:ооо|ао|ип)\s',q) and 'client' not in found and not re.search('техноопт|чайпром|оптторг',q):
        raise ValueError('Не нашёл такого клиента. Проверьте название в разделе «Данные 1С».')
    for manager in MANAGERS:
        if re.search(r'\b'+norm(manager.split()[0]).removesuffix('а')+r'\w*\b',q):
            found['manager'] = manager
    for region in REGIONS:
        if re.search(r'\b'+norm(region).rstrip('аья')+r'\w*\b',q):
            found['warehouse' if 'склад' in q else 'region'] = region
    for stem, value in [('кухонн','Кухонная техника'),('климатическ','Климатическая техника'),
                        ('крупн\\w* бытов','Крупная бытовая техника'),('уход за дом','Уход за домом'),
                        ('красот','Красота и здоровье')]:
        if re.search(stem,q):
            found['category'] = value
    for stem,value in [('дилер','Дилер'),('розничн','Розничная сеть'),('корпоративн','Корпоративный'),
                       ('интернет-магазин','Интернет-магазин')]:
        if stem in q:
            found['segment'] = value
    for product in tables['products']:
        if re.search(r'\b'+norm(product['article'])+r'\b',q):
            found['article'] = product['article']
            break
    if 'article' not in found:
        if re.search(r'\b[а-яa-z]{1,4}-\d+\b',q) and not re.search(r'\b(?:топ|top)-',q):
            raise ValueError('Такого артикула нет в справочнике товаров.')
        for product in tables['products']:
            stem = norm(product['product'].split()[0]).rstrip('аыья')
            if re.search(r'\b'+stem+r'\w*',q):
                found['product'] = stem
                break
    doc = re.search(r'\b(?:то|вз)\d{2}-\d+\b',q)
    if doc:
        found['number'] = doc[0].upper()
    return found

MANAGERS = sorted(group(tables['sales'],'manager'))
REGIONS = sorted(group(tables['sales'],'region'))

def matches(row,conditions):
    for k,v in conditions.items():
        if k in ('product','warehouse'):
            if norm(v) not in norm(row.get(k,'')):
                return False
        elif row.get(k)!=v:
            return False
    return True

def choose(table,period,conditions):
    a,b = period
    return [r for r in tables[table] if a<=r['date'][:10]<=b and matches(r,conditions)]

def lookup(q):
    """Поиск подходящего раздела по словам вопроса среди пяти документов."""
    rules = [('скид|ндс|индексац|прайс','politika_skidok'),
             ('термостат|чайпром|служебн|качеств.*ч(э|ай)','kachestvo_che200'),
             ('регламент|гарант|срок.*верн|срок.*возврат|верну.*срок|брак|перевоз|транспортиров|оформ.*возврат|порог','reglament_vozvratov'),
             ('план|риск|сезонност','plan_prodazh_2026'),
             ('компани|техноопт|конфигурац|какие склады|уч[её]т','o_kompanii')]
    key = next((name for pattern,name in rules if re.search(pattern,q)),None)
    if not key:
        return
    sections = books[key].split('\n## ')[1:]
    if not sections:
        return result(books[key].split('\n',1)[1].strip(),books=[key])
    words = [w[:5] for w in re.findall('[а-я]{4,}',q)]
    section = max(sections,key=lambda s:sum(w in norm(s) for w in words))
    if key=='reglament_vozvratov':
        if re.search('перевоз|транспортир',q):
            section = sections[3]
        elif re.search('брак|порог|контроль',q):
            section = sections[2]
        elif re.search('гарант|срок',q):
            section = sections[0]
    if key=='politika_skidok' and re.search('дилер|базов|сетям|положен|корпоративн',q):
        section = '\n\n'.join([s.strip() for s in sections[:2]])
    if key=='plan_prodazh_2026':
        section = sections[2 if re.search('риск|сезонност',q) else 1 if re.search('менеджер|петров',q) else 0]
    if key=='politika_skidok' and re.search('индивидуал|выше 10|согласу',q):
        section = sections[2]
    if key=='politika_skidok' and re.search('ндс|индексац',q):
        section = sections[3]
    paragraphs = [' '.join(part.split('\n',1)[-1].split()) for part in section.split('\n\n') if part.strip()]
    return result('\n\n'.join(paragraphs), books=[key])

COMMENTS = [('сертификат','сертификат'),('отсроч','отсроч'),('предоплат','предоплат'),
            ('самовывоз','самовывоз'),('пятниц','пятниц'),('жалоб|жаловал|жалует','жалует'),
            ('срочн.*отгруз','срочная отгрузка'),('b2b|личн.*кабинет','b2b'),
            ('конкурент|оптторг','оптторг'),('отказ.*скидк','отказ'),
            ('повторн.*заказ','повторный заказ'),('перв.*поставк','первая поставка'),
            ('прям.*поставк','прямые поставки'),('согласован.*скид|скид.*согласован','скидка согласована')]

def comments(term,period,conditions):
    # Не ограничиваем число документов при подсчёте клиентов.
    ids = {r['doc_id'] for r in choose('sales',period,conditions)}
    docs = [r for r in tables['sales_docs'] if r['doc_id'] in ids and term in norm(r['comment'])]
    clients = group(docs,'client_id')
    lines = sorted([[g[0]['client'],len(g)] for g in clients.values()])
    return result(f'Клиентов — {len(lines)}. Подходящих документов — {len(docs)}.',
        note=f'В комментариях к реализациям ищем «{term}». Клиентов считаем один раз по коду, даже если у них несколько документов.',
        columns=['Клиент','Документов'], rows=lines, sources=[source('sales_docs',docs)])

def report(q,intervals,conditions):
    period = intervals[0]
    term = next((term for pattern,term in COMMENTS if re.search(pattern,q)),None)
    if term:
        return comments(term,period,conditions)
    if re.search('сколько (?:всего )?(?:у нас |в базе )?(?:разных |уникальных )?клиент|количество клиент',q):
        rows = choose('sales',period,conditions)
        return result(f'Покупали {len(group(rows,"client_id"))} клиентов.',note='Считаем разные коды клиентов в продажах.',sources=[source('sales',rows)])
    if re.search('без возврат|за вычетом возврат|с учетом возврат',q) and re.search('выруч|оборот|продаж',q):
        sold = choose('sales',period,conditions)
        returned = choose('returns',period,conditions)
        if 'warehouse' in conditions or len(intervals)>1:
            return result('Для вычета возвратов укажите один период без фильтра по складу.')
        return result(f'Продажи за вычетом возвратов — {money(total(sold)-total(returned))}.',
            note=f'Из продаж на {money(total(sold))} вычитаем возвраты на {money(total(returned))} по дате возврата.',
            sources=[source('sales',sold),source('returns',returned)])
    if 'перестал' in q or 'ушедш' in q or 'потерял' in q or 'не покупа' in q:
        sales = choose('sales',period,conditions)
        last = [(k,max(x['date'][:10] for x in g)) for k,g in group(sales,'client').items()]
        from datetime import date
        inactive = [[k,fmt(d)] for k,d in last if (date.fromisoformat(period[1])-date.fromisoformat(d)).days>=90]
        return result(f'Клиентов без покупок за последние 90 дней — {len(inactive)}.',
            note='Берём тех, кто покупал в выбранный период, и проверяем дату последней покупки относительно конца периода. Это признак паузы, а не доказательство ухода.',
            columns=['Клиент','Последняя покупка'],rows=inactive,sources=[source('sales',sales)])
    if re.search('прибыл|себестоим|марж|налог|остатк|прогноз|зарплат|доходност',q):
        return result('В учебной базе для этого недостаточно данных. Можно проверить выручку, количество проданных товаров и возвраты.')
    if 'number' not in conditions:
        ref = lookup(q)
        if ref and ('план' in q or not re.search('выручк|продали|сумма продаж|сколько.*возврат|почему.*вернул',q)):
            return ref
    refund = bool(re.search('возврат|возвращ|вернул|вернули|вз00-',q))
    table = 'returns' if refund else 'sales'
    label = 'Сумма возвратов' if refund else 'Выручка'
    note = ('Суммируем суммы строк по дате возврата.' if refund else
            'Складываем суммы строк продаж с учётом скидок и НДС. Возвраты не вычитаем. Документы считаем без повторов.')
    if not (refund or conditions or re.search('выруч|оборот|продаж|прода[лн]|реализац|купил|покуп|чек|клиент|товар|менеджер|топ|top|отгруз|заказ|динамик|сравн|документ',q)):
        return result('Не понял вопрос. Попробуйте указать показатель и период, например «Какая выручка за март 2025 года?»')
    if len(intervals)>1:
        groups = [choose(table,p,conditions) for p in intervals]
        lines = [[span(*p),money(total(g)),units(g)] for p,g in zip(intervals,groups)]
        delta = total(groups[-1])-total(groups[0])
        return result(f'{label} за последний из этих периодов относительно первого изменилась на {money(delta)}.',
            columns=['Период','Сумма','Штук'],rows=lines,note=note,
            sources=[source(table,g) for g in groups])
    rows = choose(table,period,conditions)
    proof = [source(table,rows)]
    if not rows:
        return result('По этим условиям записей нет. Проверьте период и условия поиска.',sources=proof)
    if 'number' in conditions or ('что отгруз' in q and period[0]==period[1] and 'client' in conditions):
        return result(f"{rows[0]['client']} · {fmt(rows[0]['date'])} · {money(total(rows))}",
            columns=['Товар','Штук','Сумма'],rows=[[r['product'],r['qty'],money(round(r['amount']*100))] for r in rows],sources=proof)
    if refund and not re.search('по месяц|по клиент|по менеджер|по товар',q):
        reasons = sorted(group(rows,'reason').items(),key=lambda x:-units(x[1]))
        head = f'Возвращено {units(rows)} шт. на {money(total(rows))}. Документов — {count(rows)}.'
        refs = []
        if conditions.get('article')=='ЧЭ-200':
            head += f' Самая частая причина — {reasons[0][0].lower()} ({units(reasons[0][1])} шт.).'
            refs = ['kachestvo_che200','reglament_vozvratov']
        sold = choose('sales',period,conditions)
        if units(sold):
            share = f'{100*units(rows)/units(sold):.1f}'.replace('.',',')
            note += f' За период продано {units(sold)} шт. Отношение количества возвратов к продажам за те же даты — {share}%.'
            proof.append(source('sales',sold))
        return result(head,note=note,columns=['Причина','Штук'],rows=[[reason,units(g)] for reason,g in reasons],sources=proof,books=refs)
    average = money(round(total(rows)/count(rows)))
    head = f'{label} — {money(total(rows))}. Документов — {count(rows)}, товаров — {units(rows)} шт.'
    if 'чек' in q or 'средн' in q:
        head = f'Средняя сумма документа — {average}. '+head
        note += ' Делим сумму на число документов.'
    choices = [('по месяц|помесяч|динамик','month','Месяц'),('по регион|по город','region','Регион'),
               ('по категор','category','Категория'),('по сегмент','segment','Сегмент'),
               ('по склад','warehouse','Склад'),('менеджер','manager','Менеджер'),
               ('клиент|покупател|кто покупа|контрагент','client','Клиент'),('товар|продукт|позиц|модел','product','Товар')]
    key,title = next(((k,t) for pattern,k,t in choices if re.search(pattern,q) and k not in conditions),('month','Месяц'))
    if key not in rows[0]:
        return result('В таблице возвратов нет сведений о складе.')
    groups = group(rows,key)
    by_units = bool(re.search('по количеству|в штуках|по числу штук|сам[а-я]* продаваем|по объему в шт',q))
    score = units if by_units else total
    pairs = sorted(groups.items()) if key=='month' else sorted(groups.items(),key=lambda x:-score(x[1]))
    limit = re.search(r'(?:топ|top)\s*[- ]?\s*(\d+)',q)
    if limit:
        pairs = pairs[:int(limit[1])]
    if key in ['client','product','manager'] and re.search('топ|top|лучш|больше всех|лидер|сам[а-я]* продаваем',q):
        metric = 'количеству штук' if by_units else ('сумме возвратов' if refund else 'сумме продаж')
        head = f'Рейтинг по {metric}. '+head
        note += ' Общая сумма включает всех участников рейтинга.'
    months = 'Январь Февраль Март Апрель Май Июнь Июль Август Сентябрь Октябрь Ноябрь Декабрь'.split()
    if key=='month':
        pairs = [(months[int(k[5:])-1]+' '+k[:4],g) for k,g in pairs]
    lines = [[k,money(total(g)),units(g)] for k,g in pairs]
    return result(head,note=note,columns=[title,label,'Штук'],rows=lines,sources=proof)

def analyse(question,previous=''):
    q = norm(question)
    try:
        # «А за май?» сохраняет предмет вопроса, но заменяет даты.
        when = periods(q)
        if re.search(r'\b(вчера|сегодня|недел\w*|позавчера)\b|\d{4}-\d{2}-\d{2}',q):
            return result('Укажите даты в формате ДД.ММ.ГГГГ. Например, с 01.04.2026 по 30.04.2026.')
        if previous and re.match(r'^(а |теперь )?(в |за |на |с )',q) and not re.search('продаж|выруч|возвра|сколько|како|каки|топ',q):
            if not re.search(r'\b20\d\d\b',q) and (years:=re.findall(r'\b20\d\d\b',previous)):
                when = periods(q+' '+years[-1])
            q = norm(previous)+' '+q
        conditions = filters(q)
        if any(a>b or a>LAST or b<FIRST for a,b in when):
            return result('Проверьте даты. В базе есть записи с 01.01.2025 по 30.11.2026.')
        actual = [(max(a,FIRST),min(b,LAST)) for a,b in when]
        answer = report(q,actual,conditions)
        if answer['sources']:
            answer['scope'] = ' · '.join([*(span(*p) for p in actual),*conditions.values()])
            if when!=actual:
                answer['note'] += ' Период неполный. Учтены только доступные даты.'
        answer['context'] = q[-1200:]
        return answer
    except ValueError as exc:
        return result(str(exc) if str(exc).startswith(('Не нашёл','Такого')) else 'Не удалось разобрать дату. Пример периода — с 01.04.2026 по 30.06.2026.')
