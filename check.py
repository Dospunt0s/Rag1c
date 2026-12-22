"""Сверка ответов с независимыми запросами SQLite. Запуск — python check.py."""
import sqlite3
from analysis import DATA, analyse, money

db = sqlite3.connect((DATA/'sales.db').as_uri()+'?mode=ro',uri=True)
answer = analyse('Какая выручка за 2 квартал 2026 года?')
n, docs, amount = db.execute("""
    SELECT COUNT(*), COUNT(DISTINCT doc_id), SUM(ROUND(amount*100))
    FROM sales WHERE date >= '2026-04-01' AND date < '2026-07-01'
""").fetchone()
assert (n,docs,amount)==(840,314,15155959464)
assert len(answer['sources'][0]['ids'])==n and money(amount) in answer['text']
print('II квартал 2026', n, 'строк,', docs, 'документов,',money(amount))

answer = analyse('Какие клиенты запрашивали сертификаты соответствия на всю партию?')
clients = db.execute("""
    SELECT client, COUNT(*) FROM sales_docs
    WHERE comment = 'Клиент запросил сертификаты соответствия на всю партию.'
    GROUP BY client_id ORDER BY client
""").fetchall()
assert answer['rows']==[list(r) for r in clients]
assert len(clients)==20 and len(answer['sources'][0]['ids'])==sum(n for _,n in clients)==40
print('Сертификаты — 20 клиентов и 40 документов')

answer = analyse('Почему возвращают чайник ЧЭ-200?')
qty = db.execute("SELECT SUM(qty) FROM returns WHERE article='ЧЭ-200'").fetchone()[0]
assert qty==1073 and sum(r[1] for r in answer['rows'])==qty
assert 'термостат' in answer['text'] and 'kachestvo_che200' in answer['books']
print('ЧЭ-200 — 1073 возвращённых чайника')
assert 'дилеры — 7%' in analyse('Какие скидки положены дилерам?')['text']
assert '32 408 750,00' in analyse('А за март?', 'Выручка за 2025 год')['text']
assert 'Проверьте даты' in analyse('Продажи за 2027 год')['text']

# Сверяем строки с исходной выгрузкой, независимо от того, как работает поиск.
from collections import Counter
import json

def verify_export(name,table,doc_key):
    path = DATA/'1c_export'/f'Document_{name}.json'
    docs = json.loads(path.read_text(encoding='utf-8-sig'))['value']
    posted = [d for d in docs if d['Posted'] and not d['DeletionMark']]
    expected = Counter(
        (d['Ref_Key'],d['Number'],d['Date'].replace('T',' '),d['Контрагент_Key'],
         d['Менеджер_Key'],p['Номенклатура_Key'],p['Количество'],round(p['Сумма']*100),
         p.get('ПричинаВозврата'))
        for d in posted for p in d['Товары'])
    reason = 'reason' if table=='returns' else 'NULL'
    actual = Counter(db.execute(f"""
        SELECT {doc_key}, number, date, client_id, manager_id, product_id, qty,
               ROUND(amount*100), {reason} FROM {table}
    """))
    assert expected==actual, table
    if table=='sales':
        headers = Counter((d['Ref_Key'],d['Комментарий'],round(d['СуммаДокумента']*100)) for d in posted)
        assert headers==Counter(db.execute('SELECT doc_id,comment,ROUND(doc_sum*100) FROM sales_docs'))
    print(table, len(posted), 'документов,', sum(actual.values()), 'строк совпали с выгрузкой')

verify_export('РеализацияТоваровУслуг','sales','doc_id')
verify_export('ВозвратТоваровОтПокупателя','returns','return_id')

def verify_sales(question,start,end):
    rows = db.execute("""SELECT rowid-1, ROUND(amount*100) FROM sales
                       WHERE DATE(date) BETWEEN ? AND ? ORDER BY rowid""",(start,end)).fetchall()
    result = analyse(question)
    assert result['sources'][0]['ids']==[r[0] for r in rows],question
    assert money(sum(r[1] for r in rows)) in result['text'],question

from calendar import monthrange
months = 'январь февраль март апрель май июнь июль август сентябрь октябрь ноябрь декабрь'.split()
for year in [2025,2026]:
    for m,name in enumerate(months,1):
        if year==2026 and m==12:
            continue
        start = f'{year}-{m:02d}-01'
        end = f'{year}-{m:02d}-{monthrange(year,m)[1]}'
        verify_sales(f'Выручка за {name} {year}',start,end)
    for quarter in range(1,5):
        m = quarter*3
        start = f'{year}-{m-2:02d}-01'
        end = min(f'{year}-{m:02d}-{monthrange(year,m)[1]}','2026-11-30')
        verify_sales(f'Оборот за {quarter} квартал {year}',start,end)
print('23 месяца и 8 кварталов — суммы и номера строк совпали с SQL')
verify_sales('Продажи с 1 по 15 марта 2025 года','2025-03-01','2025-03-15')
verify_sales('Выручка с 01.02.2026 по 15.02.2026','2026-02-01','2026-02-15')
assert not analyse('Выручка за 5 квартал 2025')['sources']
assert not analyse('Выручка за 31.02.2025')['sources']
assert not analyse('Какая прибыль за 2025?')['sources']
assert len(analyse('Продажи за 1 и 2 квартал 2026')['rows'])==2

for title,field,order in [('клиентов по выручке','client','SUM(amount)'),('товаров по количеству','product','SUM(qty)')]:
    expected = db.execute(f"""SELECT {field},SUM(ROUND(amount*100)),SUM(qty) FROM sales
                             WHERE date LIKE '2025-%' GROUP BY {field}
                             ORDER BY {order} DESC LIMIT 5""").fetchall()
    assert analyse(f'Топ-5 {title} за 2025 год')['rows']==[[k,money(s),n] for k,s,n in expected]

assert analyse('Какие клиенты перестали у нас покупать?')['rows']==[['ООО «Вектор»','28.04.2026']]
for question,condition in [('Как работает менеджер Петрова?', "manager LIKE 'Петрова %'"),
                           ('Как продавались кондиционеры по месяцам?', "product LIKE 'Кондиционер %'")]:
    expected = list(db.execute(f'SELECT SUM(ROUND(amount*100)), SUM(qty) FROM sales WHERE {condition} GROUP BY month ORDER BY month'))
    assert [r[1:] for r in analyse(question)['rows']]==[[money(s),n] for s,n in expected]
half = analyse('Сравни выручку за 1 полугодие 2025 и 1 полугодие 2026')
assert [row[1] for row in half['rows']]==['209 913 496,00 ₽','255 497 699,52 ₽']
print('Рейтинги, возвраты, клиенты, скидки, сравнение периодов и уточнения проверены.')
db.close()
print('Проверки пройдены. Внешние сервисы не использовались.')
